"""Serve scoped browser sessions alongside the existing adapter credentials."""

import hashlib
import secrets
from collections.abc import Callable
from datetime import datetime, timedelta
from hmac import compare_digest
from urllib.parse import urlsplit

from fastapi import Request, Response
from pydantic import Field
from sqlalchemy import text

from digital_life.adapters.storage.repository import Repository
from digital_life.api.model_settings import Form
from digital_life.config import FIXTURE_CHARACTER, FIXTURE_OWNER, Settings
from digital_life.errors import ApplicationError
from digital_life.local_console import redeem

COOKIE = "digital_life_console"
SESSION_AGE = 8 * 60 * 60
LOOPBACK = {"localhost", "127.0.0.1", "::1"}
READ_METHODS = {"GET", "HEAD", "OPTIONS"}


class LoginForm(Form):
    character_id: str = Field(min_length=1, max_length=128)
    token: str = Field(min_length=32, max_length=512, repr=False)


class LocalTicket(Form):
    ticket: str = Field(min_length=43, max_length=43, repr=False)


def digest(value: bytes) -> bytes:
    return hashlib.sha256(value).digest()


class ConsoleSessions:
    def __init__(self, repository: Repository, settings: Settings, clock: Callable[[], datetime]):
        self.repository = repository
        self.settings = settings
        self.clock = clock

    def origin(self, request: Request) -> str:
        url = urlsplit(str(request.url))
        if url.hostname in LOOPBACK:
            return f"{url.scheme}://{url.netloc}"
        if self.settings.console_origin:
            return self.settings.console_origin
        raise ApplicationError(403, "console_origin_required")

    def require_origin(self, request: Request) -> None:
        if request.headers.get("origin") != self.origin(request):
            raise ApplicationError(403, "console_origin_mismatch")

    def require_local_console(self, request: Request) -> None:
        if (
            self.settings.local_console_dir is None
            or self.settings.console_origin is not None
            or request.url.scheme != "http"
            or request.url.hostname != "127.0.0.1"
            or request.client is None
            or request.client.host != "127.0.0.1"
        ):
            raise ApplicationError(404, "not_found")
        self.require_origin(request)

    def local_login(self, request: Request, response: Response, form: LocalTicket) -> dict:
        self.require_local_console(request)
        directory = self.settings.local_console_dir
        assert directory is not None
        owner = dict(self.settings.tokens).get(FIXTURE_OWNER)
        if owner is None or not redeem(directory, form.ticket):
            raise ApplicationError(401, "local_ticket_expired")
        return self.login(
            request, response, LoginForm(character_id=FIXTURE_CHARACTER, token=owner.decode())
        )

    def session(self, request: Request) -> dict | None:
        secret = request.cookies.get(COOKIE, "")
        if not 32 <= len(secret) <= 80:
            return None
        if request.method not in READ_METHODS:
            self.require_origin(request)
        self.origin(request)
        session = self.session_by_digest(digest(secret.encode()))
        character = request.path_params.get("character_id")
        if session and character is not None and character != session["character_id"]:
            raise ApplicationError(403, "console_character_mismatch")
        return session

    def session_by_digest(self, fingerprint: bytes) -> dict | None:
        with self.repository.read() as connection:
            row = (
                connection.execute(
                    text("""
                    SELECT character_id, subject_id, credential_hash
                    FROM console_sessions WHERE session_hash=:hash AND expires_at>:now
                """),
                    {"hash": fingerprint, "now": self.clock()},
                )
                .mappings()
                .one_or_none()
            )
            if not row or not any(
                subject == row["subject_id"]
                and compare_digest(digest(token), row["credential_hash"])
                for subject, token in self.settings.tokens
            ):
                return None
            self.repository.get_grant(
                connection, row["character_id"], row["subject_id"], "character.admin"
            )
            return {"character_id": row["character_id"], "subject_id": row["subject_id"]}

    def login(self, request: Request, response: Response, form: LoginForm) -> dict:
        self.require_origin(request)
        subject = self.settings.authenticate(form.token)
        if subject is None:
            raise ApplicationError(401, "authentication_required")
        secret = secrets.token_urlsafe(32)
        previous = request.cookies.get(COOKIE, "")
        now = self.clock()
        with self.repository.engine.begin() as connection:
            self.repository.get_grant(connection, form.character_id, subject, "character.admin")
            connection.execute(
                text("DELETE FROM console_sessions WHERE expires_at<=:now OR session_hash=:old"),
                {"now": now, "old": digest(previous.encode())},
            )
            connection.execute(
                text("""
                    INSERT INTO console_sessions(session_hash, character_id, subject_id, credential_hash, expires_at)
                    VALUES (:hash, :character, :subject, :credential, :expires)
                """),
                {
                    "hash": digest(secret.encode()),
                    "character": form.character_id,
                    "subject": subject,
                    "credential": digest(form.token.encode()),
                    "expires": now + timedelta(seconds=SESSION_AGE),
                },
            )
        response.set_cookie(
            COOKIE,
            secret,
            httponly=True,
            secure=self.origin(request).startswith("https://"),
            samesite="strict",
            max_age=SESSION_AGE,
            path="/",
        )
        return {"character_id": form.character_id}

    def logout(self, request: Request, response: Response) -> dict:
        self.require_origin(request)
        secret = request.cookies.get(COOKIE, "")
        if 32 <= len(secret) <= 80:
            with self.repository.engine.begin() as connection:
                connection.execute(
                    text("DELETE FROM console_sessions WHERE session_hash=:hash"),
                    {"hash": digest(secret.encode())},
                )
        response.delete_cookie(
            COOKIE,
            path="/",
            httponly=True,
            samesite="strict",
            secure=self.origin(request).startswith("https://"),
        )
        return {"signed_out": True}
