"""网页管理的连接器继续复用独立网关的白名单、回执与会话目录。"""

import asyncio
import base64
import hashlib
import logging
from contextlib import AsyncExitStack

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from starlette.responses import PlainTextResponse

from digital_life.config import FIXTURE_CHANNEL, FIXTURE_CHARACTER, FIXTURE_TELEGRAM, Settings
from digital_life.entrypoints.channel import build_channel_service
from digital_life.plugins.console import ACCOUNTS, enabled

PLATFORMS = {
    "telegram": (FIXTURE_TELEGRAM, "fixture-telegram"),
    "onebot": (FIXTURE_CHANNEL, "fixture-channel"),
}
ONEBOT_PATH = f"/bridge/channels/onebot/{FIXTURE_CHANNEL}/reverse"
LOG = logging.getLogger(__name__)


class ManagedChannels:
    def __init__(self, repository, settings: Settings):
        self.repository = repository
        self.settings = settings
        derived = hashlib.sha256(
            b"digital-life/console-accounts/v1\x00" + settings.cursor_key
        ).digest()
        self.cipher = Fernet(base64.urlsafe_b64encode(derived))
        self.app = None
        self.active_versions: dict[str, int] = {}
        self.unavailable: set[str] = set()

    async def __call__(self, scope, receive, send):
        if self.app is not None:
            await self.app(scope, receive, send)
        elif scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1013})
        else:
            await PlainTextResponse("Connector unavailable", status_code=503)(scope, receive, send)

    def state(self, platform: str, revision: int, enabled: bool) -> tuple[str, str | None]:
        if platform in self.unavailable:
            return "error", "channel_credential_unavailable"
        if not enabled:
            return "disabled", None
        if self.app is None or self.active_versions.get(platform) != revision:
            return "pending", None
        health = self.app.state.channel_health[PLATFORMS[platform][0]].view()
        if health["ready"]:
            return "ready", None
        for check in health["checks"].values():
            if check["code"] not in {"pending", "ready"}:
                return "waiting", check["code"]
        return "pending", None

    def _accounts(self) -> list[dict]:
        with self.repository.read() as connection:
            exists = connection.execute(
                text("SELECT 1 FROM characters WHERE character_id=:character"),
                {"character": FIXTURE_CHARACTER},
            ).scalar_one_or_none()
            if not exists or not enabled(connection, FIXTURE_CHARACTER, ACCOUNTS):
                return []
            return [
                dict(row)
                for row in connection.execute(
                    text("""
                SELECT platform, account_id, credential, revision FROM console_channel_accounts
                WHERE character_id=:character AND enabled ORDER BY platform
            """),
                    {"character": FIXTURE_CHARACTER},
                ).mappings()
            ]

    async def run(self, stop: asyncio.Event) -> None:
        versions: dict[str, int] | None = None
        async with AsyncExitStack() as stack:
            while not stop.is_set():
                try:
                    rows = await asyncio.to_thread(self._accounts)
                    next_versions = {row["platform"]: row["revision"] for row in rows}
                    if versions != next_versions:
                        # 先停旧轮询和旧 WebSocket，再启动新连接器，避免两个实例重复取消息。
                        self.app = None
                        self.active_versions = {}
                        await stack.aclose()
                        self._start(rows)
                        if self.app is not None:
                            await stack.enter_async_context(
                                self.app.router.lifespan_context(self.app)
                            )
                        versions = next_versions
                except (DBAPIError, OSError, ValueError):
                    LOG.warning("Managed channel startup will retry")
                try:
                    await asyncio.wait_for(stop.wait(), 1.0)
                except TimeoutError:
                    pass
        self.app = None
        self.active_versions = {}

    def _start(self, accounts: list[dict]) -> None:
        credentials = dict(self.settings.tokens)
        secrets, rows, active, unavailable = {}, [], {}, set()
        for account in accounts:
            platform = account["platform"]
            channel, subject = PLATFORMS[platform]
            try:
                provider_secret = self.cipher.decrypt(bytes(account["credential"])).decode()
                if subject not in credentials:
                    raise InvalidToken
            except InvalidToken:
                unavailable.add(platform)
                continue
            secrets[f"{platform}_provider"] = provider_secret
            secrets[f"{platform}_core"] = credentials[subject].decode()
            rows.append(
                {
                    "platform": platform,
                    "channel_id": channel,
                    "character_id": FIXTURE_CHARACTER,
                    "bot_account_id": account["account_id"],
                    "ingress": "polling",
                    "transport": "reverse_ws",
                    "core_url": f"http://127.0.0.1:{self.settings.api_port}",
                    "core_token_env": f"{platform}_core",
                    "bot_token_env": f"{platform}_provider",
                    "access_token_env": f"{platform}_provider",
                }
            )
            active[platform] = account["revision"]
        self.unavailable = unavailable
        if rows:
            self.app = build_channel_service(
                rows,
                self.settings.managed_channel_dir / "channel-state.sqlite",
                read_secret=secrets.get,
            )
            self.active_versions = active
