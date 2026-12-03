"""Stable deduplication for independently checked external plugin evidence."""

import sqlite3
from contextlib import closing
from pathlib import Path

from .contract import Invocation, PluginError, ReceiptAssessment


class SqliteVerifiedFacts:
    """Store scoped evidence identifiers only, alongside the caller's fact registrar."""

    def __init__(self, database: Path):
        self.database = database
        with closing(sqlite3.connect(database)) as connection, connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS plugin_verified_facts (
                    plugin_id TEXT NOT NULL,
                    connection_id TEXT NOT NULL,
                    connection_revision INTEGER NOT NULL,
                    invocation_id TEXT NOT NULL,
                    evidence_id TEXT NOT NULL,
                    PRIMARY KEY (plugin_id, connection_id, connection_revision, invocation_id, evidence_id)
                )
            """)

    def record(self, invocation: Invocation, assessment: ReceiptAssessment) -> bool:
        if (
            assessment.destination != "external_fact"
            or not assessment.evidence_id
            or assessment.result.get("invocation_id") != invocation.request["invocation_id"]
            or assessment.result.get("capability") != invocation.request["capability"]
        ):
            raise PluginError("plugin_fact_not_verified")
        key = (
            invocation.plugin_id,
            invocation.connection_id,
            invocation.connection_revision,
            invocation.request["invocation_id"],
            assessment.evidence_id,
        )
        with closing(sqlite3.connect(self.database)) as connection, connection:
            result = connection.execute(
                "INSERT OR IGNORE INTO plugin_verified_facts VALUES (?, ?, ?, ?, ?)", key
            )
            return result.rowcount == 1
