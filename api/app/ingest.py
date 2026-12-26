"""MQTT in and out: checks each reading and passes it on, and talks to the simulator about faults."""

import asyncio
import json
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Annotated
from uuid import uuid4

import aiomqtt
from paho.mqtt.subscribeoptions import SubscribeOptions
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, field_validator

from app import config
from app.rules import Reading, iso

log = logging.getLogger("ingest")

SENSOR_TOPIC = "boat/usv1/sensor/+"
STATUS_TOPIC = "boat/usv1/status/faults"
COMMAND_TOPIC = "boat/usv1/cmd/faults"


class Strict(BaseModel):
    """No type guessing, no unknown fields, no NaN or infinity."""
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


Latitude = Annotated[float, Field(ge=-90, le=90)]
Longitude = Annotated[float, Field(ge=-180, le=180)]
Voltage = Annotated[float, Field(ge=0, le=60)]
Percent = Annotated[float, Field(ge=0, le=100)]
Acceleration = Annotated[float, Field(ge=-200, le=200)]
Rotation = Annotated[float, Field(ge=-50, le=50)]


class GpsValue(Strict):
    lat: Latitude
    lon: Longitude


class BatteryValue(Strict):
    voltage: Voltage
    percent: Percent


class ImuValue(Strict):
    ax: Acceleration
    ay: Acceleration
    az: Acceleration
    gx: Rotation
    gy: Rotation
    gz: Rotation


class Message(Strict):
    sensor_id: str
    seq: int = Field(ge=0, le=9223372036854775807)  # the largest BIGINT
    recorded_at: AwareDatetime = Field(strict=False)  # must have a timezone

    @field_validator("recorded_at", mode="before")
    @classmethod
    def written_as_a_date(cls, text):
        # Not strict above, because strict mode cannot be combined with this check.
        # Without it, pydantic would also read 1700000000 or "1700000000" as a time.
        if not isinstance(text, str) or "T" not in text:
            raise ValueError("not an ISO 8601 date and time")
        return text


class GpsMessage(Message):
    value: GpsValue


class BatteryMessage(Message):
    value: BatteryValue


class ImuMessage(Message):
    value: ImuValue


MESSAGES = {"gps": GpsMessage, "battery": BatteryMessage, "imu": ImuMessage}


class ActiveFault(Strict):
    sensor: str | None
    fault: str


class FaultStatus(Strict):
    active: list[ActiveFault]
    last_command_id: str | None


class Rejected(Exception):
    """A message we will not use. The text is the reason."""


def check(topic, payload, retained, now):
    """Returns the checked message, or raises Rejected."""
    if retained:
        raise Rejected("retained message")
    sensor_id = topic.rsplit("/", 1)[-1]
    model = MESSAGES.get(sensor_id)
    if model is None:
        raise Rejected("unknown sensor")
    try:
        message = model.model_validate_json(payload)
    except ValidationError as error:
        first = error.errors()[0]
        field = ".".join(str(part) for part in first["loc"])
        raise Rejected(f"{field}: {first['msg']}" if field else first["msg"]) from None
    if message.sensor_id != sensor_id:
        raise Rejected("sensor_id does not match the topic")
    if message.recorded_at - now > timedelta(seconds=config.MAX_FUTURE):
        raise Rejected("recorded_at is in the future")
    return message


class Ingest:
    def __init__(self, boat, writer):
        self.boat = boat
        self.writer = writer
        self.client = None  # set while connected to the broker
        self.confirmations = {}  # command id -> future, completed by the matching status
        self.accepted = 0
        self.rejected = 0
        self.last_rejection = None
        self.status = None  # the simulator's latest FaultStatus
        self.status_at = None  # monotonic

    @property
    def connected(self):
        return self.client is not None

    def simulator_up(self):
        return self.status_at is not None and time.monotonic() - self.status_at <= config.SIMULATOR_TIMEOUT

    def active_faults(self):
        """What the simulator last reported, or None if that is too old to trust."""
        if not self.simulator_up():
            return None
        return [fault.model_dump() for fault in self.status.active]

    async def send_command(self, sensor, fault, action):
        """Sends a fault command and waits for the simulator to confirm it.

        Returns the active faults, or None if there was no confirmation in time.
        """
        command_id = str(uuid4())
        command = {"command_id": command_id, "sensor": sensor, "fault": fault, "action": action}
        confirmation = asyncio.get_running_loop().create_future()
        self.confirmations[command_id] = confirmation
        try:
            async with asyncio.timeout(config.CONFIRM_TIMEOUT):
                if not self.connected:
                    return None
                await self.client.publish(COMMAND_TOPIC, json.dumps(command), qos=1)
                return await confirmation
        except (TimeoutError, aiomqtt.MqttError):
            return None
        finally:
            del self.confirmations[command_id]

    async def run(self):
        while True:
            try:
                async with aiomqtt.Client(config.MQTT_HOST, username="api", password=config.MQTT_API_PASSWORD,
                                          protocol=aiomqtt.ProtocolVersion.V5) as client:
                    # retainAsPublished (MQTT 5) keeps the retain flag, so we can refuse retained messages.
                    options = SubscribeOptions(qos=1, retainAsPublished=True)
                    await client.subscribe([(SENSOR_TOPIC, options), (STATUS_TOPIC, options)])
                    self.client = client
                    log.info("connected to the broker")
                    async for message in client.messages:
                        self.handle(message)
            except aiomqtt.MqttError as error:
                log.warning("broker lost: %s", error)
            finally:
                self.client = None
            await asyncio.sleep(1)

    def handle(self, message):
        now = time.monotonic()  # stamp both clocks before anything else
        received_at = datetime.now(timezone.utc)
        topic = message.topic.value
        if topic == STATUS_TOPIC:
            self.handle_status(message)
        else:
            self.handle_reading(topic, message, received_at, now)

    def handle_status(self, message):
        if message.retain:
            return  # an old status must not look current
        try:
            self.status = FaultStatus.model_validate_json(message.payload)
        except ValidationError as error:
            log.warning("bad status message ignored: %s", error)
            return
        self.status_at = time.monotonic()
        confirmation = self.confirmations.get(self.status.last_command_id)
        if confirmation and not confirmation.done():
            confirmation.set_result(self.active_faults())

    def handle_reading(self, topic, message, received_at, now):
        try:
            checked = check(topic, message.payload, message.retain, received_at)
            recorded_at = checked.recorded_at.astimezone(timezone.utc)
        except Rejected as reason:
            self.reject(topic, str(reason), received_at)
            return
        except Exception:  # a bad message must never crash the API
            log.exception("could not read a message on %s", topic)
            self.reject(topic, "could not be read", received_at)
            return
        self.accepted += 1
        reading = Reading(checked.sensor_id, checked.seq, recorded_at, received_at, checked.value.model_dump())
        self.boat.accept(reading, now)  # also decides whether it is late
        self.writer.add((reading.sensor_id, reading.seq, recorded_at, received_at, reading.value, reading.is_late))

    def reject(self, topic, reason, at):
        self.rejected += 1
        self.last_rejection = {"at": iso(at), "topic": topic, "reason": reason}
        log.warning("rejected message on %s: %s", topic, reason)
