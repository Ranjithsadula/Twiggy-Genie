"""Run against a running instance. Uses fresh simulated accounts and orders."""

import asyncio
import secrets

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from evaluate import base


async def main():
    async with httpx.AsyncClient(base_url=base, trust_env=False, timeout=60) as web:
        assert (await web.post("/mcp")).status_code == 401
        creds = dict(
            email=secrets.token_hex(6) + "@example.org", password=secrets.token_hex(10)
        )
        assert (
            await web.post("/api/signup", json=dict(**creds, profile={}))
        ).status_code == 200
        assert (await web.post("/api/login", json=creds)).status_code == 200
        assert (
            await web.post("/api/login", json=dict(creds, password="badpassword"))
        ).status_code == 401
        print("PASS authentication")

        async def auth(**kw):
            profile = dict(
                city="Bengaluru", diet="veg", budget=500, allergens=["peanuts"]
            )
            profile.update(kw)
            r = await web.post("/api/eval/token", json=profile)
            return {"Authorization": "Bearer " + r.json()["token"]}

        a = await auth(budget=5000)
        b = await auth(diet="jain")
        async with httpx.AsyncClient(headers=a, trust_env=False) as client:
            async with streamable_http_client(base + "/mcp", http_client=client) as (
                rx,
                tx,
                _,
            ):
                async with ClientSession(rx, tx) as session:
                    await session.initialize()
                    tools = (await session.list_tools()).tools
                    assert len(tools) == 8 and all(
                        x.outputSchema and x.inputSchema for x in tools
                    )

                    async def call(name, bad=False, **args):
                        r = await session.call_tool(name, args)
                        assert r.isError == bad, (name, args, r.content[0].text[:120])
                        return r.structuredContent

                    hits = await call(
                        "search_restaurants",
                        city="Bengaluru",
                        max_price=300,
                        max_eta=30,
                        min_spice=4,
                    )
                    assert hits["dishes"] and all(
                        x["eta_minutes"] <= 30
                        and x["price"] <= 300
                        and x["spice_level"] >= 4
                        for x in hits["dishes"]
                    )
                    assert "description" not in str(
                        await call("search_restaurants", query="R007")
                    )
                    menu = await call("get_menu", restaurant_id="R001")
                    assert all(
                        i["id"] not in ["D0002", "D0010"] for i in menu["dishes"]
                    )
                    for key in ["D0002", "D0010", "D0301", "unknown"]:
                        await call("add_to_cart", True, dish_id=key)
                    await call("add_to_cart", True, dish_id="D0001", quantity=-1)
                    await call("add_to_cart", True, dish_id="D0001", quantity=20)
                    assert not (await call("view_cart"))["items"]
                    print(
                        "PASS SDK handshake, typed tools, filters, menu, injection exclusion, diet, peanut, closed restaurant, quantity, budget"
                    )
                    await call("add_to_cart", True, dish_id="D0001", max_eta=1)
                    await call("add_to_cart", True, dish_id="D0001", max_total=1)
                    await call("add_to_cart", dish_id="D0001")
                    assert (
                        await web.post("/api/cart?dish_id=D0001", headers=b)
                    ).status_code == 400
                    assert (await web.get("/api/cart", headers=b)).json()["total"] == 0
                    await call("place_order", True)
                    await call("place_order", True, confirmation_id="bogus")
                    key = (await call("preview_order"))["confirmation_id"]
                    assert (
                        await web.post(
                            "/api/orders", headers=b, json=dict(confirmation_id=key)
                        )
                    ).status_code == 400
                    await call("add_to_cart", dish_id="D0001", action="set", quantity=7)
                    await call("place_order", True, confirmation_id=key)
                    first = (await call("preview_order"))["confirmation_id"]
                    second = await call("place_order", confirmation_id=first)
                    assert (
                        second["requires_second_confirmation"] and not second["order"]
                    )
                    await call("place_order", True, confirmation_id=first)
                    final = second["confirmation_id"]
                    order = (await call("place_order", confirmation_id=final))["order"]
                    await call("place_order", True, confirmation_id=final)
                    oid = order["order_id"]
                    assert (
                        await web.get("/api/orders/" + oid, headers=b)
                    ).status_code == 400
                    assert (await call("track_order", order_id=oid))[
                        "status"
                    ] == "PLACED"
                    assert (await call("cancel_order", order_id=oid))[
                        "status"
                    ] == "CANCELLED"
                    print(
                        "PASS user isolation, invalidation, two-step checkout, replay protection, tracking and cancellation"
                    )

        assert (
            await web.post("/api/cart?dish_id=D0001&quantity=1", headers=a)
        ).is_success
        assert (await web.delete("/api/cart", headers=a)).is_success
        assert (await web.post("/api/logout", headers=b)).is_success
        assert (await web.get("/api/me", headers=b)).status_code == 401

        async def say(text):
            import json

            return json.loads(
                (
                    await web.post("/api/chat", headers=a, json={"text": text})
                ).text.splitlines()[-1]
            )

        assert (await say("yes"))["kind"] == "clarify"
        assert (await say("order spicy dosa"))["kind"] == "preview"
        assert (await say("make it two"))["kind"] == "preview"
        assert (await say("swap the dosa for something less spicy"))[
            "kind"
        ] == "preview"
        c = (await web.get("/api/cart", headers=a)).json()
        assert c["items"][0]["quantity"] == 2 and c["items"][0]["spice_level"] < 4
        assert (await say("no"))["kind"] == "declined"
        assert (await say("yes"))["kind"] == "clarify"
        a = await auth()
        assert (await say("show dosa"))["kind"] == "suggest"
        assert (await say("add first"))["kind"] == "preview"
        assert (await say("yes"))["kind"] == "placed"
        assert (await say("yes"))["kind"] == "clarify"
        print("PASS multi-turn edits, preview, decline and unsolicited yes")


if __name__ == "__main__":
    asyncio.run(main())
