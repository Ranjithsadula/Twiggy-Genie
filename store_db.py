import jwt
import hashlib
import hmac
import json
import os
import secrets
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import registry, Session
from sqlalchemy import (
    JSON,
    Column,
    Float,
    ForeignKey,
    MetaData,
    String,
    Table,
    create_engine,
    select,
)

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
SECRET = os.getenv("JWT_SECRET") or secrets.token_hex(32)
if len(SECRET) < 32 or (os.getenv("RENDER") and not os.getenv("JWT_SECRET")):
    raise RuntimeError("Set JWT_SECRET with at least 32 random characters")
URL = os.getenv("DATABASE_URL") or "sqlite:///" + str(ROOT / "twiggy.db")
engine = create_engine(
    URL.replace("postgresql://", "postgresql+psycopg://"), pool_pre_ping=True
)
meta = MetaData()
users = Table(
    "genie_users",
    meta,
    Column("id", String, primary_key=True),
    Column("email", String, unique=True),
    Column("password", String),
    Column("state", JSON, nullable=False),
)
sessions = Table(
    "genie_sessions",
    meta,
    Column("digest", String, primary_key=True),
    Column("uid", ForeignKey(users.c.id)),
    Column("expires", Float),
)
restaurants = Table(
    "genie_restaurants",
    meta,
    Column("id", String, primary_key=True),
    Column("record", JSON),
)
dishes = Table(
    "genie_dishes",
    meta,
    Column("id", String, primary_key=True),
    Column("restaurant_id", ForeignKey(restaurants.c.id)),
    Column("record", JSON),
)
mapper = registry(metadata=meta)


@mapper.mapped
class Account:
    __table__ = users


R, D = {}, {}
centres = {
    "Hyderabad": (17.385, 78.487),
    "Mumbai": (19.076, 72.8777),
    "Delhi": (28.6139, 77.209),
    "Bengaluru": (12.9716, 77.5946),
    "Pune": (18.5204, 73.8567),
    "Chennai": (13.0827, 80.2707),
}
aliases = {
    "nuts": "tree_nut",
    "tree_nuts": "tree_nut",
    "peanuts": "peanut",
    "milk": "dairy",
    "eggs": "egg",
    "soya": "soy",
    "wheat": "gluten",
    "groundnut": "peanut",
    "prawn": "shellfish",
}


def normalize(values):
    result = set()
    for raw in values:
        k = raw.strip().lower().replace(" ", "_").replace("-", "_")
        if k in ("nuts", "nut"):
            result.update(["peanut", "tree_nut"])
            continue
        k = aliases.get(k, k)
        if k not in {
            "tree_nut",
            "peanut",
            "dairy",
            "egg",
            "gluten",
            "shellfish",
            "soy",
        }:
            raise ValueError("Unsupported allergen. Check the profile options.")
        result.add(k)
    return sorted(result)


class Profile(BaseModel):
    name: str = Field(default="Guest", max_length=60)
    city: str = "Hyderabad"
    address: str = Field(default="City centre", min_length=1, max_length=220)
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)
    diet: Literal["veg", "nonveg", "eggetarian", "jain"] = "veg"
    allergens: list[str] = []
    budget: int = Field(500, gt=0, le=100000)

    @model_validator(mode="after")
    def clean(self):
        self.city = self.city.strip().title()
        if self.city not in centres or (self.lat is None) != (self.lng is None):
            raise ValueError(
                "Select a supported city and supply both coordinates or neither."
            )
        self.allergens = normalize(self.allergens)
        return self


