"""Mount authenticated channel ingress in an independent connector service.

Pass the returned router to a FastAPI application. Run polling accounts by calling
ChannelConnector.poll_telegram with a persistent OffsetStore. Credentials belong
to this process and intentionally do not appear in the core service API.
"""

import asyncio
import hmac
import json
from collections.abc import Callable
from dataclasses import dataclass, field

from fastapi import APIRouter, HTTPException, Request, WebSocket
from starlette.responses import Response
from starlette.websockets import WebSocketDisconnect

from .connector import ChannelConnector
from .models import ChannelError, JsonObject
from .onebot import OneBotAdapter, valid_http_signature
from .telegram import TelegramAdapter, valid_webhook_secret

MAX_EVENT_BYTES = 1_000_000


class OneBotReverseTransport:
    """Correlate API replies by echo on a single authenticated connection."""

    def __init__(self, timeout_seconds: float = 10.0) -> None:
        if not 0 < timeout_seconds <= 60:
            raise ValueError("invalid OneBot WebSocket timeout")
        self.timeout_seconds = timeout_seconds
        self.socket: WebSocket | None = None
        self.event_socket: WebSocket | None = None
        self.generation = 0
        self.pending: dict[str, asyncio.Future] = {}

    def attach(self, socket: WebSocket, *, api: bool = True, events: bool = False) -> bool:
        if (api and self.socket is not None) or (events and self.event_socket is not None):
            return False
        if api:
            self.socket = socket
        if events:
            self.event_socket = socket
        self.generation += 1
        return True

    def detach(self, socket: WebSocket) -> None:
        if self.event_socket is socket:
            self.event_socket = None
            self.generation += 1
        if self.socket is not socket:
            return
        self.socket = None
        self.generation += 1
        for future in self.pending.values():
            if not future.done():
                future.set_exception(ChannelError("OneBot socket disconnected"))

    async def disconnect(self) -> None:
        # 连接器热重载时关闭旧接入，防止旧令牌继续接收事件。
        for socket in {self.socket, self.event_socket} - {None}:
            self.detach(socket)
            try:
                await socket.close(1012)
            except (RuntimeError, OSError, WebSocketDisconnect):
                pass

    def response(self, socket: WebSocket, message: JsonObject) -> bool:
        echo = message.get("echo")
        if self.socket is not socket or not isinstance(echo, str):
            return False
        future = self.pending.get(echo)
        if future is None or future.done():
            return False
        future.set_result(message)
        return True

    async def request(self, action: str, params: JsonObject, echo: str) -> JsonObject:
        socket = self.socket
        if socket is None or echo in self.pending:
            raise ChannelError("OneBot API socket unavailable")
        future = asyncio.get_running_loop().create_future()
        self.pending[echo] = future
        try:
            async with asyncio.timeout(self.timeout_seconds):
                await socket.send_json({"action": action, "params": params, "echo": echo})
                return await future
        except (TimeoutError, OSError, WebSocketDisconnect, RuntimeError):
            raise ChannelError("OneBot API result could not be confirmed") from None
        finally:
            self.pending.pop(echo, None)
            if not future.done():
                future.cancel()
            elif not future.cancelled():
                future.exception()


@dataclass(frozen=True)
class OneBotIngress:
    connector: ChannelConnector
    access_token: str = field(default="", repr=False)
    post_secret: bytes = field(default=b"", repr=False)
    on_reconnect: Callable[[], None] | None = None
    on_disconnect: Callable[[str], None] | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.connector.platform, OneBotAdapter):
            raise ValueError("OneBot ingress requires a OneBot connector")


@dataclass(frozen=True)
class TelegramIngress:
    connector: ChannelConnector
    webhook_secret: str = field(repr=False)

    def __post_init__(self) -> None:
        platform = self.connector.platform
        if not isinstance(platform, TelegramAdapter) or platform.ingress_mode != "webhook":
            raise ValueError("Telegram ingress requires a webhook connector")
        if not valid_webhook_secret(self.webhook_secret, self.webhook_secret):
            raise ValueError("Telegram ingress requires a valid webhook secret")


async def _read_body(request: Request) -> bytes:
    limit = MAX_EVENT_BYTES
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > limit:
            raise HTTPException(413, "event_too_large")
        body.extend(chunk)
    return bytes(body)


