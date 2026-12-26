# Sounding: build instructions

**Sounding** ("Check before you trust.") is a live dashboard for one unmanned boat. It tells a healthy sensor from one that has gone **quiet, frozen or fallen behind**. It runs on one machine with no internet. It answers RSKD Labs intern task FS-3.

You (the coding agent) build this with Ashwin, who must be able to explain and change every line in a 45-minute review call.

---

## 1. Working rules

1. Work through section 10 in order, one task at a time. **One task = one commit.**
2. **Stop at the end of every stage.** Run its checks, show the real output, explain the new code in plain language, and wait for Ashwin's go-ahead.
3. **Do not guess.** If something is missing here, or an instruction fails, stop and ask. Do not quietly choose something else.
4. If this file and the RSKD brief disagree, the brief wins. Tell Ashwin about the conflict.
5. Build only what is listed here. No extra features, settings, libraries or abstractions.
6. Write simple code: short functions, clear names, and a comment only where the *reason* is not obvious.
7. Commits use the real date and time. **Never set, change or backdate commit dates, and never rewrite history.** Message style: `Add silent sensor rule`.
8. Every number in the README or docs comes from a script that was run. Never invent or round in our favour. Report poor results honestly.
9. Never run `docker compose down -v` on the main project without asking. It deletes the database.
10. Run checks that do not affect each other at the same time. Do not skip or shorten a check to save time.
11. No paid services. If code is copied from somewhere, name the source in `docs/AI_USAGE.md`.

### Rules for the product, most important first

1. **Old data never looks live.**
2. The screen answers "can I trust this number?" at a glance.
3. Each limit fits its sensor and can be defended.
4. The server enforces roles and logs who acknowledged what.
5. One command starts everything, and it runs with no internet.

### Out of scope

Map, more than one boat, sign-up, password reset, email, user management, login attempt limit, log of refused actions, log of fault commands, Redis, microservices.

### Later (needed to submit, but not part of this build)

Scaling answers, video, visual polish of the page. Stage 7 already collects the numbers the scaling answers need.

---

## 2. Architecture

```
sim --readings--> broker --readings--> api --SQL--> db
sim <--commands-- broker <--commands-- api
sim ---status---> broker ---status---> api
browser <--HTTP and WebSocket--> web (nginx) <--> api
```

| Service | Image or base | Job | Host port |
|---|---|---|---|
| `db` | `postgres:16.16-alpine` | Stores readings, alerts, users, acknowledgements | none |
| `broker` | `eclipse-mosquitto:2.0.23` | Carries readings, fault commands and fault status (MQTT) | none |
| `api` | `python:3.12.16-slim` | Checks readings, applies rules, serves HTTP and WebSocket | 8000 |
| `sim` | `python:3.12.16-slim` | Pretends to be the boat, including its faults | none |
| `web` | build `node:24.24.0-alpine`, run `nginx:1.30.9-alpine` | Serves the page, forwards requests to `api` | 3000 |

The API runs **exactly one** Uvicorn worker, because sensor state and alerts live in its memory.

### Pinned versions

These existed in the public registries on 25 December 2026. They have not been built together yet. If one fails, stop and ask.

| File | Contents |
|---|---|
| `api/requirements.txt` | `fastapi==0.168.5`, `uvicorn==0.58.0`, `websockets==17.4`, `aiomqtt==2.5.1`, `asyncpg==0.32.0`, `pydantic==2.14.4`, `PyJWT==2.15.1`, `bcrypt==5.1.0`, `httpx==0.29.0`, `pytest==9.2.0` |
| `simulator/requirements.txt` | `aiomqtt==2.5.1` |
| `web/package.json` | `react` and `react-dom` 19.3.1, `vite` 8.4.6, `typescript` 7.1.2, `@vitejs/plugin-react` 6.4.0, `@types/react` 19.3.4, `@types/react-dom` 19.3.0 (exact versions, no `^`) |

---

## 3. Repository structure

Create each file in the task that needs it. No empty placeholder files.

