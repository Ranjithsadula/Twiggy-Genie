"""Use a temporary database on a local MongoDB service only."""

import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier


def check():
    os.environ.update(
        STORAGE="mongodb",
        MONGODB_URI="mongodb://127.0.0.1:"
        + str(int(os.getenv("TEST_MONGO_PORT", "27017"))),
        MONGODB_DB="twiggy_check_" + secrets.token_hex(12),
    )
    import commerce as c
    from store_db import mongo, seed, login, Profile, identify, state, logout

    try:
        seed()
        seed()
        token = login(Profile(city="Bengaluru").model_dump())["token"]
        uid = identify(token)
        c.current.set(uid)
        c.add_to_cart("D0001")
        key = c.preview_order().confirmation_id
        gate = Barrier(2)

        def place():
            c.current.set(uid)
            gate.wait(timeout=10)
            try:
                return bool(c.place_order(key).order)
            except ValueError:
                return False

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: place(), range(2)))
        assert sum(results) == 1
        with state(uid) as s:
            assert len(s["orders"]) == 1 and not s["cart"] and not s["pending"]
        logout(token)
        assert not identify(token)
        print("PASS repeat seed, concurrent checkout, atomic state, logout")
    finally:
        mongo.client.drop_database(mongo.db.name)
        mongo.client.close()


if __name__ == "__main__":
    check()
