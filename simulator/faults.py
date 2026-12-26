"""Which faults are switched on."""

from sensors import SENSORS


class Faults:
    def __init__(self):
        self.active = set()  # of (sensor id, fault name); the sensor id is None for link_drop

    def apply(self, command):
        """Starting an active fault or stopping an inactive one changes nothing."""
        sensor, fault, action = command["sensor"], command["fault"], command["action"]
        if fault == "link_drop":
            valid = sensor is None
        else:
            valid = fault in ("silent", "frozen") and sensor in SENSORS
        if not valid or action not in ("start", "stop"):
            raise ValueError(f"unknown command: {command}")
        if action == "start":
            self.active.add((sensor, fault))
        else:
            self.active.discard((sensor, fault))

    def is_on(self, fault, sensor=None):
        return (sensor, fault) in self.active
