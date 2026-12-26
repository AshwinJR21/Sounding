# Sounding: design

How the system is built, why, what was measured, and what it does not do.

## 1. Parts

```
sim --readings--> broker --readings--> api --SQL--> db
sim <--commands-- broker <--commands-- api
sim ---status---> broker ---status---> api
browser <--HTTP and WebSocket--> web (nginx) <--> api
```

| Service | Job | Host port |
|---|---|---|
| `db` (PostgreSQL 16) | Readings, alerts, users, acknowledgements | none |
| `broker` (Mosquitto 2.0) | Readings, fault commands, fault status | none |
| `api` (Python 3.12, FastAPI) | Checks readings, applies rules, serves HTTP and WebSocket | 8000 |
| `sim` (Python 3.12) | Pretends to be the boat, including its faults | none |
| `web` (React, served by nginx) | The page; forwards requests to `api` | 3000 |

The API runs exactly one worker, because sensor states and alerts live in its memory.

## 2. Simulator

| Sensor | Rate | Values |
|---|---|---|
| `gps` | 1 Hz | Starts at 9.96, 76.15 and moves north-east at 1.5 m/s, with a little noise |
| `battery` | 1 Hz | Drains from 90 %; voltage in 10 mV steps |
| `imu` | 20 Hz | Acceleration around (0, 0, 9.81) m/s², rotation around 0, with noise |

Each sensor has its own random generator seeded from `SIM_SEED` and its id, so tick `n` has the same
value in every run. Tick `n` is due at `start + n/rate` on the monotonic clock, so errors do not add up.

Every reading goes into one queue (at most 13,200; the oldest is dropped). One sender publishes the front
reading and removes it only when the broker has confirmed it, at most 200 a second.

| Fault | What the simulator does |
|---|---|
| `silent` (one sensor) | Keeps ticking but queues nothing |
| `frozen` (one sensor) | Keeps sending with new `seq` and time, but repeats the last value |
| `link_drop` (whole boat) | Stops sending; readings queue up and are later sent oldest first |

## 3. MQTT

| Topic | Direction | Content |
|---|---|---|
| `boat/usv1/sensor/{id}` | sim to api | One reading |
| `boat/usv1/cmd/faults` | api to sim | Start or stop a fault, with a `command_id` |
| `boat/usv1/status/faults` | sim to api | Active faults and the last `command_id`, every second |

QoS 1, and nothing is retained, because a retained old value would look new. The broker has two accounts.
Access rules stop the `sim` account from sending fault commands.

## 4. Readings and storage

The API notes the arrival time first, then rejects a message that is retained, not valid JSON, missing or
adding a field, wrongly typed, from an unknown sensor or the wrong topic, has a `seq` outside 0 to the
largest BIGINT, a `recorded_at` without a timezone or more than 1 s in the future, or a number that is NaN,
infinite or out of range. Rejections are counted, logged and shown in `/health`.

To notice a retained message the API subscribes with MQTT 5 "retain as published". Without it the broker
clears the retain flag for a client that is already subscribed.

Readings are written every 200 ms in batches of up to 1,000, and duplicates are skipped by a unique key on
sensor and `recorded_at`. If the database cannot be reached the readings wait in memory (at most 13,200) and
are retried every second. If the database refuses a row, the batch is written one row at a time, so one bad
row cannot block the rest.

| Time | Meaning | Used for |
|---|---|---|
| `recorded_at` | The sensor recorded it | Latest value, age on screen, history chart |
| `received_at` | Our system received it | With `recorded_at`, late or on time |
| Monotonic arrival time | Kept in memory only | The silent rule and the states |

## 5. States and alerts

### Limits

All are in `api/app/config.py` and can be changed by an environment variable (add it under `api` in
`docker-compose.yml`).

| | gps | battery | imu | Why |
|---|---|---|---|---|
| Silent after | 3 s | 3 s | 0.5 s | Three missing readings at 1 Hz, ten at 20 Hz. One lost reading does not alert. |
| Maximum age for LIVE | 3.5 s | 3.5 s | 1 s | A reading can arrive late and still be old. Just above the silent limit, so a stopped sensor shows SILENT. |
| Frozen after identical readings | 10 | 30 | 20 | GPS moves 13.5 m over 10 readings. A healthy battery often repeats itself. The motion sensor always jitters. |

Late: more than 2 s from recorded to received. A burst ends after 5 s with no late reading. A sensor that has
never reported alerts after 10 s. The rules run every 100 ms.

The figures behind the frozen limits are in [results/steady-values.txt](results/steady-values.txt). In
3,000 simulated 10 minute runs the whole battery reading (voltage and charge) repeated at most 25 times,
median 11. Voltage alone repeated up to 33 times, so the rule compares the whole reading. In one simulated
hour the IMU never repeated a reading.

### State of a sensor

Worked out each time it is needed, never stored. The first row that matches wins.

| State | Condition |
|---|---|
| `NO_DATA` | No reading stored or received, ever |
| `SILENT` | Nothing received for longer than the silent limit, or nothing since the API started |
| `DELAYED` | The latest reading is older than the LIVE limit, or it arrived late |
| `FROZEN` | The repeat count has reached the frozen limit |
| `LIVE` | None of the above |

A late reading never clears a silent alert and never changes the repeat count.

### Alerts

