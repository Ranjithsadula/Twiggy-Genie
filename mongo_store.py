"""MongoDB persistence. A conditional single-document update commits an entire checkout."""

import os
import json
import time
import secrets
import hmac
from datetime import datetime, timedelta, timezone
from contextlib import contextmanager

import jwt
from pymongo import MongoClient, UpdateOne
from pymongo.errors import PyMongoError


class MongoStore:
    def __init__(self, uri, root, secret, restaurants, dishes, digest, hash_pw):
        self.client = MongoClient(
            uri,
            serverSelectionTimeoutMS=6000,
            connectTimeoutMS=6000,
            socketTimeoutMS=15000,
            appname="TwiggyGenie",
        )
        self.db = self.client[os.getenv("MONGODB_DB") or "twiggy_genie"]
        self.root = root
        self.secret = secret
        self.restaurants = restaurants
        self.dishes = dishes
        self.digest = digest
        self.hash_pw = hash_pw

    def seed(self):
        try:
            self.db.command("ping")
            self.db.users.create_index("email", unique=True, sparse=True)
            self.db.sessions.create_index("expires", expireAfterSeconds=0)
            self.db.dishes.create_index("restaurant_id")
            for name, count, cache in [
                ("restaurants", 120, self.restaurants),
                ("dishes", 3000, self.dishes),
            ]:
                records = json.loads(
                    (self.root / "data" / (name + ".json")).read_text(encoding="utf8")
                )
                if len(records) != count or len({x["id"] for x in records}) != count:
                    raise ValueError("Incorrect catalogue size")
                if name == "dishes" and any(
                    x["restaurant_id"] not in self.restaurants for x in records
                ):
                    raise ValueError("Dish missing its restaurant")
                collection = self.db[name]
                ids = [x["id"] for x in records]
                existing = set(collection.distinct("_id", {"_id": {"$in": ids}}))
                writes = [
                    UpdateOne({"_id": x["id"]}, {"$setOnInsert": x}, upsert=True)
                    for x in records
                    if x["id"] not in existing
                ]
                if writes:
                    collection.bulk_write(writes, ordered=False)
                cache.clear()
                cache.update(
                    (x["id"], x)
                    for x in collection.find({"_id": {"$in": ids}}, {"_id": 0})
                )
                if len(cache) != count:
                    raise RuntimeError("Catalogue seed incomplete")
            self.db.migrations.update_one(
                {"_id": 1},
                {"$setOnInsert": {"created": datetime.now(timezone.utc)}},
                upsert=True,
            )
        except PyMongoError:
            raise RuntimeError(
                "MongoDB unavailable. Start the local MongoDB service or check MONGODB_URI, credentials and network access. See START_HERE.txt."
            ) from None
        print("MongoDB ready", len(self.restaurants), len(self.dishes))

    def login(self, profile=None, email=None, password=None):
        if profile:
            uid = secrets.token_hex(16)
            doc = {
                "_id": uid,
                "state": dict(
                    email=email,
                    profile=profile,
                    cart={},
                    orders=[],
                    pending=None,
                    dialog={},
                    limits={},
                    revision=0,
                ),
            }
            if email:
                doc.update(email=email, password=password)
            self.db.users.insert_one(doc)
        else:
            user = self.db.users.find_one({"email": email}, {"password": 1})
            if not user or not hmac.compare_digest(
                self.hash_pw(password, user["password"][:32]), user["password"]
            ):
                raise ValueError("Invalid email or password")
            uid = user["_id"]
        expiry = datetime.now(timezone.utc) + timedelta(days=1)
        token = jwt.encode(
            dict(sub=uid, exp=expiry, jti=secrets.token_hex(16)),
            self.secret,
            algorithm="HS256",
        )
        self.db.sessions.insert_one(
            {"_id": self.digest(token), "uid": uid, "expires": expiry}
        )
        return {"token": token}

    def identify(self, token):
        try:
            uid = jwt.decode(
                token,
                self.secret,
                algorithms=["HS256"],
                options={"require": ["sub", "exp"]},
            )["sub"]
        except jwt.InvalidTokenError:
            return None
        if self.db.sessions.find_one(
            {
                "_id": self.digest(token),
                "uid": uid,
                "expires": {"$gt": datetime.now(timezone.utc)},
            },
            {"_id": 1},
        ):
            return uid

    def logout(self, token):
        self.db.sessions.delete_one({"_id": self.digest(token)})

    @contextmanager
    def state(self, uid, write=False):
        user = self.db.users.find_one({"_id": uid}, {"state": 1})
        if not user:
            raise ValueError("Session unavailable")
        s = user["state"]
        revision = s["revision"]
        yield s
        if write:
            s["revision"] = revision + 1
            updated = self.db.users.update_one(
                {"_id": uid, "state.revision": revision}, {"$set": {"state": s}}
            )
            if not updated.matched_count:
                raise ValueError(
                    "Account changed in another request. Refresh and try again."
                )
