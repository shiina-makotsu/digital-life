"""Route-safe ingress and claimed outbound dispatch.

The connector can be driven by an independent service or by a synthetic test. It
never starts a platform request without a core lease and one-time dispatch permission.
The receipt journal is independent from the delivery lease to allow retrying publication
after a successful external call, even when the connector has since been disabled.
"""

import hashlib
import json
import sqlite3
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Protocol

from digital_life.contracts import accepts_schema

from .history import ConversationHistory
from .models import (
    Account,
    ChannelError,
    Clock,
    Conversation,
    JsonObject,
    PlatformMessage,
    PlatformOutcome,
    instant,
    utc_clock,
    utc_text,
)
from .ports import CoreGateway, CoreRejectedError, PlatformAdapter
from .telegram import TelegramAdapter


@dataclass(frozen=True)
class PendingReceipt:
    delivery_id: str
    body: JsonObject


class ReceiptJournal(Protocol):
    def remember(self, channel_id: str, receipt: PendingReceipt) -> None: ...

    def pending(self, channel_id: str) -> list[PendingReceipt]: ...

    def published(self, channel_id: str, receipt_id: str) -> None: ...


class SqliteReceiptJournal:
    """Small durable spool. Stores only receipt fields and stable IDs, not message text."""

    def __init__(self, path: Path) -> None:
        self.path = path
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS channel_receipts (
                    channel_id TEXT NOT NULL, receipt_id TEXT NOT NULL, delivery_id TEXT NOT NULL,
                    payload TEXT NOT NULL, PRIMARY KEY (channel_id, receipt_id)
                )
            """)

    def remember(self, channel_id: str, receipt: PendingReceipt) -> None:
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute(
                "INSERT OR IGNORE INTO channel_receipts VALUES (?, ?, ?, ?)",
                (
                    channel_id,
                    receipt.body["receipt_id"],
                    receipt.delivery_id,
                    json.dumps(receipt.body),
                ),
            )

    def pending(self, channel_id: str) -> list[PendingReceipt]:
        with closing(sqlite3.connect(self.path)) as connection:
            rows = connection.execute(
                "SELECT delivery_id, payload FROM channel_receipts WHERE channel_id = ? ORDER BY rowid",
                (channel_id,),
            )
            return [PendingReceipt(delivery, json.loads(body)) for delivery, body in rows]

    def published(self, channel_id: str, receipt_id: str) -> None:
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute(
                "DELETE FROM channel_receipts WHERE channel_id = ? AND receipt_id = ?",
                (channel_id, receipt_id),
            )


class OffsetStore(Protocol):
    def load(self, channel_id: str) -> int: ...

    def save(self, channel_id: str, next_offset: int) -> None: ...


class SqliteOffsetStore:
    """A Telegram account's persistent next offset; advances only after handling each update."""

    def __init__(self, path: Path) -> None:
        self.path = path
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS telegram_offsets (
                    channel_id TEXT PRIMARY KEY, next_offset INTEGER NOT NULL
                )
            """)

    def load(self, channel_id: str) -> int:
        with closing(sqlite3.connect(self.path)) as connection:
            row = connection.execute(
                "SELECT next_offset FROM telegram_offsets WHERE channel_id = ?", (channel_id,)
            ).fetchone()
            return row[0] if row else 0

    def save(self, channel_id: str, next_offset: int) -> None:
        if type(next_offset) is not int or next_offset < 0:
            raise ValueError("invalid Telegram offset")
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute(
                """
                INSERT INTO telegram_offsets VALUES (?, ?)
                ON CONFLICT (channel_id) DO UPDATE
                SET next_offset = MAX(telegram_offsets.next_offset, excluded.next_offset)
            """,
                (channel_id, next_offset),
            )


class ChannelConnector:
    def __init__(
        self,
        platform: PlatformAdapter,
        core: CoreGateway,
        journal: ReceiptJournal,
        *,
        clock: Clock = utc_clock,
        enabled: bool = False,
        history: ConversationHistory | None = None,
        known_reply: Callable[[Conversation, str], bool] | None = None,
        on_echo: Callable[[Account, PlatformMessage], Awaitable[None]] | None = None,
    ) -> None:
        self.platform = platform
        self.core = core
        self.journal = journal
        self.clock = clock
        self.enabled = enabled
        self.history = history
        self.known_reply = known_reply
        self.on_echo = on_echo
        self.established: set[str] = set()
        self.message_keys: OrderedDict[tuple[str, str], None] = OrderedDict()
        self.resume_after: datetime | None = None

    @property
    def account(self) -> Account:
        return self.platform.account

    async def ingest(self, event: JsonObject) -> JsonObject | None:
        if not self.enabled:
            return None
        normalized = self.platform.normalize(event)
        if normalized is None:
            return None
        if normalized.echo:
            if self.on_echo is not None:
                await self.on_echo(self.account, normalized)
            return None
        accepted = await self.core.inbound(normalized.inbound(self.account))
        route_id = normalized.route.conversation_id
        if self.history is not None:
            self.history.record(self.account.channel_id, normalized)
            return accepted
        if normalized.route.kind == "private" and normalized.kind == "created":
            self.established.add(route_id)
        key = (route_id, normalized.message_id)
        if normalized.kind == "deleted":
            self.message_keys.pop(key, None)
        elif normalized.kind == "created":
            self.message_keys[key] = None
            self.message_keys.move_to_end(key)
            if len(self.message_keys) > 2048:
                self.message_keys.popitem(last=False)
        return accepted

    async def poll_telegram(self, store: OffsetStore) -> None:
        if not self.enabled or not isinstance(self.platform, TelegramAdapter):
            return
        channel_id = self.account.channel_id
        offset = store.load(channel_id)
        for event in await self.platform.poll(offset):
            event_id = event["update_id"]
            if event_id < offset:
                continue
            await self.ingest(event)
            offset = event_id + 1
            store.save(channel_id, offset)

    async def deliver_once(self, limit: int = 1) -> None:
        if type(limit) is not int or not 1 <= limit <= 20:
            raise ValueError("claim limit must be within 1–20")
        await self.flush()
        if not self.available:
            return
        for task in await self.core.claim(self.account.channel_id, limit):
            if not self.available:
                break
            await self.dispatch_task(task)
        await self.flush()

    @property
    def available(self) -> bool:
        return self.enabled and (self.resume_after is None or self.clock() >= self.resume_after)

    def _route_allowed(self, route: Conversation, reply_to: str | None) -> bool:
        if not route.allow_outbound:
            return False
        route_id = route.conversation_id
        established = route.private_established or route_id in self.established
        if self.history is not None:
            established = established or self.history.established(self.account.channel_id, route_id)
        if route.kind == "private" and not established:
            return False
        if reply_to is None:
            return route.allow_proactive
        if self.history is not None:
            return self.history.can_quote(self.account.channel_id, route_id, reply_to)
        return (route_id, reply_to) in self.message_keys or (
            self.known_reply is not None and self.known_reply(route, reply_to)
        )

    async def dispatch_task(self, task: JsonObject) -> None:
        if (
            not self.available
            or task.get("channel_id") != self.account.channel_id
            or not accepts_schema("Delivery", task)
        ):
            return
        route = self.account.to_platform(task["conversation_id"])
        reply_to = task.get("reply_to_platform_message_id")
        if (
            route is None
            or not self._route_allowed(route, reply_to)
            or self.clock() >= min(instant(task["lease_until"]), instant(task["expires_at"]))
        ):
            return
        call = self.platform.prepare(route, task["content"], reply_to)
        if call is None:
            return
        delivery_id, lease_id = task["delivery_id"], task["lease_id"]
        try:
            permission = await self.core.begin(delivery_id, lease_id)
        except CoreRejectedError as error:
            if error.status in (403, 404, 409, 410):
                return
            raise
        if (
            not accepts_schema("DispatchPermission", permission)
            or permission["delivery_id"] != delivery_id
        ):
            raise ChannelError("core returned the wrong dispatch permission")
        now = self.clock()
        if not self.enabled or now >= min(
            instant(permission["dispatch_by_at"]), instant(task["expires_at"])
        ):
            outcome = PlatformOutcome("failed", error_code="locally_not_dispatched")
        else:
            try:
                echo = hashlib.sha256(f"{delivery_id}:{lease_id}".encode()).hexdigest()
                outcome = await self.platform.dispatch(*call, echo)
            except (ChannelError, TimeoutError, OSError):
                outcome = PlatformOutcome("unknown", error_code="transport_unconfirmed")
        if outcome.retry_after is not None:
            self.resume_after = self.clock() + timedelta(seconds=outcome.retry_after)
        receipt: JsonObject = {
            "receipt_id": hashlib.sha256(f"{delivery_id}:{lease_id}:dispatch".encode()).hexdigest(),
            "lease_id": lease_id,
            "status": outcome.status,
            "occurred_at": utc_text(self.clock()),
        }
        if outcome.message_id is not None:
            receipt["platform_message_id"] = outcome.message_id
        if outcome.error_code is not None:
            receipt["error_code"] = outcome.error_code
        self.journal.remember(self.account.channel_id, PendingReceipt(delivery_id, receipt))

    async def flush(self) -> None:
        for receipt in self.journal.pending(self.account.channel_id):
            await self.core.receipt(receipt.delivery_id, receipt.body)
            self.journal.published(self.account.channel_id, receipt.body["receipt_id"])
