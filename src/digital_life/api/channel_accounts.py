"""控制台账号配置，凭据仅用于连接并在服务端加密保存。"""

import asyncio
import re
from typing import Literal

from fastapi import Depends, Request
from pydantic import Field
from sqlalchemy import text

from digital_life.adapters.channels.diagnostics import error_code
from digital_life.adapters.channels.models import Account, ChannelError, numeric_id
from digital_life.adapters.channels.ports import HttpJsonTransport
from digital_life.adapters.channels.telegram import TelegramAdapter
from digital_life.api.model_settings import Form
from digital_life.config import FIXTURE_CHARACTER
from digital_life.errors import ApplicationError
from digital_life.plugins.channel_accounts import ONEBOT_PATH, PLATFORMS, ManagedChannels
from digital_life.plugins.console import ACCOUNTS, require_enabled


class AccountForm(Form):
    account_id: str = Field(default="", max_length=24)
    display_name: str = Field(default="", max_length=80)
    credential: str = Field(default="", max_length=512, repr=False)
    enabled: bool = True
    if_revision: int = Field(ge=0)


async def verify_telegram(character: str, token: str) -> str:
    if not re.fullmatch(r"[1-9][0-9]{0,17}:[A-Za-z0-9_-]{20,200}", token):
        raise ApplicationError(422, "invalid_channel_credential")
    account_id = token.partition(":")[0]
    account = Account(character, PLATFORMS["telegram"][0], "telegram", account_id, ())
    adapter = TelegramAdapter(account, token, HttpJsonTransport(timeout_seconds=4), "polling")
    try:
        await adapter.verify_account()
        await adapter.verify_ingress()
    except (ChannelError, TimeoutError) as error:
        raise ApplicationError(422, error_code(error)) from None
    return account_id


def mount_channel_accounts(
    app, require_session, repository, settings, managed: ManagedChannels | None
):
    browser = Depends(require_session)

    @app.get("/console/api/accounts", include_in_schema=False)
    def list_accounts(request: Request, session: dict = browser) -> dict:
        character = session["character_id"]
        with repository.read() as connection:
            require_enabled(connection, character, ACCOUNTS)
            if managed is None or character != FIXTURE_CHARACTER:
                return {"managed": False, "accounts": []}
            accounts = (
                connection.execute(
                    text("""
                SELECT platform, account_id, display_name, enabled, revision FROM console_channel_accounts
                WHERE character_id=:character ORDER BY platform
            """),
                    {"character": character},
                )
                .mappings()
                .all()
            )
        origin = settings.console_origin or f"{request.url.scheme}://{request.url.netloc}"
        return {
            "managed": True,
            "onebot_endpoint": ("wss" if origin.startswith("https://") else "ws")
            + origin[origin.index(":") :]
            + ONEBOT_PATH,
            "accounts": [
                {**row, "status": status, "code": code}
                for row in accounts
                for status, code in [
                    managed.state(row["platform"], row["revision"], row["enabled"])
                ]
            ],
        }

    def save(character: str, platform: str, form: AccountForm, account_id: str) -> dict:
        channel, _ = PLATFORMS[platform]
        key = {"character": character, "platform": platform}
        with repository.engine.begin() as connection:
            repository.lock_stream(connection, character)
            require_enabled(connection, character, ACCOUNTS)
            previous = (
                connection.execute(
                    text("""
                SELECT account_id, credential, revision FROM console_channel_accounts
                WHERE character_id=:character AND platform=:platform
            """),
                    key,
                )
                .mappings()
                .one_or_none()
            )
            revision = previous["revision"] if previous else 0
            if revision != form.if_revision:
                raise ApplicationError(409, "console_settings_changed")
            if not form.credential and previous is None:
                raise ApplicationError(422, "invalid_channel_credential")
            account_id = account_id or previous["account_id"]
            registered = connection.execute(
                text("""
                SELECT account_id FROM channel_accounts WHERE character_id=:character AND channel_id=:channel
            """),
                {**key, "channel": channel},
            ).scalar_one_or_none()
            if (previous and previous["account_id"] != account_id) or (
                registered and registered != account_id
            ):
                raise ApplicationError(409, "channel_account_mismatch")
            credential = (
                managed.cipher.encrypt(form.credential.encode())
                if form.credential
                else previous["credential"]
            )
            connection.execute(
                text("""
                INSERT INTO console_channel_accounts(character_id, platform, account_id, display_name, credential, enabled, revision)
                VALUES (:character, :platform, :id, :name, :credential, :enabled, :revision)
                ON CONFLICT(character_id, platform) DO UPDATE SET display_name=EXCLUDED.display_name,
                    credential=EXCLUDED.credential, enabled=EXCLUDED.enabled, revision=EXCLUDED.revision
            """),
                {
                    **key,
                    "id": account_id,
                    "name": form.display_name.strip(),
                    "credential": credential,
                    "enabled": form.enabled,
                    "revision": revision + 1,
                },
            )
        return {"platform": platform, "account_id": account_id, "revision": revision + 1}

    @app.put("/console/api/accounts/{platform}", include_in_schema=False)
    async def save_account(
        platform: Literal["telegram", "onebot"], form: AccountForm, session: dict = browser
    ) -> dict:
        character = session["character_id"]
        if managed is None or character != FIXTURE_CHARACTER:
            raise ApplicationError(404, "managed_channels_unavailable")
        account_id = form.account_id
        with repository.read() as connection:
            require_enabled(connection, character, ACCOUNTS)
        if platform == "telegram" and form.credential:
            account_id = await verify_telegram(character, form.credential)
        if platform == "onebot" and (
            numeric_id(account_id) != account_id
            or int(account_id) <= 0
            or (form.credential and not re.fullmatch(r"[\x21-\x7e]{12,256}", form.credential))
        ):
            raise ApplicationError(422, "invalid_channel_credential")
        return await asyncio.to_thread(save, character, platform, form, account_id)
