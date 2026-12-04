"""Discord Bot 的文本频道、私聊、Gateway 收件与 REST 递送。"""

import asyncio
import json
import random
import ssl
from dataclasses import dataclass, field
from datetime import UTC, datetime
from math import isfinite
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener

from wsproto import ConnectionType, WSConnection
from wsproto.events import (
    AcceptConnection,
    CloseConnection,
    Ping,
    RejectConnection,
    TextMessage,
)
from wsproto.events import (
    Request as Upgrade,
)
from wsproto.utilities import RemoteProtocolError

from .models import (
    Account,
    ChannelError,
    Conversation,
    JsonObject,
    PlatformMessage,
    PlatformOutcome,
    instant,
    numeric_id,
)
from .ports import NoRedirects

REST = "https://discord.com/api/v10"
GATEWAY = "wss://gateway.discord.gg"
INTENTS = (1 << 0) | (1 << 9) | (1 << 12) | (1 << 15)


def _rest(token: str, method: str, path: str, body: dict | None) -> tuple[int, object]:
    raw = json.dumps(body).encode() if body is not None else None
    request = Request(
        REST + path,
        data=raw,
        method=method,
        headers={
            "Authorization": f"Bot {token}",
            "Content-Type": "application/json",
            "User-Agent": "DiscordBot (https://github.com/shiina-makotsu/digital-life, 0.2.0)",
        },
    )
    try:
        try:
            response = build_opener(NoRedirects()).open(request, timeout=12)
        except HTTPError as error:
            response = error
        with response:
            code, data = response.status, response.read(2_000_001)
        if len(data) > 2_000_000:
            raise ValueError
        return code, json.loads(data) if data else None
    except (URLError, OSError, ValueError):
        raise ChannelError("Discord REST outcome unavailable") from None


