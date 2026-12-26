"""Tests for the states and rules. Times are made up and nothing sleeps, so no services are needed."""

from datetime import datetime, timedelta, timezone

from app.alerts import Alerts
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


# Rules

def feed_all(boat, t):
    for name in VALUES:
        send(boat, name, t, value={**VALUES[name], **{next(iter(VALUES[name])): t}})


def test_silent_rule_fires_after_the_limit_and_resolves():
    for name, limit in (("gps", 3), ("battery", 3), ("imu", 0.5)):
        boat = Boat(started=0)
        send(boat, name, 100)
        assert (name, "silent") not in boat.active_faults(100 + limit - 0.01)
        assert (name, "silent") in boat.active_faults(100 + limit + 0.01)
        send(boat, name, 110)
        assert (name, "silent") not in boat.active_faults(110)


def test_a_sensor_that_never_reports_alerts_after_10_s_and_not_before():
    boat = Boat(started=50)
    assert boat.active_faults(59.99) == set()
    assert boat.active_faults(60) == {("gps", "silent"), ("battery", "silent"), ("imu", "silent")}


def test_frozen_rule_fires_at_the_limit_and_resolves():
    for name, limit in (("gps", 10), ("battery", 30), ("imu", 20)):
        boat = Boat(started=0)
        for i in range(limit - 1):
            send(boat, name, i * 0.05)
        assert (name, "frozen") not in boat.active_faults((limit - 2) * 0.05)
        send(boat, name, limit * 0.05)
        assert (name, "frozen") in boat.active_faults(limit * 0.05)
        send(boat, name, limit * 0.05 + 0.05, value={next(iter(VALUES[name])): 1.0})
        assert (name, "frozen") not in boat.active_faults(limit * 0.05 + 0.05)


def test_20_steady_readings_are_normal_for_the_battery_and_a_fault_for_the_imu():
    boat = Boat(started=0)
    for i in range(20):
        send(boat, "battery", i)
        send(boat, "imu", i)
    frozen = {fault for fault in boat.active_faults(19) if fault[1] == "frozen"}
    assert frozen == {("imu", "frozen")}


def test_burst_rule_fires_on_a_late_reading_and_ends_after_5_quiet_seconds():
    boat = Boat(started=0)
    send(boat, "gps", 100, age=1.99)
    assert ("link", "burst") not in boat.active_faults(100)
    send(boat, "gps", 101, age=2.01)
    assert ("link", "burst") in boat.active_faults(101)
    assert ("link", "burst") in boat.active_faults(105.99)
    assert ("link", "burst") not in boat.active_faults(106.01)


def test_late_readings_never_clear_a_silent_alert():
    boat = Boat(started=0)
    feed_all(boat, 20)
    for t in (30, 30.1, 30.2):
        send(boat, "gps", t, age=5)
        assert ("gps", "silent") in boat.active_faults(t)


def test_silent_and_frozen_together():
    boat = Boat(started=0)
    for t in range(10):
        send(boat, "gps", t)
    assert state(boat, "gps", 20) == "SILENT"
    assert {("gps", "silent"), ("gps", "frozen")} <= boat.active_faults(20)


# Alerts

def open_keys(alerts):
    return sorted((a.sensor_id, a.type) for a in alerts.open_alerts())


def test_alerts_open_and_resolve_with_the_faults():
    alerts = Alerts()
    alerts.update({("gps", "silent")}, wall(1))
    alerts.update({("gps", "silent")}, wall(2))
    assert open_keys(alerts) == [("gps", "silent")]
    assert len(alerts.items) == 1  # still the same alert, not a second one
    alerts.update(set(), wall(3))
    assert open_keys(alerts) == []
    assert alerts.items[1].resolved_at == wall(3)
    alerts.update({("gps", "silent")}, wall(4))
    assert [a.id for a in alerts.newest_first()] == [2, 1]


def test_silent_on_every_sensor_is_grouped_under_link_and_stays_grouped():
    alerts = Alerts()
    alerts.update({("gps", "silent"), ("imu", "silent")}, wall(1))
    assert not any(a.is_link for a in alerts.open_alerts())
    everything = {("gps", "silent"), ("imu", "silent"), ("battery", "silent")}
    alerts.update(everything, wall(2))
    assert all(a.is_link for a in alerts.open_alerts())
    alerts.update({("gps", "silent")}, wall(3))
    assert all(a.is_link for a in alerts.items.values())


def test_burst_alerts_are_always_link_alerts():
    alerts = Alerts()
    alerts.update({("link", "burst")}, wall(1))
    assert alerts.items[1].is_link


def test_only_the_newest_alerts_and_the_open_ones_are_kept():
    alerts = Alerts()
    alerts.update({("battery", "frozen")}, wall(0))  # stays open throughout
    for i in range(250):
        alerts.update({("battery", "frozen"), ("gps", "silent")}, wall(i))
        alerts.update({("battery", "frozen")}, wall(i))
    assert len(alerts.items) == 201
    assert 1 in alerts.items


# After an API restart

def stored(name, t):
    return Reading(name, 5, wall(t), wall(t), dict(VALUES[name]))


def test_restored_data_is_silent_never_live():
    boat = Boat(started=1000)
    boat.restore("gps", stored("gps", 999.9), [dict(GPS)], set())
    assert state(boat, "gps", 1000) == "SILENT"


def test_a_frozen_battery_is_still_not_live_after_a_restart():
    boat = Boat(started=1000)
    boat.restore("battery", stored("battery", 999), [dict(BATTERY)] * 30, {"frozen"})
    assert state(boat, "battery", 1000) == "SILENT"
    assert ("battery", "frozen") in boat.active_faults(1000)
    send(boat, "battery", 1001)
    assert state(boat, "battery", 1001) == "FROZEN"


def test_an_open_frozen_alert_keeps_the_count_at_the_limit():
    boat = Boat(started=1000)
    boat.restore("gps", stored("gps", 999), [dict(GPS)], {"frozen"})
    assert count(boat, "gps") == 10


def test_the_count_is_rebuilt_from_the_newest_identical_values():
    boat = Boat(started=1000)
    other = {"lat": 1.0, "lon": 1.0}
    boat.restore("gps", stored("gps", 999), [GPS, GPS, GPS, other, GPS], set())
    assert count(boat, "gps") == 3


def test_an_open_silent_alert_stays_open_until_an_on_time_reading():
    boat = Boat(started=1000)
    boat.restore("gps", stored("gps", 900), [dict(GPS)], {"silent"})
    assert ("gps", "silent") in boat.active_faults(1000.1)  # well inside the 10 s grace
    send(boat, "gps", 1001, age=5)  # late, so it does not count
    assert ("gps", "silent") in boat.active_faults(1001)
    send(boat, "gps", 1002)
    assert ("gps", "silent") not in boat.active_faults(1002)
