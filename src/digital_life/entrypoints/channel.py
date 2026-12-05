"""Run independently configured chat connectors alongside the core API."""

import argparse
import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
import tomllib
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import quote

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from starlette.responses import JSONResponse

from digital_life.adapters.channels.connector import (
    ChannelConnector,
    SqliteOffsetStore,
    SqliteReceiptJournal,
)
from digital_life.adapters.channels.diagnostics import (
    ChannelHealth,
    SqliteChannelObservations,
    VerifiedLink,
    error_code,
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
from digital_life.adapters.channels.ports import CoreApiGateway, HttpJsonTransport, service_endpoint
from digital_life.adapters.channels.telegram import TelegramAdapter

_LOG = logging.getLogger(__name__)


def _secret(settings: dict, field: str, *, optional: bool = False, read_secret=os.getenv) -> str:
    env_name = settings.get(field)
    if optional and env_name is None:
        return ""
    if not isinstance(env_name, str) or not env_name.isidentifier():
        raise ValueError(f"configure an environment variable name via {field}")
    secret = read_secret(env_name)
    if not secret:
        raise ValueError(f"required channel credential is missing from {env_name}")
    return secret


async def _run_channel(
    channel_id: str,
    label: str,
    action: Callable[[], Awaitable[None]],
    delay: float,
    health: ChannelHealth,
) -> None:
    backoff = delay
    while True:
        try:
            await action()
            health.observe(label, "ready")
            backoff = delay
        except (ChannelError, OSError, TimeoutError) as error:
            code = error_code(error)
            # 同一故障持续时只更新最近检查时间，不重复把它宣告成一次新断连。
            if health.observe(label, code):
                _LOG.warning("%s %s unavailable (%s)", channel_id, label, code)
            backoff = (
                1.0
                if code in {"onebot_waiting_api_socket", "onebot_waiting_event_socket"}
                else min(30.0, max(1.0, backoff * 2))
            )
        await asyncio.sleep(backoff)


def _load_config(config_path: Path) -> tuple[dict, list[dict]]:
    with config_path.open("rb") as handle:
        config = tomllib.load(handle)
    channels = config.get("channels", [])
    if not isinstance(channels, list):
        raise ValueError("channels must be a list of account tables")
    enabled = []
    for row in channels:
        if not isinstance(row, dict) or type(row.get("enabled", False)) is not bool:
            raise ValueError("channel enabled switch must be a boolean")
        if row.get("enabled", False):
            if not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", row.get("channel_id", "")):
                raise ValueError(
                    "channel_id must be a URL segment of letters, numbers, dots, hyphens or underscores"
                )
            enabled.append(row)
    names = [row["channel_id"] for row in enabled]
    if len(names) != len(set(names)):
        raise ValueError("enabled connector IDs must be unique")
    return config, enabled


def create_channel_service(config_path: Path) -> FastAPI:
    config, enabled = _load_config(config_path)
    return build_channel_service(
        enabled, config_path.parent / config.get("state_file", "channel-state.sqlite")
    )


def build_channel_service(enabled: list[dict], database: Path, *, read_secret=os.getenv) -> FastAPI:
    def credential(row, field, *, optional=False):
        return _secret(row, field, optional=optional, read_secret=read_secret)

    onebot, telegram, workloads = [], [], []
    diagnostics: dict[str, tuple[ChannelHealth, str]] = {}
    if enabled:
        database.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        journal = SqliteReceiptJournal(database)
        history = SqliteConversationHistory(database)
        offsets = SqliteOffsetStore(database)
        observations = SqliteChannelObservations(database)
        accounts = set()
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
                credential(row, "core_token_env"),
            )
            directory_enabled = row.get("discover_conversations", True)
            if type(directory_enabled) is not bool:
                raise ValueError("discover_conversations must be a boolean")
            mode = (
                row.get("transport", "reverse_ws")
                if account.platform == "onebot"
                else row.get("ingress", "webhook")
                if account.platform == "telegram"
                else "gateway"
            )
            lanes = ["platform", "outbound"]
            if mode in ("polling", "gateway"):
                lanes.append(mode)
            if directory_enabled:
                lanes.append("catalog")
            observation_key = hashlib.sha256(
                json.dumps([account.character_id, account.channel_id, *platform_account]).encode()
            ).hexdigest()
            health = ChannelHealth(
                account.platform,
                mode,
                tuple(lanes),
                journal=observations if directory_enabled else None,
                channel_id=observation_key,
            )
            diagnostics[account.channel_id] = (health, core.token)

            if account.platform == "onebot":
                access_token = credential(row, "access_token_env")
                if mode == "http":
                    platform_transport = OneBotHttpTransport(row["platform_url"], access_token)
                elif mode == "reverse_ws":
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
                post_secret = credential(row, "post_secret_env", optional=mode == "reverse_ws")
                onebot.append(
                    OneBotIngress(
                        connector,
                        access_token,
                        post_secret.encode(),
                        health.reconnect,
                        lambda code, status=health: status.observe("platform", code),
                    )
                )
                link = VerifiedLink(
                    connector, health, platform_transport if mode == "reverse_ws" else None
                )
            elif account.platform == "telegram":
                platform = TelegramAdapter(
                    account,
                    credential(row, "bot_token_env"),
                    ingress_mode=mode,
                )
                connector = ChannelConnector(
                    platform,
                    core,
                    journal,
                    history=history,
                    enabled=True,
                    directory_enabled=directory_enabled,
                )
                expected_webhook = row.get("webhook_public_url")
                if expected_webhook is not None and (
                    mode != "webhook"
                    or not service_endpoint(expected_webhook).startswith("https://")
                ):
                    raise ValueError("webhook_public_url requires Telegram HTTPS webhook mode")
                link = VerifiedLink(connector, health, expected_webhook=expected_webhook)
                if mode == "polling":

                    async def poll(channel=connector, verified=link):
                        await verified.confirm()
                        await channel.poll_telegram(offsets)

                    workloads.append((account.channel_id, "polling", poll, 0.2, health))
                else:
                    telegram.append(
                        TelegramIngress(connector, credential(row, "webhook_secret_env"))
                    )

            else:
                platform = DiscordAdapter(account, credential(row, "bot_token_env"))
                connector = ChannelConnector(
                    platform,
                    core,
                    journal,
                    history=history,
                    enabled=True,
                    directory_enabled=directory_enabled,
                )
                gateway = DiscordGateway()
                link = VerifiedLink(connector, health)

                async def receive(
                    channel=connector, adapter=platform, stream=gateway, status=health
                ):
                    async def ingest(payload):
                        status.observe("gateway", "ready")
                        return await channel.ingest(payload)

                    await stream.run(adapter, ingest)

                workloads.append((account.channel_id, "gateway", receive, 1.0, health))

            async def send(channel=connector, verified=link):
                # Allow already observed receipts to drain after a provider loses connectivity.
                await channel.flush()
                if not channel.available:
                    return
                await verified.confirm()
                await channel.sync_directory()
                await channel.deliver_once()

            async def publish_evidence(channel=connector, status=health):
                pending = status.journal.pending(status.channel_id)
                if not pending:
                    return
                # 断连时也可登记账号。证据上传独立于平台发送，不阻塞已有会话。
                await channel.sync_directory()
                await channel.core.report_channel_observations(
                    {
                        "channel_id": channel.account.channel_id,
                        "platform": channel.account.platform,
                        "account_id": channel.account.bot_account_id,
                        "observations": pending,
                    }
                )
                status.journal.acknowledge(status.channel_id, pending)

            async def catalog(channel=connector, verified=link):
                channel_id = channel.account.channel_id
                now = asyncio.get_running_loop().time()
                if now >= catalog_at.get(channel_id, float("-inf")) + 120.0:
                    # 首次发现失败时仍把账号登记到界面，用户可以补填平台允许的会话号。
                    await channel.sync_directory()
                    await verified.confirm()
                    await channel.refresh_conversations()
                    catalog_at[channel_id] = now

            if directory_enabled:
                workloads.append((account.channel_id, "catalog", catalog, 8.0, health))
                workloads.append((account.channel_id, "evidence", publish_evidence, 1.0, health))

            workloads.append((account.channel_id, "outbound", send, 1.0, health))

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        tasks = [
            asyncio.create_task(_run_channel(channel, label, action, delay, health))
            for channel, label, action, delay, health in workloads
        ]
        try:
            yield
        finally:
            for route in onebot:
                route.connector.enabled = False
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            for route in onebot:
                transport = route.connector.platform.transport
                if isinstance(transport, OneBotReverseTransport):
                    await transport.disconnect()

    app = FastAPI(
        title="Digital Life channel connectors",
        openapi_url=None,
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )
    app.state.channel_health = {name: health for name, (health, _) in diagnostics.items()}
    app.include_router(channel_router(tuple(onebot), tuple(telegram)))

    @app.get("/channels/status/{channel_id}")
    async def status(channel_id: str, request: Request):
        found = diagnostics.get(channel_id)
        if found is None:
            raise HTTPException(404, "not_found")
        health, token = found
        if not hmac.compare_digest(
            request.headers.get("Authorization", "").encode(), f"Bearer {token}".encode()
        ):
            raise HTTPException(401, "invalid_connector_token")
        return JSONResponse(health.view(), headers={"Cache-Control": "no-store"})

    return app


