"""Pretends to be the boat: makes readings on time, queues them and sends them over MQTT."""

import asyncio
import json
import logging
import os
import random
from collections import deque
from datetime import datetime, timezone

import aiomqtt

from sensors import SENSORS

log = logging.getLogger("sim")

MQTT_HOST = os.environ.get("MQTT_HOST", "broker")
MQTT_SIM_PASSWORD = os.environ.get("MQTT_SIM_PASSWORD", "sim-secret")
SIM_SEED = os.environ.get("SIM_SEED", "42")

QUEUE_LIMIT = 13_200  # 10 minutes at 22 readings per second
SEND_PAUSE = 0.005  # at most 200 sends per second


def utc_now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


async def tick(sensor_id, rate, make_value, queue):
    """Adds one reading per tick. Tick n is due at start + n/rate, so timing errors do not add up."""
    rng = random.Random(f"{SIM_SEED}-{sensor_id}")
    clock = asyncio.get_running_loop().time  # monotonic
    start = clock()
    n = 0
    while True:
        await asyncio.sleep(max(0, start + n / rate - clock()))
        value = make_value(n, rng)
        queue.append({"sensor_id": sensor_id, "seq": n, "recorded_at": utc_now(), "value": value})
        n += 1


async def send(client, queue):
    """Publishes the oldest reading, and removes it only after the broker confirms it."""
    while True:
        if not queue:
            await asyncio.sleep(0.01)
            continue
        reading = queue[0]
        topic = f"boat/usv1/sensor/{reading['sensor_id']}"
        await client.publish(topic, json.dumps(reading), qos=1)
        # A full queue may have dropped this reading while we were waiting.
        if queue and queue[0] is reading:
            queue.popleft()
        await asyncio.sleep(SEND_PAUSE)


async def stay_connected(queue):
    while True:
        try:
            async with aiomqtt.Client(MQTT_HOST, username="sim", password=MQTT_SIM_PASSWORD,
                                      clean_session=True) as client:
                log.info("connected to the broker")
                await send(client, queue)
        except aiomqtt.MqttError as error:
            log.warning("broker lost: %s", error)
        await asyncio.sleep(1)


async def main():
    queue = deque(maxlen=QUEUE_LIMIT)  # a full deque drops its oldest item
    async with asyncio.TaskGroup() as tasks:
        for sensor_id, (rate, make_value) in SENSORS.items():
            tasks.create_task(tick(sensor_id, rate, make_value, queue))
        tasks.create_task(stay_connected(queue))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    asyncio.run(main())
