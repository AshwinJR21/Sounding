"""Measures how long each fault takes to raise its alert, and what fires when nothing is wrong.

    docker compose run --rm measure quick    one run of each fault, to check this script
    docker compose run --rm measure faults   10 runs of each fault
    docker compose run --rm measure normal   10 minutes with no fault

Times run from sending the fault command until the new alert arrives on /live.
"""

import asyncio
import json
import os
import random
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import asyncpg
import httpx
from websockets.asyncio.client import connect

API = os.environ.get("API_URL", "http://api:8000")
PASSWORD = os.environ.get("OPERATOR_PASSWORD") or "Operator@Boat27"
RESULTS = Path("/results")

SENSORS = ("gps", "battery", "imu")
# A run counts as missed if no alert arrives within this many seconds.
MISSED_AFTER = {
    ("gps", "silent"): 8, ("battery", "silent"): 8, ("imu", "silent"): 2,
    ("gps", "frozen"): 20, ("battery", "frozen"): 60, ("imu", "frozen"): 4,
}
BURST_MISSED_AFTER = 5  # seconds after reconnecting
LINK_DROP = 10  # seconds
NORMAL_FOR = 600  # seconds


class Watch:
    """Follows /live: every alert, when it first arrived, and the latest snapshot."""

    def __init__(self, alerts):
        self.alerts = {alert["id"]: alert for alert in alerts}
        self.arrived = {}  # id -> monotonic time the alert was first seen
        self.snapshot = None

    async def follow(self, socket):
        async for text in socket:
            message = json.loads(text)
            if message["type"] == "snapshot":
                self.snapshot = message
            else:
                alert = message["alert"]
                self.arrived.setdefault(alert["id"], time.monotonic())
                self.alerts[alert["id"]] = alert

    def newest_id(self):
        return max(self.alerts, default=0)

    def new(self, after_id, sensor, kind):
        return next((i for i, a in self.alerts.items()
                     if i > after_id and a["sensor_id"] == sensor and a["type"] == kind), None)

    def is_open(self, sensor=None, kind=None):
        return any(a["resolved_at"] is None and sensor in (None, a["sensor_id"]) and kind in (None, a["type"])
                   for a in self.alerts.values())

    def all_live(self):
        return bool(self.snapshot) and all(s["state"] == "LIVE" for s in self.snapshot["sensors"])


async def until(check, seconds):
    """Waits for check() to give something true, and returns it, or None after that many seconds."""
    end = time.monotonic() + seconds
    while not (found := check()):
        if time.monotonic() > end:
            return None
        await asyncio.sleep(0.02)
    return found


async def settle(check, what):
    if not await until(check, 90):
        raise SystemExit(f"gave up waiting for {what}")


async def fault(client, action, kind, sensor=None):
    body = {"fault": kind, "action": action}
    if sensor:
        body["sensor"] = sensor
    (await client.post("/simulator/faults", json=body)).raise_for_status()


async def sensor_run(client, watch, sensor, kind):
    """Returns the seconds until the alert arrived, or None if it was missed."""
    await settle(lambda: not watch.is_open(sensor, kind), f"{sensor} {kind} to be clear")
    await asyncio.sleep(random.random())  # so a fault does not always start at the same point of a tick
    before = watch.newest_id()
    sent = time.monotonic()
    command = asyncio.create_task(fault(client, "start", kind, sensor))
    limit = MISSED_AFTER[sensor, kind]
    alert_id = await until(lambda: watch.new(before, sensor, kind), limit)
    await command
    seconds = watch.arrived[alert_id] - sent if alert_id else None
    await fault(client, "stop", kind, sensor)
    await settle(lambda: not watch.is_open(sensor, kind), f"{sensor} {kind} to resolve")
    await asyncio.sleep(2)
    print(f"  {sensor} {kind}: {'missed' if seconds is None or seconds > limit else f'{seconds:.2f} s'}", flush=True)
    return round(seconds, 3) if seconds is not None and seconds <= limit else None


async def sensor_runs(client, watch, kind, runs):
    """All three sensors at the same time; they do not affect each other."""
    async def series(sensor):
        return [await sensor_run(client, watch, sensor, kind) for _ in range(runs)]

    return dict(zip(SENSORS, await asyncio.gather(*(series(sensor) for sensor in SENSORS))))


