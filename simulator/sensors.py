"""Makes the sensor values. Each function takes the tick number and the sensor's own random generator."""

import math

METRES_PER_DEGREE = 111320


def gps(n, rng):
    """Starts off Kochi and moves north-east at 1.5 m/s."""
    step = 1.5 * math.cos(math.radians(45))  # metres north (and east) each second
    lat = 9.96 + step * n / METRES_PER_DEGREE + rng.gauss(0, 0.000001)
    lon = 76.15 + step * n / (METRES_PER_DEGREE * math.cos(math.radians(9.96))) + rng.gauss(0, 0.000001)
    return {"lat": round(lat, 6), "lon": round(lon, 6)}


def battery(n, rng):
    """Drains slowly from 90 %. Voltage is reported in 10 mV steps."""
    percent = max(0, 90 - 0.002 * n)
    voltage = 12 + 0.6 * percent / 100 + rng.gauss(0, 0.005)
    return {"voltage": round(voltage, 2), "percent": round(percent, 1)}


def imu(n, rng):
    """A boat at rest: gravity on az, and a little noise on all six channels."""
    means = {"ax": 0, "ay": 0, "az": 9.81, "gx": 0, "gy": 0, "gz": 0}
    return {name: round(rng.gauss(mean, 0.02 if name.startswith("a") else 0.01), 4)
            for name, mean in means.items()}


# sensor id -> (readings per second, value function)
SENSORS = {
    "gps": (1, gps),
    "battery": (1, battery),
    "imu": (20, imu),
}
