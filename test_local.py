"""Isolated, deterministic tests. This process never connects to a configured cloud database."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ["STORAGE"] = "sql"
tmp = tempfile.TemporaryDirectory()
os.environ["DATABASE_URL"] = "sqlite:///" + Path(tmp.name, "test.db").as_posix()
import commerce as c
from store_db import Profile, engine, identify, login, seed, state


class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        seed()
        seed()

    @classmethod
    def tearDownClass(cls):
        engine.dispose()
        tmp.cleanup()

    def setUp(self):
        self.uid = identify(login(Profile(city="Bengaluru").model_dump())["token"])
        c.current.set(self.uid)
        c.add_to_cart("D0001")

    def test_expiry(self):
        preview = c.preview_order()
        with patch("commerce.time.time", return_value=preview.expires_at + 1):
            with self.assertRaises(ValueError):
                c.place_order(preview.confirmation_id)

    def test_address_change(self):
        preview = c.preview_order()
        with state(self.uid, True) as s:
            s["profile"]["address"] = "New location"
        with self.assertRaises(ValueError):
            c.place_order(preview.confirmation_id)

    def test_simulator(self):
        order = c.place_order(c.preview_order().confirmation_id).order
        for step, expected in enumerate(c.stages):
            with patch("commerce.time.time", return_value=order.placed_at + step * 30):
                self.assertEqual(c.track_order(order.order_id).status, expected)
                if step >= 2:
                    with self.assertRaises(ValueError):
                        c.cancel_order(order.order_id)

    def test_rollback(self):
        with self.assertRaises(ValueError):
            c.add_to_cart("D0002", action="swap", replace_id="D0001")
        self.assertEqual(c.view_cart().items[0].id, "D0001")

    def test_diet_matrix(self):
        for d in c.D.values():
            self.assertEqual(
                c.allowed(d, "jain"), d["jain_friendly"] and d["veg_type"] == "veg"
            )
            self.assertEqual(c.allowed(d, "eggetarian"), d["veg_type"] != "nonveg")
            for a in d["allergens"]:
                self.assertFalse(c.safe(d, dict(diet="nonveg", allergens=[a])))

    def test_concurrent_checkout(self):
        from concurrent.futures import ThreadPoolExecutor

        key = c.preview_order().confirmation_id

        def place(_):
            c.current.set(self.uid)
            try:
                return bool(c.place_order(key).order)
            except ValueError:
                return False

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(place, range(2))), 1)


if __name__ == "__main__":
    unittest.main()


def test_mcp_and_auth(tmp_path, monkeypatch):
    """Run the real client against an isolated child server."""
    import subprocess, sys, socket, time, httpx

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])
    url = "http://127.0.0.1:" + port
    env = dict(
        os.environ,
        PORT=port,
        BASE_URL=url,
        BIND="127.0.0.1",
        DATABASE_URL="sqlite:///" + (tmp_path / "integration.db").as_posix(),
        GEMINI_API_KEY="",
    )
    proc = subprocess.Popen([sys.executable, "main.py"], env=env)
    try:
        for _ in range(100):
            try:
                if httpx.get(url + "/health", trust_env=False).is_success:
                    break
            except httpx.ConnectError:
                time.sleep(0.15)
        subprocess.run([sys.executable, "verify.py"], env=env, check=True, timeout=90)
    finally:
        proc.terminate()
        proc.wait(timeout=10)
