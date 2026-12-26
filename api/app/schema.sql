-- Run at every API start, so every statement must be safe to repeat.

CREATE TABLE IF NOT EXISTS sensors (
    id      TEXT PRIMARY KEY,
    rate_hz REAL NOT NULL
);

INSERT INTO sensors (id, rate_hz) VALUES ('gps', 1), ('battery', 1), ('imu', 20)
ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS users (
    username      TEXT PRIMARY KEY,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('viewer', 'operator'))
);

CREATE TABLE IF NOT EXISTS readings (
    id          BIGSERIAL PRIMARY KEY,
    sensor_id   TEXT NOT NULL REFERENCES sensors (id),
    seq         BIGINT NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL, -- when the sensor recorded it
    received_at TIMESTAMPTZ NOT NULL, -- when our system received it
    value       JSONB NOT NULL,
    is_late     BOOLEAN NOT NULL,
    UNIQUE (sensor_id, recorded_at)   -- also serves as the index
);

CREATE TABLE IF NOT EXISTS alerts (
    id          BIGINT PRIMARY KEY,
    sensor_id   TEXT NOT NULL,
    type        TEXT NOT NULL,
    reason      TEXT NOT NULL,
    is_link     BOOLEAN NOT NULL,
    opened_at   TIMESTAMPTZ NOT NULL,
    resolved_at TIMESTAMPTZ
);

-- The log of who acknowledged what.
CREATE TABLE IF NOT EXISTS acknowledgements (
    alert_id        BIGINT PRIMARY KEY REFERENCES alerts (id),
    username        TEXT NOT NULL REFERENCES users (username),
    acknowledged_at TIMESTAMPTZ NOT NULL
);
