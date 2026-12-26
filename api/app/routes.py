"""HTTP addresses."""

import time
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict, model_validator

from app import config
from app.auth import User, api_error, current_user, operator_to
from app.db import is_outage
from app.rules import iso

router = APIRouter()


class Body(BaseModel):
    """A request body: no unknown fields and no type guessing."""
    model_config = ConfigDict(strict=True, extra="forbid")


class Login(Body):
    username: str
    password: str


class FaultCommand(Body):
    sensor: Literal["gps", "battery", "imu"] | None = None
    fault: Literal["silent", "frozen", "link_drop"]
    action: Literal["start", "stop"]

    @model_validator(mode="after")
    def sensor_matches_fault(self):
        if self.fault == "link_drop" and self.sensor is not None:
            raise ValueError("sensor must not be given for link_drop")
        if self.fault != "link_drop" and self.sensor is None:
            raise ValueError(f"sensor is required for {self.fault}")
        return self


@router.post("/auth/login")
async def login(body: Login, request: Request, response: Response):
    auth = request.app.state.auth
    user = await auth.log_in(body.username, body.password)
    if user is None:
        raise api_error(401, "bad_login", "Wrong username or password.")
    token = auth.make_token(user)
    response.set_cookie("session", token, max_age=config.TOKEN_HOURS * 3600, path="/",
                        httponly=True, samesite="strict")
    return {"token": token, "username": user.name, "role": user.role}


@router.post("/auth/logout")
async def logout(response: Response):
    response.delete_cookie("session", path="/", httponly=True, samesite="strict")
    return {"ok": True}


@router.get("/auth/me")
async def me(user: User = Depends(current_user)):
    return {"username": user.name, "role": user.role}


@router.get("/health")
async def health(request: Request):
    """Always 200, so the answer can be read even when something is broken."""
    state = request.app.state
    parts = {
        "database": await state.db.is_up(),
        "broker": state.ingest.connected,
        "simulator": state.ingest.simulator_up(),
    }
    return {
        "status": "ok" if all(parts.values()) else "degraded",
        **{name: "up" if up else "down" for name, up in parts.items()},
        "readings_accepted": state.ingest.accepted,
        "readings_rejected": state.ingest.rejected,
        "readings_waiting": len(state.writer.waiting),
        "readings_dropped": state.writer.dropped,
        "last_rejection": state.ingest.last_rejection,
    }


@router.get("/alerts", dependencies=[Depends(current_user)])
async def alerts(request: Request):
    return {"alerts": [alert.to_json() for alert in request.app.state.alerts.newest_first()]}


@router.post("/alerts/{alert_id}/acknowledge")
async def acknowledge(alert_id: int, request: Request, user: User = Depends(operator_to("acknowledge alerts"))):
    try:
        alert, is_new = await request.app.state.alerts.acknowledge(alert_id, user.name, datetime.now(timezone.utc))
    except Exception as error:
        if not is_outage(error):
            raise
        raise api_error(503, "unavailable", "The database is down, so the acknowledgement was not saved.") from None
    if alert is None:
        raise api_error(404, "not_found", "No alert with that id.")
    if not is_new:
        raise api_error(409, "already_acknowledged",
                        f"Already acknowledged by {alert.acknowledged_by} at {iso(alert.acknowledged_at)}.")
    return alert.to_json()


@router.post("/simulator/faults", dependencies=[Depends(operator_to("control simulator faults"))])
async def faults(command: FaultCommand, request: Request):
    active = await request.app.state.ingest.send_command(command.sensor, command.fault, command.action)
    if active is None:
        raise api_error(503, "unavailable", "The simulator did not confirm the command.")
    return {"active_faults": active}


@router.get("/sensors", dependencies=[Depends(current_user)])
async def sensors(request: Request):
    now_utc = datetime.now(timezone.utc)
    return {"server_time": iso(now_utc), "sensors": request.app.state.boat.snapshot(time.monotonic(), now_utc)}


@router.get("/sensors/{sensor_id}/history", dependencies=[Depends(current_user)])
async def history(sensor_id: str, request: Request, seconds: int = Query(60, ge=1, le=600)):
    if sensor_id not in config.SENSORS:
        raise api_error(404, "not_found", "No sensor with that id.")
    since = datetime.now(timezone.utc) - timedelta(seconds=seconds)
    try:
        points = await request.app.state.db.history(sensor_id, since)
    except Exception as error:
        if not is_outage(error):
            raise
        raise api_error(503, "unavailable", "The database is down, so there is no history.") from None
    return {"sensor_id": sensor_id, "points": [
        {"recorded_at": iso(recorded_at), "value": value, "is_late": is_late}
        for recorded_at, value, is_late in points
    ]}