def _decode(raw: bytes | str) -> JsonObject:
    try:
        data = json.loads(raw)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise HTTPException(400, "invalid_event") from None
    if not isinstance(data, dict):
        raise HTTPException(400, "invalid_event")
    return data


def channel_router(
    onebot: tuple[OneBotIngress, ...] = (), telegram: tuple[TelegramIngress, ...] = ()
) -> APIRouter:
    routers = [route.connector.account.channel_id for route in (*onebot, *telegram)]
    if len(routers) != len(set(routers)):
        raise ValueError("connector account route IDs must be unique")
    qq_by_channel = {route.connector.account.channel_id: route for route in onebot}
    tg_by_channel = {route.connector.account.channel_id: route for route in telegram}
    router = APIRouter()

    @router.post("/channels/onebot/{channel_id}/events", status_code=204)
    async def onebot_event(channel_id: str, request: Request):
        route = qq_by_channel.get(channel_id)
        if route is None or not route.connector.enabled or not route.post_secret:
            raise HTTPException(404, "not_found")
        raw = await _read_body(request)
        if not valid_http_signature(route.post_secret, raw, request.headers.get("X-Signature")):
            raise HTTPException(401, "invalid_platform_signature")
        try:
            await route.connector.ingest(_decode(raw))
        except ChannelError:
            raise HTTPException(503, "core_unavailable") from None
        return Response(status_code=204)

    @router.post("/channels/telegram/{channel_id}/webhook", status_code=204)
    async def telegram_event(channel_id: str, request: Request):
        route = tg_by_channel.get(channel_id)
        if route is None or not route.connector.enabled:
            raise HTTPException(404, "not_found")
        if not valid_webhook_secret(
            route.webhook_secret, request.headers.get("X-Telegram-Bot-Api-Secret-Token")
        ):
            raise HTTPException(401, "invalid_platform_secret")
        try:
            await route.connector.ingest(_decode(await _read_body(request)))
        except ChannelError:
            raise HTTPException(503, "core_unavailable") from None
        return Response(status_code=204)

    @router.websocket("/channels/onebot/{channel_id}/reverse")
    async def onebot_reverse(channel_id: str, socket: WebSocket):
        route = qq_by_channel.get(channel_id)
        if route is None or not route.connector.enabled or not route.access_token:
            await socket.close(1008)
            return
        role = socket.headers.get("X-Client-Role")
        auth = socket.headers.get("Authorization", "")
        if (
            role not in ("API", "Event", "Universal")
            or socket.headers.get("X-Self-ID") != route.connector.account.bot_account_id
            or not hmac.compare_digest(auth.encode(), f"Bearer {route.access_token}".encode())
        ):
            await socket.close(1008)
            return
        transport = route.connector.platform.transport
        bound = isinstance(transport, OneBotReverseTransport)
        is_api = role in ("API", "Universal")
        is_event = role in ("Event", "Universal")
        if is_api and not bound:
            await socket.close(1008)
            return
        await socket.accept()
        # API 任务只能拿到握手已完成的 socket，避免把连接刚进来当成发送失败。
        if bound and not transport.attach(socket, api=is_api, events=is_event):
            await socket.close(1008)
            return
        try:
            if bound and transport.socket is not None and transport.event_socket is not None:
                if route.on_reconnect:
                    route.on_reconnect()
            while route.connector.enabled:
                raw = await socket.receive_text()
                if not route.connector.enabled:
                    return
                if len(raw.encode()) > MAX_EVENT_BYTES:
                    await socket.close(1009)
                    return
                data = _decode(raw)
                if is_api and transport.response(socket, data):
                    continue
                if role in ("Event", "Universal") and "post_type" in data:
                    await route.connector.ingest(data)
            await socket.close(1000)
        except WebSocketDisconnect:
            pass
        except HTTPException:
            await socket.close(1007)
        except ChannelError:
            await socket.close(1011)
        finally:
            if bound:
                was_bound = socket in (transport.socket, transport.event_socket)
                transport.detach(socket)
                if was_bound and route.connector.enabled and route.on_disconnect:
                    route.on_disconnect(
                        "onebot_waiting_api_socket"
                        if transport.socket is None
                        else "onebot_waiting_event_socket"
                    )

    return router
