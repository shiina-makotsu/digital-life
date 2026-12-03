import os
from dataclasses import dataclass, field
from datetime import UTC, datetime
from secrets import compare_digest

from sqlalchemy.engine import make_url

SYNTHETIC_ANCHOR = datetime(2026, 12, 3, 1, 0, tzinfo=UTC)
FIXTURE_CHARACTER = "test-roommate"
FIXTURE_CHANNEL = "sim-chat-account"
FIXTURE_GROUP = "sim-group"
FIXTURE_PRIVATE = "sim-private"
SUBJECTS = (
    ("fixture-owner", "DL_FIXTURE_OWNER_TOKEN"),
    ("fixture-reader", "DL_FIXTURE_READER_TOKEN"),
    ("fixture-channel", "DL_FIXTURE_CHANNEL_TOKEN"),
)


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

    @classmethod
    def from_environment(cls) -> "Settings":
        require_fixture_profile()
        tokens = tuple((subject, os.getenv(key, "").encode()) for subject, key in SUBJECTS)
        if any(len(value) < 32 for _, value in tokens) or len({v for _, v in tokens}) != len(
            tokens
        ):
            raise RuntimeError(
                "Set three distinct synthetic fixture tokens, each at least 32 bytes."
            )
        cursor_key = os.getenv("DL_CURSOR_KEY", "").encode()
        if not cursor_key:
            raise RuntimeError("Set DL_CURSOR_KEY to a generated Fernet key.")
        return cls(database_url(), cursor_key, tokens)

    def authenticate(self, credential: str) -> str | None:
        encoded = credential.encode()
        for subject, expected in self.tokens:
            if compare_digest(encoded, expected):
                return subject
        return None
