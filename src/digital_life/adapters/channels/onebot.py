"""OneBot v11 event normalization and message commands."""

import hashlib
import hmac
from dataclasses import dataclass, field
from typing import Protocol
from uuid import uuid4

from .models import (
    Account,
    ChannelDiagnosticError,
    ChannelError,
    Conversation,
    JsonObject,
    MediaRegistry,
    PlatformMessage,
    PlatformOutcome,
    numeric_id,
    platform_instant,
)
from .ports import HttpJsonTransport, JsonTransport, service_endpoint


class OneBotTransport(Protocol):
    async def request(self, action: str, params: JsonObject, echo: str) -> JsonObject: ...


@dataclass(frozen=True)
class OneBotHttpTransport:
    base_url: str
    access_token: str = field(repr=False)
    transport: JsonTransport = field(default_factory=HttpJsonTransport)

    def __post_init__(self) -> None:
        service_endpoint(self.base_url)
        if not self.access_token or any(character.isspace() for character in self.access_token):
            raise ValueError("OneBot HTTP requires an access token")

    async def request(self, action: str, params: JsonObject, echo: str) -> JsonObject:
        if action not in (
            "send_private_msg",
            "send_group_msg",
            "get_login_info",
            "get_friend_list",
            "get_group_list",
        ):
            raise ChannelError("unsupported OneBot HTTP action")
        reply = await self.transport.post(
            f"{service_endpoint(self.base_url)}/{action}",
            params,
            {"Authorization": f"Bearer {self.access_token}"},
        )
        if reply.status != 200:
            raise ChannelError("OneBot HTTP outcome could not be confirmed")
        return reply.payload


def valid_http_signature(secret: bytes, body: bytes, signature: str | None) -> bool:
    if not secret or signature is None:
        return False
    expected = b"sha1=" + hmac.digest(secret, body, "sha1").hex().encode()
    return hmac.compare_digest(expected, signature.encode())


