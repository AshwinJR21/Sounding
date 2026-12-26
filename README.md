# Sounding

Check before you trust.

A live dashboard for one unmanned boat. It tells a healthy sensor from one that has gone quiet, frozen or
fallen behind. It runs on one machine with no internet.

## Run it

```
docker compose up
```

Open <http://localhost:3000>. The API is also on <http://localhost:8000>.

| Username | Password | Can |
|---|---|---|
| `operator` | `Operator@Boat27` | See everything, acknowledge alerts, start and stop simulator faults |
| `viewer` | `Viewer@Boat27` | See everything |

The first build needs the internet. After that it runs without. After a code change, use
`docker compose up --build`.

Tests: `docker compose exec api pytest`. Sample requests: `sh samples/api_requests.sh` (Git Bash on Windows)
and `docker compose exec broker sh //samples/send_readings.sh`.

## Example

```
curl -c cookies.txt -H "Content-Type: application/json" \
     -d '{"username":"viewer","password":"Viewer@Boat27"}' http://localhost:3000/auth/login
curl -b cookies.txt http://localhost:3000/sensors
```

```json
{"server_time": "2026-12-26T12:23:46.195Z", "sensors": [
 {"id": "gps", "value": {"lat": 9.987909, "lon": 76.178334},
  "recorded_at": "2026-12-26T12:23:46.028Z", "received_at": "2026-12-26T12:23:46.041Z", "age_seconds": 0.2,
  "state": "LIVE", "reason": "Updating normally", "same_value_count": 1, "same_value_limit": 10},
 {"id": "battery", "value": {"voltage": 12.5, "percent": 84.1},
  "recorded_at": "2026-12-26T12:23:46.028Z", "received_at": "2026-12-26T12:23:46.048Z", "age_seconds": 0.2,
  "state": "LIVE", "reason": "Updating normally", "same_value_count": 1, "same_value_limit": 30},
 {"id": "imu", "value": {"ax": -0.0191, "ay": 0.0276, "az": 9.8277, "gx": 0.0071, "gy": -0.016, "gz": 0.0117},
  "recorded_at": "2026-12-26T12:23:46.178Z", "received_at": "2026-12-26T12:23:46.180Z", "age_seconds": 0.0,
  "state": "LIVE", "reason": "Updating normally", "same_value_count": 1, "same_value_limit": 20}]}
```

## How it works

```
sim --readings--> broker --readings--> api --SQL--> db
sim <--commands-- broker <--commands-- api
sim ---status---> broker ---status---> api
browser <--HTTP and WebSocket--> web (nginx) <--> api
```

The simulator plays the boat and its faults. The API checks each reading, applies the rules, stores it and
sends the page a fresh picture five times a second.

| Part of the screen | Time it uses |
|---|---|
| Latest value | Newest `recorded_at` (when the sensor recorded it) |
| Age | Server time now minus `recorded_at`, never the browser's clock |
| History line | `recorded_at`; points that arrived late are orange |
| Silent | Time since the last on-time reading arrived |
| Late or on time | `received_at` minus `recorded_at` (late is over 2 s) |

## Measured results

Seconds from sending the fault command until the alert arrived, 10 runs each, as median / maximum.

| FAULT | SECONDS UNTIL ALERT | MISSED | FALSE ALERTS IN 10 MIN |
|---|---|---|---|
| Sensor silent | GPS 2.70 / 3.19, battery 2.62 / 2.95, IMU 0.69 / 0.87 | 0 of 30 | 0 |
| Value frozen | GPS 8.62 / 9.22, battery 28.28 / 29.05, IMU 1.05 / 1.24 | 0 of 30 | 0 |
| Burst of old readings | 10.19 / 10.35 from the start of a 10 s link drop; 0.19 / 0.34 from reconnecting | 0 of 10 | 0 |

Computer: AMD Ryzen 5 4600H laptop (12 threads, 4.8 GiB of memory available to Docker), Windows 11, Docker
Desktop. Raw files are in [docs/results/](docs/results/). No false alerts in one 10 minute run does not mean
there will never be one.

## One decision and its cost

Readings travel over MQTT, which is close to how real boats send telemetry. The cost is another service, two
broker accounts with access rules, and duplicate handling, because a reading can be delivered twice.

## What still fails

- A moored boat with a coarse GPS could raise a false frozen alert.
- One stuck IMU axis is missed while the others move.
- A sensor that is always 1 to 2 s behind can show DELAYED without an alert.
- A link drop under 2 s raises no burst alert, but over 0.5 s it raises an IMU silent alert.
- After 12.5 hours the simulated battery reaches 0 % and can raise a false frozen alert.
- Readings sent while the API is down are lost. So is anything unwritten if it stops while the database is down.
- Clocks are assumed to agree. Here all containers share one; a real boat needs clock synchronisation.
- No HTTPS, the demo passwords are published, and a copied token works until it expires.
- Old readings are never deleted: about 1.9 million rows a day.

Next: clock synchronisation, HTTPS with real passwords, and deleting or summarising old readings.

## More

[Design notes](docs/DESIGN.md) and [how AI was used](docs/AI_USAGE.md).
