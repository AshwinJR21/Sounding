"""HTTP addresses."""

from datetime import datetime, timezone

from fastapi import APIRouter, Request

router = APIRouter()


@router.get("/health")
async def health(request: Request):
    database = "up" if await request.app.state.db.is_up() else "down"
    broker = "up" if request.app.state.ingest.connected else "down"
    status = "ok" if database == broker == "up" else "degraded"
    return {"status": status, "database": database, "broker": broker}


@router.get("/sensors")
async def sensors(request: Request):
    now = datetime.now(timezone.utc)
    return {"sensors": [
        {"id": sensor_id, "value": value, "age_seconds": round(max(0, (now - recorded_at).total_seconds()), 1)}
        for sensor_id, (value, recorded_at) in request.app.state.ingest.latest.items()
    ]}