```
.
├── CLAUDE.md               # this file
├── README.md               # one page
├── docker-compose.yml
├── .gitattributes
├── .gitignore
├── api/
│   ├── Dockerfile
│   ├── .dockerignore
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py         # startup, background tasks, error format
│   │   ├── config.py       # every limit and setting
│   │   ├── schema.sql      # tables and sensor rows
│   │   ├── db.py           # all SQL
│   │   ├── ingest.py       # MQTT in and out, checks each reading
│   │   ├── rules.py        # states and fault rules (no I/O)
│   │   ├── alerts.py       # opens, resolves and acknowledges alerts
│   │   ├── auth.py         # login and roles
│   │   ├── routes.py       # HTTP addresses
│   │   └── live.py         # WebSocket /live
│   └── tests/
│       ├── test_rules.py   # no services needed
│       └── test_api.py     # runs against the running system
├── simulator/
│   ├── Dockerfile
│   ├── .dockerignore
│   ├── requirements.txt
│   ├── sensors.py          # makes the values
│   ├── faults.py           # which faults are active
│   └── main.py             # timing, queue, MQTT
├── web/
│   ├── Dockerfile
│   ├── .dockerignore
│   ├── nginx.conf
│   ├── package.json, package-lock.json, tsconfig.json, vite.config.ts, index.html
│   └── src/
│       ├── main.tsx
│       ├── App.tsx         # login or dashboard
│       ├── api.ts          # HTTP calls and types
│       ├── useLive.ts      # WebSocket, reconnect, disconnect check
│       ├── labels.ts       # sensor names, state meanings, icons
│       ├── components/     # Login, Verdict, SensorCard, HistoryLine, AlertList, FaultPanel, Icon
│       └── styles.css
├── broker/
│   ├── mosquitto.conf
│   ├── acl
│   └── entrypoint.sh
├── samples/
│   ├── send_readings.sh    # good and bad readings
│   └── api_requests.sh     # good and bad API calls
├── scripts/
│   └── measure.py
└── docs/
    ├── DESIGN.md
    ├── AI_USAGE.md
    └── results/
```

---

## 4. Simulator

### 4.1 Values

`n` is the tick number, starting at 0. Each sensor has its own random generator: `random.Random(f"{SIM_SEED}-{sensor_id}")`, with `SIM_SEED=42`. Same seed and same `n` give the same value. Timestamps differ between runs.

| Sensor | Rate | Value |
|---|---|---|
| `gps` | 1 Hz | Starts at 9.96, 76.15 and moves north-east at 1.5 m/s. `step = 1.5 * cos(45°)` metres each second. `lat = 9.96 + step*n/111320`, `lon = 76.15 + step*n/(111320*cos(9.96°))`. Add Gaussian noise, SD 0.000001°, to each. Round to 6 decimals. |
| `battery` | 1 Hz | `p = max(0, 90 - 0.002*n)`. `voltage = 12 + 0.6*p/100` plus Gaussian noise, SD 0.005 V, rounded to **2 decimals (10 mV)**. `percent = round(p, 1)`. |
| `imu` | 20 Hz | `ax, ay, az` in m/s² around 0, 0, 9.81, noise SD 0.02. `gx, gy, gz` in rad/s around 0, noise SD 0.01. Round to 4 decimals. |

Draw random numbers in the order the fields are listed. Schedule tick `n` at `start + n/rate` on the monotonic clock, so timing errors do not add up.

### 4.2 Sending

- Every tick makes a reading with `seq = n` and `recorded_at = now (UTC)`, and adds it to **one queue**, oldest first.
- Queue limit: 13,200 readings (10 minutes at 22 per second). When full, the oldest is dropped.
- One sender task publishes the front reading and removes it only after the broker confirms it. It waits 5 ms after each send, so it sends at most 200 per second.
- If the broker is lost, the reading stays in the queue. Reconnect after 1 second.

### 4.3 Faults

| Fault | Behaviour | On stop |
|---|---|---|
| `silent` (one sensor) | Its readings are not queued. Ticks and values keep advancing. | Readings resume |
| `frozen` (one sensor) | Readings continue with new `seq` and `recorded_at`, but repeat the last value | Normal values resume |
| `link_drop` (whole boat) | The sender pauses and readings collect in the queue | The queue is sent **oldest first**, then live readings follow |

- Starting an active fault or stopping an inactive one changes nothing and still succeeds.
- Silent and frozen on the same sensor: silent wins. If silent stops first, frozen continues.
- A new link drop during a flush pauses the flush.
- Commands and status keep working during `link_drop`. They are test controls, not boat data.
- Restarting the simulator clears all faults and restarts the values from `n = 0`.

---

## 5. MQTT

| Topic | From, to | JSON body |
|---|---|---|
| `boat/usv1/sensor/{sensor_id}` | sim to api | `{"sensor_id":"gps","seq":12,"recorded_at":"2026-12-25T10:00:00.123Z","value":{"lat":9.960114,"lon":76.150116}}` |
| `boat/usv1/cmd/faults` | api to sim | `{"command_id":"<uuid>","sensor":"gps","fault":"silent","action":"start"}` (`sensor` is `null` for `link_drop`) |
| `boat/usv1/status/faults` | sim to api | `{"active":[{"sensor":"gps","fault":"silent"}],"last_command_id":"<uuid or null>"}` |

