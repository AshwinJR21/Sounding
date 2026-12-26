"""Opens, resolves and acknowledges alerts. All open alerts, and the newest others, live in memory."""

import asyncio
import logging
from collections import deque
from dataclasses import dataclass
from datetime import datetime

from app import config
from app.db import is_outage
from app.rules import iso

log = logging.getLogger("alerts")


@dataclass
class Alert:
    id: int
    sensor_id: str
    type: str  # silent, frozen or burst
    reason: str
    is_link: bool  # caused by the link, not by one sensor
    opened_at: datetime
    resolved_at: datetime | None = None
    acknowledged_by: str | None = None
    acknowledged_at: datetime | None = None

    def to_json(self):
        return {
            "id": self.id,
            "sensor_id": self.sensor_id,
            "type": self.type,
            "reason": self.reason,
            "is_link": self.is_link,
            "opened_at": iso(self.opened_at),
            "resolved_at": iso(self.resolved_at) if self.resolved_at else None,
            "acknowledged_by": self.acknowledged_by,
            "acknowledged_at": iso(self.acknowledged_at) if self.acknowledged_at else None,
        }


def reason_for(sensor_id, kind):
    if kind == "silent":
        return f"No on-time reading for more than {config.SENSORS[sensor_id].silent_after:g} s"
    if kind == "frozen":
        return f"Same value {config.SENSORS[sensor_id].frozen_after} times in a row"
    return "Readings are arriving late"


class Alerts:
    def __init__(self, db=None):
        self.db = db
        self.next_id = 1
        self.items = {}  # id -> Alert
        self.unsaved = {}  # id -> Alert, waiting to be written to the database
        self.acknowledging = asyncio.Lock()  # one acknowledgement at a time
        self.listeners = []  # one queue of changes for each /live connection

    async def load(self):
        """Reads back the alerts from before a restart."""
        self.next_id = await self.db.next_alert_id()
        for row in await self.db.load_alerts(config.KEPT_ALERTS):
            self.items[row["id"]] = Alert(**row)

    def subscribe(self):
        """A queue that receives every alert change from now on."""
        changes = deque()
        self.listeners.append(changes)
        return changes

    def unsubscribe(self, changes):
        # By identity: two queues with the same contents compare as equal.
        self.listeners = [other for other in self.listeners if other is not changes]

    def open_alerts(self):
        return [alert for alert in self.items.values() if alert.resolved_at is None]

    def newest_first(self):
        return [self.items[alert_id] for alert_id in sorted(self.items, reverse=True)]

    def update(self, active, now):
        """Makes the open alerts match the set of (sensor_id, type) faults that are active now."""
        still_open = set()
        for alert in sorted(self.open_alerts(), key=lambda a: a.id, reverse=True):
            key = (alert.sensor_id, alert.type)
            # Never more than one open alert per sensor and type.
            if key in active and key not in still_open:
                still_open.add(key)
            else:
                alert.resolved_at = now
                self._changed(alert)
        for sensor_id, kind in sorted(active - still_open):
            alert = Alert(self.next_id, sensor_id, kind, reason_for(sensor_id, kind), kind == "burst", now)
            self.next_id += 1
            self.items[alert.id] = alert
            self._changed(alert)
        self._group_under_link()
        self._forget_old()

    async def acknowledge(self, alert_id, username, now):
        """Returns (alert, True) on success, (alert, False) if it was already acknowledged,
        and (None, False) if there is no such alert. Acknowledging does not resolve.

        The database is written before memory changes, so an acknowledgement is never lost silently.
        """
        async with self.acknowledging:
            alert = self.items.get(alert_id)
            if alert is None or alert.acknowledged_by:
                return alert, False
            await self.db.save_alert(alert)  # the acknowledgement refers to this row
            who, when, is_new = await self.db.insert_acknowledgement(alert_id, username, now)
            alert.acknowledged_by, alert.acknowledged_at = who, when
            self._changed(alert)
            return alert, is_new

    def _group_under_link(self):
        """Silent alerts open on every sensor at once mean the link, so mark them. Never unmarked."""
        silent = [alert for alert in self.open_alerts() if alert.type == "silent"]
        if len({alert.sensor_id for alert in silent}) < len(config.SENSORS):
            return
        for alert in silent:
            if not alert.is_link:
                alert.is_link = True
                self._changed(alert)

    def _forget_old(self):
        for alert_id in sorted(self.items, reverse=True)[config.KEPT_ALERTS:]:
            if self.items[alert_id].resolved_at:
                del self.items[alert_id]

    def _changed(self, alert):
        self.unsaved[alert.id] = alert
        for changes in self.listeners:
            changes.append(alert.to_json())

    async def save_forever(self):
        while True:
            await asyncio.sleep(config.WRITE_EVERY)
            try:
                await self.save_unsaved()
            except Exception as error:
                if not is_outage(error):
                    raise
                log.warning("database unreachable, alerts not saved yet: %s", error)
                await asyncio.sleep(1)

    async def save_unsaved(self):
        for alert_id in sorted(self.unsaved):
            # Taken out first, so a change made while we are writing puts it back.
            alert = self.unsaved.pop(alert_id)
            try:
                await self.db.save_alert(alert)
            except BaseException:
                self.unsaved.setdefault(alert_id, alert)
                raise
