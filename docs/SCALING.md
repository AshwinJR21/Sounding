# Scaling answers

Each answer is at most 200 words. Measured inputs and how to repeat them are at the end.

## 1. Two hundred boats

- Messages: 200 × 50 × 1 = **10,000 per second**.
- Rows: 10,000 × 86,400 = **864 million per day**.
- Storage: 864 million × 241.7 bytes = **209 GB per day**, assuming rows the size of mine.

My build's batched inserts reached about 12,500 rows/s on my laptop, only 25 % above the need, on a small table. That is too close.

**Changes to writing**
1. Load one-second batches with `COPY` into a staging table, then insert, skipping duplicates. I measured 17,300 rows/s.
2. Split `readings` into one partition per day. Deleting a day becomes instant.
3. Add `boat_id` to the unique key. My schema assumes one boat.
4. Run several API processes, each owning a group of boats, because sensor state lives in one process's memory.

**Keeping data**
- Raw readings for 7 days: 1.46 TB. Enough to investigate an incident.
- One-minute summaries for 90 days: 14.4 million rows a day, about 313 GB.
- Alerts and acknowledgements: kept.

**Cost:** a crash can lose up to a second of readings instead of 0.2 s, and fine detail is gone after a week. This needs server disks, not a laptop.

## 2. One screen, 200 boats

Today `/live` sends every value 5 times a second: 875 bytes for 3 sensors. The same design for 10,000 sensors would send about 2.9 MB each time, or **14.6 MB/s to each browser**.

**Show:** one row per boat, worst first, with the boat's name, worst state, age of its newest reading and open alerts. Healthy boats shrink to a count, such as "183 LIVE".

**Do not send:** raw motion readings, history, or values from boats that are not open. One minute of motion history alone is 171 KB. Opening a boat subscribes to that boat only, at today's 5 updates a second.

**Redraw:** the overview once a second, sending only boats that changed. Assuming 100 bytes a row, even all 200 changing is 20 KB/s. Alerts are sent at once.

Every message still carries the server time, even if nothing changed, so the page can tell "all quiet" from "disconnected". I would raise the disconnected limit from 2 s to 3 s to match the slower rate.

**Cost:** the overview can be a second behind, and the server must track what each browser is watching.

## 3. The alert storm

**Today:** my build handles one boat. Each link drop raised 4 alerts in all 10 measured runs: three silent and one burst. For 60 boats, that is 180 alerts within about 13 seconds (10 s of failures plus the 3 s limit), then 60 more on recovery. The operator would have **240 alerts to acknowledge one by one**.

**Redesign**
1. Store which mast each boat uses.
2. When all of a boat's sensors go silent, raise one "boat silent" event.
3. Hold these events for 5 seconds, grouped by mast.
4. If at least 5 boats, and at least half of that mast's boats, are silent, open one alert:

> **Mast A may be down.** 60 of 60 boats silent since 10:42:07. Their last values are old.

The count updates in place, and one acknowledgement covers it. Every boat still shows SILENT, so grouping hides no state. After recovery, any boat still silent gets its own alert.

**Cost:** a real single-boat link loss is reported up to 5 s later, and the mast list must be correct. A boat that fails by itself during the outage is noticed only after the mast returns.

## 4. Everyone comes back

**Size:** 60 boats × 50 sensors × 7,200 s = **21.6 million readings**, about 5.2 GB.

**Today this fails.** My simulated boat stores only 10 minutes, so 110 of the 120 minutes would be lost. It also sends oldest first, so live data waits: with a bigger buffer, two hours at 22 readings/s would keep one boat DELAYED for about 20 minutes. I chose that order to keep "fallen behind" visible.

**Redesign**
1. The boat stores readings on disk.
2. Live and stored readings use separate topics. **Live goes first.**
3. The server limits the backlog. `COPY` handled 17,300 rows/s and live needs 10,000, so I would allow 6,000 in total, or 100 per boat. It finishes in 21.6 million ÷ 6,000 = **60 minutes**.
4. The boat deletes a reading only after the server has saved it.

**Duplicates:** resending is then safe. The unique key becomes boat, sensor and `recorded_at`, and a repeat is skipped with `ON CONFLICT DO NOTHING`, as today. Backlog readings never change the live state.