@dataclass(frozen=True)
class DiscordAdapter:
    account: Account
    bot_token: str = field(repr=False)

    def __post_init__(self):
        if (
            self.account.platform != "discord"
            or not self.bot_token
            or any(c.isspace() for c in self.bot_token)
        ):
            raise ValueError("Discord account and Bot token required")

    async def request(self, method, path, body=None):
        return await asyncio.to_thread(_rest, self.bot_token, method, path, body)

    async def verify_account(self):
        status, result = await self.request("GET", "/users/@me")
        if (
            status != 200
            or not isinstance(result, dict)
            or result.get("bot") is not True
            or numeric_id(result.get("id")) != self.account.bot_account_id
        ):
            raise ChannelError("Discord account mismatch")

    async def discover_conversations(self) -> list[JsonObject]:
        found = []
        cursor = None
        for _ in range(20):
            params = {"limit": 200}
            if cursor:
                params["after"] = cursor
            status, guilds = await self.request("GET", "/users/@me/guilds?" + urlencode(params))
            if status != 200 or not isinstance(guilds, list):
                raise ChannelError("Discord guild list unavailable")
            for guild in guilds:
                identifier = numeric_id(guild.get("id")) if isinstance(guild, dict) else None
                if not identifier or int(identifier) <= 0:
                    continue
                status, channels = await self.request("GET", f"/guilds/{identifier}/channels")
                if status == 403:
                    continue
                if status != 200 or not isinstance(channels, list):
                    raise ChannelError("Discord channel list unavailable")
                for channel in channels:
                    chat_id = numeric_id(channel.get("id")) if isinstance(channel, dict) else None
                    if chat_id and int(chat_id) > 0 and channel.get("type") in (0, 5):
                        name = channel.get("name")
                        found.append(
                            {
                                "kind": "channel",
                                "platform_chat_id": chat_id,
                                "title": name[:160] if isinstance(name, str) else "",
                            }
                        )
            if len(guilds) < 200:
                break
            cursor = numeric_id(guilds[-1].get("id")) if isinstance(guilds[-1], dict) else None
            if not cursor:
                break
        return found

    def normalize(self, payload: JsonObject) -> PlatformMessage | None:
        event = payload.get("_discord_event")
        if event not in {"MESSAGE_CREATE", "MESSAGE_UPDATE", "MESSAGE_DELETE"}:
            return None
        chat_id = numeric_id(payload.get("channel_id"))
        message_id = numeric_id(payload.get("id"))
        # Discord 的频道 ID 全局唯一。部分更新事件省略 guild_id，可用已授权的频道 ID 复原路由。
        route = self.account.from_platform("channel", chat_id) or self.account.from_platform(
            "private", chat_id
        )
        if not route or not message_id or int(message_id) <= 0:
            return None
        author = payload.get("author")
        sender = numeric_id(author.get("id")) if isinstance(author, dict) else None
        own = sender == self.account.bot_account_id
        kind = {
            "MESSAGE_CREATE": "created",
            "MESSAGE_UPDATE": "edited",
            "MESSAGE_DELETE": "deleted",
        }[event]
        body = payload.get("content")
        if (
            kind == "created"
            and not own
            and (
                not sender
                or author.get("bot") is True
                or not isinstance(body, str)
                or not body.strip()
            )
        ):
            return None
        if kind == "edited" and not isinstance(body, str):
            return None
        timestamp = (
            payload.get("edited_timestamp") if kind == "edited" else payload.get("timestamp")
        )
        try:
            occurred = (
                instant(timestamp)
                if isinstance(timestamp, str)
                else datetime.fromtimestamp((1420070400000 + (int(message_id) >> 22)) / 1000, UTC)
            )
        except ValueError:
            return None
        source_id = f"discord:{chat_id}:{kind}:{message_id}"
        if kind == "edited":
            source_id += ":" + occurred.isoformat()
        reference = payload.get("message_reference")
        quoted = (
            numeric_id(reference.get("message_id"))
            if isinstance(reference, dict) and numeric_id(reference.get("channel_id")) == chat_id
            else None
        )
        return PlatformMessage(
            route,
            source_id,
            kind,
            message_id,
            sender,
            occurred,
            text=body if isinstance(body, str) else None,
            reply_to=quoted,
            echo=own,
        )

    def prepare(self, route: Conversation, content: JsonObject, reply_to: str | None):
        body = content.get("text")
        if (
            not isinstance(body, str)
            or not body.strip()
            or len(body) > 2000
            or content.get("media_refs")
        ):
            return None
        params = {"content": body, "allowed_mentions": {"parse": [], "replied_user": False}}
        if reply_to:
            params["message_reference"] = {"message_id": reply_to, "fail_if_not_exists": True}
        return f"/channels/{route.platform_chat_id}/messages", params

    async def dispatch(self, action: str, body: JsonObject, echo: str) -> PlatformOutcome:
        if not action.startswith("/channels/") or not action.endswith("/messages"):
            raise ChannelError("Discord send route required")
        # enforce_nonce 让上游能核对短时间内重复提交，无需再次尝试不确定递送。
        status, result = await self.request(
            "POST", action, {**body, "nonce": echo[:24], "enforce_nonce": True}
        )
        message_id = numeric_id(result.get("id")) if isinstance(result, dict) else None
        if status in (200, 201) and message_id:
            return PlatformOutcome("submitted", message_id)
        if status == 429:
            delay = result.get("retry_after", 1) if isinstance(result, dict) else 1
            wait = (
                min(300, max(1, int(delay) + 1))
                if type(delay) in (int, float) and isfinite(delay)
                else 1
            )
            return PlatformOutcome("failed", error_code="rate_limited", retry_after=wait)
        if 400 <= status < 500:
            return PlatformOutcome("failed", error_code="platform_rejected")
        return PlatformOutcome("unknown", error_code="platform_timeout")