- QoS 1 everywhere. **Never retain a message**: a retained old value would look new.
- The simulator sends status every second, and at once after each command.
- Both clients use clean sessions and reconnect after 1 second. Readings sent while the API is down are therefore lost. State this in the README.

**Broker setup**
- `mosquitto.conf`: `listener 1883`, `allow_anonymous false`, password file, ACL file, `persistence false`, `message_size_limit 4096`, log to stdout.
- `entrypoint.sh` creates the password file from environment variables, gives it to user `mosquitto` with mode 0600, then starts Mosquitto. Compose runs it as `["sh", "/entrypoint.sh"]`, so no executable bit is needed.
- ACL: user `sim` may write `boat/usv1/sensor/+` and `boat/usv1/status/faults`, and read `boat/usv1/cmd/faults`. User `api` has the reverse. This stops the simulator account from sending fault commands.

---

## 6. API: readings and storage

### 6.1 Checking a reading (`ingest.py`)

On arrival, stamp `received_at` (UTC) and the monotonic time **before** anything else. Reject the message if any of these is true:

- it is retained, not valid JSON, or has missing, extra or wrongly typed fields (Pydantic strict mode, `extra="forbid"`)
- `sensor_id` is unknown or does not match the topic
- `seq` is negative or above 9223372036854775807
- `recorded_at` has no timezone, or is more than **1 s in the future**
- a number is NaN or infinite, or outside its range: lat ±90, lon ±180, voltage 0 to 60, percent 0 to 100, acceleration ±200, rotation ±50

Rejected messages are counted, logged with a short reason, and shown in `/health`. They never crash the API.

### 6.2 Tables (`schema.sql`)

Run at every API start. Use `CREATE TABLE IF NOT EXISTS` and `ON CONFLICT DO NOTHING`.

```sql
sensors(id TEXT PRIMARY KEY, rate_hz REAL NOT NULL)            -- 3 rows
users(username TEXT PRIMARY KEY, password_hash TEXT NOT NULL,
      role TEXT NOT NULL CHECK (role IN ('viewer','operator')))
readings(id BIGSERIAL PRIMARY KEY, sensor_id TEXT NOT NULL REFERENCES sensors(id),
      seq BIGINT NOT NULL, recorded_at TIMESTAMPTZ NOT NULL, received_at TIMESTAMPTZ NOT NULL,
      value JSONB NOT NULL, is_late BOOLEAN NOT NULL,
      UNIQUE (sensor_id, recorded_at))                         -- also serves as the index
alerts(id BIGINT PRIMARY KEY, sensor_id TEXT NOT NULL, type TEXT NOT NULL,
      reason TEXT NOT NULL, is_link BOOLEAN NOT NULL,
      opened_at TIMESTAMPTZ NOT NULL, resolved_at TIMESTAMPTZ)
acknowledgements(alert_id BIGINT PRIMARY KEY REFERENCES alerts(id),
      username TEXT NOT NULL REFERENCES users(username),
      acknowledged_at TIMESTAMPTZ NOT NULL)                    -- the log of who acknowledged what
```

`recorded_at` is when the **sensor recorded** the reading. `received_at` is when **our system received** it.

| Part of the system | Time it uses |
|---|---|
| Latest value | Newest `recorded_at` |
| Age on screen | Server time now minus `recorded_at` |
| History chart | `recorded_at` |
| Silent rule | Time since the last on-time reading was received |
| Late or on time | `received_at` minus `recorded_at` |

### 6.3 Writing (`db.py`)

- Every 200 ms, write waiting readings in batches of up to 1,000 with `ON CONFLICT DO NOTHING`, so duplicates are harmless.
- **Connection error or timeout:** keep the rows and retry every second. Keep at most 13,200; drop the oldest and count them.
- **Any other database error:** insert that batch row by row, log and count the bad rows, and carry on. One bad row must never block the others.

---

## 7. API: states and alerts

`rules.py` is plain Python: no database, no MQTT, and the current time is passed in. All limits are in `config.py`, each readable from an environment variable of the same name.

### 7.1 Limits

| Setting | gps | battery | imu | Why |
|---|---|---|---|---|
| Silent after | 3 s | 3 s | 0.5 s | Three missing readings at 1 Hz, ten at 20 Hz. One lost reading does not alert. |
| Maximum age for LIVE | 3.5 s | 3.5 s | 1 s | A reading can arrive late and still be old. Slightly above the silent limit so a stopped sensor shows SILENT. |
| Frozen after identical readings | 10 | 30 | 20 | See below |