def seed():
    with engine.begin() as conn:
        meta.create_all(conn)
        conn.exec_driver_sql(
            "CREATE TABLE IF NOT EXISTS genie_migrations (version INTEGER PRIMARY KEY)"
        )
        if not conn.exec_driver_sql(
            "SELECT version FROM genie_migrations WHERE version=1"
        ).first():
            if conn.dialect.name == "postgresql":
                for table in [*meta.tables, "genie_migrations"]:
                    conn.exec_driver_sql(
                        f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"
                    )
            conn.exec_driver_sql("INSERT INTO genie_migrations (version) VALUES (1)")
    with engine.begin() as db:
        for table, name, count, cache in [
            (restaurants, "restaurants", 120, R),
            (dishes, "dishes", 3000, D),
        ]:
            rows = json.loads(
                (ROOT / "data" / f"{name}.json").read_text(encoding="utf8")
            )
            assert len(set(x["id"] for x in rows)) == len(rows) == count
            existing = set(db.scalars(select(table.c.id)))
            new = []
            for x in rows:
                item = dict(id=x["id"], record=x)
                if table is dishes:
                    assert x["restaurant_id"] in R
                    item.update(restaurant_id=x["restaurant_id"])
                if x["id"] not in existing:
                    new.append(item)
            if new:
                db.execute(table.insert(), new)
            cache.update(dict(db.execute(select(table.c.id, table.c.record)).all()))
            if len(cache) != count:
                raise RuntimeError("Unexpected catalogue size")
    print("Catalogue ready", len(R), len(D))


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def login(profile=None, email=None, password=None):

    with engine.begin() as db:
        if profile:
            uid = secrets.token_hex(16)
            db.execute(
                users.insert().values(
                    id=uid,
                    email=email,
                    password=password,
                    state=dict(
                        email=email,
                        profile=profile,
                        cart={},
                        orders=[],
                        pending=None,
                        dialog={},
                    ),
                )
            )
        else:
            row = db.execute(
                select(users.c.id, users.c.password).where(users.c.email == email)
            ).first()
            if not row or not hmac.compare_digest(
                hash_pw(password, row.password[:32]), row.password
            ):
                raise ValueError("Invalid email or password")
            uid = row.id
        token = jwt.encode(
            dict(sub=uid, exp=int(time.time()) + 86400, jti=secrets.token_hex(16)),
            SECRET,
            algorithm="HS256",
        )
        db.execute(
            sessions.insert().values(
                digest=digest(token), uid=uid, expires=time.time() + 86400
            )
        )
    return {"token": token}


def hash_pw(password, salt=None):
    salt = salt or secrets.token_hex(16)
    return (
        salt
        + hashlib.scrypt(
            password.encode(),
            salt=bytes.fromhex(salt),
            n=32768,
            r=8,
            p=1,
            maxmem=67108864,
        ).hex()
    )


def identify(token):
    try:
        uid = jwt.decode(
            token, SECRET, algorithms=["HS256"], options={"require": ["exp", "sub"]}
        )["sub"]
    except jwt.InvalidTokenError:
        return None
    with Session(engine) as db:
        return db.scalar(
            select(Account.id)
            .join(sessions, sessions.c.uid == Account.id)
            .where(
                sessions.c.uid == uid,
                sessions.c.digest == digest(token),
                sessions.c.expires > time.time(),
            )
        )


@contextmanager
def state(uid, write=False):
    with engine.begin() as db:
        q = select(users.c.state).where(users.c.id == uid)
        if write:
            if engine.dialect.name == "sqlite":
                db.exec_driver_sql("BEGIN IMMEDIATE")
            else:
                q = q.with_for_update()
        s = db.scalar(q)
        if not s:
            raise ValueError("Session unavailable")
        yield s
        if write:
            s["revision"] = s.get("revision", 0) + 1
            db.execute(users.update().where(users.c.id == uid).values(state=s))


def logout(token):
    with engine.begin() as db:
        db.execute(sessions.delete().where(sessions.c.digest == digest(token)))


BACKEND = os.getenv("STORAGE", "mongodb").strip().lower()
if BACKEND == "mongodb":
    from mongo_store import MongoStore

    uri = os.getenv("MONGODB_URI") or "mongodb://127.0.0.1:27017"
    mongo = MongoStore(uri, ROOT, SECRET, R, D, digest, hash_pw)
    seed, login, identify, state, logout = (
        mongo.seed,
        mongo.login,
        mongo.identify,
        mongo.state,
        mongo.logout,
    )
elif BACKEND != "sql":
    raise RuntimeError("STORAGE must be mongodb or sql")

if __name__ == "__main__":
    seed()
