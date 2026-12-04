"""Run independently configured chat connectors alongside the core API."""

import argparse
import asyncio
import logging
import os
import tomllib
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from ipaddress import ip_address
from pathlib import Path

import uvicorn
from fastapi import FastAPI

from digital_life.adapters.channels.connector import (
    ChannelConnector,
    SqliteOffsetStore,
    SqliteReceiptJournal,
)
from digital_life.adapters.channels.discord import DiscordAdapter, DiscordGateway
from digital_life.adapters.channels.history import SqliteConversationHistory
from digital_life.adapters.channels.ingress import (
    OneBotIngress,
    OneBotReverseTransport,
    TelegramIngress,
    channel_router,
)
from digital_life.adapters.channels.models import Account, ChannelError, Conversation
from digital_life.adapters.channels.onebot import OneBotAdapter, OneBotHttpTransport
from digital_life.adapters.channels.ports import CoreApiGateway
from digital_life.adapters.channels.telegram import TelegramAdapter

_LOG = logging.getLogger(__name__)


def _secret(settings: dict, field: str, *, optional: bool = False) -> str:
    env_name = settings.get(field)
    if optional and env_name is None:
        return ""
    if not isinstance(env_name, str) or not env_name.isidentifier():
        raise ValueError(f"configure an environment variable name via {field}")
    secret = os.getenv(env_name)
    if not secret:
        raise ValueError(f"required channel credential is missing from {env_name}")
    return secret


async def _run_channel(
    channel_id: str,
    label: str,
    action: Callable[[], Awaitable[None]],
    delay: float,
) -> None:
    backoff = delay
    while True:
        try:
            await action()
            backoff = delay
        except (ChannelError, OSError, TimeoutError) as error:
            # Keep account workloads independent and never log URLs or credential fields.
            _LOG.warning("%s %s unavailable (%s)", channel_id, label, type(error).__name__)
            backoff = min(30.0, max(1.0, backoff * 2))
        await asyncio.sleep(backoff)


def create_channel_service(config_path: Path) -> FastAPI:
    with config_path.open("rb") as handle:
        config = tomllib.load(handle)
    channels = config.get("channels", [])
    if not isinstance(channels, list):
        raise ValueError("channels must be a list of account tables")
    enabled = []
    for row in channels:
        if type(row.get("enabled", False)) is not bool:
            raise ValueError("channel enabled switch must be a boolean")
        if row.get("enabled", False):
            enabled.append(row)
    onebot, telegram, workloads = [], [], []
    if enabled:
        database = config_path.parent / config.get("state_file", "channel-state.sqlite")
        database.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        journal = SqliteReceiptJournal(database)
        history = SqliteConversationHistory(database)
        offsets = SqliteOffsetStore(database)
        accounts = set()
        verified_at: dict[str, float] = {}
        catalog_at: dict[str, float] = {}
        for row in enabled:
            account = Account(
                character_id=row["character_id"],
                channel_id=row["channel_id"],
                platform=row["platform"],
                bot_account_id=row["bot_account_id"],
                routes=tuple(Conversation(**route) for route in row.get("routes", [])),
            )
            platform_account = (account.platform, account.bot_account_id)
            if platform_account in accounts:
                raise ValueError("each bot account needs a single connector configuration")
            accounts.add(platform_account)
            core = CoreApiGateway(
                row.get("core_url", "http://127.0.0.1:8765"),
                account.character_id,
                _secret(row, "core_token_env"),
            )
            directory_enabled = row.get("discover_conversations", True)
            if type(directory_enabled) is not bool:
                raise ValueError("discover_conversations must be a boolean")
            if account.platform == "onebot":
                access_token = _secret(row, "access_token_env")
                outbound_transport = row.get("transport", "reverse_ws")
                if outbound_transport == "http":
                    platform_transport = OneBotHttpTransport(row["platform_url"], access_token)
                elif outbound_transport == "reverse_ws":
                    platform_transport = OneBotReverseTransport()
                else:
                    raise ValueError("OneBot transport must be reverse_ws or http")
                platform = OneBotAdapter(account, platform_transport)
                connector = ChannelConnector(
                    platform,
                    core,
                    journal,
                    history=history,
                    enabled=True,
                    directory_enabled=directory_enabled,
                )
                post_secret = _secret(
                    row, "post_secret_env", optional=outbound_transport == "reverse_ws"
                )
                onebot.append(OneBotIngress(connector, access_token, post_secret.encode()))
            elif account.platform == "telegram":
                platform = TelegramAdapter(
                    account,
                    _secret(row, "bot_token_env"),
                    ingress_mode=row.get("ingress", "webhook"),
                )
                connector = ChannelConnector(
                    platform,
                    core,
                    journal,
                    history=history,
                    enabled=True,
                    directory_enabled=directory_enabled,
                )
                if platform.ingress_mode == "polling":

                    async def poll(channel=connector):
                        await channel.poll_telegram(offsets)

                    workloads.append((account.channel_id, "polling", poll, 0.2))
                else:
                    telegram.append(TelegramIngress(connector, _secret(row, "webhook_secret_env")))

            else:
                platform = DiscordAdapter(account, _secret(row, "bot_token_env"))
                connector = ChannelConnector(
                    platform,
                    core,
                    journal,
                    history=history,
                    enabled=True,
                    directory_enabled=directory_enabled,
                )
                gateway = DiscordGateway()

                async def receive(channel=connector, adapter=platform, stream=gateway):
                    await stream.run(adapter, channel.ingest)

                workloads.append((account.channel_id, "gateway", receive, 1.0))

            async def send(channel=connector, adapter=platform):
                # Allow already observed receipts to drain after a provider loses connectivity.
                await channel.flush()
                if not channel.available:
                    return
                now = asyncio.get_running_loop().time()
                channel_id = channel.account.channel_id
                if now >= verified_at.get(channel_id, float("-inf")) + 60.0:
                    await adapter.verify_account()
                    verified_at[channel_id] = now
                await channel.sync_directory()
                await channel.deliver_once()

            async def catalog(channel=connector):
                channel_id = channel.account.channel_id
                now = asyncio.get_running_loop().time()
                if now >= catalog_at.get(channel_id, float("-inf")) + 120.0:
                    await channel.platform.verify_account()
                    # 首次发现失败时仍把账号登记到界面，用户可以补填平台允许的会话号。
                    await channel.sync_directory()
                    await channel.refresh_conversations()
                    catalog_at[channel_id] = now

            if directory_enabled:
                workloads.append((account.channel_id, "catalog", catalog, 8.0))

            workloads.append((account.channel_id, "outbound", send, 1.0))

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        tasks = [
            asyncio.create_task(_run_channel(channel, label, action, delay))
            for channel, label, action, delay in workloads
        ]
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    app = FastAPI(
        title="Digital Life channel connectors",
        openapi_url=None,
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )
    app.include_router(channel_router(tuple(onebot), tuple(telegram)))
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8090)
    args = parser.parse_args()
    if not ip_address(args.host).is_loopback:
        parser.error("use a loopback address and a separately configured TLS reverse proxy")
    uvicorn.run(
        create_channel_service(args.config),
        host=args.host,
        port=args.port,
        access_log=False,
        ws_max_size=1_000_000,
    )


if __name__ == "__main__":
    main()
