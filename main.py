import asyncio
import time
import json
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from pymongo.errors import DuplicateKeyError

from agent import run_turn
from commerce import cart, current, mcp, status
from store_db import (
    ROOT,
    R,
    D,
    Profile,
    BACKEND,
    logout as revoke,
    hash_pw,
    identify,
    login,
    seed,
    state,
)

remote = mcp.streamable_http_app()


@asynccontextmanager
async def lifecycle(app):
    seed()
    async with mcp.session_manager.run():
        yield


app = FastAPI(lifespan=lifecycle)


class Auth:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope["path"]
        if path in (
            "/api/eval/token",
            "/api/signup",
            "/api/login",
        ) or not path.startswith(("/api", "/mcp")):
            return await self.app(scope, receive, send)
        req = Request(scope)
        value = req.headers.get("authorization", "")
        token = value[7:] if value.lower().startswith("bearer ") else ""
        uid = await asyncio.to_thread(identify, token) if token else None
        if not uid:
            return await JSONResponse(
                {"detail": "Sign in again"}, 401, headers={"WWW-Authenticate": "Bearer"}
            )(scope, receive, send)
        key = current.set(uid)
        req.state.token = token
        try:
            await self.app(scope, receive, send)
        finally:
            current.reset(key)


app.add_middleware(Auth)
from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        os.getenv("FRONTEND_URL") or "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


site = ROOT / "frontend" / "dist"
if (site / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=site / "assets"))


@app.get("/")
def index():
    if (site / "index.html").exists():
        return FileResponse(site / "index.html", headers={"Cache-Control": "no-store"})
    return {"service": "Twiggy Genie", "docs": "/docs"}


@app.get("/health")
def health():
    return {
        "ok": True,
        "storage": BACKEND,
        "restaurants": len(R),
        "dishes": len(D),
        "mode": "Gemini configured"
        if os.getenv("GEMINI_API_KEY")
        else "Local assistant",
    }


class Credentials(BaseModel):
    email: str = Field(
        min_length=5, max_length=200, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$"
    )
    password: str = Field(min_length=8, max_length=128)


class Signup(Credentials):
    profile: Profile


@app.post("/api/signup")
def signup(data: Signup):
    try:
        return login(
            data.profile.model_dump(), data.email.lower(), hash_pw(data.password)
        )
    except (IntegrityError, DuplicateKeyError):
        raise HTTPException(409, "Email already registered")


@app.post("/api/login")
def signin(data: Credentials):
    try:
        return login(email=data.email.lower(), password=data.password)
    except ValueError as e:
        raise HTTPException(401, str(e))


@app.post("/api/logout")
def logout(req: Request):
    revoke(req.state.token)
    return {"ok": True}


@app.post("/api/eval/token")
def evaluate(profile: Profile):
    return login(profile.model_dump())


@app.put("/api/profile")
def profile(data: Profile):
    with state(current.get(), True) as s:
        s.update(profile=data.model_dump(), pending=None, dialog={})
        # Existing request constraints still apply to the current basket.
        previous = s["cart"]
        s["cart"] = {}
        for key, n in previous.items():
            s["cart"][key] = n
            try:
                cart(s)
            except ValueError:
                del s["cart"][key]
        if not s["cart"]:
            s["limits"] = {}
    return data


def snapshot(uid):
    with state(uid) as s:
        return dict(
            revision=s.get("revision", 0),
            sampled_at=time.time(),
            profile=s["profile"],
            email=s.get("email"),
            cart=cart(s).model_dump(),
            orders=[status(o) for o in s["orders"]],
        )


@app.get("/api/me")
def me():
    return snapshot(current.get())


@app.get("/api/events")
async def events(req: Request):
    uid = current.get()

    async def updates():
        last = None
        while await asyncio.to_thread(identify, req.state.token) == uid:
            data = await asyncio.to_thread(snapshot, uid)
            marker = (data["revision"], [o["status"] for o in data["orders"]])
            if marker != last:
                yield "data: " + json.dumps(data) + "\n\n"
                last = marker
            else:
                yield ": heartbeat\n\n"
            await asyncio.sleep(2)

    return StreamingResponse(
        updates(),
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"},
    )


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=600)


locks = [asyncio.Lock() for _ in range(128)]


@app.post("/api/chat")
async def chat(req: Request, data: Message):
    uid = current.get()
    queue = asyncio.Queue()

    async def produce():
        try:
            async with locks[hash(uid) % 128]:
                async with asyncio.timeout(45):
                    result = await run_turn(req.state.token, uid, data.text, queue.put)
                for word in result["reply"].split():
                    await queue.put({"delta": word + " "})
                    await asyncio.sleep(0.008)
                await queue.put(result)
        except Exception:
            logging.exception("Turn failed")
            await queue.put(
                {
                    "kind": "error",
                    "reply": "Connection interrupted. Check the cart and order history before retrying.",
                }
            )
        finally:
            await queue.put(None)

    async def stream():
        task = asyncio.create_task(produce())
        try:
            while (item := await queue.get()) is not None:
                yield json.dumps(item) + "\n"
        finally:
            task.cancel()

    return StreamingResponse(
        stream(),
        media_type="application/x-ndjson",
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"},
    )


# A single set of typed functions serves both HTTP and MCP clients.
from commerce import (
    add_to_cart,
    cancel_order,
    get_menu,
    place_order,
    preview_order,
    search_restaurants,
    track_order,
    view_cart,
)


@app.exception_handler(ValueError)
async def invalid(req, exc):
    return JSONResponse({"detail": str(exc)}, status_code=400)


app.get("/api/restaurants")(search_restaurants)
app.get("/api/menu/{restaurant_id}")(get_menu)
app.get("/api/cart")(view_cart)
from typing import Literal, Annotated
from fastapi import Query


@app.post("/api/cart")
def http_cart(
    dish_id: str,
    quantity: Annotated[int, Query(ge=1, le=99)] = 1,
    action: Literal["add", "set", "remove", "swap", "decrement"] = "add",
    replace_id: str | None = None,
    max_total: int | None = None,
    max_eta: int | None = None,
    diet: Literal["veg", "jain", "nonveg", "eggetarian"] | None = None,
    exclude_allergens: Annotated[list[str] | None, Query()] = None,
):
    return add_to_cart(
        dish_id,
        quantity,
        action,
        replace_id,
        max_total,
        max_eta,
        exclude_allergens,
        diet,
    )


app.post("/api/preview")(preview_order)


class Confirmation(BaseModel):
    confirmation_id: str


@app.post("/api/orders")
def checkout(data: Confirmation):
    return place_order(data.confirmation_id)


app.get("/api/orders/{order_id}")(track_order)
app.post("/api/orders/{order_id}/cancel")(cancel_order)


@app.delete("/api/cart")
def clear():
    with state(current.get(), True) as s:
        s.update(cart={}, pending=None, dialog={}, limits={})
    return {"ok": True}


app.mount("/", remote)
if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host=os.getenv("BIND", "127.0.0.1"),
        port=int(os.getenv("PORT", "8000")),
        access_log=False,
    )
