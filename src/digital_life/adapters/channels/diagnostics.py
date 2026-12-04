"""连接器观测状态与各工作循环共用的身份校验。"""

import asyncio
from dataclasses import dataclass, field

from .models import ChannelDiagnosticError, ChannelError, utc_clock, utc_text
from .ports import CoreRejectedError
from .telegram import TelegramAdapter


@dataclass
class ChannelHealth:
    platform: str
    transport: str
    lanes: tuple[str, ...]
    observations: dict[str, dict] = field(default_factory=dict)

    def observe(self, lane: str, code: str) -> bool:
        now = utc_text(utc_clock())
        previous = self.observations.get(lane)
        changed = previous is None or previous["code"] != code
        self.observations[lane] = {
            "code": code,
            "checked_at": now,
            "since": now if changed else previous["since"],
            "last_ready_at": now if code == "ready" else previous and previous["last_ready_at"],
        }
        return changed

    def view(self) -> dict:
        items = {lane: self.observations.get(lane, {"code": "pending"}) for lane in self.lanes}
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