| Setting | Value | Why |
|---|---|---|
| Late | over 2 s | Delay on one machine is milliseconds, and 2 s is two 1 Hz periods |
| Burst ends | 5 s with no late reading | Stops the alert flickering during a flush |
| Startup grace | 10 s | Time for services to connect before a missing sensor alerts |
| Rule check | every 100 ms | Adds at most 0.1 s |

**Why a steady battery is fine but a steady motion sensor is not.** Battery voltage changes slowly and is reported in 10 mV steps, so equal readings are normal. In 3,000 simulated 10-minute runs of the battery model above, the longest identical run was 11 readings on average (median) and 25 at most, so the limit is 30. The motion sensor has six channels that always jitter: in one simulated hour it never repeated once, so 20 repeats (1 s) means a fault. GPS moves 13.5 m across 10 readings, so 10 repeats means a fault.

### 7.2 Handling an accepted reading

Per sensor, keep: latest reading, last on-time value, repeat count, monotonic time of the last reading received, and monotonic time of the last on-time reading. For the whole link, keep the monotonic time of the last late reading.

In this order:

1. `is_late = received_at - recorded_at > 2 s`. Queue the reading for the database.
2. If late, update the link's last late time.
3. If `recorded_at` is not newer than the latest reading, stop here. It is a duplicate or out of order.
4. It becomes the latest reading. Update the last received time.
5. If on time: update the last on-time time. If the value equals the last on-time value, add 1 to the repeat count; otherwise set it to 1. Then store the value. **Late readings never change the repeat count or clear silence.**

### 7.3 State of a sensor

Calculate it **every time it is needed**; never store it. Use the first row that matches.

| State | Condition | Reason text example |
|---|---|---|
| `NO_DATA` | No reading stored or received, ever | `No reading received yet` |
| `SILENT` | Nothing received for longer than the silent limit, or nothing since the API started | `No data for 6 s` |
| `DELAYED` | Age of the latest reading is over the LIVE limit | `Newest reading is 12 s old` |
| `FROZEN` | Repeat count has reached the frozen limit | `Same value 30 times in a row` |
| `LIVE` | None of the above | `Updating normally` |

### 7.4 Alerts

Every 100 ms, `rules.py` returns the set of `(sensor_id, type)` faults that are active now. `alerts.py` compares it with the open alerts: a new fault opens an alert, and a missing one resolves it. There is therefore never more than one open alert per sensor and type.

| Type | Sensor | Active while |
|---|---|---|
| `silent` | gps, battery, imu | No **on-time** reading for longer than the silent limit. Before the first on-time reading since API start: active once 10 s have passed. |
| `frozen` | gps, battery, imu | Repeat count is at or above the limit. It stays active through silence, until the value changes. |
| `burst` | `link` | A late reading arrived in the last 5 s |

- **Acknowledging does not resolve an alert, and a resolved alert can still be acknowledged.**
- **Link group:** `is_link` is true for every burst alert. If silent alerts for all three sensors are open together, set `is_link` on all three. It is never set back. A link drop therefore gives four true alerts, which the page groups under "Link".
- Alerts live in memory: all open ones plus the newest 200. IDs come from a counter that starts at the highest stored ID plus 1.
- Save an alert each time it changes. If the database is down, retry every second. Alerts still appear on screen.

### 7.5 After an API restart

1. Load the newest reading of each sensor. With nothing received since the start, its state is `SILENT`, never `LIVE`.
2. Rebuild the repeat count from the last on-time rows, as many as the frozen limit. If a frozen alert is still open, the count is at least the limit, so a frozen sensor stays `FROZEN`.
3. Load open alerts. An open silent alert stays open until an on-time reading arrives. For an open burst alert, set the last late time to now, so it resolves after 5 quiet seconds.

If a core background task (MQTT, rule check, database writer) crashes, log it and exit the process. Docker restarts it. A half-working API could show old states as current.

### 7.6 Known limits to write down in the docs

- A moored boat with a coarse GPS could raise a false frozen alert.
- One stuck IMU axis is missed while the others move.
- A sensor always 1 to 2 s behind can show DELAYED without an alert.
- A link drop under 2 s raises no burst alert, but over 0.5 s it raises an IMU silent alert.
- Real boats need clock sync; here all containers share one clock.

---

## 8. API: addresses and login

### 8.1 Login

| Username | Password | Role | Password variable |
|---|---|---|---|
| `operator` | `Operator@Boat27` | operator | `OPERATOR_PASSWORD` |
| `viewer` | `Viewer@Boat27` | viewer | `VIEWER_PASSWORD` |

