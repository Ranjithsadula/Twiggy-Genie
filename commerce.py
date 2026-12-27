import math
import os
import secrets
import time
from contextvars import ContextVar
from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel, Field

from store_db import D, R, centres, normalize, state

current = ContextVar("uid")
hosts = ["127.0.0.1:*", "localhost:*", "localhost", "127.0.0.1"] + [
    h for h in [os.getenv("RENDER_EXTERNAL_HOSTNAME"), os.getenv("PUBLIC_HOST")] if h
]
mcp = FastMCP(
    "Twiggy Genie",
    stateless_http=True,
    json_response=True,
    transport_security=TransportSecuritySettings(
        allowed_hosts=hosts,
        allowed_origins=["https://" + h for h in hosts]
        + ["http://localhost:*", "http://127.0.0.1:*"],
    ),
)


class Dish(BaseModel):
    id: str
    restaurant_id: str
    name: str
    restaurant: str
    cuisine: str
    veg_type: str
    jain_friendly: bool
    allergens: list[str]
    spice_level: int
    price: int
    rating: float
    prep_minutes: int
    eta_minutes: int
    quantity: int = 1


class Restaurant(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    is_open: bool
    eta_minutes: int
    min_price: int


class Matches(BaseModel):
    restaurants: list[Restaurant]
    dishes: list[Dish]


class Menu(BaseModel):
    restaurant_id: str
    is_open: bool
    dishes: list[Dish]


class Cart(BaseModel):
    items: list[Dish]
    total: int
    address: str
    eta_minutes: int
    budget: int
    above_2000: bool


class Preview(Cart):
    confirmation_id: str
    expires_at: float


class Order(Cart):
    order_id: str
    status: str
    placed_at: float


class Result(BaseModel):
    order: Order | None = None
    confirmation_id: str | None = None
    requires_second_confirmation: bool = False
    message: str


def require(condition, message):
    if not condition:
        raise ValueError(message)


def allowed(d, diet):
    return (
        diet == "nonveg"
        or (diet == "eggetarian" and d["veg_type"] in ("veg", "egg"))
        or (d["veg_type"] == "veg" and (diet != "jain" or d["jain_friendly"]))
    )


def safe(d, p):
    return allowed(d, p["diet"]) and not set(p["allergens"]).intersection(
        d["allergens"]
    )


def show(d, p, quantity=1):
    r = R[d["restaurant_id"]]
    lat, lng = centres[p["city"]] if p["lat"] is None else (p["lat"], p["lng"])
    a, b, x, y = map(math.radians, (lat, lng, r["lat"], r["lng"]))
    h = (
        math.sin((a - x) / 2) ** 2
        + math.cos(a) * math.cos(x) * math.sin((b - y) / 2) ** 2
    )
    travel = math.ceil(12742 * math.asin(math.sqrt(min(1, h))) * 60 / 25)
    return Dish(
        **d,
        restaurant=r["name"],
        cuisine=r["cuisine"],
        eta_minutes=d["prep_minutes"] + travel,
        quantity=quantity,
    )


@mcp.tool()
def search_restaurants(
    query: str = "",
    city: str = "",
    cuisine: str = "",
    veg: bool = False,
    max_price: int | None = None,
    min_rating: float = 0,
    max_eta: int | None = None,
    min_spice: int = 0,
    max_spice: int = 5,
    diet: Literal["veg", "nonveg", "jain", "eggetarian"] | None = None,
    exclude_allergens: list[str] | None = None,
    restaurant_id: str = "",
    is_open: bool | None = True,
    limit: Annotated[int, Field(ge=1, le=500)] = 40,
) -> Matches:
    """Find open restaurants and matching dishes in the user's city. Prices in rupees and ETA in minutes. Profile restrictions always apply."""
    with state(current.get()) as s:
        p = s["profile"]
    bad = set(normalize(exclude_allergens or []))
    found = []
    for d in D.values():
        r = R[d["restaurant_id"]]
        if (
            r["city"] != p["city"]
            or (is_open is not None and is_open != r["is_open"])
            or (city and city.title() != r["city"])
        ):
            continue
        if restaurant_id and restaurant_id != r["id"]:
            continue
        if cuisine.lower() not in r["cuisine"].lower() or r["rating"] < min_rating:
            continue
        if (
            query.lower()
            not in (
                " ".join([d["name"], r["name"], r["cuisine"], d["id"], r["id"]])
            ).lower()
        ):
            continue
        if (
            not safe(d, p)
            or bad.intersection(d["allergens"])
            or (veg and d["veg_type"] != "veg")
            or (diet and not allowed(d, diet))
        ):
            continue
        if not min_spice <= d["spice_level"] <= max_spice or d["price"] > min(
            p["budget"], max_price if max_price is not None else p["budget"]
        ):
            continue
        item = show(d, p)
        if max_eta is None or item.eta_minutes <= max_eta:
            found.append(item)
    found.sort(key=lambda d: (-d.rating, d.eta_minutes, d.price))
    groups = {}
    for d in found:
        groups.setdefault(d.restaurant_id, []).append(d)
    return Matches(
        restaurants=[
            Restaurant(
                **R[k],
                eta_minutes=min(i.eta_minutes for i in v),
                min_price=min(i.price for i in v),
            )
            for k, v in groups.items()
        ],
        dishes=found[:limit],
    )


@mcp.tool()
def get_menu(restaurant_id: str) -> Menu:
    """Return diet-compatible dishes for one local restaurant. Check is_open and budget before ordering."""
    with state(current.get()) as s:
        p = s["profile"]
    r = R.get(restaurant_id)
    require(r and r["city"] == p["city"], "Restaurant unavailable in your city")
    return Menu(
        restaurant_id=restaurant_id,
        is_open=r["is_open"],
        dishes=[
            show(d, p)
            for d in D.values()
            if d["restaurant_id"] == restaurant_id and safe(d, p)
        ],
    )


def cart(s):
    p = s["profile"]
    items = []
    for key, n in s["cart"].items():
        d = D[key]
        r = R[d["restaurant_id"]]
        require(
            r["is_open"] and r["city"] == p["city"],
            "Restaurant closed or outside your city",
        )
        require(safe(d, p), "Blocked by diet or declared allergens")
        items.append(show(d, p, n))
    limits = s.get("limits", {})
    for i in items:
        require(
            i.eta_minutes <= limits.get("max_eta", float("inf")),
            "Requested ETA exceeded",
        )
        require(
            not set(i.allergens).intersection(limits.get("exclude_allergens", [])),
            "Request allergen conflict",
        )
        for diet in limits.get("diets", []):
            require(allowed(D[i.id], diet), "Request diet conflict")
    total = sum(i.price * i.quantity for i in items)
    cap = limits.get("max_total", float("inf"))
    require(
        total <= cap,
        f"₹{total} exceeds the requested ₹{cap} cap. Clear the cart to start a new request.",
    )
    require(
        total <= p["budget"],
        f"₹{total} exceeds your ₹{p['budget']} budget. Raise the limit in Profile and retry.",
    )
    return Cart(
        items=items,
        total=total,
        address=p["address"] + ", " + p["city"],
        eta_minutes=max([i.eta_minutes for i in items], default=0),
        budget=min(p["budget"], cap),
        above_2000=total > 2000,
    )


@mcp.tool()
def add_to_cart(
    dish_id: str,
    quantity: Annotated[int, Field(strict=True, ge=1, le=99)] = 1,
    action: Literal["add", "set", "remove", "swap", "decrement"] = "add",
    replace_id: str | None = None,
    max_total: int | None = None,
    max_eta: int | None = None,
    exclude_allergens: list[str] | None = None,
    diet: Literal["veg", "jain", "eggetarian", "nonveg"] | None = None,
) -> Cart:
    """Add or edit a dish. For swap supply replace_id and new dish_id. Optional max_total enforces an additional cap."""
    with state(current.get(), True) as s:
        c = s["cart"]
        require(dish_id in D, "Unknown dish")
        if action == "swap":
            require(replace_id in c, "Select an item to swap")
            del c[replace_id]
        if action == "decrement":
            require(dish_id in c, "Item missing")
            c[dish_id] -= quantity
            if c[dish_id] <= 0:
                del c[dish_id]
        elif action == "remove":
            require(dish_id in c, "Item missing")
            del c[dish_id]
        else:
            c[dish_id] = quantity + (0 if action == "set" else c.get(dish_id, 0))
            require(c[dish_id] <= 99, "Maximum quantity is 99")
        limits = s.setdefault("limits", {})
        for key, value in [("max_total", max_total), ("max_eta", max_eta)]:
            if value is not None:
                limits[key] = min(value, limits.get(key, value))
        limits["exclude_allergens"] = normalize(
            limits.get("exclude_allergens", []) + (exclude_allergens or [])
        )
        if diet:
            limits["diets"] = sorted(set(limits.get("diets", []) + [diet]))
        if not c:
            s.update(limits={}, dialog={})
        result = cart(s)
        require(
            max_total is None or result.total <= max_total, "Requested budget exceeded"
        )
        s["pending"] = None
        s["dialog"]["shown"] = None
        return result


@mcp.tool()
def view_cart() -> Cart:
    """View the current cart, ETA and total."""
    with state(current.get()) as s:
        return cart(s)


def issue(s, second=False):
    c = cart(s)
    require(c.items, "Your cart is empty")
    key = secrets.token_urlsafe(24)
    expires = time.time() + 300
    s["pending"] = dict(
        key=key, expires=expires, snapshot=c.model_dump(), second=second
    )
    return Preview(**c.model_dump(), confirmation_id=key, expires_at=expires)


@mcp.tool()
def preview_order() -> Preview:
    """Show this exact preview and ask for consent. ID expires after five minutes."""
    with state(current.get(), True) as s:
        return issue(s)


@mcp.tool()
def place_order(confirmation_id: str) -> Result:
    """Only after explicit consent. Over ₹2000 ask again and use the new ID after a second yes."""
    with state(current.get(), True) as s:
        a = s["pending"]
        c = cart(s)
        require(
            a
            and a["key"] == confirmation_id
            and a["expires"] > time.time()
            and a["snapshot"] == c.model_dump(),
            "Invalid or expired confirmation. Preview again.",
        )
        if c.above_2000 and not a["second"]:
            return Result(
                confirmation_id=issue(s, True).confirmation_id,
                requires_second_confirmation=True,
                message=f"Total ₹{c.total} is above ₹2,000. Confirm again with yes?",
            )
        order = Order(
            **c.model_dump(),
            order_id=secrets.token_hex(8),
            placed_at=time.time(),
            status="PLACED",
        )
        s["orders"].insert(0, order.model_dump())
        s.update(cart={}, pending=None, dialog={}, limits={})
        return Result(order=order, message="Order placed")


stages = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


def status(o):
    if o["status"] != "CANCELLED":
        o["status"] = stages[max(0, min(4, int((time.time() - o["placed_at"]) // 30)))]
    return o


def lookup(s, key):
    for o in s["orders"]:
        if o["order_id"] == key:
            return Order(**status(o))
    raise ValueError("Order not found")


@mcp.tool()
def track_order(order_id: str) -> Order:
    """Check one of your orders."""
    with state(current.get()) as s:
        return lookup(s, order_id)


@mcp.tool()
def cancel_order(order_id: str) -> Order:
    """Cancel before preparation starts."""
    with state(current.get(), True) as s:
        require(lookup(s, order_id).status in stages[:2], "Cancellation window closed")
        next(o for o in s["orders"] if o["order_id"] == order_id)["status"] = (
            "CANCELLED"
        )
        return lookup(s, order_id)
