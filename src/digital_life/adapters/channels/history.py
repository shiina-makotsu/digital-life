"""Bounded connector-local identifiers for private consent and scoped replies."""

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Protocol

from .models import PlatformMessage


class ConversationHistory(Protocol):
    def record(self, channel_id: str, message: PlatformMessage) -> None: ...

    def established(self, channel_id: str, conversation_id: str) -> bool: ...

    def can_quote(self, channel_id: str, conversation_id: str, message_id: str) -> bool: ...


class SqliteConversationHistory:
    """Keep route/message IDs and tombstones, with no retained text or attachments."""

    def __init__(self, path: Path, quote_limit: int = 4096) -> None:
        if quote_limit < 1:
            raise ValueError("quote_limit must be positive")
        self.path = path
        self.quote_limit = quote_limit
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS channel_private_contacts (
                    channel_id TEXT, conversation_id TEXT,
                    PRIMARY KEY (channel_id, conversation_id)
                );
                CREATE TABLE IF NOT EXISTS channel_message_refs (
                    channel_id TEXT, conversation_id TEXT, message_id TEXT, usable INTEGER NOT NULL,
                    PRIMARY KEY (channel_id, conversation_id, message_id)
                );
                CREATE INDEX IF NOT EXISTS ix_channel_message_refs_channel
                ON channel_message_refs (channel_id);
            """)

    def record(self, channel_id: str, message: PlatformMessage) -> None:
        if message.kind not in ("created", "deleted"):
            return
        route = message.route.conversation_id
        key = (channel_id, route, message.message_id, int(message.kind == "created"))
        with closing(sqlite3.connect(self.path)) as connection, connection:
            # A delayed 'created' observation must never undo an established deletion.
            connection.execute(
                """
                INSERT INTO channel_message_refs VALUES (?, ?, ?, ?)
                ON CONFLICT (channel_id, conversation_id, message_id)
                DO UPDATE SET usable = MIN(usable, excluded.usable)
            """,
                key,
            )
            connection.execute(
                """
                DELETE FROM channel_message_refs WHERE rowid IN (
                    SELECT rowid FROM channel_message_refs WHERE channel_id = ?
                    ORDER BY rowid DESC LIMIT -1 OFFSET ?
                )
            """,
                (channel_id, self.quote_limit),
            )
            if message.route.kind == "private" and message.kind == "created":
                connection.execute(
                    "INSERT OR IGNORE INTO channel_private_contacts VALUES (?, ?)",
                    (channel_id, route),
                )

    def established(self, channel_id: str, conversation_id: str) -> bool:
        with closing(sqlite3.connect(self.path)) as connection:
            return (
                connection.execute(
                    """
                SELECT 1 FROM channel_private_contacts WHERE channel_id = ? AND conversation_id = ?
            """,
                    (channel_id, conversation_id),
                ).fetchone()
                is not None
            )

    def can_quote(self, channel_id: str, conversation_id: str, message_id: str) -> bool:
        with closing(sqlite3.connect(self.path)) as connection:
            return (
                connection.execute(
                    """
                SELECT 1 FROM channel_message_refs WHERE channel_id = ? AND conversation_id = ?
                AND message_id = ? AND usable = 1
            """,
                    (channel_id, conversation_id, message_id),
                ).fetchone()
                is not None
            )
