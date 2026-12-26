"""HTTP addresses."""

import time
from datetime import datetime, timezone

from fastapi import APIRouter, Request

from app.rules import iso

router = APIRouter()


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


@router.get("/alerts")
async def alerts(request: Request):
    return {"alerts": [alert.to_json() for alert in request.app.state.alerts.newest_first()]}


@router.get("/sensors")
async def sensors(request: Request):
    now_utc = datetime.now(timezone.utc)
    return {"server_time": iso(now_utc), "sensors": request.app.state.boat.snapshot(time.monotonic(), now_utc)}