- At start, hash both passwords with bcrypt, save them to `users`, then keep users in memory. Reads and roles then work during a database outage.
- **Run bcrypt in a thread** (`asyncio.to_thread`). Otherwise a login freezes the API and could cause a false IMU alert.
- The token is a JWT (HS256) with `sub` (username) and `exp` (8 hours). Accept only HS256. **The role is looked up on the server, never read from the token or request.**
- `JWT_SECRET`: if unset, a random one is made at start, so an API restart logs everyone out.
- The token is accepted from the `session` cookie (HttpOnly, SameSite=Strict, Path=/) or `Authorization: Bearer <token>`. If both are sent, use the header.
- Never log passwords or tokens.

### 8.2 Addresses

The first five are fixed by the brief. Never change them. They must work on port 8000 and, through nginx, on port 3000.

| Address | Who | Success |
|---|---|---|
| `GET /sensors` | both roles | 200 |
| `GET /alerts` | both roles | 200, newest first |
| `POST /alerts/{id}/acknowledge` | **operator** | 200, the updated alert |
| `POST /simulator/faults` | **operator** | 200, active faults |
| `WS /live` | both roles | Stream |
| `POST /auth/login` | anyone | 200, sets cookie |
| `POST /auth/logout` | anyone | 200, clears cookie |
| `GET /auth/me` | both roles | 200 |
| `GET /sensors/{id}/history?seconds=60` | both roles | 200, `seconds` from 1 to 600 |
| `GET /health` | anyone | Always 200 |

Turn off FastAPI's `/docs` and `/redoc` (`docs_url=None, redoc_url=None`): they load scripts from the internet.

### 8.3 Exact JSON

Times are UTC ISO 8601 text. Values shown are examples.

`POST /auth/login` with `{"username":"operator","password":"Operator@Boat27"}`:
```json
{"token": "eyJ...", "username": "operator", "role": "operator"}
```
`GET /auth/me` returns `{"username":"operator","role":"operator"}`. Logout returns `{"ok":true}`.

`GET /sensors` (`value`, `recorded_at`, `received_at` and `age_seconds` are `null` for `NO_DATA`; age is never below 0):
```json
{"server_time": "2026-12-25T10:00:00.500Z",
 "sensors": [{"id": "battery", "value": {"voltage": 12.54, "percent": 90.0},
   "recorded_at": "2026-12-25T10:00:00.100Z", "received_at": "2026-12-25T10:00:00.104Z",
   "age_seconds": 0.4, "state": "LIVE", "reason": "Updating normally",
   "same_value_count": 3, "same_value_limit": 30}]}
```

`GET /alerts` (`resolved_at`, `acknowledged_by` and `acknowledged_at` are `null` until set):
```json
{"alerts": [{"id": 7, "sensor_id": "gps", "type": "silent",
   "reason": "No on-time reading for more than 3 s", "is_link": false,
   "opened_at": "2026-12-25T10:00:03.200Z", "resolved_at": null,
   "acknowledged_by": "operator", "acknowledged_at": "2026-12-25T10:00:09.000Z"}]}
```

`POST /simulator/faults` body is one of:
```json
{"sensor": "gps", "fault": "silent", "action": "start"}
{"fault": "link_drop", "action": "stop"}
```
`sensor` is required for `silent` and `frozen`, and refused for `link_drop`. Response: `{"active_faults":[{"sensor":"gps","fault":"silent"}]}`. The API waits up to 2 s for a status message carrying its `command_id`; otherwise it returns 503.

`GET /sensors/{id}/history`, oldest first by `recorded_at`:
```json
{"sensor_id": "gps", "points": [{"recorded_at": "2026-12-25T10:00:00.100Z",
   "value": {"lat": 9.960114, "lon": 76.150116}, "is_late": false}]}
```

`GET /health`:
```json
{"status": "ok", "database": "up", "broker": "up", "simulator": "up",
 "readings_accepted": 1320, "readings_rejected": 1, "readings_waiting": 4, "readings_dropped": 0,
 "last_rejection": {"at": "2026-12-25T10:00:00.000Z", "topic": "boat/usv1/sensor/gps",
   "reason": "recorded_at is in the future"}}
```
`status` is `degraded` if anything is `down`. The simulator is `up` if a status message arrived in the last 3 s. `last_rejection` is `null` if there is none.

### 8.4 Errors

Every error, including unknown addresses and wrong methods, looks like this. Never return a stack trace.
```json
{"error": {"code": "forbidden", "message": "Only operators can acknowledge alerts."}}
```

