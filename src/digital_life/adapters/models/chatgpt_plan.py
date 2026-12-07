"""在用户控制的本地文件中保存独立的 ChatGPT 授权会话。"""

import json
import os
import sqlite3
from contextlib import closing, contextmanager
from hashlib import sha256
from pathlib import Path
from time import time
from uuid import uuid4

from cryptography.fernet import InvalidToken

from digital_life.adapters.models import chatgpt_oauth as oauth
from digital_life.adapters.models.providers import provider_cipher
from digital_life.errors import ApplicationError

TOKEN_FIELDS = {"access_token", "refresh_token", "expires_at", "scopes"}


class ChatGPTPlan:
    def __init__(self, directory: Path | None, key: bytes):
        root = directory or Path.home() / ".digital-life" / "chatgpt-plan"
        self.path = root / sha256(key).hexdigest()[:24] / "sessions.sqlite3"
        self.cipher = provider_cipher(key)

    @contextmanager
    def _database(self, *, write: bool):
        try:
            if not write and not self.path.is_file():
                yield None
                return
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            os.close(os.open(self.path, os.O_CREAT | os.O_WRONLY, 0o600))
            with closing(sqlite3.connect(self.path, timeout=25)) as database, database:
                database.execute("PRAGMA secure_delete=ON")
                database.execute(
                    "CREATE TABLE IF NOT EXISTS records (key TEXT PRIMARY KEY, data BLOB NOT NULL)"
                )
                if write:
                    # 同一账号刷新令牌时，另一个进程必须读取更新后的凭证。
                    database.execute("BEGIN IMMEDIATE")
                yield database
        except (sqlite3.Error, OSError, InvalidToken):
            raise ApplicationError(503, "chatgpt_plan_storage_unavailable") from None

    def _read(self, database, key: str) -> dict:
        if database is None:
            return {}
        row = database.execute("SELECT data FROM records WHERE key=?", (key,)).fetchone()
        return json.loads(self.cipher.decrypt(row[0])) if row else {}

    def _write(self, database, key: str, value: dict) -> None:
        encrypted = self.cipher.encrypt(json.dumps(value).encode())
        database.execute(
            "INSERT OR REPLACE INTO records (key, data) VALUES (?, ?)", (key, encrypted)
        )

    def host_id(self) -> str:
        with self._database(write=True) as database:
            host = self._read(database, "host")
            if not host:
                host = {"id": "urn:uuid:" + str(uuid4())}
                self._write(database, "host", host)
            return host["id"]

    def status(self, scope: str) -> dict:
        with self._database(write=False) as database:
            saved = self._read(database, scope)
        active = saved.get("active")
        account = saved.get("accounts", {}).get(active)
        return {
            "active": active,
            "connected": bool(account and account.get("access_token")),
            "model": account.get("model") if account else None,
            "accounts": [
                {
                    "id": key,
                    "label": (account.get("email") or "ChatGPT") + " · " + key[-6:],
                    "connected": bool(account.get("access_token")),
                }
                for key, account in saved.get("accounts", {}).items()
            ],
        }

    def import_legacy(self, scope: str, legacy: "ChatGPTPlan") -> bool:
        if legacy.path == self.path or not legacy.path.is_file():
            return False
        with self._database(write=False) as database:
            if self._read(database, scope):
                return False
        with legacy._database(write=False) as database:
            prior = legacy._read(database, scope)
            host = legacy._read(database, "host")
        account = prior.get("accounts", {}).get(prior.get("active"), {})
        if not account.get("access_token"):
            return False
        with self._database(write=True) as database:
            if self._read(database, scope):
                return False
            self._write(database, scope, prior)
            if host and not self._read(database, "host"):
                self._write(database, "host", host)
        return True

    def sign_in(self, scope: str, selected: str | None, redirect: str) -> oauth.SignIn:
        if selected is None:
            return oauth.SignIn(redirect)
        with self._database(write=False) as database:
            account = self._read(database, scope).get("accounts", {}).get(selected)
        if account is None:
            raise ApplicationError(404, "chatgpt_plan_account_not_found")
        return oauth.SignIn(redirect, selected, account["subject"])

    def activate(self, scope: str, account: dict) -> bool:
        client_id = account["client_id"]
        with self._database(write=True) as database:
            saved = self._read(database, scope)
            accounts = saved.setdefault("accounts", {})
            previous = accounts.get(client_id)
            if previous and previous["subject"] != account["subject"]:
                raise ApplicationError(403, "chatgpt_plan_invalid_identity")
            if previous and previous.get("model"):
                account["model"] = previous["model"]
            accounts[client_id] = account
            saved["active"] = client_id
            self._write(database, scope, saved)
        return previous is None

    def _active(self, database, scope: str) -> tuple[dict, dict]:
        saved = self._read(database, scope)
        account = saved.get("accounts", {}).get(saved.get("active"))
        if not account or not account.get("access_token"):
            raise ApplicationError(409, "chatgpt_plan_sign_in_required")
        return saved, account

    def _credential(self, scope: str) -> dict:
        terminal = None
        with self._database(write=True) as database:
            saved, account = self._active(database, scope)
            if account["expires_at"] > time() + 60:
                return account
            try:
                account = oauth.refresh(account)
            except ApplicationError as error:
                if error.code not in {"chatgpt_plan_sign_in_required", "chatgpt_plan_permission"}:
                    raise
                terminal = error
                account = {key: value for key, value in account.items() if key not in TOKEN_FIELDS}
            saved["accounts"][saved["active"]] = account
            self._write(database, scope, saved)
        if terminal is not None:
            raise terminal
        return account

    def disconnect(self, scope: str, client_id: str) -> bool:
        with self._database(write=True) as database:
            saved = self._read(database, scope)
            account = saved.get("accounts", {}).get(client_id)
            if account is None:
                raise ApplicationError(404, "chatgpt_plan_account_not_found")
            saved["accounts"][client_id] = {
                key: value for key, value in account.items() if key not in TOKEN_FIELDS
            }
            self._write(database, scope, saved)
        try:
            if account.get("refresh_token"):
                oauth.revoke(account)
            return True
        except ApplicationError:
            return False

    def models(self, scope: str) -> list[dict]:
        return oauth.catalog(self._credential(scope)["access_token"])

    def select_model(self, scope: str, client_id: str, model: str) -> None:
        account = self._credential(scope)
        if client_id != account["client_id"]:
            raise ApplicationError(409, "chatgpt_plan_account_changed")
        if not any(item["id"] == model for item in oauth.catalog(account["access_token"])):
            raise ApplicationError(422, "chatgpt_plan_model_unavailable")
        with self._database(write=True) as database:
            saved, latest = self._active(database, scope)
            if latest["client_id"] != client_id:
                raise ApplicationError(409, "chatgpt_plan_account_changed")
            latest["model"] = model
            self._write(database, scope, saved)

    def respond(self, scope: str, instructions: str, prompt: str, client_id: str | None = None):
        account = self._credential(scope)
        if client_id is not None and client_id != account["client_id"]:
            raise ApplicationError(409, "chatgpt_plan_account_changed")
        if not account.get("model"):
            raise ApplicationError(422, "chatgpt_plan_model_required")
        return oauth.respond(account["access_token"], account["model"], instructions, prompt)
