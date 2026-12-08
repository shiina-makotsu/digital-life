"""Telegram Bot API webhook, polling, and outbound HTTP adaptation."""

import hmac
import re
from dataclasses import dataclass, field
from typing import Literal

from .models import (
    Account,
    ChannelDiagnosticError,
    ChannelError,
    Conversation,
    JsonObject,
    MediaRegistry,
    MediaResolver,
    PlatformMessage,
    PlatformOutcome,
    numeric_id,
    platform_instant,
)
from .ports import HttpJsonTransport, JsonReply, JsonTransport
from .typing import TypingPulse


def valid_webhook_secret(configured: str, supplied: str | None) -> bool:
    if re.fullmatch(r"[A-Za-z0-9_-]{1,256}", configured) is None or supplied is None:
        return False
    return hmac.compare_digest(configured.encode(), supplied.encode())


def text_units(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


@dataclass(frozen=True)
class TelegramAdapter:
    account: Account
    bot_token: str = field(repr=False)
    transport: JsonTransport = field(default_factory=HttpJsonTransport)
    ingress_mode: Literal["webhook", "polling"] = "webhook"
    register_media: MediaRegistry | None = None
    resolve_media: MediaResolver | None = None

    def __post_init__(self) -> None:
        if self.account.platform != "telegram" or self.ingress_mode not in ("webhook", "polling"):
            raise ValueError("Telegram adapter requires its own account and a single ingress mode")
        if re.fullmatch(r"[1-9][0-9]{0,18}:[A-Za-z0-9_-]+", self.bot_token) is None:
            raise ValueError("Telegram token format invalid")
        if self.bot_token.partition(":")[0] != self.account.bot_account_id:
            raise ValueError("Telegram token does not belong to the configured account")

    def normalize(self, payload: JsonObject) -> PlatformMessage | None:
        update_id = payload.get("update_id")
        if type(update_id) is not int or update_id < 0:
            return None
        key = next(
            (
                name
                for name in ("message", "edited_message", "channel_post", "edited_channel_post")
                if name in payload
            ),
            "",
        )
        edited = key.startswith("edited_")
        message = payload.get(key)
        if not isinstance(message, dict):
            return None
        chat = message.get("chat")
        if not isinstance(chat, dict):
            return None
        chat_type = chat.get("type")
        if chat_type not in ("private", "group", "supergroup", "channel"):
            return None
        chat_id = numeric_id(chat.get("id"))
        topic = numeric_id(message.get("message_thread_id"))
        if "message_thread_id" in message and (topic is None or int(topic) <= 0):
            return None
        route = self.account.from_platform(
            "private"
            if chat_type == "private"
            else "channel"
            if chat_type == "channel"
            else "group",
            chat_id,
            topic,
        )
        message_id = numeric_id(message.get("message_id"))
        occurred_at = platform_instant(message.get("edit_date" if edited else "date"))
        if route is None or message_id is None or int(message_id) <= 0 or occurred_at is None:
            return None
        sender_chat, sender = message.get("sender_chat"), message.get("from")
        try_sender = sender_chat if isinstance(sender_chat, dict) else sender
        sender_id = numeric_id(try_sender.get("id")) if isinstance(try_sender, dict) else None
        if sender_id is None and not edited:
            return None
        if isinstance(sender_chat, dict) and sender_id is not None:
            sender_id = f"telegram:sender-chat:{sender_id}"
        event_id = f"telegram:{update_id}"
        kind = "edited" if edited else "created"
        if sender_id == self.account.bot_account_id:
            return PlatformMessage(
                route, event_id, kind, message_id, sender_id, occurred_at, echo=True
            )
        text = message.get("text", message.get("caption"))
        text = text if isinstance(text, str) else None
        document = message.get("document")
        filename = document.get("file_name") if isinstance(document, dict) else None
        names = (filename,) if isinstance(filename, str) and 0 < len(filename) <= 160 else ()
        media = []
        if self.register_media:
            for name in ("photo", "document", "video", "voice", "audio", "animation", "sticker"):
                data = message.get(name)
                if isinstance(data, list) and data:
                    data = data[-1]  # Telegram photo size variants describe the same media
                if isinstance(data, dict) and isinstance(data.get("file_id"), str):
                    reference = self.register_media(
                        self.account, route, event_id, {"type": name, "data": data}
                    )
                    if reference:
                        media.append(reference)
        if not edited and not (text or "").strip() and not media and not names:
            return None
        reply_to = None
        quoted = message.get("reply_to_message")
        # External replies are intentionally excluded from this scoped contract.
        if isinstance(quoted, dict) and isinstance(quoted.get("chat"), dict):
            if numeric_id(quoted["chat"].get("id")) == chat_id:
                reply_to = numeric_id(quoted.get("message_id"))
        return PlatformMessage(
            route,
            event_id,
            kind,
            message_id,
            sender_id,
            occurred_at,
            text=text,
            media_refs=tuple(media),
            reply_to=reply_to,
            attachment_names=names,
        )

    def prepare(
        self, route: Conversation, content: JsonObject, reply_to: str | None
    ) -> tuple[str, JsonObject] | None:
        text = content.get("text")
        if text is not None and not isinstance(text, str):
            return None
        destination: JsonObject = {"chat_id": int(route.platform_chat_id)}
        if route.topic_id is not None:
            destination["message_thread_id"] = int(route.topic_id)
        if reply_to:
            if numeric_id(reply_to) is None or int(reply_to) <= 0:
                return None
            destination["reply_parameters"] = {"message_id": int(reply_to)}
        refs = content.get("media_refs")
        if refs:
            if not isinstance(refs, list) or len(refs) != 1 or self.resolve_media is None:
                return None
            file_id = self.resolve_media(self.account, route, refs[0])
            if not isinstance(file_id, str) or re.fullmatch(r"[A-Za-z0-9_-]+", file_id) is None:
                return None  # never let a text or media URL become a provider fetch
            if text is not None and text_units(text) > 1024:
                return None
            destination["photo"] = file_id
            if text is not None:
                destination["caption"] = text
            return "sendPhoto", destination
        if not text or not text.strip() or text_units(text) > 4096:
            return None
        return "sendMessage", {**destination, "text": text}

    async def _request(self, method: str, body: JsonObject) -> JsonReply:
        try:
            return await self.transport.post(
                f"https://api.telegram.org/bot{self.bot_token}/{method}", body, {}
            )
        except (ChannelError, OSError, TimeoutError):
            raise ChannelError("Telegram request could not be confirmed") from None

    async def verify_account(self) -> None:
        reply = await self._request("getMe", {})
        if reply.status in (401, 403):
            raise ChannelDiagnosticError("telegram_token_rejected")
        data = reply.payload.get("result")
        if (
            reply.status != 200
            or reply.payload.get("ok") is not True
            or not isinstance(data, dict)
            or numeric_id(data.get("id")) != self.account.bot_account_id
            or data.get("is_bot") is not True
        ):
            raise ChannelDiagnosticError("telegram_account_unverified")

    async def verify_ingress(self, expected_webhook: str | None = None) -> None:
        reply = await self._request("getWebhookInfo", {})
        data = reply.payload.get("result")
        if reply.status != 200 or reply.payload.get("ok") is not True or not isinstance(data, dict):
            raise ChannelDiagnosticError("telegram_webhook_info_unavailable")
        current = data.get("url")
        if not isinstance(current, str):
            raise ChannelDiagnosticError("telegram_webhook_info_unavailable")
        if self.ingress_mode == "polling" and current:
            raise ChannelDiagnosticError("telegram_webhook_already_registered")
        if self.ingress_mode == "webhook" and not current:
            raise ChannelDiagnosticError("telegram_webhook_not_registered")
        if (
            self.ingress_mode == "webhook"
            and expected_webhook is not None
            and current != expected_webhook
        ):
            raise ChannelDiagnosticError("telegram_webhook_mismatch")

    async def poll(self, offset: int) -> list[JsonObject]:
        if self.ingress_mode != "polling":
            raise ChannelError("Telegram polling is disabled for this account")
        reply = await self._request(
            "getUpdates",
            {
                "offset": offset,
                "timeout": 8,
                "allowed_updates": [
                    "message",
                    "edited_message",
                    "channel_post",
                    "edited_channel_post",
                    "my_chat_member",
                ],
            },
        )
        if reply.status == 409:
            raise ChannelDiagnosticError("telegram_polling_conflict")
        updates = reply.payload.get("result")
        if (
            reply.status != 200
            or reply.payload.get("ok") is not True
            or not isinstance(updates, list)
            or any(
                not isinstance(item, dict)
                or type(item.get("update_id")) is not int
                or item["update_id"] < 0
                for item in updates
            )
        ):
            raise ChannelError("Telegram polling result is unavailable")
        return sorted(updates, key=lambda item: item["update_id"])

    async def typing(self, route: Conversation, pulse: TypingPulse) -> None:
        if route.kind == "channel":
            return
        body = {"chat_id": int(route.platform_chat_id), "action": "typing"}
        if route.topic_id is not None:
            body["message_thread_id"] = int(route.topic_id)
        url = f"https://api.telegram.org/bot{self.bot_token}/sendChatAction"
        try:
            if isinstance(self.transport, HttpJsonTransport):
                reply = await self.transport.post_guarded(url, body, pulse.submit)
            elif pulse.submit():
                reply = await self.transport.post(url, body, {})
            else:
                return
        except (OSError, ChannelError, TimeoutError):
            raise ChannelError("Telegram typing request could not be confirmed") from None
        if reply is not None and (reply.status != 200 or reply.payload.get("ok") is not True):
            raise ChannelError("Telegram typing request was rejected")

    async def dispatch(self, action: str, body: JsonObject, echo: str) -> PlatformOutcome:
        if action not in ("sendMessage", "sendPhoto"):
            raise ChannelError("unsupported Telegram send action")
        reply = await self._request(action, body)
        data = reply.payload.get("result")
        if reply.status == 200 and reply.payload.get("ok") is True and isinstance(data, dict):
            message_id = numeric_id(data.get("message_id"))
            if message_id is not None and int(message_id) > 0:
                chat = data.get("chat")
                if isinstance(chat, dict) and numeric_id(chat.get("id")) != numeric_id(
                    body["chat_id"]
                ):
                    return PlatformOutcome("unknown", error_code="telegram_reply_chat_mismatch")
                return PlatformOutcome("submitted", message_id=message_id)
        code = reply.payload.get("error_code")
        if reply.payload.get("ok") is False and type(code) is int and 400 <= code < 500:
            if code == 429:
                parameters = reply.payload.get("parameters")
                delay = parameters.get("retry_after") if isinstance(parameters, dict) else None
                return PlatformOutcome(
                    "failed",
                    error_code="telegram_rate_limited",
                    retry_after=delay if type(delay) is int and 0 < delay <= 86400 else 1,
                )
            return PlatformOutcome("failed", error_code="telegram_rejected")
        return PlatformOutcome("unknown", error_code="telegram_uncertain")
