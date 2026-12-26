"""Startup, background tasks and the error format."""

import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app import config
from app.alerts import Alerts
from app.auth import Auth
from app.db import Database, Writer
from app.ingest import Ingest
from app.live import router as live_router
from app.routes import router
from app.rules import Boat

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("main")


def exit_if_crashed(task):
    if task.cancelled():
        return
    log.critical("%s stopped unexpectedly", task.get_name(), exc_info=task.exception())
    os._exit(1)  # Docker restarts us. A half-working API could show old states as current.


def start(name, coroutine):
    task = asyncio.create_task(coroutine, name=name)
    task.add_done_callback(exit_if_crashed)
    return task


async def check_rules(boat, alerts):
    while True:
        alerts.update(boat.active_faults(time.monotonic()), datetime.now(timezone.utc))
        await asyncio.sleep(config.RULE_CHECK_EVERY)


async def restore(db, boat, alerts):
    """Rebuilds what we knew before a restart, so that a fault does not vanish with it."""
    await alerts.load()
    open_alerts = alerts.open_alerts()
    for name, limits in config.SENSORS.items():
        boat.restore(name, await db.latest_reading(name),
                     await db.recent_on_time_values(name, limits.frozen_after),
                     {alert.type for alert in open_alerts if alert.sensor_id == name})
    if any(alert.type == "burst" for alert in open_alerts):
        boat.last_late = time.monotonic()  # so it resolves after the usual quiet seconds


@asynccontextmanager
async def lifespan(app):
    db = await Database.connect()
    await db.apply_schema()
    auth = Auth(config.JWT_SECRET)
    await auth.add_user(db, "operator", config.OPERATOR_PASSWORD, "operator")
    await auth.add_user(db, "viewer", config.VIEWER_PASSWORD, "viewer")
    boat = Boat(started=time.monotonic())
    alerts = Alerts(db)
    await restore(db, boat, alerts)
    writer = Writer(db)
    ingest = Ingest(boat, writer)
    app.state.boat = boat
    app.state.alerts = alerts
    app.state.db = db
    app.state.auth = auth
    app.state.writer = writer
    app.state.ingest = ingest
    tasks = [
        start("MQTT", ingest.run()),
        start("rule check", check_rules(boat, alerts)),
        start("database writer", writer.run()),
        start("alert saver", alerts.save_forever()),
    ]
    yield
    for task in tasks:
        task.cancel()
    await db.close()


# /docs and /redoc are off because they load scripts from the internet.
app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None)
app.include_router(router)
app.include_router(live_router)


def error_response(status, code, message, headers=None):
    return JSONResponse({"error": {"code": code, "message": message}}, status, headers)


@app.exception_handler(HTTPException)
async def http_error(request, error):
    if isinstance(error.detail, dict):  # one of ours
        return error_response(error.status_code, error.detail["code"], error.detail["message"])
    if error.status_code == 404:
        return error_response(404, "not_found", "Unknown address.")
    if error.status_code == 405:
        return error_response(405, "method_not_allowed", "That method is not allowed here.", error.headers)
    return error_response(422, "invalid_input", "The request could not be read.")


@app.exception_handler(RequestValidationError)
async def invalid_input(request, error):
    first = error.errors()[0]
    if first["type"] == "json_invalid":
        message = "body: not valid JSON"
    else:
        # ("body", "username") becomes "username"; ("body",) stays "body".
        field = ".".join(str(part) for part in first["loc"][1:]) or first["loc"][0]
        message = f"{field}: {first['msg']}"
    return error_response(422, "invalid_input", message)


@app.exception_handler(Exception)
async def unexpected_error(request, error):
    # Uvicorn logs the traceback; the caller is told nothing about the inside.
    return error_response(500, "internal_error", "Something went wrong. The details are in the API log.")
