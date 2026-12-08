import os
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime
from math import isfinite
from pathlib import Path
from secrets import compare_digest
from typing import Literal
from urllib.parse import urlsplit

from sqlalchemy.engine import make_url

from digital_life.plugins.presentation import PRESENTATION_PLUGINS

SYNTHETIC_ANCHOR = datetime(2026, 12, 3, 1, 0, tzinfo=UTC)
FIXTURE_OWNER = "fixture-owner"
FIXTURE_CHARACTER = "test-roommate"
FIXTURE_CHANNEL = "sim-chat-account"
FIXTURE_GROUP = "sim-group"
FIXTURE_PRIVATE = "sim-private"
FIXTURE_TELEGRAM = "sim-telegram-account"
FIXTURE_TELEGRAM_GROUP = "sim-telegram-group"
FIXTURE_TELEGRAM_PRIVATE = "sim-telegram-private"
FIXTURE_DISCORD = "discord-account"
FIXTURE_DESKTOP = "sim-desktop-account"
FIXTURE_DESKTOP_PRIVATE = "sim-desktop-private"
SUBJECTS = (
    (FIXTURE_OWNER, "DL_FIXTURE_OWNER_TOKEN"),
    ("fixture-reader", "DL_FIXTURE_READER_TOKEN"),
    ("fixture-channel", "DL_FIXTURE_CHANNEL_TOKEN"),
)
OPTIONAL_SUBJECTS = (
    ("fixture-telegram", "DL_FIXTURE_TELEGRAM_TOKEN"),
    ("discord-connector", "DL_DISCORD_CORE_TOKEN"),
    ("fixture-sensor", "DL_FIXTURE_SENSOR_TOKEN"),
    ("fixture-desktop", "DL_FIXTURE_DESKTOP_TOKEN"),
) + tuple((plugin.subject, plugin.token_variable) for plugin in PRESENTATION_PLUGINS)


def require_fixture_profile() -> None:
    if os.getenv("DL_PROFILE") != "local_fixture":
        raise RuntimeError("Set DL_PROFILE=local_fixture to run the W1 service or seed.")


def database_url() -> str:
    value = os.getenv("DL_DATABASE_URL", "")
    if not value or make_url(value).drivername != "postgresql+psycopg":
        raise RuntimeError("Set DL_DATABASE_URL to a postgresql+psycopg database URL.")
    return value


