"""Create a local secret only once without overwriting user configuration."""

from pathlib import Path
import secrets
import socket

root = Path(__file__).resolve().parent
target = root / ".env"
if not target.exists():
    config = (root / ".env.example").read_text(encoding="utf8")
    with target.open("x", encoding="utf8") as stream:
        stream.write(
            config.replace(
                "JWT_SECRET=\n", "JWT_SECRET=" + secrets.token_urlsafe(48) + "\n"
            )
        )
with socket.socket() as s:
    if s.connect_ex(("127.0.0.1", 8000)) == 0:
        raise SystemExit(
            "Port 8000 is busy. Stop the previous Twiggy server with Ctrl+C, then launch again."
        )
