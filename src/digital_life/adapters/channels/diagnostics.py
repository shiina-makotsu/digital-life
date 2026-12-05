"""连接器观测状态与各工作循环共用的身份校验。"""

import asyncio
import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from time import monotonic
from uuid import uuid4

from .models import ChannelDiagnosticError, ChannelError, utc_clock, utc_text
from .ports import CoreRejectedError
from .telegram import TelegramAdapter


class SqliteChannelObservations:
    """连接器与核心断开时保存证据。核心确认后只移除待提交记录。"""

    def __init__(self, path: Path):
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS connector_observations (
                    channel_id TEXT NOT NULL, operation_id TEXT NOT NULL, body TEXT NOT NULL,
                    PRIMARY KEY (channel_id, operation_id)
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS connector_health_cache (
                    channel_id TEXT PRIMARY KEY, body TEXT NOT NULL
                )
            """)

    def snapshot(self, channel: str) -> dict | None:
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute(
                "SELECT body FROM connector_health_cache WHERE channel_id=?", (channel,)
            ).fetchone()
        return json.loads(row[0]) if row else None

    def append(self, channel: str, kind: str, code: str, at: str, snapshot=None) -> None:
        operation = dict(operation_id=uuid4().hex, kind=kind, code=code, observed_at=at)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "INSERT INTO connector_observations VALUES (?, ?, ?)",
                (channel, operation["operation_id"], json.dumps(operation)),
            )
            if snapshot is not None:
                db.execute(
                    "INSERT OR REPLACE INTO connector_health_cache VALUES (?, ?)",
                    (channel, json.dumps(snapshot)),
                )

    def pending(self, channel: str) -> list[dict]:
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute(
                "SELECT body FROM connector_observations WHERE channel_id=? ORDER BY rowid LIMIT 40",
                (channel,),
            ).fetchall()
        return [json.loads(row[0]) for row in rows]

    def acknowledge(self, channel: str, observations: list[dict]) -> None:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executemany(
                "DELETE FROM connector_observations WHERE channel_id=? AND operation_id=?",
                ((channel, item["operation_id"]) for item in observations),
            )


@dataclass
class ChannelHealth:
    platform: str
    transport: str
    lanes: tuple[str, ...]
    observations: dict[str, dict] = field(default_factory=dict)
    journal: SqliteChannelObservations | None = None
    channel_id: str = ""
    _last_platform_write: float = float("-inf")
    _platform_observed: bool = False

    def __post_init__(self) -> None:
        if self.journal and (snapshot := self.journal.snapshot(self.channel_id)):
            self.observations["platform"] = snapshot

    def observe(self, lane: str, code: str) -> bool:
        now = utc_text(utc_clock())
        previous = self.observations.get(lane)
        changed = previous is None or previous["code"] != code
        new_segment = (
            changed
            if lane != "platform" or previous is None
            else ((previous["code"] == "ready") != (code == "ready"))
        )
        self.observations[lane] = {
            "code": code,
            "checked_at": now,
            "since": now if new_segment else previous["since"],
            "last_ready_at": now if code == "ready" else previous and previous["last_ready_at"],
        }
        if lane == "platform":
            self._platform_observed = True
            tick = monotonic()
            if self.journal and (changed or tick >= self._last_platform_write + 45.0):
                self.journal.append(self.channel_id, "check", code, now, self.observations[lane])
                self._last_platform_write = tick
        return changed

    def reconnect(self) -> None:
        if self.journal and self.observations.get("platform", {}).get("code") not in (
            None,
            "ready",
        ):
            self.journal.append(
                self.channel_id, "reconnect", "socket_attached", utc_text(utc_clock())
            )

    def view(self) -> dict:
        items = {
            lane: self.observations.get(lane, {"code": "pending"})
            if lane != "platform" or self._platform_observed
            else {"code": "pending"}
            for lane in self.lanes
        }
        return {
            "version": 1,
            "platform": self.platform,
            "transport": self.transport,
            "ready": all(value["code"] == "ready" for value in items.values()),
            "checks": items,
        }


def error_code(error: Exception) -> str:
    if isinstance(error, ChannelDiagnosticError):
        return error.code
    if isinstance(error, CoreRejectedError):
        if error.status == 409:
            return "core_account_conflict"
        return "core_scope_denied" if error.status in (401, 403, 404) else "core_unavailable"
    return "operation_unconfirmed"


class VerifiedLink:
    def __init__(self, connector, health: ChannelHealth, reverse=None, expected_webhook=None):
        self.connector = connector
        self.health = health
        self.reverse = reverse
        self.expected_webhook = expected_webhook
        self.lock = asyncio.Lock()
        self.checked = float("-inf")
        self.generation = None
        self.failure = None

    def reverse_generation(self):
        reverse = self.reverse
        if reverse is None:
            return None
        if reverse.socket is None:
            raise ChannelDiagnosticError("onebot_waiting_api_socket")
        if reverse.event_socket is None:
            raise ChannelDiagnosticError("onebot_waiting_event_socket")
        return reverse.generation

    async def confirm(self) -> None:
        async with self.lock:
            now = asyncio.get_running_loop().time()
            try:
                generation = self.reverse_generation()
                interval = 6 if self.failure else 45
                if self.generation == generation and now < self.checked + interval:
                    if self.failure:
                        raise ChannelDiagnosticError(self.failure)
                    return
                self.generation, self.checked = generation, now
                platform = self.connector.platform
                await platform.verify_account()
                if isinstance(platform, TelegramAdapter):
                    await platform.verify_ingress(self.expected_webhook)
                if generation != self.reverse_generation():
                    raise ChannelDiagnosticError("onebot_connection_changed")
            except (ChannelError, OSError, TimeoutError) as error:
                code = error_code(error)
                self.failure = code
                self.health.observe("platform", code)
                raise ChannelDiagnosticError(code) from None
            self.failure = None
            self.health.observe("platform", "ready")
