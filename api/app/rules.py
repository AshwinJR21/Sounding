"""Sensor states and fault rules. Plain Python with no I/O: the current time is passed in.

Two clocks are used. `now` is monotonic seconds, for measuring how long it has been since
something arrived. `now_utc` is the wall clock, for the age of a reading.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from itertools import takewhile

from app import config


def iso(moment):
    """A time as text, such as 2026-12-25T10:00:00.500Z."""
    return moment.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def duration(seconds):
    return f"{seconds:.0f} s" if seconds >= 1 else f"{seconds:.1f} s"


@dataclass
class Reading:
    sensor_id: str
    seq: int
    recorded_at: datetime  # when the sensor recorded it
    received_at: datetime  # when our system received it
    value: dict
    is_late: bool = False


@dataclass
class Sensor:
    """What we remember about one sensor."""
    latest: Reading | None = None  # the reading with the newest recorded_at
    last_on_time_value: dict | None = None
    repeat_count: int = 0  # how many on-time readings in a row had that value
    last_received: float | None = None  # monotonic
    last_on_time: float | None = None  # monotonic
    silent_carried: bool = False  # a silent alert was still open when the API restarted


class Boat:
    def __init__(self, started):
        self.started = started  # monotonic
        self.sensors = {name: Sensor() for name in config.SENSORS}
        self.last_late = None  # monotonic; when the link last delivered a late reading

    def restore(self, name, latest, on_time_values, open_types):
        """Sets up one sensor after an API restart.

        on_time_values are the newest stored ones, newest first. open_types are the types of the
        alerts still open for this sensor. Nothing counts as received until a new reading arrives.
        """
        sensor = self.sensors[name]
        sensor.latest = latest
        if on_time_values:
            newest = on_time_values[0]
            sensor.last_on_time_value = newest
            sensor.repeat_count = len(list(takewhile(lambda value: value == newest, on_time_values)))
        if "frozen" in open_types:
            sensor.repeat_count = max(sensor.repeat_count, config.SENSORS[name].frozen_after)
        sensor.silent_carried = "silent" in open_types

    def accept(self, reading, now):
        """Takes in a checked reading, and marks it late or on time."""
        reading.is_late = reading.received_at - reading.recorded_at > timedelta(seconds=config.LATE_AFTER)
        if reading.is_late:
            self.last_late = now
        sensor = self.sensors[reading.sensor_id]
        if sensor.latest and reading.recorded_at <= sensor.latest.recorded_at:
            return  # a duplicate, or out of order
        sensor.latest = reading
        sensor.last_received = now
        # Late readings never change the repeat count or clear silence.
        if not reading.is_late:
            sensor.last_on_time = now
            same = reading.value == sensor.last_on_time_value
            sensor.repeat_count = sensor.repeat_count + 1 if same else 1
            sensor.last_on_time_value = reading.value

    def state(self, name, now, now_utc):
        """Returns (state, reason). Worked out every time, never stored."""
        sensor, limits = self.sensors[name], config.SENSORS[name]
        if sensor.latest is None:
            return "NO_DATA", "No reading received yet"
        if sensor.last_received is None:
            return "SILENT", "No data since the API started"
        quiet = now - sensor.last_received
        if quiet > limits.silent_after:
            return "SILENT", f"No data for {duration(quiet)}"
        age = (now_utc - sensor.latest.recorded_at).total_seconds()
        # A late reading is old data even when its age is under the limit, so it is never LIVE.
        if sensor.latest.is_late or age > limits.live_max_age:
            return "DELAYED", f"Newest reading is {duration(age)} old"
        if sensor.repeat_count >= limits.frozen_after:
            return "FROZEN", f"Same value {sensor.repeat_count} times in a row"
        return "LIVE", "Updating normally"

    def active_faults(self, now):
        """The set of (sensor_id, alert type) that are wrong right now."""
        faults = set()
        for name, sensor in self.sensors.items():
            limits = config.SENSORS[name]
            if sensor.last_on_time is None:
                # Nothing on time since the start. An alert open before a restart stays open.
                silent = sensor.silent_carried or now - self.started >= config.STARTUP_GRACE
            else:
                silent = now - sensor.last_on_time > limits.silent_after
            if silent:
                faults.add((name, "silent"))
            # Stays through silence: the count only changes when a new on-time value arrives.
            if sensor.repeat_count >= limits.frozen_after:
                faults.add((name, "frozen"))
        if self.last_late is not None and now - self.last_late < config.BURST_ENDS_AFTER:
            faults.add(("link", "burst"))
        return faults

    def snapshot(self, now, now_utc):
        """Every sensor, in the shape GET /sensors and /live send."""
        sensors = []
        for name, sensor in self.sensors.items():
            state, reason = self.state(name, now, now_utc)
            latest = sensor.latest
            age = max(0, (now_utc - latest.recorded_at).total_seconds()) if latest else None
            sensors.append({
                "id": name,
                "value": latest.value if latest else None,
                "recorded_at": iso(latest.recorded_at) if latest else None,
                "received_at": iso(latest.received_at) if latest else None,
                "age_seconds": round(age, 1) if latest else None,
                "state": state,
                "reason": reason,
                "same_value_count": sensor.repeat_count,
                "same_value_limit": config.SENSORS[name].frozen_after,
            })
        return sensors
