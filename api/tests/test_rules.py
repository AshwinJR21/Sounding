"""Tests for the states and rules. Times are made up and nothing sleeps, so no services are needed."""

from datetime import datetime, timedelta, timezone

from app.rules import Boat, Reading

START = datetime(2026, 12, 25, 10, 0, 0, tzinfo=timezone.utc)

GPS = {"lat": 9.96, "lon": 76.15}
BATTERY = {"voltage": 12.54, "percent": 90.0}
IMU = {"ax": 0.0, "ay": 0.0, "az": 9.81, "gx": 0.0, "gy": 0.0, "gz": 0.0}
VALUES = {"gps": GPS, "battery": BATTERY, "imu": IMU}


def wall(t):
    """The wall clock at monotonic time t."""
    return START + timedelta(seconds=t)


def send(boat, name, t, value=None, age=0.0, seq=0):
    """A reading that arrives at time t and was recorded `age` seconds before that."""
    reading = Reading(name, seq, wall(t - age), wall(t), dict(value or VALUES[name]))
    boat.accept(reading, t)
    return reading


def state(boat, name, t):
    return boat.state(name, t, wall(t))[0]


def count(boat, name):
    return boat.sensors[name].repeat_count


# States

def test_no_data_before_any_reading():
    assert state(Boat(started=0), "gps", 100) == "NO_DATA"


def test_live_after_an_on_time_reading():
    boat = Boat(started=0)
    send(boat, "gps", 1)
    assert state(boat, "gps", 1) == "LIVE"


def test_silent_just_after_the_limit_and_not_before():
    for name, limit in (("gps", 3), ("battery", 3), ("imu", 0.5)):
        boat = Boat(started=0)
        send(boat, name, 10)
        assert state(boat, name, 10 + limit - 0.01) != "SILENT"
        assert state(boat, name, 10 + limit + 0.01) == "SILENT"


def test_delayed_when_the_reading_is_older_than_the_live_limit():
    boat = Boat(started=0)
    send(boat, "gps", 10, age=1.9)  # on time, and 1.9 s old when it arrives
    assert state(boat, "gps", 11.5) == "LIVE"  # age 3.4 s
    assert state(boat, "gps", 11.7) == "DELAYED"  # age 3.6 s


def test_on_time_imu_reading_1_9_s_old_is_not_live():
    boat = Boat(started=0)
    reading = send(boat, "imu", 10, age=1.9)
    assert not reading.is_late
    assert state(boat, "imu", 10) == "DELAYED"


def test_late_reading_is_never_live_and_never_counts():
    for name in VALUES:
        boat = Boat(started=0)
        send(boat, name, 10)
        reading = send(boat, name, 13, age=2.1)
        assert reading.is_late
        assert state(boat, name, 13) == "DELAYED"
        assert count(boat, name) == 1


def test_duplicates_change_nothing():
    boat = Boat(started=0)
    first = send(boat, "gps", 10)
    boat.accept(Reading("gps", 0, first.recorded_at, wall(10.5), dict(GPS)), 10.5)
    assert count(boat, "gps") == 1
    assert boat.sensors["gps"].last_received == 10
    assert boat.sensors["gps"].latest is first


def test_out_of_order_reading_is_ignored():
    boat = Boat(started=0)
    newest = send(boat, "gps", 10)
    send(boat, "gps", 10.5, value={"lat": 1.0, "lon": 1.0}, age=1.5)
    assert boat.sensors["gps"].latest is newest


def test_frozen_at_the_limit_and_not_before():
    for name, limit in (("gps", 10), ("battery", 30), ("imu", 20)):
        boat = Boat(started=0)
        for i in range(limit - 1):
            send(boat, name, i * 0.05)
        assert state(boat, name, (limit - 2) * 0.05) == "LIVE"
        send(boat, name, limit * 0.05)
        assert state(boat, name, limit * 0.05) == "FROZEN"


def test_a_changed_value_ends_frozen():
    boat = Boat(started=0)
    for t in range(10):
        send(boat, "gps", t)
    send(boat, "gps", 10, value={"lat": 9.97, "lon": 76.15})
    assert state(boat, "gps", 10) == "LIVE"
    assert count(boat, "gps") == 1
