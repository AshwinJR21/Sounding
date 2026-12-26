"""MQTT in: receives readings, remembers the latest of each sensor and stores it."""

import asyncio
import json
import logging
from datetime import datetime, timezone

import aiomqtt

from app import config

log = logging.getLogger("ingest")

SENSOR_TOPIC = "boat/usv1/sensor/+"


class Ingest:
    def __init__(self, db):
        self.db = db
        self.latest = {}  # sensor id -> (value, recorded_at)
        self.connected = False

    async def run(self):
        while True:
            try:
                async with aiomqtt.Client(config.MQTT_HOST, username="api", password=config.MQTT_API_PASSWORD,
                                          protocol=aiomqtt.ProtocolVersion.V5) as client:
                    await client.subscribe(SENSOR_TOPIC, qos=1)
                    self.connected = True
                    log.info("connected to the broker")
                    async for message in client.messages:
                        await self.handle(message)
            except aiomqtt.MqttError as error:
                log.warning("broker lost: %s", error)
            finally:
                self.connected = False
            await asyncio.sleep(1)

    async def handle(self, message):
        received_at = datetime.now(timezone.utc)
        reading = json.loads(message.payload)
        recorded_at = datetime.fromisoformat(reading["recorded_at"])
        self.latest[reading["sensor_id"]] = (reading["value"], recorded_at)
        await self.db.insert_reading(reading["sensor_id"], reading["seq"], recorded_at, received_at, reading["value"])
