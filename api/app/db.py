"""All SQL."""

import asyncio
import json
import logging
from collections import deque
from pathlib import Path

import asyncpg

from app import config
from app.rules import Reading

log = logging.getLogger("db")

SCHEMA = Path(__file__).with_name("schema.sql")

INSERT_READING = """
    INSERT INTO readings (sensor_id, seq, recorded_at, received_at, value, is_late)
    VALUES ($1, $2, $3, $4, $5, $6)
    ON CONFLICT DO NOTHING
"""  # a duplicate is skipped, so writing the same reading twice is harmless


def is_outage(error):
    """True if the database could not be reached, False if it refused what we sent."""
    if isinstance(error, ValueError):  # asyncpg could not even encode a value
        return False
    return isinstance(error, (OSError, TimeoutError, asyncpg.InterfaceError, asyncpg.PostgresConnectionError,
                              asyncpg.TooManyConnectionsError, asyncpg.exceptions.OperatorInterventionError))


class Database:
    def __init__(self, pool):
        self.pool = pool

    @classmethod
    async def connect(cls):
        return cls(await asyncpg.create_pool(min_size=0, max_size=5, timeout=5, command_timeout=5))

    async def close(self):
        await self.pool.close()

    async def apply_schema(self):
        await self.pool.execute(SCHEMA.read_text())

    async def is_up(self):
        try:
            await asyncio.wait_for(self.pool.fetchval("SELECT 1"), timeout=1)
            return True
        except Exception:  # any failure at all means "down"
            return False

    async def save_user(self, username, password_hash, role):
        await self.pool.execute(
            "INSERT INTO users (username, password_hash, role) VALUES ($1, $2, $3) "
            "ON CONFLICT (username) DO UPDATE SET password_hash = $2, role = $3",
            username, password_hash, role)

    async def latest_reading(self, sensor_id):
        row = await self.pool.fetchrow(
            "SELECT sensor_id, seq, recorded_at, received_at, value, is_late FROM readings "
            "WHERE sensor_id = $1 ORDER BY recorded_at DESC LIMIT 1", sensor_id)
        return Reading(**{**row, "value": json.loads(row["value"])}) if row else None

    async def recent_on_time_values(self, sensor_id, limit):
        """Newest first."""
        rows = await self.pool.fetch(
            "SELECT value FROM readings WHERE sensor_id = $1 AND NOT is_late "
            "ORDER BY recorded_at DESC LIMIT $2", sensor_id, limit)
        return [json.loads(row["value"]) for row in rows]

    async def load_alerts(self, newest):
        """Every open alert, and the newest ones, with who acknowledged each."""
        return await self.pool.fetch(
            """
            SELECT a.id, a.sensor_id, a.type, a.reason, a.is_link, a.opened_at, a.resolved_at,
                   k.username AS acknowledged_by, k.acknowledged_at
            FROM alerts a LEFT JOIN acknowledgements k ON k.alert_id = a.id
            WHERE a.resolved_at IS NULL OR a.id IN (SELECT id FROM alerts ORDER BY id DESC LIMIT $1)
            """, newest)

    async def history(self, sensor_id, since):
        """Oldest first by the time the sensor recorded them."""
        rows = await self.pool.fetch(
            "SELECT recorded_at, value, is_late FROM readings "
            "WHERE sensor_id = $1 AND recorded_at >= $2 ORDER BY recorded_at", sensor_id, since)
        return [(row["recorded_at"], json.loads(row["value"]), row["is_late"]) for row in rows]

    async def insert_acknowledgement(self, alert_id, username, at):
        """Stores it unless the alert has one already. Returns (who, when, is_new) as stored."""
        inserted = await self.pool.fetchval(
            "INSERT INTO acknowledgements (alert_id, username, acknowledged_at) VALUES ($1, $2, $3) "
            "ON CONFLICT (alert_id) DO NOTHING RETURNING alert_id", alert_id, username, at)
        if inserted is not None:
            return username, at, True
        row = await self.pool.fetchrow(
            "SELECT username, acknowledged_at FROM acknowledgements WHERE alert_id = $1", alert_id)
        return row["username"], row["acknowledged_at"], False

    async def next_alert_id(self):
        return await self.pool.fetchval("SELECT COALESCE(MAX(id), 0) + 1 FROM alerts")

    async def save_alert(self, alert):
        # Only is_link and resolved_at ever change, and each only one way,
        # so a slow older write cannot undo a newer one.
        await self.pool.execute(
            """
            INSERT INTO alerts (id, sensor_id, type, reason, is_link, opened_at, resolved_at)
            VALUES ($1, $2, $3, $4, $5, $6, $7)
            ON CONFLICT (id) DO UPDATE SET
                is_link = alerts.is_link OR EXCLUDED.is_link,
                resolved_at = COALESCE(alerts.resolved_at, EXCLUDED.resolved_at)
            """,
            alert.id, alert.sensor_id, alert.type, alert.reason, alert.is_link, alert.opened_at, alert.resolved_at)

    async def insert_readings(self, rows):
        """Each row is (sensor_id, seq, recorded_at, received_at, value, is_late). All or nothing."""
        await self.pool.executemany(
            INSERT_READING,
            [(sensor_id, seq, recorded_at, received_at, json.dumps(value), is_late)
             for sensor_id, seq, recorded_at, received_at, value, is_late in rows])


class Writer:
    """Collects readings and writes them to the database in batches.

    While the database is down the readings wait here and are written when it returns.
    """

    def __init__(self, db):
        self.db = db
        self.waiting = deque()
        self.dropped = 0  # readings given up on: too many waiting, or refused by the database

    def add(self, row):
        self.waiting.append(row)
        self._trim()

    def _trim(self):
        while len(self.waiting) > config.WAITING_LIMIT:
            self.waiting.popleft()  # the oldest
            self.dropped += 1

    async def run(self):
        while True:
            await asyncio.sleep(config.WRITE_EVERY)
            try:
                await self.flush()
            except Exception as error:
                if not is_outage(error):
                    raise
                log.warning("database unreachable, %d readings waiting: %r", len(self.waiting), error)
                await asyncio.sleep(1)

    async def flush(self):
        while self.waiting:
            batch = [self.waiting.popleft() for _ in range(min(config.BATCH_SIZE, len(self.waiting)))]
            try:
                await self._write(batch)
            except BaseException:
                self.waiting.extendleft(reversed(batch))  # back to the front, in the same order
                self._trim()
                raise

    async def _write(self, batch):
        try:
            await self.db.insert_readings(batch)
        except Exception as error:
            if is_outage(error):
                raise
            # Something in the batch was refused. Find it, so it does not block the others.
            for row in batch:
                await self._write_one(row)

    async def _write_one(self, row):
        try:
            await self.db.insert_readings([row])
        except Exception as error:
            if is_outage(error):
                raise
            self.dropped += 1
            log.error("row refused by the database: %r: %r", row, error)
