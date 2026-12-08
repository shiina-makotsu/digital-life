"""Account bindings, normalized platform events and transport results."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

JsonObject = dict[str, object]
Clock = Callable[[], datetime]
Platform = Literal["onebot", "telegram", "discord"]
EventKind = Literal["created", "edited", "deleted"]


class ChannelError(RuntimeError):
    """An adapter boundary was unavailable or returned an invalid response."""


class ChannelDiagnosticError(ChannelError):
    """A stable, publishable diagnosis that contains no platform response or credentials."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def utc_clock() -> datetime:
    return datetime.now(UTC)


def instant(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError("expected an RFC 3339 timestamp")
    result = datetime.fromisoformat(value)
    if result.tzinfo is None:
        raise ValueError("timestamp must have a timezone")
    return result.astimezone(UTC)


def utc_text(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("timestamp must have a timezone")
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def platform_instant(value: object) -> datetime | None:
    if type(value) is not int or not 0 <= value <= 253402300799:
        return None
    return datetime(1970, 1, 1, tzinfo=UTC) + timedelta(seconds=value)


def numeric_id(value: object) -> str | None:
    if type(value) is int:
        value = str(value)
    if not isinstance(value, str) or re.fullmatch(r"-?(?:0|[1-9][0-9]{0,18})", value) is None:
        return None
    number = int(value)
    return str(number) if -(2**63) <= number <= 2**63 - 1 else None


@dataclass(frozen=True)
class Conversation:
    conversation_id: str
    kind: Literal["private", "group", "channel"]
    platform_chat_id: str
    topic_id: str | None = None
    allow_outbound: bool = False
    allow_proactive: bool = False
    private_established: bool = False

    def __post_init__(self) -> None:
        if (
            not self.conversation_id.strip()
            or len(self.conversation_id.encode()) > 512
            or self.kind not in ("private", "group", "channel")
            or numeric_id(self.platform_chat_id) != self.platform_chat_id
            or self.platform_chat_id == "0"
            or (self.kind == "private" and self.platform_chat_id.startswith("-"))
            or (
                self.topic_id is not None
                and (numeric_id(self.topic_id) != self.topic_id or int(self.topic_id) <= 0)
            )
        ):
            raise ValueError("invalid conversation binding")
        if self.allow_proactive and not self.allow_outbound:
            raise ValueError("proactive chat requires outbound permission")
        if self.private_established and self.kind != "private":
            raise ValueError("private establishment applies only to private conversations")


@dataclass(frozen=True)
class Account:
    character_id: str
    channel_id: str
    platform: Platform
    bot_account_id: str
    routes: tuple[Conversation, ...]

    def __post_init__(self) -> None:
        if (
            not self.character_id.strip()
            or not self.channel_id.strip()
            or len(self.channel_id.encode()) > 512
            or self.platform not in ("onebot", "telegram", "discord")
            or numeric_id(self.bot_account_id) != self.bot_account_id
            or int(self.bot_account_id) <= 0
        ):
            raise ValueError("invalid channel account")
        keys = {(route.kind, route.platform_chat_id, route.topic_id) for route in self.routes}
        ids = {route.conversation_id for route in self.routes}
        if len(keys) != len(self.routes) or len(ids) != len(self.routes):
            raise ValueError("conversation bindings must be unique")
        if self.platform == "onebot" and any(
            route.topic_id is not None or int(route.platform_chat_id) <= 0 for route in self.routes
        ):
            raise ValueError("OneBot requires positive chat IDs without topics")

    def from_platform(
        self, kind: str, chat_id: str | None, topic_id: str | None = None
    ) -> Conversation | None:
        return next(
            (
                route
                for route in self.routes
                if (route.kind, route.platform_chat_id, route.topic_id) == (kind, chat_id, topic_id)
            ),
            None,
        )

    def to_platform(self, conversation_id: object) -> Conversation | None:
        return next(
            (route for route in self.routes if route.conversation_id == conversation_id), None
        )


@dataclass(frozen=True)
class PlatformMessage:
    route: Conversation
    event_id: str
    kind: EventKind
    message_id: str
    sender_id: str | None
    occurred_at: datetime
    text: str | None = None
    media_refs: tuple[str, ...] = ()
    reply_to: str | None = None
    echo: bool = False
    attachment_names: tuple[str, ...] = ()

    def inbound(self, account: Account) -> JsonObject:
        content = {"text": self.text, "media_refs": list(self.media_refs)}
        if self.attachment_names:
            content["attachment_names"] = list(self.attachment_names)
        body: JsonObject = {
            "channel_id": account.channel_id,
            "conversation_id": self.route.conversation_id,
            "source_event_id": self.event_id,
            "kind": self.kind,
            "platform_message_id": self.message_id,
            "sender_id": self.sender_id,
            "occurred_at": utc_text(self.occurred_at),
            "content": content,
        }
        if self.reply_to:
            body["reply_to_platform_message_id"] = self.reply_to
        return body


@dataclass(frozen=True)
class PlatformOutcome:
    status: Literal["submitted", "delivered", "failed", "unknown"]
    message_id: str | None = None
    error_code: str | None = None
    retry_after: int | None = None


# Registration is supplied by the deployment. The adapter never accepts raw platform URLs as refs.
MediaRegistry = Callable[[Account, Conversation, str, JsonObject], str | None]
MediaResolver = Callable[[Account, Conversation, str], str | None]