| Type | Active while |
|---|---|
| `silent` | No on-time reading for longer than the silent limit |
| `frozen` | The repeat count is at the limit or more, including through silence, until the value changes |
| `burst` (sensor `link`) | A late reading arrived in the last 5 s |

A new fault opens an alert and a gone one resolves it, so there is at most one open alert per sensor and
type. Acknowledging does not resolve, and a resolved alert can still be acknowledged. Burst alerts, and
silent alerts open on all three sensors at once, are marked `is_link` and grouped under "Link".

### After an API restart

The newest reading of each sensor is loaded and shows `SILENT` until something arrives. Repeat counts are
rebuilt from stored on-time readings, and open alerts are loaded back, so a frozen sensor stays `FROZEN` and
never passes through `LIVE`. If a background task crashes, the process exits and Docker restarts it.

## 6. Login and API

Passwords are hashed with bcrypt in a thread, and users are kept in memory, so login and reads work during a
database outage. The token is an HS256 JWT with the username and an 8 hour expiry, sent as an HttpOnly,
SameSite=Strict cookie or an `Authorization: Bearer` header. The role is looked up on the server and never
read from the token or the request. `/live` also refuses a browser page from another host.

| Address | Who |
|---|---|
| `GET /sensors`, `GET /alerts`, `GET /sensors/{id}/history`, `GET /auth/me`, `WS /live` | viewer and operator |
| `POST /alerts/{id}/acknowledge`, `POST /simulator/faults` | operator |
| `POST /auth/login`, `POST /auth/logout`, `GET /health` | anyone |

Errors are `{"error": {"code": "...", "message": "..."}}`. An acknowledgement is written to the database
before the API reports success; if the database is down the answer is 503.

## 7. Measured results

Measured with `scripts/measure.py`; raw output is in [results/](results/). The computer was an AMD Ryzen 5
4600H laptop running Windows 11 and Docker Desktop, with no other load applied on purpose.

Seconds from sending the fault command until the alert arrived on `/live`, 10 runs each:

| Fault | Sensor | Expected | Median | Maximum | Missed |
|---|---|---|---|---|---|
| Silent | gps | 2 to 3 | 2.70 | 3.19 | 0 |
| Silent | battery | 2 to 3 | 2.62 | 2.95 | 0 |
| Silent | imu | 0.5 | 0.69 | 0.87 | 0 |
| Frozen | gps | 8 to 9 | 8.62 | 9.22 | 0 |
| Frozen | battery | up to 29 | 28.28 | 29.05 | 0 |
| Frozen | imu | 1 | 1.05 | 1.24 | 0 |
| Burst, from the start of a 10 s link drop | link | | 10.19 | 10.35 | 0 |
| Burst, from reconnecting | link | | 0.19 | 0.34 | 0 |

Times run a little over the limit because the command has to reach the simulator, the rules run every
100 ms and `/live` sends every 200 ms. That matters most for the IMU, whose limit is only 0.5 s.

- With no fault for 10 minutes: no new alerts of any type.
- Each link drop raised four alerts: silent on each sensor, grouped under "Link", and one burst.
- A 10 s backlog of 220 readings arrived within 1.42 s of reconnecting (median; maximum 1.47 s).
- A stored reading takes 241.7 bytes including indexes.
- Restarting `api`, `db` and `broker` one at a time never showed old data as `LIVE`
  ([results/restarts.txt](results/restarts.txt)).

## 8. Choices beyond the build instructions

| Choice | Why |
|---|---|
| A latest reading that arrived late is never `LIVE` | The state table alone would call a GPS reading 2.5 s old `LIVE`, although it is late |
| A disconnected page shows `UNKNOWN` on every card | Greying out alone would leave the word `LIVE` on screen |
| `recorded_at` must be written as ISO 8601 | Otherwise a bare number such as `"1700000000"` is read as a time |
| Simulator times have microseconds | Two readings must never share a `recorded_at`, which is the duplicate key |
| Unknown addresses on port 3000 get the JSON error | nginx would otherwise answer with its own HTML page |
| The database pool keeps no idle connection | Otherwise it logs a traceback every few seconds of an outage |

## 9. Known limits

- A moored boat with a coarse GPS could raise a false frozen alert.
- One stuck IMU axis is missed while the others move.
- A sensor that is always 1 to 2 s behind can show DELAYED without an alert.
- A link drop under 2 s raises no burst alert, but over 0.5 s it raises an IMU silent alert.
- Real boats need clock synchronisation. Here all containers share one clock.
- Readings sent while the API is down are lost, because the MQTT sessions are clean.
- If the API stops while the database is down, readings and alerts not yet written are lost.
- The API cannot start while the database is down; Docker keeps restarting it until the database is back.
- Zero false alerts in one 10 minute run does not show there will never be one.
- There is no HTTPS, the demo passwords are published, and ports 3000 and 8000 are open to the local network.
- A copied token works until it expires, even after logout.
- Old readings are never deleted (about 1.9 million rows a day).
- The simulated battery reaches 0 % after 12.5 hours. The charge then stops changing, and a false frozen
  alert becomes possible.
- Unless `JWT_SECRET` is set, the server's signing key is random, so the running-system test for an expired
  token cannot sign one the server would otherwise accept. The same test checks the expiry rule in `auth.py`
  directly, and passes end to end when `JWT_SECRET` is set.
