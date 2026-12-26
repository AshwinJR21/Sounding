"""MQTT in: receives readings, checks each one, remembers the latest of each sensor and stores it."""

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Annotated

import aiomqtt
from paho.mqtt.subscribeoptions import SubscribeOptions
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, field_validator

from app import config

log = logging.getLogger("ingest")

SENSOR_TOPIC = "boat/usv1/sensor/+"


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
    def __init__(self, db):
        self.db = db
        self.latest = {}  # sensor id -> (value, recorded_at)
        self.connected = False
        self.accepted = 0
        self.rejected = 0
        self.last_rejection = None

    async def run(self):
        while True:
            try:
                async with aiomqtt.Client(config.MQTT_HOST, username="api", password=config.MQTT_API_PASSWORD,
                                          protocol=aiomqtt.ProtocolVersion.V5) as client:
                    # retainAsPublished (MQTT 5) keeps the retain flag, so we can refuse retained messages.
                    await client.subscribe(SENSOR_TOPIC, options=SubscribeOptions(qos=1, retainAsPublished=True))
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
        received_at = datetime.now(timezone.utc)  # stamp before anything else
        topic = message.topic.value
        try:
            reading = check(topic, message.payload, message.retain, received_at)
            recorded_at = reading.recorded_at.astimezone(timezone.utc)
        except Rejected as reason:
            self.reject(topic, str(reason), received_at)
            return
        except Exception:  # a bad message must never crash the API
            log.exception("could not read a message on %s", topic)
            self.reject(topic, "could not be read", received_at)
            return
        self.accepted += 1
        value = reading.value.model_dump()
        self.latest[reading.sensor_id] = (value, recorded_at)
        await self.db.insert_reading(reading.sensor_id, reading.seq, recorded_at, received_at, value)

    def reject(self, topic, reason, at):
        self.rejected += 1
        self.last_rejection = {"at": at, "topic": topic, "reason": reason}
        log.warning("rejected message on %s: %s", topic, reason)
