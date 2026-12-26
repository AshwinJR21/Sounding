"""Pretends to be the boat: makes readings on time, queues them and sends them over MQTT."""

import asyncio
import json
import logging
import os
import random
from collections import deque
from datetime import datetime, timezone

import aiomqtt

from faults import Faults
from sensors import SENSORS

log = logging.getLogger("sim")

MQTT_HOST = os.environ.get("MQTT_HOST", "broker")
MQTT_SIM_PASSWORD = os.environ.get("MQTT_SIM_PASSWORD", "sim-secret")
SIM_SEED = os.environ.get("SIM_SEED", "42")

COMMAND_TOPIC = "boat/usv1/cmd/faults"
STATUS_TOPIC = "boat/usv1/status/faults"

QUEUE_LIMIT = 13_200  # 10 minutes at 22 readings per second
SEND_PAUSE = 0.005  # at most 200 sends per second


def utc_now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


async def tick(sensor_id, rate, make_value, queue, faults):
    """Adds one reading per tick. Tick n is due at start + n/rate, so timing errors do not add up."""
    rng = random.Random(f"{SIM_SEED}-{sensor_id}")
    clock = asyncio.get_running_loop().time  # monotonic
    start = clock()
    n = 0
    held = None  # the last value queued
    while True:
        await asyncio.sleep(max(0, start + n / rate - clock()))
        value = make_value(n, rng)  # always drawn, so values keep advancing during a fault
        if faults.is_on("frozen", sensor_id) and held is not None:
            value = held
        if not faults.is_on("silent", sensor_id):
            held = value
            queue.append({"sensor_id": sensor_id, "seq": n, "recorded_at": utc_now(), "value": value})
        n += 1


async def send(client, queue, faults):
    """Publishes the oldest reading, and removes it only after the broker confirms it."""
    while True:
        # During a link drop readings stay queued, so afterwards they go out oldest first.
        if faults.is_on("link_drop") or not queue:
            await asyncio.sleep(0.01)
            continue
        reading = queue[0]
        topic = f"boat/usv1/sensor/{reading['sensor_id']}"
        await client.publish(topic, json.dumps(reading), qos=1)
        # A full queue may have dropped this reading while we were waiting.
        if queue and queue[0] is reading:
            queue.popleft()
        await asyncio.sleep(SEND_PAUSE)


async def publish_status(client, faults):
    await client.publish(STATUS_TOPIC, json.dumps(faults.status()), qos=1)


async def report_status(client, faults):
    while True:
        await publish_status(client, faults)
        await asyncio.sleep(1)


async def listen(client, faults):
    """Applies fault commands from the API, and confirms each one with a status message."""
    async for message in client.messages:
        try:
            faults.apply(json.loads(message.payload))
            log.info("command applied: %s", message.payload.decode())
        except (ValueError, KeyError, TypeError) as error:
            log.warning("bad command ignored: %s", error)
            continue
        await publish_status(client, faults)


async def stay_connected(queue, faults):
    while True:
        try:
            async with aiomqtt.Client(MQTT_HOST, username="sim", password=MQTT_SIM_PASSWORD,
                                      clean_session=True) as client:
                await client.subscribe(COMMAND_TOPIC, qos=1)
                log.info("connected to the broker")
                async with asyncio.TaskGroup() as tasks:
                    tasks.create_task(send(client, queue, faults))
                    tasks.create_task(listen(client, faults))
                    tasks.create_task(report_status(client, faults))
        except* aiomqtt.MqttError as errors:
            log.warning("broker lost: %s", errors.exceptions)
        await asyncio.sleep(1)


async def main():
    queue = deque(maxlen=QUEUE_LIMIT)  # a full deque drops its oldest item
    faults = Faults()
    async with asyncio.TaskGroup() as tasks:
        for sensor_id, (rate, make_value) in SENSORS.items():
            tasks.create_task(tick(sensor_id, rate, make_value, queue, faults))
        tasks.create_task(stay_connected(queue, faults))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    asyncio.run(main())
