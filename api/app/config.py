"""Every limit and setting. Each can be changed by an environment variable of the same name."""

import os


def env(name, default):
    """The variable converted to the default's type, or the default if it is unset or empty."""
    return type(default)(os.environ.get(name) or default)


MQTT_HOST = env("MQTT_HOST", "broker")
MQTT_API_PASSWORD = env("MQTT_API_PASSWORD", "api-secret")
# The database is configured by the standard PGHOST, PGUSER, PGPASSWORD and PGDATABASE,
# which asyncpg reads by itself.

MAX_FUTURE = env("MAX_FUTURE", 1.0)  # seconds a recorded_at may be ahead of our clock
WRITE_EVERY = env("WRITE_EVERY", 0.2)  # seconds between database writes
BATCH_SIZE = env("BATCH_SIZE", 1000)  # most readings in one write
WAITING_LIMIT = env("WAITING_LIMIT", 13200)  # most readings kept while the database is down
SIMULATOR_TIMEOUT = env("SIMULATOR_TIMEOUT", 3.0)  # seconds without a status before it is "down"