| Status | Code | When |
|---|---|---|
| 401 | `not_logged_in` | No, expired or invalid token. Message: `Log in with POST /auth/login, then send the token as 'Authorization: Bearer <token>'.` |
| 401 | `bad_login` | Wrong username or password; the same message for both |
| 403 | `forbidden` | Viewer tries an operator action |
| 404 | `not_found` | Unknown address, sensor or alert |
| 405 | `method_not_allowed` | Wrong method |
| 409 | `already_acknowledged` | Second acknowledgement; name who did it and when |
| 422 | `invalid_input` | Malformed JSON or bad fields; name the field and the problem |
| 500 | `internal_error` | Anything unexpected; details go to the log only |
| 503 | `unavailable` | Database needed but down, or simulator did not confirm |

**Acknowledging:** check the role, find the alert in memory, save the alert row, then insert the acknowledgement. Only then update memory. If the database is down, return 503: an acknowledgement must never be lost silently.

### 8.5 `WS /live`

- Uses the same cookie or header. If login fails or the token expires, accept the connection, then close it with code **4401**.
- **Origin check:** if an `Origin` header is present, its hostname must match the `Host` header's hostname, or the connection closes with code 4403. A missing Origin is allowed, because command-line tools do not send one.
- Every 200 ms, send waiting alert messages, then a snapshot. If a send takes over 2 s, close the connection.

```json
{"type": "alert", "alert": {"id": 7}}
{"type": "snapshot", "server_time": "2026-12-25T10:00:00.500Z", "sensors": [],
 "link": "ok", "active_faults": []}
```

- `alert` holds the full alert object from `GET /alerts`. Send one whenever an alert opens, resolves, joins the link group or is acknowledged.
- `sensors` is the same list as `GET /sensors`.
- `link` is `catching_up` if a burst alert is open, otherwise `possible_link_loss` if all three sensors are `SILENT`, otherwise `ok`.
- `active_faults` is `null` if no simulator status arrived in the last 3 s.

---

## 9. Page

Modern, minimal and self-explanatory. Plain CSS, system fonts, icons drawn in `Icon.tsx`, nothing loaded from outside.

- **Themes:** dark (default) and light, neither using white. A button switches and the browser remembers. All colours are named at the top of `styles.css`.

- **Login:** name, tagline, form, clear error message.
- **Top bar:** Sounding, connection status, Fault simulator button (operators), role, theme, Log out.
- **Verdict:** one large line that answers "can I trust this?", such as "All readings are live" or "Do not trust GPS". `possible_link_loss` shows "Possible link loss". `catching_up` shows "Catching up on old readings".
- **Three sensor cards:** value with units, age, state as a **word, an icon and a colour**, reason, and a small SVG line of the last 60 s (`lat`, `voltage`, `az`). Any state except `LIVE` fades and hatches the value. Always show "Same value in a row: 12 of 30" with a bar.
- **History line:** fetch on load, then every 5 s. Late points use a different colour. If it fails, show "History unavailable".
- **Alerts:** open first, then past. Alerts with `is_link` sit under the heading "Link". Show type, sensor, opened, resolved, and who acknowledged and when. Operators get an Acknowledge button on every unacknowledged alert.
- **Fault simulator, operators only:** a side panel beside the cards that draws the boat, its sensors and the link to shore. Each sensor has "Go silent" and "Freeze" switches; the link has one "Cut the link" button. Switches follow `active_faults` and are locked if it is `null`. While a fault runs, show the expected wait, then "Alert raised". "Stop all faults" appears when any is on.
- **Ages** come from the server and advance between messages with `performance.now()`, never the browser's clock.
- **No snapshot for 2 s:** grey out everything and show **"CONSOLE DISCONNECTED - values are not live"**. Reconnect every 2 s. Close code 4401 returns to the login page. Check again when a hidden tab becomes visible.

**nginx:** serve the page at `/`. Forward `/sensors`, `/alerts`, `/simulator`, `/auth`, `/health` and `/live` to `api:8000` with the path unchanged and `Host` set to `$http_host`. Add WebSocket upgrade headers for `/live`. Use `resolver 127.0.0.11` and a variable for the address, so nginx finds the API again after it is recreated.

---

## 10. Tasks

### Stage 1: Skeleton, GPS end to end

