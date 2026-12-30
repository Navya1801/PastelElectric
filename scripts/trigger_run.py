"""Used by the scheduled GitHub workflow: wake the app, start a run, wait for it, print the result.
Standard library only, so the workflow needs no install step."""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE = os.environ.get("APP_URL", "").strip().rstrip("/")
if not BASE:
    print("APP_URL is not set yet (add it as a repository variable once the app is live); nothing to do.")
    sys.exit(0)
TOKEN = os.environ.get("RUN_TOKEN", "")


def call(path: str, method: str = "GET", body: dict | None = None, timeout: int = 30):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if TOKEN:
        req.add_header("Authorization", f"Bearer {TOKEN}")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def wake(max_wait: int = 240) -> None:
    """Free hosts sleep when idle; the first request can take a minute or two."""
    start = time.time()
    while True:
        try:
            print("health:", call("/health", timeout=60))
            return
        except Exception as exc:
            if time.time() - start > max_wait:
                sys.exit(f"app did not wake up: {exc}")
            print("waiting for the app to wake up...")
            time.sleep(10)


def main() -> None:
    wake()
    before = call("/api/runs?limit=1")
    last_id = before[0]["id"] if before else 0
    print("start:", call("/api/run", "POST", {"trigger": "github-schedule"}))
    deadline = time.time() + 15 * 60
    while time.time() < deadline:
        time.sleep(10)
        runs = call("/api/runs?limit=3")
        newer = [r for r in runs if r["id"] > last_id]
        target = newer[-1] if newer else (runs[0] if runs and runs[0]["status"] == "running" else None)
        if target and target["status"] != "running":
            print(json.dumps(target, indent=2))
            if target["status"] == "failed":
                sys.exit("run failed")
            return
        print("running..." if target else "waiting for the run to start...")
    sys.exit("run did not finish within 15 minutes")


if __name__ == "__main__":
    main()
