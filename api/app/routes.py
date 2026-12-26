"""HTTP addresses."""

import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict

from app import config
from app.auth import User, api_error, current_user
from app.rules import iso

router = APIRouter()


class Body(BaseModel):
    """A request body: no unknown fields and no type guessing."""
    model_config = ConfigDict(strict=True, extra="forbid")


class Login(Body):
    username: str
    password: str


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


@router.get("/sensors", dependencies=[Depends(current_user)])
async def sensors(request: Request):
    now_utc = datetime.now(timezone.utc)
    return {"server_time": iso(now_utc), "sensors": request.app.state.boat.snapshot(time.monotonic(), now_utc)}
