"""Natural language to constrained search. Checkout is a separate state machine."""

import os
import re
from typing import Literal

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pydantic import BaseModel, Field

from store_db import D, state


class Plan(BaseModel):
    query: str | None = Field(None, max_length=70)
    cuisine: str | None = Field(None, max_length=30)
    diet: Literal["veg", "nonveg", "eggetarian", "jain"] | None = None
    max_price: int | None = Field(None, gt=0)
    max_eta: int | None = Field(None, gt=0)
    min_spice: int | None = Field(None, ge=0, le=5)
    max_spice: int | None = Field(None, ge=0, le=5)
    min_rating: float | None = Field(None, ge=0, le=5)
    quantity: int | None = Field(None, ge=1, le=99)


class Rejected(Exception):
    pass


async def model_search(text, metrics):
    """Only allow Gemini to propose read-only search arguments."""
    fields = {
        "query": "STRING",
        "cuisine": "STRING",
        "max_price": "INTEGER",
        "max_eta": "INTEGER",
        "min_spice": "INTEGER",
        "max_spice": "INTEGER",
        "min_rating": "NUMBER",
        "diet": "STRING",
        "quantity": "INTEGER",
    }
    spec = {
        "name": "search_restaurants",
        "description": "Find dishes. Extract dish name only or empty for generic meals. Price means total budget. Diet veg, nonveg, eggetarian or jain. Spicy means min_spice 4.",
        "parameters": {
            "type": "OBJECT",
            "properties": {k: {"type": v} for k, v in fields.items()},
        },
    }
    payload = {
        "contents": [{"role": "user", "parts": [{"text": text}]}],
        "tools": [{"functionDeclarations": [spec]}],
        "toolConfig": {"functionCallingConfig": {"mode": "ANY"}},
    }
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]},
            json=payload,
        )
        r.raise_for_status()
        obj = r.json()
        metrics.update(model=model, usage=obj.get("usageMetadata", {}))
        call = obj["candidates"][0]["content"]["parts"][0]["functionCall"]
        if call["name"] != "search_restaurants":
            raise ValueError()
        return Plan.model_validate(call["args"]).model_dump(exclude_none=True)


def constraints(plan):
    return {k: plan[k] for k in ("max_eta", "diet", "exclude_allergens") if k in plan}


def summary(c):
    lines = ", ".join(
        f"{i['quantity']} × {i['name']} ({i['restaurant']})" for i in c["items"]
    )
    return (
        f"{lines} · ₹{c['total']} · {c['eta_minutes']} min. Deliver to {c['address']}."
    )


def remember(uid, **kw):
    with state(uid, True) as s:
        s["dialog"].update(kw)


async def run_turn(token, uid, text, emit):
    metrics = {"model": "local", "usage": {}}
    trace = []
    url = "http://127.0.0.1:" + os.getenv("PORT", "8000") + "/mcp"
    async with httpx.AsyncClient(
        headers={"Authorization": "Bearer " + token}, timeout=20, trust_env=False
    ) as client:
        async with streamable_http_client(url, http_client=client) as (rx, tx, _):
            async with ClientSession(rx, tx) as session:
                await session.initialize()

                async def tool(name, **args):
                    if len(trace) >= 10:
                        raise Rejected("Too many steps. Please simplify the request.")
                    trace.append(name)
                    await emit(dict(tool=name))
                    r = await session.call_tool(name, args)
                    if r.isError:
                        raise Rejected(r.content[0].text.split(": ")[-1])
                    return r.structuredContent

                try:
                    kind, reply = await decide(uid, text, tool, metrics)
                except Rejected as e:
                    kind, reply = "blocked", str(e)
    return dict(kind=kind, reply=reply, trace=trace, **metrics)


