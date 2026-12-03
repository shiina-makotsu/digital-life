"""Rule-based project recall. Ambiguous references stay read-only."""

import re
import unicodedata
from datetime import datetime

from sqlalchemy.engine import Connection

from digital_life.memory.store import MemoryStore
from digital_life.memory.types import MemoryCue, MemoryRecord, MemoryScope, RecallChoice

IDENTIFIER = re.compile(r"[a-z0-9][a-z0-9_-]*")
EXPLICIT_VERSION = re.compile(r"(?:\b(?:v|version)\s*|版本\s*)([0-9]+)\b", re.I)


def _normalize(value: str) -> str:
    return unicodedata.normalize("NFKC", value).casefold().strip()


def _matches(phrase: str, record: MemoryRecord, identifiers: set[str]) -> bool:
    if record.project_id and _normalize(record.project_id) in identifiers:
        return True
    if record.project_label and _normalize(record.project_label) in phrase:
        return True
    return any(len(word) >= 3 and word in _normalize(record.summary) for word in identifiers)


def choose_recall(cue: MemoryCue, candidates: list[MemoryRecord]) -> RecallChoice:
    phrase = _normalize(cue.phrase)
    if not phrase:
        return RecallChoice("wait")
    identifiers = set(IDENTIFIER.findall(phrase))
    provided_version = EXPLICIT_VERSION.search(phrase)
    version = cue.project_version
    if version is None and provided_version:
        version = int(provided_version.group(1))

    eligible = [
        item
        for item in candidates
        if item.project_id
        and item.project_version is not None
        and item.next_step
        and (cue.project_id is None or item.project_id == cue.project_id)
        and (version is None or item.project_version == version)
    ]
    explicit = [item for item in eligible if _matches(phrase, item, identifiers)]
    if cue.project_id is not None:
        eligible = explicit or eligible
    elif explicit:
        eligible = explicit
    elif not (
        version is not None
        or any(
            marker in phrase
            for marker in ("继续", "接着", "上次", "昨天", "下一步", "continue", "resume")
        )
    ):
        return RecallChoice("wait")

    if not eligible:
        return RecallChoice("wait")
    groups = {(item.project_id, item.project_version) for item in eligible}
    if len(groups) != 1:
        return RecallChoice("clarify", tuple(eligible[:4]))
    return RecallChoice("inspect_project", tuple(eligible[:2]))


def recall_project(
    connection: Connection, scope: MemoryScope, cue: MemoryCue, now: datetime
) -> RecallChoice:
    return choose_recall(
        cue,
        MemoryStore().visible(
            connection,
            scope,
            now,
            project_id=cue.project_id,
            project_version=cue.project_version,
        ),
    )