async def _check(config_path: Path, host: str, port: int) -> bool:
    _, enabled = _load_config(config_path)
    client = HttpJsonTransport(timeout_seconds=4.0)
    origin = f"http://[{host}]:{port}" if ":" in host else f"http://{host}:{port}"

    async def lookup(row: dict) -> dict:
        name = row["channel_id"]
        try:
            reply = await client.get(
                f"{origin}/channels/status/{quote(name, safe='')}",
                {"Authorization": f"Bearer {_secret(row, 'core_token_env')}"},
            )
        except ChannelError:
            return {"channel_id": name, "ready": False, "code": "connector_not_reachable"}
        if reply.status != 200 or type(reply.payload.get("ready")) is not bool:
            return {"channel_id": name, "ready": False, "code": "connector_status_unavailable"}
        return {"channel_id": name, **reply.payload}

    accounts = await asyncio.gather(*(lookup(row) for row in enabled))
    ready = bool(accounts) and all(account["ready"] for account in accounts)
    print(json.dumps({"ready": ready, "accounts": accounts}, ensure_ascii=False, indent=2))
    return ready


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8090)
    parser.add_argument(
        "--check",
        action="store_true",
        help="read connector readiness without sending or changing routes",
    )
    args = parser.parse_args()
    if not ip_address(args.host).is_loopback:
        parser.error("use a loopback address and a separately configured TLS reverse proxy")
    if args.check:
        raise SystemExit(0 if asyncio.run(_check(args.config, args.host, args.port)) else 1)
    uvicorn.run(
        create_channel_service(args.config),
        host=args.host,
        port=args.port,
        access_log=False,
        ws_max_size=1_000_000,
    )


if __name__ == "__main__":
    main()