| Task | Do |
|---|---|
| 1.1 Repository structure | Show Ashwin the tree in section 3 and get a yes. Then create `.gitattributes` (`* text=auto eol=lf`), `.gitignore` (Python, Node, `.env`, `*.pdf`) and a README with name, tagline and purpose. Commit them with this file. |
| 1.2 Database | `docker-compose.yml` with `db`, a named volume, and healthcheck `pg_isready -h 127.0.0.1` |
| 1.3 Broker | Section 5 setup. Healthcheck `nc -z 127.0.0.1 1883` |
| 1.4 Simulator | GPS only, with the queue and sender from 4.2 |
| 1.5 API | Apply schema, receive GPS, store it, serve `/health` and `GET /sensors` with id, value and `age_seconds` (no login or states yet). Healthcheck with Python `urllib`, since the image has no `curl` |
| 1.6 Page | Fetches `/sensors` every second and shows the value and age. Create the lock file with npm inside the Node image, and build with `npm ci`. nginx healthcheck uses `wget` on `127.0.0.1`, not `localhost` |

Compose rules: `depends_on` with `condition: service_healthy`, `restart: unless-stopped`, every setting has a working default (`${NAME:-default}`), and no `.env` is needed.

**Done when**
- [ ] A clone in a separate folder starts with `docker compose up` and shows moving GPS at `http://localhost:3000`. Stop the main copy first, because the ports clash. Use `-p sounding-clone`, and remove only that project afterwards.
- [ ] With images already built and Wi-Fi off (Ashwin does this), `docker compose up` still works.

### Stage 2: Simulator

| Task | Do |
|---|---|
| 2.1 | Add battery and IMU |
| 2.2 | Add silent and frozen, with the command topic |
| 2.3 | Add link drop |
| 2.4 | Add the status topic |

Until Stage 5, send commands with `mosquitto_pub` inside the broker container, as user `api`.

**Done when**
- [ ] `mosquitto_sub` output shows each fault starting and stopping, and old readings arriving first after a link drop.
- [ ] Two runs give identical values for the first 60 `seq` of every sensor.

### Stage 3: Ingest and storage

| Task | Do |
|---|---|
| 3.1 | All checks from 6.1, and `samples/send_readings.sh` |
| 3.2 | Batched writes and duplicates |
| 3.3 | Database outage handling |
| 3.4 | Complete `/health` |

`send_readings.sh` sends one valid reading and one for each kind of rejection. Mount `samples/` into the broker, so this works on any system: `docker compose exec broker sh /samples/send_readings.sh`.

**Done when**
- [ ] 60 s of data adds 1,320 rows, give or take 22.
- [ ] Each bad sample raises `readings_rejected` by exactly 1 with the right reason. Sending the same valid reading twice stores one row.
- [ ] After `docker compose stop db` for 20 s and a start, there is no gap in stored `seq`.

### Stage 4: Rules and alerts

| Task | Do |
|---|---|
| 4.1 | States (7.2, 7.3) with tests |
| 4.2 | Three alert rules (7.4) with tests |
| 4.3 | `alerts.py`: open, resolve, save, link group. Add `GET /alerts`, without login for now |
| 4.4 | Restart recovery (7.5) with tests |

`test_rules.py` uses made-up times and never sleeps. It must cover:
- each rule fires at its limit, does not fire just below it, and resolves
- a battery steady for 20 readings raises nothing; an IMU steady for 20 does
- a late reading never gives `LIVE`, never clears a silent alert, and never adds to the repeat count
- an on-time reading 1.9 s old does not give `LIVE` for the IMU
- duplicates change nothing
- a sensor that never reports alerts after 10 s, not before
- silent and frozen together give state `SILENT` with both alerts active
- after a restart, a frozen battery is not `LIVE` and restored data is `SILENT`

**Done when**
- [ ] `docker compose exec api pytest tests/test_rules.py` passes.
- [ ] Each fault shows its alert opening and resolving in `GET /alerts`.
- [ ] Freeze the battery, wait for `FROZEN`, restart `api`: it never shows `LIVE`.

### Stage 5: Login and full API

| Task | Do |
|---|---|
| 5.1 | Login, logout, `/auth/me`, error format, and login required for `/sensors` and `/alerts`. The Stage 1 page stops working until 6.1. |
| 5.2 | Full `/sensors`, and history |
| 5.3 | Acknowledge |
| 5.4 | Faults, with confirmation from the simulator |
| 5.5 | `/live` |

`test_api.py` calls the running system and always stops the faults it starts. It must cover:
- no token, a changed token, an expired token and an `alg: none` token all get 401
- a viewer gets 403 on acknowledge and faults, even when sending `"role":"operator"` or a token with an added role
- first acknowledge gives 200 with the username, the second gives 409, and the row is in `acknowledgements`
- a resolved alert can be acknowledged
- bad input on every address gives the right status and the error format
- `/live` sends snapshots, closes with 4401 without login, refuses a foreign Origin and accepts a missing one

