"""Common core/platform ports with an HTTPS JSON transport."""

import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from digital_life.contracts import accepts_schema

from .models import (
    Account,
    ChannelError,
    Conversation,
    JsonObject,
    PlatformMessage,
    PlatformOutcome,
)


class CoreGateway(Protocol):
    async def inbound(self, payload: JsonObject) -> JsonObject: ...

    async def claim(self, channel_id: str, limit: int) -> list[JsonObject]: ...

    async def begin(self, delivery_id: str, lease_id: str) -> JsonObject: ...

    async def receipt(self, delivery_id: str, body: JsonObject) -> JsonObject: ...


class PlatformAdapter(Protocol):
    account: Account

    def normalize(self, payload: JsonObject) -> PlatformMessage | None: ...

    def prepare(
        self, route: Conversation, content: JsonObject, reply_to: str | None
    ) -> tuple[str, JsonObject] | None: ...

    async def dispatch(self, action: str, body: JsonObject, echo: str) -> PlatformOutcome: ...


class CoreRejectedError(ChannelError):
    def __init__(self, status: int) -> None:
        self.status = status
        super().__init__(f"core rejected request ({status})")


@dataclass(frozen=True)
class JsonReply:
    status: int
    payload: JsonObject


class JsonTransport(Protocol):
    async def post(self, url: str, payload: JsonObject, headers: dict[str, str]) -> JsonReply: ...


def service_endpoint(url: str) -> str:
    parts = urlsplit(url)
    if (
        not parts.hostname
        or parts.username is not None
        or parts.password is not None
        or parts.query
        or parts.fragment
        or (
            parts.scheme != "https"
            and not (parts.scheme == "http" and parts.hostname in ("localhost", "127.0.0.1", "::1"))
        )
    ):
        raise ValueError("service URL must use HTTPS or loopback HTTP")
    return url.rstrip("/")


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@dataclass(frozen=True)
class HttpJsonTransport:
    timeout_seconds: float = 15.0
    max_response_bytes: int = 2_000_000

    def __post_init__(self) -> None:
        if not 0 < self.timeout_seconds <= 60 or self.max_response_bytes < 1:
            raise ValueError("invalid HTTP limits")

    async def post(self, url: str, payload: JsonObject, headers: dict[str, str]) -> JsonReply:
        return await asyncio.to_thread(self._post, url, payload, headers)

    async def post_guarded(
        self, url: str, payload: JsonObject, allow: Callable[[], bool]
    ) -> JsonReply | None:
        return await asyncio.to_thread(self._request, self._body_request(url, payload, {}), allow)

    async def get(self, url: str, headers: dict[str, str]) -> JsonReply:
        return await asyncio.to_thread(
            self._request, Request(service_endpoint(url), headers=headers)
        )

    def _post(self, url: str, payload: JsonObject, headers: dict[str, str]) -> JsonReply:
        return self._request(self._body_request(url, payload, headers))

    @staticmethod
    def _body_request(url: str, payload: JsonObject, headers: dict[str, str]) -> Request:
        return Request(
            service_endpoint(url),
            data=json.dumps(payload, ensure_ascii=False).encode(),
            headers={"Content-Type": "application/json", **headers},
            method="POST",
        )

    def _request(
        self, request: Request, allow: Callable[[], bool] | None = None
    ) -> JsonReply | None:
        try:
            try:
                opener = build_opener(NoRedirects())
                # 在线程真正提交请求前复核，避免排队中的心跳越过已经结束的轮次。
                if allow is not None and not allow():
                    return None
                response = opener.open(request, timeout=self.timeout_seconds)
            except HTTPError as error:
                response = error
            with response:
                raw = response.read(self.max_response_bytes + 1)
                status = response.code
            if len(raw) > self.max_response_bytes:
                raise ChannelError("HTTP response exceeded configured limit")
            decoded = json.loads(raw) if raw else {}
            return JsonReply(status, decoded if isinstance(decoded, dict) else {})
        except (OSError, URLError, ValueError):
            # Do not include request URLs or headers. Some services authenticate via the URL.
            raise ChannelError("HTTP request could not be confirmed") from None


@dataclass(frozen=True)
class CoreApiGateway:
    base_url: str
    character_id: str
    token: str = field(repr=False)
    transport: JsonTransport = field(default_factory=HttpJsonTransport)

    def __post_init__(self) -> None:
        service_endpoint(self.base_url)
        if not self.character_id or not self.token or any(ch.isspace() for ch in self.token):
            raise ValueError("core credentials and character are required")

    async def _post(self, path: str, payload: JsonObject, status: int, schema: str) -> JsonObject:
        root = service_endpoint(self.base_url)
        character = quote(self.character_id, safe="")
        reply = await self.transport.post(
            f"{root}/v1/characters/{character}{path}",
            payload,
            {"Authorization": f"Bearer {self.token}"},
        )
        if reply.status != status:
            raise CoreRejectedError(reply.status)
        if not accepts_schema(schema, reply.payload):
            raise ChannelError("core returned an invalid response")
        return reply.payload

    async def inbound(self, payload: JsonObject) -> JsonObject:
        return await self._post("/messages/inbound", payload, 202, "EventAccepted")

    async def sync_directory(self, payload: JsonObject) -> JsonObject:
        return await self._post(
            "/chat-settings/directory/sync", payload, 200, "ChannelDirectorySyncResult"
        )

    async def report_channel_observations(self, payload: JsonObject) -> None:
        await self._post(
            "/chat-settings/diagnostics/observations", payload, 200, "ChannelObservationResult"
        )

    async def claim(
        self, channel_id: str, limit: int, *, claim_id: str | None = None
    ) -> list[JsonObject]:
        body = {"channel_id": channel_id, "limit": limit}
        if claim_id is not None:
            body["claim_id"] = claim_id
        reply = await self._post("/deliveries/claim", body, 200, "ClaimResult")
        return reply["deliveries"]

    async def reply_activity(self, channel_id: str, claim_id: str) -> list[JsonObject]:
        reply = await self._post(
            "/deliveries/reply-activity",
            {"channel_id": channel_id, "claim_id": claim_id},
            200,
            "ReplyActivity",
        )
        return reply["rounds"]

    async def begin(self, delivery_id: str, lease_id: str) -> JsonObject:
        delivery = quote(delivery_id, safe="")
        return await self._post(
            f"/deliveries/{delivery}/begin", {"lease_id": lease_id}, 200, "DispatchPermission"
        )

    async def receipt(self, delivery_id: str, body: JsonObject) -> JsonObject:
        delivery = quote(delivery_id, safe="")
        return await self._post(f"/deliveries/{delivery}/receipts", body, 200, "ReceiptResult")
