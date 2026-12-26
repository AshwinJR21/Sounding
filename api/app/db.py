"""All SQL."""

import asyncio
import json
from pathlib import Path

import asyncpg

SCHEMA = Path(__file__).with_name("schema.sql")

INSERT_READING = """
    INSERT INTO readings (sensor_id, seq, recorded_at, received_at, value, is_late)
    VALUES ($1, $2, $3, $4, $5, $6)
    ON CONFLICT DO NOTHING
"""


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

    async def insert_reading(self, sensor_id, seq, recorded_at, received_at, value):
        await self.pool.execute(INSERT_READING, sensor_id, seq, recorded_at, received_at, json.dumps(value), False)
