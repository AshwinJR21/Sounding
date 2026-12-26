"""Startup and background tasks."""

import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI

from app import config
from app.alerts import Alerts
from app.db import Database, Writer
from app.ingest import Ingest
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


@asynccontextmanager
async def lifespan(app):
    db = await Database.connect()
    await db.apply_schema()
    alerts = Alerts(db, await db.next_alert_id())
    boat = Boat(started=time.monotonic())
    writer = Writer(db)
    ingest = Ingest(boat, writer)
    app.state.boat = boat
    app.state.alerts = alerts
    app.state.db = db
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
