"""Wait for the local health check before opening a browser on Windows."""

import json
import time
import urllib.request
import webbrowser

for _ in range(60):
    try:
        with urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=1) as r:
            if json.load(r).get("mode"):
                webbrowser.open("http://127.0.0.1:8000/")
                break
    except (OSError, ValueError):
        pass
    time.sleep(1)