**Cost:** history has a gap for up to an hour, which the page must show. Boats need disks, and every resent row costs a lookup.

## 5. Air-gapped for a year

**Most forgotten: clocks**, because nothing looks broken at first. A typical clock drifting 20 parts per million (my assumption) moves 1.7 s a day. My API rejects readings over 1 s in the future, so a fast boat clock is refused within a day. A slow one passes my 2 s "late" limit in two days, and healthy data shows DELAYED forever. The fix is a local time server with a GPS receiver, used by boats and console, plus an alert at 0.5 s of difference.

- **Passwords:** change them every 90 days in the server's settings and restart the API. Add named accounts: today the log says "operator", not who.
- **Patches:** each quarter, build, scan and sign images on a connected machine, carry them in on a checked USB drive, and test on a spare first. Keep the previous version.
- **Disk:** one boat writes 459 MB a day, 168 GB a year, and I delete nothing today. Drop raw data after 30 days, limit Docker's log files, and alert at 80 % full.
- **Logs:** export a dated, checksummed file without passwords or tokens to USB.

**Cost:** a GPS receiver, a spare machine and regular staff time.

## Where the numbers come from

Computer: AMD Ryzen 5 4600H laptop, 4.8 GiB of memory available to Docker, Windows 11, Docker Desktop.

| Number | Source |
|---|---|
| 241.7 bytes per stored reading, 4 alerts per link drop | [results/faults-20261226-115810.json](results/faults-20261226-115810.json) |
| 220 stored readings sent in 1.42 s (155 per second, less 22 live = 133 to clear a backlog) | Same file |
| 875 byte snapshot, 171 KB of motion history | Size of a `/live` snapshot and of `GET /sensors/imu/history?seconds=60`, 26 December 2026 |
| About 12,500 rows/s today and 17,300 with `COPY` | Median of 6 runs of the script below, on a second copy of the system |

The six runs, in rows/s. Today: 12,536, 12,376, 11,878, 12,682, 12,527, 12,766. `COPY`: 16,410, 17,316, 17,203, 17,344, 18,299, 17,527. The test table was small, so expect lower speeds on a large one.

To repeat, save the script as `write_speed.py` and run `docker compose exec -T api python - < write_speed.py` in Git Bash, Linux or macOS. It uses its own table and removes it afterwards.

```python
import asyncio, json, time
from datetime import datetime, timedelta, timezone
import asyncpg
from app.db import INSERT_READING

N = 50_000
VALUE = json.dumps({"ax": -0.0191, "ay": 0.0276, "az": 9.8277, "gx": 0.0071, "gy": -0.016, "gz": 0.0117})
COLUMNS = "sensor_id, seq, recorded_at, received_at, value, is_late"

def rows(day):
    start = datetime(2020, 1, 1, tzinfo=timezone.utc) + timedelta(days=day)
    times = [start + timedelta(milliseconds=i) for i in range(N)]
    return [("imu", i, t, t, VALUE, False) for i, t in enumerate(times)]

async def main():
    db = await asyncpg.connect()  # the PG* variables
    await db.execute("DROP TABLE IF EXISTS bench")  # an ordinary table, so writes are logged as in real use
    await db.execute("CREATE TABLE bench (LIKE readings INCLUDING ALL)")
    await db.execute(f"CREATE TEMP TABLE staging AS SELECT {COLUMNS} FROM readings LIMIT 0")
    for run in range(3):
        data, began = rows(run * 2), time.perf_counter()
        for i in range(0, N, 1000):  # what the app does today
            await db.executemany(INSERT_READING.replace("readings", "bench"), data[i:i + 1000])
        today = N / (time.perf_counter() - began)
        data, began = rows(run * 2 + 1), time.perf_counter()
        for i in range(0, N, 10_000):
            async with db.transaction():
                await db.copy_records_to_table("staging", records=data[i:i + 10_000])
                await db.execute(f"INSERT INTO bench ({COLUMNS}) SELECT * FROM staging ON CONFLICT DO NOTHING")
                await db.execute("TRUNCATE staging")
        print(f"today: {today:.0f} rows/s   COPY: {N / (time.perf_counter() - began):.0f} rows/s")
    await db.execute("DROP TABLE bench")

asyncio.run(main())
```