async def burst_run(client, watch, database):
    await settle(lambda: not watch.is_open() and watch.all_live(), "everything to be normal")
    await asyncio.sleep(random.random())
    before = watch.newest_id()
    dropped = time.monotonic()
    await fault(client, "start", "link_drop")
    await asyncio.sleep(LINK_DROP - (time.monotonic() - dropped))
    reconnected, reconnected_at = time.monotonic(), datetime.now(timezone.utc)
    command = asyncio.create_task(fault(client, "stop", "link_drop"))
    alert_id = await until(lambda: watch.new(before, "link", "burst"), BURST_MISSED_AFTER)
    await command
    await settle(lambda: not watch.is_open(), "every alert to resolve")
    await asyncio.sleep(2)
    # The readings recorded during the drop that arrived afterwards, and when the last one did.
    backlog = await database.fetchrow(
        "SELECT count(*) AS readings, max(received_at) AS last FROM readings "
        "WHERE recorded_at < $1 AND received_at >= $1", reconnected_at)
    missed = alert_id is None or watch.arrived[alert_id] - reconnected > BURST_MISSED_AFTER
    result = {
        "seconds_from_start": None if missed else round(watch.arrived[alert_id] - dropped, 3),
        "seconds_from_reconnect": None if missed else round(watch.arrived[alert_id] - reconnected, 3),
        "alerts_raised": sorted(f"{a['sensor_id']} {a['type']}" for i, a in watch.alerts.items() if i > before),
        "backlog_readings": backlog["readings"],
        "flush_seconds": round((backlog["last"] - reconnected_at).total_seconds(), 3) if backlog["last"] else None,
    }
    print(f"  burst: {result}", flush=True)
    return result


def summarise(times):
    found = [t for t in times if t is not None]
    return {"runs": len(times), "missed": len(times) - len(found),
            "median": round(statistics.median(found), 2) if found else None,
            "max": round(max(found), 2) if found else None}


async def measure_faults(client, watch, database, runs):
    print("silent", flush=True)
    silent = await sensor_runs(client, watch, "silent", runs)
    print("frozen", flush=True)
    frozen = await sensor_runs(client, watch, "frozen", runs)
    print("bursts", flush=True)
    bursts = [await burst_run(client, watch, database) for _ in range(runs)]
    size = await database.fetchrow("SELECT pg_total_relation_size('readings') AS bytes, count(*) AS rows FROM readings")
    summary = {
        "silent": {sensor: summarise(times) for sensor, times in silent.items()},
        "frozen": {sensor: summarise(times) for sensor, times in frozen.items()},
        "burst from start": summarise([b["seconds_from_start"] for b in bursts]),
        "burst from reconnect": summarise([b["seconds_from_reconnect"] for b in bursts]),
        "flush of a 10 s backlog, seconds": summarise([b["flush_seconds"] for b in bursts]),
        "alerts per link drop": [len(b["alerts_raised"]) for b in bursts],
        "bytes per stored reading, with indexes": round(size["bytes"] / size["rows"], 1),
    }
    return {"summary": summary, "silent": silent, "frozen": frozen, "bursts": bursts,
            "readings_table": dict(size)}


async def measure_normal(client, watch):
    await settle(lambda: watch.all_live() and not watch.is_open(), "everything to be normal")
    before = watch.newest_id()
    print(f"watching for {NORMAL_FOR} s with no fault", flush=True)
    await asyncio.sleep(NORMAL_FOR)
    new = [a for i, a in watch.alerts.items() if i > before]
    counts = {kind: sum(a["type"] == kind for a in new) for kind in ("silent", "frozen", "burst")}
    return {"summary": {"seconds": NORMAL_FOR, "new alerts by type": counts}, "alerts": new}


def computer():
    lines = Path("/proc/cpuinfo").read_text().splitlines()
    model = next((line.split(":", 1)[1].strip() for line in lines if line.startswith("model name")), "unknown CPU")
    memory = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024 ** 3
    return {"cpu": model, "cpus": os.cpu_count(), "memory_gib_available_to_docker": round(memory, 1)}


async def main(mode):
    async with httpx.AsyncClient(base_url=API, timeout=10) as client:
        response = await client.post("/auth/login", json={"username": "operator", "password": PASSWORD})
        response.raise_for_status()
        token = response.json()["token"]
        client.headers["Authorization"] = f"Bearer {token}"
        # Only the simulator's status can show that no fault is left over from earlier.
        for sensor in SENSORS:
            await fault(client, "stop", "silent", sensor)
            await fault(client, "stop", "frozen", sensor)
        await fault(client, "stop", "link_drop")

        url = API.replace("http", "ws", 1) + "/live"
        async with connect(url, additional_headers={"Authorization": f"Bearer {token}"}) as socket:
            watch = Watch((await client.get("/alerts")).json()["alerts"])
            following = asyncio.create_task(watch.follow(socket))
            database = await asyncpg.connect()  # the PG* variables
            started = datetime.now(timezone.utc)
            try:
                if mode == "normal":
                    result = await measure_normal(client, watch)
                else:
                    result = await measure_faults(client, watch, database, runs=1 if mode == "quick" else 10)
            finally:
                for sensor in SENSORS:
                    await fault(client, "stop", "silent", sensor)
                    await fault(client, "stop", "frozen", sensor)
                await fault(client, "stop", "link_drop")
                following.cancel()
                await database.close()

    result = {"mode": mode, "started": started.isoformat(), "finished": datetime.now(timezone.utc).isoformat(),
              "computer": computer(), **result}
    path = RESULTS / f"{mode}-{started:%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps(result["summary"], indent=1))
    print(f"saved {path.name} in docs/results/")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("quick", "faults", "normal"):
        raise SystemExit("usage: docker compose run --rm measure quick|faults|normal")
    asyncio.run(main(sys.argv[1]))