@dataclass(frozen=True)
class OneBotAdapter:
    account: Account
    transport: OneBotTransport
    register_media: MediaRegistry | None = None

    def __post_init__(self) -> None:
        if self.account.platform != "onebot":
            raise ValueError("OneBot adapter requires a OneBot account")

    def normalize(self, payload: JsonObject) -> PlatformMessage | None:
        if numeric_id(payload.get("self_id")) != self.account.bot_account_id:
            return None
        occurred_at = platform_instant(payload.get("time"))
        message_id = numeric_id(payload.get("message_id"))
        if occurred_at is None or message_id in (None, "0"):
            return None
        post_type = payload.get("post_type")
        recall = post_type == "notice" and payload.get("notice_type") in (
            "friend_recall",
            "group_recall",
        )
        if post_type not in ("message", "message_sent") and not recall:
            return None
        sender = numeric_id(payload.get("user_id"))
        if sender in ("0",) or (sender is None and not recall):
            return None
        echo = not recall and (post_type == "message_sent" or sender == self.account.bot_account_id)
        if recall:
            kind = "group" if payload["notice_type"] == "group_recall" else "private"
        else:
            kind = payload.get("message_type")
        if kind == "private":
            if not recall and not echo and payload.get("sub_type") != "friend":
                return None  # temporary group/private sessions are not in the v1 profile
            chat_id = numeric_id(payload.get("target_id")) if echo else sender
        elif kind == "group":
            if not recall and (payload.get("sub_type") == "anonymous" or payload.get("anonymous")):
                return None
            chat_id = numeric_id(payload.get("group_id"))
        else:
            return None
        route = self.account.from_platform(kind, chat_id)
        if route is None:
            return None
        if echo and sender != self.account.bot_account_id:
            return None
        event_kind = "deleted" if recall else "created"
        route_key = hashlib.sha256(route.conversation_id.encode()).hexdigest()
        event_id = f"onebot:{route_key}:{event_kind}:{message_id}"
        if echo or recall:
            return PlatformMessage(
                route, event_id, event_kind, message_id, sender, occurred_at, echo=echo
            )
        segments = payload.get("message")
        if isinstance(segments, str):
            if "[CQ:" in segments:
                return None  # configure array segments for CQ metadata
            segments = [{"type": "text", "data": {"text": segments}}]
        if not isinstance(segments, list):
            return None
        fragments, media = [], []
        filenames = []
        reply_to = None
        for segment in segments:
            if not isinstance(segment, dict) or not isinstance(segment.get("data"), dict):
                continue
            name, data = segment.get("type"), segment["data"]
            if name == "file" and len(filenames) < 8:
                filename = data.get("name") or data.get("file")
                if isinstance(filename, str) and 0 < len(filename) <= 160:
                    filenames.append(filename)
            if name == "text" and isinstance(data.get("text"), str):
                fragments.append(data["text"])
            elif name == "reply" and reply_to is None:
                reply_to = numeric_id(data.get("id"))
            elif self.register_media and name in ("image", "record", "video", "file"):
                reference = self.register_media(self.account, route, event_id, segment)
                if reference:
                    media.append(reference)
        text = "".join(fragments)
        if not text.strip() and not media and not filenames:
            return None
        return PlatformMessage(
            route,
            event_id,
            event_kind,
            message_id,
            sender,
            occurred_at,
            text=text or None,
            media_refs=tuple(media),
            reply_to=reply_to,
            attachment_names=tuple(filenames),
        )

    def prepare(
        self, route: Conversation, content: JsonObject, reply_to: str | None
    ) -> tuple[str, JsonObject] | None:
        text = content.get("text")
        if not isinstance(text, str) or not text.strip() or content.get("media_refs"):
            return None
        message = [{"type": "text", "data": {"text": text}}]
        if reply_to:
            message.insert(0, {"type": "reply", "data": {"id": reply_to}})
        if route.kind == "private":
            return "send_private_msg", {"user_id": int(route.platform_chat_id), "message": message}
        return "send_group_msg", {"group_id": int(route.platform_chat_id), "message": message}

    async def discover_conversations(self) -> list[JsonObject]:
        found = []
        for action, kind, key, label in (
            ("get_friend_list", "private", "user_id", "nickname"),
            ("get_group_list", "group", "group_id", "group_name"),
        ):
            response = await self.transport.request(action, {}, uuid4().hex)
            rows = response.get("data")
            if response.get("retcode") != 0 or not isinstance(rows, list):
                raise ChannelError("OneBot conversation list unavailable")
            for row in rows:
                identifier = numeric_id(row.get(key)) if isinstance(row, dict) else None
                if identifier and int(identifier) > 0:
                    title = row.get(label)
                    found.append(
                        {
                            "kind": kind,
                            "platform_chat_id": identifier,
                            "title": title[:160] if isinstance(title, str) else "",
                        }
                    )
        return found

    async def verify_account(self) -> None:
        reply = await self.transport.request("get_login_info", {}, uuid4().hex)
        data = reply.get("data")
        if (
            reply.get("status") != "ok"
            or reply.get("retcode") != 0
            or not isinstance(data, dict)
            or numeric_id(data.get("user_id")) != self.account.bot_account_id
        ):
            raise ChannelDiagnosticError("onebot_account_mismatch")

    async def dispatch(self, action: str, body: JsonObject, echo: str) -> PlatformOutcome:
        reply = await self.transport.request(action, body, echo)
        if "echo" in reply and reply["echo"] != echo:
            return PlatformOutcome("unknown", error_code="onebot_echo_mismatch")
        data = reply.get("data")
        code = reply.get("retcode")
        if (
            reply.get("status") == "ok"
            and type(code) is int
            and code == 0
            and isinstance(data, dict)
        ):
            message_id = numeric_id(data.get("message_id"))
            if message_id not in (None, "0"):
                return PlatformOutcome("submitted", message_id=message_id)
        if reply.get("status") == "failed" and type(code) is int and code != 0:
            return PlatformOutcome("failed", error_code="onebot_rejected")
        return PlatformOutcome("unknown", error_code="onebot_uncertain")
