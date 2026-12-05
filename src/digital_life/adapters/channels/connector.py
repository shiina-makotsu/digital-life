"""Route-safe ingress and claimed outbound dispatch.

The connector can be driven by an independent service or by a synthetic test. It
never starts a platform request without a core lease and one-time dispatch permission.
The receipt journal is independent from the delivery lease to allow retrying publication
after a successful external call, even when the connector has since been disabled.
"""

import asyncio
import hashlib
import json
import sqlite3
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Protocol
from uuid import uuid4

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
    numeric_id,
    utc_clock,
    utc_text,
)
from .ports import CoreGateway, CoreRejectedError, PlatformAdapter
from .telegram import TelegramAdapter
from .typing import TypingPulse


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
    def load(self, channel_id: str, at: datetime | None = None) -> int: ...

    def save(self, channel_id: str, next_offset: int, at: datetime | None = None) -> None: ...


TELEGRAM_IDLE_RESET = timedelta(days=6)
TYPING_FIRST_CHECK_SECONDS = 0.35
TYPING_SEARCH_SECONDS = 0.75
TYPING_HEARTBEAT_SECONDS = 3.0


class SqliteOffsetStore:
    """A Telegram account's persistent next offset; advances only after handling each update."""

    def __init__(self, path: Path) -> None:
        self.path = path
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("""
                CREATE TABLE IF NOT EXISTS telegram_offsets (
                    channel_id TEXT PRIMARY KEY, next_offset INTEGER NOT NULL,
                    arrived_at REAL
                )
            """)
            columns = connection.execute("PRAGMA table_info(telegram_offsets)").fetchall()
            if not any(column[1] == "arrived_at" for column in columns):
                connection.execute("ALTER TABLE telegram_offsets ADD COLUMN arrived_at REAL")

    def load(self, channel_id: str, at: datetime | None = None) -> int:
        with closing(sqlite3.connect(self.path)) as connection:
            row = connection.execute(
                "SELECT next_offset, arrived_at FROM telegram_offsets WHERE channel_id = ?",
                (channel_id,),
            ).fetchone()
        if not row:
            return 0
        # 平台长时间空闲后可能换到较小的 update_id。提前清掉查询门槛，避免确认掉尚未收到的新事件。
        if at is not None and (row[1] is None or row[1] <= (at - TELEGRAM_IDLE_RESET).timestamp()):
            return 0
        return row[0]

    def save(self, channel_id: str, next_offset: int, at: datetime | None = None) -> None:
        if type(next_offset) is not int or next_offset < 0:
            raise ValueError("invalid Telegram offset")
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute(
                """
                INSERT INTO telegram_offsets (channel_id, next_offset, arrived_at) VALUES (?, ?, ?)
                ON CONFLICT (channel_id) DO UPDATE
                SET next_offset = CASE
                        WHEN excluded.arrived_at IS NOT NULL AND (telegram_offsets.arrived_at IS NULL
                             OR telegram_offsets.arrived_at <= ?) THEN excluded.next_offset
                        ELSE MAX(telegram_offsets.next_offset, excluded.next_offset) END,
                    arrived_at = COALESCE(MAX(telegram_offsets.arrived_at, excluded.arrived_at),
                                          excluded.arrived_at, telegram_offsets.arrived_at)
            """,
                (
                    channel_id,
                    next_offset,
                    at.timestamp() if at else None,
                    (at - TELEGRAM_IDLE_RESET).timestamp() if at else None,
                ),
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
        directory_enabled: bool = False,
    ) -> None:
        self.platform = platform
        self.core = core
        self.journal = journal
        self.clock = clock
        self.enabled = enabled
        self.history = history
        self.known_reply = known_reply
        self.on_echo = on_echo
        self.directory_enabled = directory_enabled
        self.directory_lock = asyncio.Lock()
        self.directory_observed: dict[tuple, str] = {}
        self.directory_initial = tuple(
            {
                "conversation_id": route.conversation_id,
                "kind": route.kind,
                "platform_chat_id": route.platform_chat_id,
                "topic_id": route.topic_id,
            }
            for route in platform.account.routes
        )
        self.established: set[str] = set()
        self.message_keys: OrderedDict[tuple[str, str], None] = OrderedDict()
        self.resume_after: datetime | None = None
        self.delivery_lock = asyncio.Lock()
        self.typing_pulses: dict[str, TypingPulse] = {}
        self.inbound_revision = 0
        self.route_revisions: OrderedDict[str, int] = OrderedDict()

    @property
    def account(self) -> Account:
        return self.platform.account

    async def sync_directory(self, observations=()) -> None:
        if not self.directory_enabled:
            return
        async with self.directory_lock:
            # 先同步启动配置，随后登记目录发现项。以核心回传的已授权路由为准。
            rows = [*self.directory_initial, *observations]
            result = None
            for start in range(0, max(1, len(rows)), 2000):
                result = await self.core.sync_directory(
                    {
                        "channel_id": self.account.channel_id,
                        "account_id": self.account.bot_account_id,
                        "platform": self.account.platform,
                        "entries": rows[start : start + 2000],
                    }
                )
            routes = tuple(
                Conversation(
                    row["conversation_id"],
                    row["kind"],
                    row["platform_chat_id"],
                    row["topic_id"],
                    allow_outbound=True,
                    allow_proactive=result["allow_proactive"],
                )
                for row in result["routes"]
            )
            self.platform = replace(self.platform, account=replace(self.account, routes=routes))
            for route_id, pulse in self.typing_pulses.items():
                if self.account.to_platform(route_id) is None:
                    pulse.close()
            self.directory_initial = ()

    async def refresh_conversations(self) -> None:
        if not self.directory_enabled:
            return
        discover = getattr(self.platform, "discover_conversations", None)
        await self.sync_directory(await discover() if discover else ())

    def observed_conversation(self, event: JsonObject) -> dict | None:
        platform = self.account.platform
        if platform == "telegram":
            source = next(
                (
                    item
                    for name in (
                        "message",
                        "edited_message",
                        "channel_post",
                        "edited_channel_post",
                        "my_chat_member",
                    )
                    if isinstance(item := event.get(name), dict)
                ),
                None,
            )
            if source is None or type(event.get("update_id")) is not int:
                return None
            chat = source.get("chat")
            if not isinstance(chat, dict):
                return None
            kind = {
                "private": "private",
                "group": "group",
                "supergroup": "group",
                "channel": "channel",
            }.get(chat.get("type"))
            chat_id = numeric_id(chat.get("id"))
            topic = numeric_id(source.get("message_thread_id"))
            title = chat.get("title") or chat.get("first_name")
        elif platform == "discord":
            if event.get("_discord_event") != "MESSAGE_CREATE":
                return None
            chat_id, topic = numeric_id(event.get("channel_id")), None
            kind = "channel" if event.get("guild_id") else "private"
            title = ""
        else:
            if (
                numeric_id(event.get("self_id")) != self.account.bot_account_id
                or event.get("post_type") != "message"
                or event.get("anonymous")
            ):
                return None
            kind, topic = event.get("message_type"), None
            if kind == "private" and event.get("sub_type") != "friend":
                return None
            chat_id = numeric_id(event.get("group_id" if kind == "group" else "user_id"))
            title = ""
            kind = kind if kind in ("group", "private") else None
        if not kind or chat_id in (None, "0") or (kind == "private" and int(chat_id) < 0):
            return None
        return {
            "kind": kind,
            "platform_chat_id": chat_id,
            "topic_id": topic,
            "title": title[:160] if isinstance(title, str) else "",
        }

    async def ingest(self, event: JsonObject) -> JsonObject | None:
        if not self.enabled:
            return None
        if self.directory_enabled and (observation := self.observed_conversation(event)):
            key = (observation["kind"], observation["platform_chat_id"], observation["topic_id"])
            if self.directory_observed.get(key) != observation["title"]:
                await self.sync_directory([observation])
                if len(self.directory_observed) >= 4096:
                    self.directory_observed.clear()
                self.directory_observed[key] = observation["title"]
        normalized = self.platform.normalize(event)
        if normalized is None:
            return None
        if normalized.echo:
            if self.on_echo is not None:
                await self.on_echo(self.account, normalized)
            return None
        try:
            accepted = await self.core.inbound(normalized.inbound(self.account))
        except CoreRejectedError as error:
            if not self.directory_enabled or error.status != 404:
                raise
            # 白名单可能刚刚关闭。旧连接器缓存无权继续提交，也不阻塞平台更新游标。
            return None
        route_id = normalized.route.conversation_id
        if not accepted["duplicate"] and isinstance(self.platform, TelegramAdapter):
            self.inbound_revision += 1
            self.route_revisions[route_id] = self.inbound_revision
            self.route_revisions.move_to_end(route_id)
            if len(self.route_revisions) > 4096:
                self.route_revisions.popitem(last=False)
            if pulse := self.typing_pulses.get(route_id):
                pulse.close()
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
        offset = store.load(channel_id, self.clock())
        for event in await self.platform.poll(offset):
            event_id = event["update_id"]
            if event_id < offset:
                continue
            await self.ingest(event)
            offset = event_id + 1
            store.save(channel_id, offset, self.clock())

    async def deliver_once(self, limit: int = 1) -> None:
        if type(limit) is not int or not 1 <= limit <= 20:
            raise ValueError("claim limit must be within 1–20")
        async with self.delivery_lock:
            await self.flush()
            if not self.available:
                return
            for task in await self._claim(limit):
                if not self.available:
                    break
                await self.dispatch_task(task)
            await self.flush()

    async def _claim(self, limit: int) -> list[JsonObject]:
        if not isinstance(self.platform, TelegramAdapter) or not hasattr(
            self.core, "reply_activity"
        ):
            return await self.core.claim(self.account.channel_id, limit)
        claim_id = uuid4().hex
        watcher = asyncio.create_task(self._watch_reply_activity(claim_id))
        try:
            return await self.core.claim(self.account.channel_id, limit, claim_id=claim_id)
        finally:
            # 领取返回后才会申请并提交最终递送。异常、取消和连接中断走同一收尾路径。
            for pulse in self.typing_pulses.values():
                pulse.close()
            watcher.cancel()
            await asyncio.gather(watcher, return_exceptions=True)

    async def _watch_reply_activity(self, claim_id: str) -> None:
        await asyncio.sleep(TYPING_FIRST_CHECK_SECONDS)
        while self.available:
            revision = self.inbound_revision
            try:
                rounds = await self.core.reply_activity(self.account.channel_id, claim_id)
                for active in rounds:
                    await self._pulse(active, revision)
            except (ChannelError, TimeoutError, OSError):
                return  # 输入提示失败不改变发送、租约或模型结果。
            await asyncio.sleep(TYPING_HEARTBEAT_SECONDS if rounds else TYPING_SEARCH_SECONDS)

    async def _pulse(self, active: JsonObject, revision: int) -> None:
        route_id = active["conversation_id"]
        route = self.account.to_platform(route_id)
        remaining = (instant(active["until"]) - self.clock()).total_seconds()
        if (
            not self.available
            or route is None
            or not self._route_allowed(route, active["reply_to_platform_message_id"])
            or self.route_revisions.get(route_id, 0) > revision
            or remaining <= 0
        ):
            return
        pulse = TypingPulse(active["generation"], remaining)
        self.typing_pulses[route_id] = pulse
        try:
            await self.platform.typing(route, pulse)
        except asyncio.CancelledError:
            pulse.close()
            raise
        else:
            pulse.finish()
        finally:
            pulse.close()
            self.typing_pulses.pop(route_id, None)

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
