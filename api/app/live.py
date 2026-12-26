"""WebSocket /live: alert changes, then a snapshot of everything, five times a second."""

import asyncio
import contextlib
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app import config
from app.auth import token_from
from app.rules import iso

router = APIRouter()

NOT_LOGGED_IN = 4401
FOREIGN_ORIGIN = 4403


def foreign_origin(websocket):
    """True if a browser on another host is asking. Command-line tools send no Origin."""
    origin = websocket.headers.get("origin")
    if origin is None:
        return False
    try:
        return urlsplit(origin).hostname != urlsplit("//" + websocket.headers.get("host", "")).hostname
    except ValueError:  # not a readable address
        return True


def link_state(open_alerts, sensors):
    if any(alert.type == "burst" for alert in open_alerts):
        return "catching_up"
    if all(sensor["state"] == "SILENT" for sensor in sensors):
        return "possible_link_loss"
    return "ok"


def snapshot(app_state):
    now_utc = datetime.now(timezone.utc)
    sensors = app_state.boat.snapshot(time.monotonic(), now_utc)
    return {
        "type": "snapshot",
        "server_time": iso(now_utc),
        "sensors": sensors,
        "link": link_state(app_state.alerts.open_alerts(), sensors),
        "active_faults": app_state.ingest.active_faults(),
    }


async def send(websocket, message):
    async with asyncio.timeout(config.SEND_TIMEOUT):
        await websocket.send_json(message)


@router.websocket("/live")
async def live(websocket: WebSocket):
    # Accept first: a browser only sees our close code on a connection that was opened.
    await websocket.accept()
    if foreign_origin(websocket):
        await websocket.close(FOREIGN_ORIGIN)
        return
    state = websocket.app.state
    token = token_from(websocket)
    changes = state.alerts.subscribe()
    try:
        while state.auth.user_for(token):  # checked every time, so an expired token ends the stream
            while changes:
                await send(websocket, {"type": "alert", "alert": changes.popleft()})
            await send(websocket, snapshot(state))
            await asyncio.sleep(config.LIVE_EVERY)
        await websocket.close(NOT_LOGGED_IN)
    except TimeoutError:  # the other end is not reading
        with contextlib.suppress(Exception):
            async with asyncio.timeout(1):
                await websocket.close()
    except WebSocketDisconnect:
        pass
    finally:
        state.alerts.unsubscribe(changes)
