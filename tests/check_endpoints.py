"""Quick HTTP check of the V3 AI Management endpoints."""
import json
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
    if "=" in line and not line.strip().startswith("#"):
        key, _, value = line.partition("=")
        os.environ[key.strip()] = value.strip().strip('"')

BASE = "http://127.0.0.1:8099"


def req(path, method="GET", data=None, headers=None):
    request = urllib.request.Request(BASE + path, data=data, headers=headers or {}, method=method)
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.status, json.loads(response.read())


_, body = req("/api/health")
print("HEALTH:", json.dumps(body))
_, body = req("/api/auth/login", "POST", json.dumps({
    "username": os.environ["VY_ADMIN_USERNAME"],
    "password": os.environ["VY_ADMIN_PASSWORD"],
}).encode(), {"Content-Type": "application/json"})
auth = {"Authorization": "Bearer " + body["token"]}
for path in ("/api/ai/providers", "/api/ai/usage", "/api/ai/operations?limit=5", "/api/ai/routing", "/api/ai/status"):
    try:
        status, data = req(path, headers=auth)
        if path == "/api/ai/providers":
            print("PROVIDERS:", [(p["provider"], p["configured"], p["active"], p["model"], p["test_status"]) for p in data["providers"]])
            print("ROUTING:", data["routing"])
        elif path == "/api/ai/usage":
            print("USAGE:", data["totals"], "alerts:", len(data["alerts"]))
        elif path.startswith("/api/ai/operations"):
            print("OPERATIONS:", [(o["provider"], o["operation"], o["status"]) for o in data["items"]])
        elif path == "/api/ai/status":
            print("STATUS:", data)
        else:
            print(path, status)
    except Exception as exc:
        print("ERR", path, exc)
