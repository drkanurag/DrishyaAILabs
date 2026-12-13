"""Run inside the disposable simulation backend after the browser workflow."""

import json
import os

import httpx


def check():
    if os.environ.get("DRISHYA_ENV") != "SIMULATION":
        raise RuntimeError("Requires isolated simulation")
    with httpx.Client(base_url="http://127.0.0.1:8000/api/v1/", timeout=10) as client:
        client.get("auth/csrf").raise_for_status()

        def send(path, body=None):
            return (
                client.post(
                    path,
                    headers={"X-CSRF-Token": client.cookies["drishya_csrf"]},
                    json=body,
                )
                .raise_for_status()
                .json()
            )

        user = send(
            "auth/login",
            {"username": "engineer", "password": os.environ["DRISHYA_DEMO_PASSWORD"]},
        )["user"]
        site = user["site_id"]
        with client.stream("GET", "events/stream") as response:
            response.raise_for_status()
            line = next(response.iter_lines())
            assert line.startswith("id: ")
            cursor = int(line[4:])
        batch = send("events/simulate?count=3")["results"]
        ids = [r["event"]["event_id"] for r in batch]
        seen = []
        with client.stream(
            "GET", "events/stream", headers={"Last-Event-ID": str(cursor)}
        ) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if line.startswith("id: "):
                    current = int(line[4:])
                if line.startswith("data: ") and line != "data: {}":
                    row = json.loads(line[6:])
                    assert row["site_id"] == site and current > cursor
                    cursor = current
                    seen.append(row["event_id"])
                    if len(seen) == len(ids):
                        break
                if line.startswith(": heartbeat"):
                    break
        assert seen == ids
        send("auth/logout")
        print("SSE recovery verified for three committed events during disconnect")


if __name__ == "__main__":
    check()