@dataclass(frozen=True)
class Settings:
    database_url: str = field(repr=False)
    cursor_key: bytes = field(repr=False)
    tokens: tuple[tuple[str, bytes], ...] = field(repr=False)
    runtime_enabled: bool = False
    life_enabled: bool = False
    integrations_enabled: bool = False
    simulated_social_enabled: bool = False
    poll_seconds: float = 0.4
    lease_seconds: float = 8
    alarm_grace_seconds: float = 1800
    model_day_cost: int = 0
    model_rate_ceiling: int = 0
    cat_enabled: bool = False
    persona_path: Path | None = field(default=None, repr=False)
    update_directory: Path | None = field(default=None, repr=False)
    release_version: str | None = None
    console_origin: str | None = None
    managed_channel_dir: Path | None = field(default=None, repr=False)
    chatgpt_plan_dir: Path | None = field(default=None, repr=False)
    local_console_dir: Path | None = field(default=None, repr=False)
    portable_home: Path | None = field(default=None, repr=False)
    portable_app_dir: Path | None = field(default=None, repr=False)
    workspace_dir: Path | None = field(default=None, repr=False)
    api_port: int = 8765
    boot_local_worker: bool = False
    life_policy: Literal["desire", "schedule"] = "desire"

    @classmethod
    def from_environment(cls) -> "Settings":
        require_fixture_profile()
        tokens = tuple((subject, os.getenv(key, "").encode()) for subject, key in SUBJECTS)
        tokens += tuple(
            (subject, value.encode())
            for subject, key in OPTIONAL_SUBJECTS
            if (value := os.getenv(key, ""))
        )
        if any(len(value) < 32 for _, value in tokens) or len({v for _, v in tokens}) != len(
            tokens
        ):
            raise RuntimeError(
                "Set the three fixture tokens. All configured tokens must be distinct and at least 32 bytes."
            )
        cursor_key = os.getenv("DL_CURSOR_KEY", "").encode()
        if not cursor_key:
            raise RuntimeError("Set DL_CURSOR_KEY to a generated Fernet key.")
        poll = float(os.getenv("DL_RUNTIME_POLL_SECONDS", "0.4"))
        lease = float(os.getenv("DL_RUNTIME_LEASE_SECONDS", "8"))
        grace = float(os.getenv("DL_WAKE_GRACE_SECONDS", "1800"))
        if not all(isfinite(value) for value in (poll, lease, grace)) or not (
            0 < poll <= 30 and 2 * poll < lease <= 300 and 0 <= grace <= 86400
        ):
            raise RuntimeError("Invalid worker polling, lease or alarm grace setting.")
        chat_cost = int(os.getenv("DL_MODEL_CHAT_DAY_MICROUNITS", "0"))
        chat_rate = int(os.getenv("DL_MODEL_CHAT_RATE_CEILING", "0"))
        if (
            min(chat_cost, chat_rate) < 0
            or max(chat_cost, chat_rate) > 10**12
            or bool(chat_cost) != bool(chat_rate)
        ):
            raise RuntimeError(
                "Configure both positive live-chat budget values, or leave both zero."
            )
        console_origin = os.getenv("DL_CONSOLE_ORIGIN", "").rstrip("/")
        if console_origin:
            origin = urlsplit(console_origin)
            if (
                not origin.hostname
                or origin.path
                or origin.query
                or origin.fragment
                or origin.username is not None
                or (
                    origin.scheme != "https"
                    and not (
                        origin.scheme == "http"
                        and origin.hostname in {"localhost", "127.0.0.1", "::1"}
                    )
                )
            ):
                raise RuntimeError("Set DL_CONSOLE_ORIGIN to the browser's HTTPS origin.")
        managed = os.getenv("DL_MANAGED_CHANNEL_DIR")
        if managed and not any(subject == "fixture-telegram" for subject, _ in tokens):
            # 内置网关与核心在同一进程部署，缺省时生成独立的内部授权令牌。
            tokens += (("fixture-telegram", secrets.token_urlsafe(36).encode()),)
        life_policy = os.getenv("DL_LIFE_POLICY", "desire")
        if life_policy not in {"desire", "schedule"}:
            raise RuntimeError("Set DL_LIFE_POLICY to desire or schedule.")
        return cls(
            database_url(),
            cursor_key,
            tokens,
            runtime_enabled=os.getenv("DL_RUNTIME_ENABLED", "1") == "1",
            life_enabled=os.getenv("DL_LIFE_ENABLED", "1") == "1",
            integrations_enabled=os.getenv("DL_INTEGRATIONS_ENABLED", "1") == "1",
            simulated_social_enabled=os.getenv("DL_SIMULATED_SOCIAL", "0") == "1",
            poll_seconds=poll,
            lease_seconds=lease,
            alarm_grace_seconds=grace,
            model_day_cost=chat_cost,
            model_rate_ceiling=chat_rate,
            cat_enabled=os.getenv("DL_ROOM_CAT_ENABLED", "0") == "1",
            persona_path=Path(persona_path)
            if (persona_path := os.getenv("DL_PERSONA_FILE"))
            else None,
            update_directory=Path(update_directory)
            if (update_directory := os.getenv("DL_UPDATE_DIR"))
            else None,
            release_version=os.getenv("DL_RELEASE_VERSION"),
            console_origin=console_origin or None,
            managed_channel_dir=Path(managed).resolve() if managed else None,
            chatgpt_plan_dir=Path(plan_directory).resolve()
            if (plan_directory := os.getenv("DL_CHATGPT_PLAN_DIR"))
            else None,
            local_console_dir=Path(local_console).resolve()
            if (local_console := os.getenv("DL_LOCAL_CONSOLE_DIR"))
            else None,
            portable_home=Path(portable_home).resolve()
            if (portable_home := os.getenv("DL_PORTABLE_HOME"))
            else None,
            portable_app_dir=Path(portable_app).resolve()
            if (portable_app := os.getenv("DL_PORTABLE_APP_DIR"))
            else None,
            workspace_dir=Path(workspace).absolute()
            if (workspace := os.getenv("DL_WORKSPACE_DIR"))
            else None,
            api_port=int(os.getenv("DL_PORT", "8765")),
            boot_local_worker=os.getenv("DL_BOOT_LOCAL_WORKER", "0") == "1",
            life_policy=life_policy,
        )

    def authenticate(self, credential: str) -> str | None:
        encoded = credential.encode()
        for subject, expected in self.tokens:
            if compare_digest(encoded, expected):
                return subject
        return None
