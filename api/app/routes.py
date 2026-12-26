"""HTTP addresses."""

from datetime import datetime, timezone

from fastapi import APIRouter, Request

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


@router.get("/sensors")
async def sensors(request: Request):
    now = datetime.now(timezone.utc)
    return {"sensors": [
        {"id": sensor_id, "value": value, "age_seconds": round(max(0, (now - recorded_at).total_seconds()), 1)}
        for sensor_id, (value, recorded_at) in request.app.state.ingest.latest.items()
    ]}