**Done when**
- [ ] `docker compose exec api pytest` passes.
- [ ] Ashwin has tried to break the roles with `curl` and failed. Give Ashwin the commands to try.

### Stage 6: Basic page

| Task | Do |
|---|---|
| 6.1 | Login, top bar, `useLive.ts`, disconnected screen |
| 6.2 | Sensor cards with history line |
| 6.3 | Alerts, grouped, with acknowledge |
| 6.4 | Fault buttons and banner |

**Done when**
- [ ] As operator: start each fault, watch the alert appear, acknowledge it, stop the fault.
- [ ] After a 30 s link drop, cards go `SILENT`, then `DELAYED`, then `LIVE`.
- [ ] As viewer: no operator controls appear.
- [ ] Within about 2 s of `docker compose stop api`, the disconnected screen shows. It recovers after a start, at the login page.
- [ ] The browser's Network tab shows only `localhost:3000`.

### Stage 7: Measure

| Task | Do |
|---|---|
| 7.1 | `scripts/measure.py`, and a `measure` service in Compose with `profiles: ["tools"]`, so `docker compose up` does not start it. It reuses the API image and mounts `scripts/` and `docs/results/`. |
| 7.2 | Run it, save raw output in `docs/results/`, fill in the README table |

Run it with `docker compose run --rm measure <mode>`:

| Mode | What it does | Time |
|---|---|---|
| `quick` | One run of each silent and frozen fault and one burst, to check the script. Not for the README. | About 1 minute |
| `faults` | 10 runs for each sensor and fault, and 10 bursts | About 10 minutes |
| `normal` | Waits until all sensors are LIVE and no alert is open, then counts new alerts by type for 10 minutes | About 10 minutes, required by the brief |

- Do silent runs, then frozen runs, then bursts. Within silent and frozen, test the three sensors **at the same time**, since they do not affect each other. Never run two modes together.
- Before each start, wait a random 0 to 1 s. After each stop, wait for the alert to resolve, then 2 s more.
- Time from sending the fault command until the new alert arrives on `/live`.
- Missed means no alert within: silent 8 s (IMU 2 s); frozen GPS 20 s, battery 60 s, IMU 4 s; burst 5 s after reconnecting.
- Each burst uses a 10 s link drop. Report the time from the start and from reconnecting.
- Expected: silent 2 to 3 s (IMU 0.5 s); frozen GPS 8 to 9 s, IMU 1 s, battery up to 29 s, or less if it was already steady. If results differ clearly, find out why before changing anything.
- Also record for the later scaling answers: bytes per stored row including indexes, seconds to flush a 10 s backlog, and alerts per link drop.

README table, with these exact columns. Put median and maximum **per sensor** in the cells, and name the computer.

| FAULT | SECONDS UNTIL ALERT | MISSED | FALSE ALERTS IN 10 MIN |
|---|---|---|---|
| Sensor silent | | | |
| Value frozen | | | |
| Burst of old readings | | | |

Zero false alerts in 10 minutes does not prove zero forever. Say so.

**Done when**
- [ ] Raw files are saved, and every README number can be found in them.

### Stage 8: Finish

| Task | Do |
|---|---|
| 8.1 | `samples/api_requests.sh`: good and bad calls to every address, with `curl` |
| 8.2 | Restart `api`, `db` and `broker` one at a time. No old data shows as LIVE, and all recover on their own |
| 8.3 | `docs/DESIGN.md`: sections 4 to 8 as built, with reasons, measured results and known limits |
| 8.4 | `docs/AI_USAGE.md`: what AI wrote, how it was checked, any copied code |
| 8.5 | Final README |

**README, about one page:**
1. Name, tagline, purpose in three sentences
2. `docker compose up`, addresses, both logins; the first build needs internet, and code changes need `--build`
3. Example: log in, then `GET /sensors`, with its real response
4. How it works: the diagram, and which timestamp each part of the screen uses
5. Results table and computer name
6. One decision and its cost: MQTT is close to real boat telemetry, but adds a service, broker accounts and duplicate handling
7. What still fails, and what comes next: known limits from 7.6, no HTTPS, published demo passwords, a copied token works until it expires, readings are lost while the API is down, old readings are never deleted (about 1.9 million rows a day)
8. Links to `docs/`

**Done when**
- [ ] The Stage 1 fresh-clone and Wi-Fi-off checks pass again.
- [ ] All tests pass.
- [ ] Ashwin has read every file and can explain it.