class DiscordGateway:
    def __init__(self):
        self.session_id = None
        self.sequence = None
        self.resume_url = GATEWAY

    async def run(self, adapter: DiscordAdapter, ingest):
        parts = urlsplit(self.resume_url)
        if (
            parts.scheme != "wss"
            or not parts.hostname
            or not (
                parts.hostname == "gateway.discord.gg" or parts.hostname.endswith(".discord.gg")
            )
            or parts.username
            or parts.password
            or parts.port not in (None, 443)
        ):
            raise ChannelError("invalid Discord gateway destination")
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(
                parts.hostname,
                443,
                ssl=ssl.create_default_context(),
                server_hostname=parts.hostname,
            ),
            timeout=12,
        )
        wire = WSConnection(ConnectionType.CLIENT)
        heartbeat = None
        ack = True
        chunks = []
        message_size = 0

        def send(event):
            writer.write(wire.send(event))

        def packet(op, data):
            send(TextMessage(data=json.dumps({"op": op, "d": data}, separators=(",", ":"))))

        async def beat(seconds):
            nonlocal ack
            await asyncio.sleep(seconds * random.random())
            while True:
                if not ack:
                    writer.close()
                    return
                ack = False
                packet(1, self.sequence)
                await writer.drain()
                await asyncio.sleep(seconds)

        try:
            send(Upgrade(host=parts.hostname, target="/?v=10&encoding=json"))
            await writer.drain()
            while True:
                data = await asyncio.wait_for(reader.read(65536), timeout=120)
                if not data:
                    raise ChannelError("Discord gateway disconnected")
                wire.receive_data(data)
                for event in wire.events():
                    if isinstance(event, AcceptConnection):
                        continue
                    if isinstance(event, RejectConnection | CloseConnection):
                        if getattr(event, "code", None) in {4007, 4009}:
                            self.session_id, self.sequence = None, None
                        raise ChannelError("Discord gateway closed")
                    if isinstance(event, Ping):
                        send(event.response())
                    if not isinstance(event, TextMessage):
                        continue
                    message_size += len(event.data)
                    if message_size > 2_000_000:
                        raise ChannelError("Discord gateway message too large")
                    chunks.append(event.data)
                    if not event.message_finished:
                        continue
                    update = json.loads("".join(chunks))
                    chunks.clear()
                    message_size = 0
                    op, payload = update.get("op"), update.get("d")
                    if op == 10 and heartbeat is None:
                        interval = float(payload["heartbeat_interval"]) / 1000
                        if not 0 < interval <= 120:
                            raise ChannelError("invalid Discord heartbeat")
                        heartbeat = asyncio.create_task(beat(interval))
                        if self.session_id and self.sequence is not None:
                            packet(
                                6,
                                {
                                    "token": adapter.bot_token,
                                    "session_id": self.session_id,
                                    "seq": self.sequence,
                                },
                            )
                        else:
                            packet(
                                2,
                                {
                                    "token": adapter.bot_token,
                                    "intents": INTENTS,
                                    "properties": {
                                        "os": "python",
                                        "browser": "digital-life",
                                        "device": "digital-life",
                                    },
                                },
                            )
                    elif op == 11:
                        ack = True
                    elif op == 1:
                        packet(1, self.sequence)
                    elif op in (7, 9):
                        if op == 9 and payload is not True:
                            self.session_id, self.sequence = None, None
                        raise ChannelError("Discord gateway requested reconnect")
                    elif op == 0 and isinstance(payload, dict):
                        event_type = update.get("t")
                        if event_type == "READY":
                            user = payload.get("user") or {}
                            if numeric_id(user.get("id")) != adapter.account.bot_account_id:
                                raise ChannelError("Discord gateway account mismatch")
                            self.session_id = payload.get("session_id")
                            self.resume_url = payload.get("resume_gateway_url") or GATEWAY
                        elif event_type in {"MESSAGE_CREATE", "MESSAGE_UPDATE", "MESSAGE_DELETE"}:
                            await ingest({**payload, "_discord_event": event_type})
                        # 只有已经由接入链处理的消息才推进序号，断线恢复可以重放未确认消息。
                        self.sequence = update.get("s")
                    await writer.drain()
        except (RemoteProtocolError, ValueError, KeyError, TypeError, AttributeError) as error:
            raise ChannelError("Discord gateway payload unavailable") from error
        finally:
            if heartbeat:
                heartbeat.cancel()
                await asyncio.gather(heartbeat, return_exceptions=True)
            writer.close()
            await writer.wait_closed()
