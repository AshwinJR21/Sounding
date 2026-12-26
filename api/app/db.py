"""All SQL."""

import asyncio
import json
from collections import deque
from pathlib import Path

import asyncpg

from app import config

SCHEMA = Path(__file__).with_name("schema.sql")

INSERT_READING = """
    INSERT INTO readings (sensor_id, seq, recorded_at, received_at, value, is_late)
    VALUES ($1, $2, $3, $4, $5, $6)
    ON CONFLICT DO NOTHING
"""  # a duplicate is skipped, so writing the same reading twice is harmless


class Database:
    def __init__(self, pool):
        self.pool = pool

    @classmethod
    async def connect(cls):
        return cls(await asyncpg.create_pool(min_size=1, max_size=5, timeout=5, command_timeout=5))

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

    async def insert_readings(self, rows):
        """Each row is (sensor_id, seq, recorded_at, received_at, value, is_late). All or nothing."""
        await self.pool.executemany(
            INSERT_READING,
            [(sensor_id, seq, recorded_at, received_at, json.dumps(value), is_late)
             for sensor_id, seq, recorded_at, received_at, value, is_late in rows])


class Writer:
    """Collects readings and writes them to the database in batches."""

    def __init__(self, db):
        self.db = db
        self.waiting = deque()

    def add(self, row):
        self.waiting.append(row)

    async def run(self):
        while True:
            await asyncio.sleep(config.WRITE_EVERY)
            await self.flush()

    async def flush(self):
        while self.waiting:
            count = min(config.BATCH_SIZE, len(self.waiting))
            await self.db.insert_readings([self.waiting.popleft() for _ in range(count)])
