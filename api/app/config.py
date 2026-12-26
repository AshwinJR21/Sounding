"""Every limit and setting. Each can be changed by an environment variable of the same name."""

import os
import secrets
from dataclasses import dataclass


def env(name, default):
    """The variable converted to the default's type, or the default if it is unset or empty."""
    return type(default)(os.environ.get(name) or default)


MQTT_HOST = env("MQTT_HOST", "broker")
MQTT_API_PASSWORD = env("MQTT_API_PASSWORD", "api-secret")
OPERATOR_PASSWORD = env("OPERATOR_PASSWORD", "Operator@Boat27")
VIEWER_PASSWORD = env("VIEWER_PASSWORD", "Viewer@Boat27")
# Without a fixed secret, a restart of the API logs everyone out.
JWT_SECRET = env("JWT_SECRET", "") or secrets.token_hex(32)
TOKEN_HOURS = env("TOKEN_HOURS", 8)
# The database is configured by the standard PGHOST, PGUSER, PGPASSWORD and PGDATABASE,
# which asyncpg reads by itself.

MAX_FUTURE = env("MAX_FUTURE", 1.0)  # seconds a recorded_at may be ahead of our clock
WRITE_EVERY = env("WRITE_EVERY", 0.2)  # seconds between database writes
BATCH_SIZE = env("BATCH_SIZE", 1000)  # most readings in one write
WAITING_LIMIT = env("WAITING_LIMIT", 13200)  # most readings kept while the database is down
SIMULATOR_TIMEOUT = env("SIMULATOR_TIMEOUT", 3.0)  # seconds without a status before it is "down"
CONFIRM_TIMEOUT = env("CONFIRM_TIMEOUT", 2.0)  # seconds to wait for the simulator to confirm a command
LIVE_EVERY = env("LIVE_EVERY", 0.2)  # seconds between snapshots on /live
SEND_TIMEOUT = env("SEND_TIMEOUT", 2.0)  # a /live client this slow is disconnected


@dataclass(frozen=True)
class Limits:
    silent_after: float  # seconds with nothing received
    live_max_age: float  # oldest a reading may be and still count as LIVE, in seconds
    frozen_after: int  # identical on-time readings in a row


def limits(sensor, silent_after, live_max_age, frozen_after):
    """One sensor's limits, for example GPS_SILENT_AFTER."""
    prefix = sensor.upper()
    return Limits(env(f"{prefix}_SILENT_AFTER", silent_after),
                  env(f"{prefix}_LIVE_MAX_AGE", live_max_age),
                  env(f"{prefix}_FROZEN_AFTER", frozen_after))


SENSORS = {
    # Silent after three missing readings at 1 Hz and ten at 20 Hz, so one lost reading does not alert.
    # The LIVE age is a little over that, so a stopped sensor shows SILENT rather than DELAYED.
    # GPS moves 13.5 m over 10 readings, so 10 identical ones mean a fault.
    "gps": limits("gps", 3.0, 3.5, 10),
    # A healthy battery repeats itself: it changes slowly and reports 10 mV steps.
    # In 3,000 simulated 10-minute runs the longest identical run never passed 25.
    "battery": limits("battery", 3.0, 3.5, 30),
    # Six channels that always jitter, so 20 repeats (1 s) mean a fault.
    "imu": limits("imu", 0.5, 1.0, 20),
}

LATE_AFTER = env("LATE_AFTER", 2.0)  # seconds from recorded to received; two 1 Hz periods
BURST_ENDS_AFTER = env("BURST_ENDS_AFTER", 5.0)  # quiet seconds, so the alert does not flicker in a flush
STARTUP_GRACE = env("STARTUP_GRACE", 10.0)  # time to connect before a missing sensor alerts
RULE_CHECK_EVERY = env("RULE_CHECK_EVERY", 0.1)  # seconds; adds at most this much delay to an alert
KEPT_ALERTS = env("KEPT_ALERTS", 200)  # newest alerts kept in memory, besides all the open ones
