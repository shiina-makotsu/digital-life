"""按会话证据寻找可续接的项目，歧义时先确认。"""

import re
import unicodedata
from datetime import datetime

from sqlalchemy.engine import Connection

from digital_life.memory.store import MemoryStore
from digital_life.memory.types import MemoryCue, MemoryRecord, MemoryScope, RecallChoice

IDENTIFIER = re.compile(r"[a-z0-9][a-z0-9_-]*")
EXPLICIT_VERSION = re.compile(
    r"(?:(?<![a-z0-9_-])(?:v|version)\s*|版本\s*)([0-9]+)(?![a-z0-9_])", re.I
)
RESUME_WORDS = re.compile(
    r"继续|接着|续上|下一步|接下来|做到哪|进度到"
    r"|(?:昨天|上次|刚才)(?:的|说的|提的)?(?:那|这)(?:个|件|份|版)"
    r"|(?:昨天|上次|刚才)(?:说|提)的(?:呢|吧|[。？?!！…]|$)"
    r"|\b(?:continue|resume)\b",
    re.I,
)
MAX_PROJECT_VERSION = (1 << 63) - 1
PROJECT_CANDIDATES_LIMIT = 50


def _normalize(value: str) -> str:
    return unicodedata.normalize("NFKC", value).casefold().strip()


def is_resume_cue(phrase: str) -> bool:
    phrase = _normalize(phrase)
    return bool(
        RESUME_WORDS.search(phrase) or EXPLICIT_VERSION.fullmatch(phrase.rstrip("。？?!！…"))
    )


def _requested_version(cue: MemoryCue) -> int | None:
    if cue.project_version is not None:
        return cue.project_version if 1 <= cue.project_version <= MAX_PROJECT_VERSION else 0
    matches = {item.lstrip("0") or "0" for item in EXPLICIT_VERSION.findall(_normalize(cue.phrase))}
    if not matches:
        return None
    if len(matches) != 1:
        return 0
    number = matches.pop()
    if len(number) > 19:
        return 0
    value = int(number)
    return value if value <= MAX_PROJECT_VERSION else 0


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
    version = _requested_version(cue)
    if version == 0:
        return RecallChoice("clarify")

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
    elif version is None and not RESUME_WORDS.search(phrase):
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
    version = _requested_version(cue)
    # 先限制项目、版本和可用下一步，避免普通聊天摘要挤掉项目候选。
    candidates = MemoryStore().visible(
        connection,
        scope,
        now,
        project_id=cue.project_id,
        project_version=version,
        limit=PROJECT_CANDIDATES_LIMIT + 1,
        resumable_only=True,
    )
    if len(candidates) > PROJECT_CANDIDATES_LIMIT and (cue.project_id is None or version is None):
        return RecallChoice("clarify" if is_resume_cue(cue.phrase) else "wait")
    return choose_recall(cue, candidates[:PROJECT_CANDIDATES_LIMIT])
