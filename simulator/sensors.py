"""Makes the sensor values. Each function takes the tick number and the sensor's own random generator."""

import math

METRES_PER_DEGREE = 111320


def gps(n, rng):
    """Starts off Kochi and moves north-east at 1.5 m/s."""
    step = 1.5 * math.cos(math.radians(45))  # metres north (and east) each second
    lat = 9.96 + step * n / METRES_PER_DEGREE + rng.gauss(0, 0.000001)
    lon = 76.15 + step * n / (METRES_PER_DEGREE * math.cos(math.radians(9.96))) + rng.gauss(0, 0.000001)
    return {"lat": round(lat, 6), "lon": round(lon, 6)}


# sensor id -> (readings per second, value function)
SENSORS = {
    "gps": (1, gps),
}