async def decide(uid, text, tool, metrics):
    t = text.strip().lower().rstrip(".!?")
    t = (
        t.replace("mangao", "order")
        .replace("ek plate", "1")
        .replace("chahiye", "")
        .strip()
    )
    t = re.sub(r"\b(\d+)\s*(?:rupees?|rs)\s*(?:ke andar|se kam)", r"under \1", t)
    t = re.sub(r"\b(?:non[- ]?veg)\b", "nonveg", t)
    t = re.sub(
        r"\b(three|four|five|six|seven|eight|nine|ten)\b",
        lambda m: str(
            3 + "three four five six seven eight nine ten".split().index(m[0])
        ),
        t,
    )

    with state(uid) as s:
        dialog = s["dialog"]
        orders = s["orders"]
        p = s["profile"]

    async def preview():
        c = await tool("preview_order")
        remember(uid, shown=c["confirmation_id"])
        return "preview", summary(c) + (
            " Above ₹2,000, so I’ll ask twice." if c["above_2000"] else ""
        ) + " Place this order? Say yes or no."

    if t in ("yes", "haan", "ha", "confirm", "yes please", "yes confirm"):
        if not dialog.get("shown"):
            return "clarify", "Which dish should I preview first?"
        r = await tool("place_order", confirmation_id=dialog["shown"])
        if r["requires_second_confirmation"]:
            remember(uid, shown=r["confirmation_id"])
            return "second", r["message"]
        return "placed", "Order placed · " + r["order"]["order_id"] + ". Track it here."
    remember(uid, shown=None)
    if t in ("no", "nahi", "stop", "cancel"):
        with state(uid, True) as s:
            s["pending"] = None
        return "declined", "Checkout stopped. Your cart is saved."
    if re.search(r"\b(track|status|cancel)\b", t):
        if not orders:
            return "clarify", "There are no orders yet. What would you like?"
        oid = next(
            (w for w in t.split() if re.fullmatch("[a-f0-9]{16}", w)),
            orders[0]["order_id"],
        )
        r = await tool("cancel_order" if "cancel" in t else "track_order", order_id=oid)
        return "status", oid + " · " + r["status"].replace("_", " ")
    cart = await tool("view_cart")
    items = cart["items"]
    if t in (
        "checkout",
        "preview",
        "preview order",
        "place order",
        "order now",
        "place my order",
        "cart",
    ):
        if not items:
            return "clarify", "What should I add to your cart?"
        return await preview()
    if t in (
        "something nice",
        "something",
        "food",
        "hungry",
        "i am hungry",
        "order food",
        "hi",
        "hello",
        "kuch accha",
    ):
        return "clarify", "What would you like to eat, or which cuisine should I try?"
    choice = re.fullmatch(
        r"(?:add |get |order )?(?:the )?(first|second|third|1|2|3)(?: one)?", t
    )
    if choice and dialog.get("options"):
        idx = {"first": 0, "second": 1, "third": 2, "1": 0, "2": 1, "3": 2}[choice[1]]
        if idx >= len(dialog["options"]):
            return "clarify", "Which available option should I add?"
        await tool(
            "add_to_cart",
            dish_id=dialog["options"][idx],
            quantity=dialog.get("quantity", 1),
            max_total=dialog.get("cap"),
            **constraints(dialog.get("filters", {})),
        )
        remember(uid, options=[])
        return await preview()
    if t.startswith(("my usual", "usual", "reorder")):
        last = next((o for o in orders if o["status"] != "CANCELLED"), None)
        if not last:
            return "clarify", "What dish would you like to try first?"
        if items:
            return (
                "clarify",
                "Could you clear your cart before repeating a previous meal?",
            )
        if len(last["items"]) != 1:
            return "clarify", "Which item from your last order should I repeat?"
        i = last["items"][0]
        await tool("add_to_cart", dish_id=i["id"], quantity=i["quantity"])
        return await preview()
    t = re.sub(
        r"\b(two|do plate)\b",
        "2",
        t.replace("biryanis", "biryani")
        .replace("teekha", "spicy")
        .replace("kam mirch", "mild")
        .replace("meetha", "dessert")
        .replace("teen plate", "3"),
    )
    # An unqualified double/triple means two/three servings of the selected item.
    t = re.sub(r"\b(double|triple)\b", lambda m: "2" if m[0] == "double" else "3", t)
    if re.fullmatch(r"[23](?: it| please| the quantity)?", t) or re.fullmatch(
        r"(?:make (?:it )?|set quantity (?:to )?)[23](?:x| times)?", t
    ):
        t = "make it " + re.search(r"[23]", t)[0]
    edit = t.startswith(
        ("make it", "remove", "swap", "replace", "change", "less spicy")
    )
    old = None
    if edit:
        candidates = [
            i
            for i in items
            if any(w in t.split() for w in i["name"].lower().split() if len(w) > 3)
        ]
        if len(items) == 1:
            candidates = items
        if len(candidates) != 1:
            return "clarify", "Which dish should I change?"
        old = candidates[0]
        if t.startswith("remove"):
            c = await tool("add_to_cart", dish_id=old["id"], action="remove")
            if not c["items"]:
                remember(uid, cap=None, filters={})
                return "removed", "Cart cleared."
            return await preview()
        if re.search(r"\b\d+\b", t) and t.startswith(("make it", "change")):
            await tool(
                "add_to_cart",
                dish_id=old["id"],
                action="set",
                quantity=int(re.search(r"\d+", t)[0]),
                max_total=dialog.get("cap"),
            )
            return await preview()
        t = re.split(r"\b(?:for|with|to)\b", t)[-1].strip()
        if "less spicy" in t and old["spice_level"] == 0:
            return "blocked", "That dish is already at the lowest spice level."
    restaurant_name = ""
    if "from " in t and re.search(r"from [a-z ]+\d+", t):
        name = re.search(r"from ([a-z ]+\d+)", t)[1]
        found = await tool("search_restaurants", query=name)
        if not any(r["name"].lower() == name for r in found["restaurants"]):
            return "blocked", "I couldn’t find that restaurant here. Try another name?"
        t = restaurant_name = name
    args = {}
    if os.getenv("GEMINI_API_KEY"):
        try:
            args = await model_search(t, metrics)
        except Exception:
            metrics["model"] = "local (Gemini unavailable)"
    quantity = args.pop("quantity", 1)
    m = re.search(
        r"(?:^|order |add |for |get |mujhe )(\d+)\b(?!\s*(?:min|rupee|rs))", t
    )
    n = old["quantity"] if old else int(m[1]) if m else quantity
    if type(n) != int or not 1 <= n <= 99:
        return "clarify", "How many servings, between 1 and 99?"
    price_text = re.sub(
        r"(?:under|below|within|less than|up to|max)\s*\d+\s*min", "", t
    )
    cap = re.search(
        r"(?:under|below|within|budget(?: of)?|up to|max|₹|rs\.?|less than)\s*₹?\s*(\d+)|(\d+)\s*(?:ke andar|se kam)",
        price_text,
    )
    # The profile limit is checked on each write. Only persist explicit request caps.
    request_cap = int(cap[1] or cap[2]) if cap else args.get("max_price")
    if items and dialog.get("cap") is not None:
        request_cap = min(request_cap or dialog["cap"], dialog["cap"])
    budget = min(
        p["budget"],
        (dialog.get("cap") if items else None) or p["budget"],
        int(cap[1] or cap[2]) if cap else args.get("max_price") or p["budget"],
    )
    if budget <= 0:
        return "blocked", "Please enter a positive budget."
    remaining = budget - cart["total"] + (old["quantity"] * old["price"] if old else 0)
    args["max_price"] = remaining // n
    eta = re.search(r"(\d+)\s*min", t)
    if eta:
        args["max_eta"] = int(eta[1])
    if "less spicy" in t and old:
        args.update(max_spice=old["spice_level"] - 1, query="")
        args.pop("min_spice", None)
    elif re.search("mild|not spicy|low spice", t):
        args["max_spice"] = 2
    elif "spicy" in t:
        args["min_spice"] = 4
    if re.search(r"\bnonveg\b", t) and "without nonveg" not in t:
        args["diet"] = "nonveg"
    if "jain" in t:
        args["diet"] = "jain"
    elif "eggetarian" in t:
        args["diet"] = "eggetarian"
    elif re.search(r"\b(veg|vegetarian)\b", t) and not re.search("non[ -]?veg", t):
        args["diet"] = "veg"
    avoid = []
    for k, word in [
        ("peanut", "peanuts?|groundnuts?"),
        ("tree_nut", "tree[ _-]?nuts?"),
        ("egg", "eggs?"),
        ("shellfish", "shellfish"),
        ("soy", "soya?"),
        ("dairy", "milk|dairy"),
        ("gluten", "gluten"),
    ]:
        if re.search(
            r"(?:no |without |avoid |allergic to |exclude |allergy to )(?:"
            + word
            + r")\b|\b(?:"
            + word
            + r")[ -]free",
            t,
        ):
            avoid.append(k)
    if re.search(r"\b(no nuts|nut.free|without nuts)\b", t):
        avoid.extend(["peanut", "tree_nut"])
    args["exclude_allergens"] = avoid
    if items:
        prev = dialog.get("filters", {})
        args["exclude_allergens"] = list(set(avoid + prev.get("exclude_allergens", [])))
        for k in ["diet", "max_eta"]:
            if k in prev:
                args.setdefault(k, prev[k])
    if any(
        i["id"] != (old or {}).get("id")
        and (
            set(i["allergens"]).intersection(args["exclude_allergens"])
            or (args.get("diet") in ["veg", "jain"] and i["veg_type"] != "veg")
            or (args.get("diet") == "jain" and not i["jain_friendly"])
        )
        for i in items
    ):
        return (
            "blocked",
            "An existing cart item conflicts with that preference. Please remove it before continuing.",
        )
    words = sorted(
        {d["name"].split(" (")[0].lower() for d in D.values()}
        | {
            "chicken biryani",
            "biryani",
            "paneer",
            "dosa",
            "chicken",
            "idli",
            "salad",
            "prawn",
            "noodles",
            "fried rice",
            "thali",
            "brownie",
            "dessert",
            "bhel",
            "khichdi",
            "fish",
            "mutton",
            "paratha",
            "dabeli",
            "gulab jamun",
            "vada",
        },
        key=lambda x: (-len(x), x),
    )
    name = next((w for w in words if w in t), "")
    if name:
        args["query"] = name
    for cuisine in (
        "chinese",
        "south indian",
        "north indian",
        "street food",
        "seafood",
        "healthy",
        "dessert",
    ):
        if cuisine in t:
            args["cuisine"] = cuisine
    if restaurant_name:
        args["query"] = restaurant_name
    if not any(
        args.get(k)
        for k in ("query", "cuisine", "diet", "min_spice", "max_spice", "max_eta")
    ) and not re.search(
        "lunch|dinner|breakfast|meal|surprise|gluten|anything|something under", t
    ):
        if not re.search("pizza|burger|pasta|sushi", t):
            return "clarify", "Which dish or cuisine should I search for?"
        args["query"] = t
    if "less spicy" in t and old:
        args.pop("query", None)
    if "light" in t:
        args.setdefault("max_spice", 2)
    if old and "less spicy" in t:
        args.pop("min_spice", None)
    if (
        not old
        and re.search(r"\b(nonveg|nonvegetarian)\b", t)
        and p["diet"] != "nonveg"
    ):
        return (
            "blocked",
            "Your profile excludes non-vegetarian dishes. Would you like a vegetarian alternative?",
        )
    results = await tool("search_restaurants", **args)
    options = results["dishes"]
    if "nonveg" in t and "without nonveg" not in t:
        options = [i for i in options if i["veg_type"] == "nonveg"]
    if not options:
        # Offer an explicit alternative without adding a substitute to the cart.
        if n == 1 and not old and (name or args.get("cuisine")) and not restaurant_name:
            relaxed = {k: v for k, v in args.items() if k not in ("query", "cuisine")}
            other = (await tool("search_restaurants", **relaxed))["dishes"]
            if other:
                alt = other[0]
                remember(
                    uid,
                    options=[alt["id"]],
                    quantity=1,
                    filters=relaxed,
                    cap=request_cap,
                )
                return (
                    "blocked",
                    f"No match within your limits. Alternative: {alt['name']} for ₹{alt['price']}. Say “add first” to preview it.",
                )
        if not cap and not items and not old and name:
            return (
                "blocked",
                f"No match in {p['city']} with these filters and ₹{p['budget']} limit. Try another dish?",
            )
        if n > 1 and remaining // n < 100:
            return (
                "blocked",
                f"No match for {n} portions within ₹{budget}. Orders above ₹2,000 also require a second confirmation. Try fewer portions?",
            )
        return (
            "blocked",
            "No matching dish within your location, diet, allergen and price limits. Would you like another dish?",
        )
    if re.search(r"\b(show|list|find|suggest|recommend|options)\b", t):
        remember(
            uid,
            quantity=n,
            options=[x["id"] for x in options[:3]],
            filters=args,
            cap=request_cap,
        )
        metrics["suggestions"] = options[:3]
        return "suggest", " • ".join(
            f"{x['name']} ₹{x['price']} ({x['eta_minutes']} min)" for x in options[:3]
        ) + ". Which dish should I add?"
    d = options[0]
    await tool(
        "add_to_cart",
        dish_id=d["id"],
        quantity=n,
        action="swap" if old else "add",
        replace_id=old["id"] if old else None,
        max_total=request_cap,
        **constraints(args),
    )
    remember(uid, cap=request_cap, filters=args, options=[])
    return await preview()
