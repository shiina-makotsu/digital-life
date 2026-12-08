"""按会话证据寻找可续接的项目，歧义时先确认。"""

import re
import unicodedata
from datetime import datetime
from urllib.parse import unquote

from sqlalchemy.engine import Connection

from digital_life.memory.store import MemoryStore
from digital_life.memory.types import MemoryCue, MemoryRecord, MemoryScope, RecallChoice

IDENTIFIER = re.compile(r"[a-z0-9][a-z0-9_-]*")
CHINESE_DIGITS = "零一二三四五六七八九"
CHINESE_NUMBER = rf"(?:[{CHINESE_DIGITS}]?十[{CHINESE_DIGITS}]?|[{CHINESE_DIGITS}两])"
EXPLICIT_VERSION = re.compile(
    rf"(?:(?<![a-z0-9_-])(?:version|v)\s*|版本\s*)([0-9]+)(?![a-z0-9_-]|\.[0-9])"
    rf"|(?<![0-9.])(?:第\s*)?([0-9]+|{CHINESE_NUMBER})\s*版(?!本)"
)
RESUME_WORDS = re.compile(
    r"继续|接着|接上|续上|下一步|接下来|做到哪|进度到"
    r"|(?:昨天|上次|刚才|之前)(?:的|说的|提的)?(?:那|这)(?:个|件|份|版|块)"
    r"|(?:昨天|上次|刚才)(?:说|提)的(?:呢|吧|[。？?!！…]|$)"
    r"|(?:还是)?按(?:昨天|上次|刚才|之前)的(?:来|做|走)"
    r"|\b(?:continue|resume)\b",
)
NON_ACTIONABLE = re.compile(
    r"(?:别|不|不用|无需|停止|取消)(?:再|要|用)?\s*(?:继续|接着|接上|续上)|\b(?:don['’]t|do not)\s+(?:continue|resume)\b"
)
PROJECT_TITLE = re.compile(r"《([^》]+)》|「([^」]+)」|『([^』]+)』")
REPORTED_SPEECH = re.compile(r'“[^”]*”|"[^"\n]*"|`[^`\n]*`|(?m:^[ \t]*>[^\n]*)')
BARE_CONTEXT = re.compile(
    r"(?:[\s,，。？?!！…、]|那就|吧|呢|呀|啊|好的?|行|做|弄|看看|说的|提的|的|"
    r"(?:昨天|上次|刚才|之前)(?:的|说的|提的)?|(?:那|这)(?:个|件|份|版|块|一项))*+"
)
MAX_PROJECT_VERSION = (1 << 63) - 1
PROJECT_CANDIDATES_LIMIT = 50
FILE_ENDING = re.compile(r"\.(?:docx|md|txt|pdf|xlsx|png|gif|webp|jpe?g|zip)$")
FILE_VERSION = re.compile(r"(?:[\s_.-]+v([0-9]+)|[\s_.-]*第([0-9]+|[一二三四五六七八九十两]+)版)$")


def _normalize(value: str) -> str:
    return unicodedata.normalize("NFKC", value).casefold().strip()


def is_resume_cue(phrase: str) -> bool:
    # 引号里的转述不是指令；书名号和项目名仍可作为实体线索。
    phrase = _intent_text(_normalize(phrase))
    return bool(
        not NON_ACTIONABLE.search(phrase)
        and (
            RESUME_WORDS.search(phrase)
            or (EXPLICIT_VERSION.search(phrase) and _has_only_context(phrase))
        )
    )


def _intent_text(phrase: str) -> str:
    return PROJECT_TITLE.sub(" ", REPORTED_SPEECH.sub(" ", phrase)).strip()


def _has_only_context(phrase: str) -> bool:
    # 只有省略了项目名称的短句，才允许用当前会话里唯一的候选续接。
    # 语气词匹配后不用回溯，连续标点或空白也能保持线性扫描。
    return (
        BARE_CONTEXT.fullmatch(RESUME_WORDS.sub("", EXPLICIT_VERSION.sub("", phrase))) is not None
    )


def parse_version_number(number: str) -> int:
    if number.isascii():
        number = number.lstrip("0") or "0"
        return int(number) if len(number) <= 19 else 0
    if number == "两":
        return 2
    if "十" not in number:
        return CHINESE_DIGITS.index(number)
    tens, units = number.split("十", 1)
    return (CHINESE_DIGITS.index(tens) if tens else 1) * 10 + CHINESE_DIGITS.index(units or "零")


def attachment_recall_cue(phrase: str, media_refs: list[str], person_id: str) -> MemoryCue | None:
    if len(media_refs) > 8 or NON_ACTIONABLE.search(_intent_text(_normalize(phrase))):
        return None
    named_versions = set()
    for reference in media_refs:
        # A filename supplies identity and version. The attachment's contents remain unobserved.
        path = reference.split("?", 1)[0].split("#", 1)[0].replace("\\", "/")
        basename = unquote(path.rsplit("/", 1)[-1])
        if len(basename) > 160:
            continue
        stem, removed = FILE_ENDING.subn("", _normalize(basename))
        match = FILE_VERSION.search(stem) if removed else None
        if not match:
            continue
        raw = match.group(1) or match.group(2)
        if not raw.isascii() and re.fullmatch(CHINESE_NUMBER, raw) is None:
            continue
        version = parse_version_number(raw)
        name = stem[: match.start()].strip(" ._-")
        if name and 0 < version <= MAX_PROJECT_VERSION:
            named_versions.add((name, version))
    if len(named_versions) != 1:
        return None
    name, version = next(iter(named_versions))
    return MemoryCue(phrase, project_version=version, person_id=person_id, attachment_name=name)


def _requested_version(cue: MemoryCue, intent: str) -> int | None:
    if cue.project_version is not None:
        return cue.project_version if 1 <= cue.project_version <= MAX_PROJECT_VERSION else 0
    matches = {
        parse_version_number(prefix or ordinal)
        for prefix, ordinal in EXPLICIT_VERSION.findall(intent)
    }
    if not matches:
        return None
    if len(matches) != 1:
        return 0
    value = matches.pop()
    return value if value <= MAX_PROJECT_VERSION else 0


def _named_candidates(phrase: str, candidates: list[MemoryRecord]) -> list[MemoryRecord]:
    titles = {
        _normalize(title) for matches in PROJECT_TITLE.findall(phrase) for title in matches if title
    }
    if titles:
        matched = set()
        selected = []
        for item in candidates:
            names = titles & _project_names(item)
            if names:
                matched.update(names)
                selected.append(item)
        return selected if matched == titles else []
    hits: dict[tuple[int, int], list[MemoryRecord]] = {}
    for item in candidates:
        for name in _project_names(item):
            pattern = re.escape(name)
            if IDENTIFIER.fullmatch(name):
                pattern = rf"(?<![a-z0-9_-]){pattern}(?![a-z0-9_-])"
            for match in re.finditer(pattern, phrase):
                hits.setdefault(match.span(), []).append(item)
    # 「联机手册」包含「手册」时，用覆盖同一位置的完整名称。并列出现的两个项目仍需确认。
    selected = set()
    farthest_end = 0
    for start, end in sorted(hits, key=lambda span: (span[0], -span[1])):
        if end > farthest_end:
            farthest_end = end
            selected.update(hits[(start, end)])
    return [item for item in candidates if item in selected]


def _project_names(item: MemoryRecord) -> set[str]:
    return {
        _normalize(name) for name in (item.project_id, item.project_label) if name and name.strip()
    }


def choose_recall(cue: MemoryCue, candidates: list[MemoryRecord]) -> RecallChoice:
    phrase = REPORTED_SPEECH.sub(" ", _normalize(cue.phrase)).strip()
    if not phrase and not cue.attachment_name:
        return RecallChoice("wait")
    intent = _intent_text(phrase)
    if NON_ACTIONABLE.search(intent):
        return RecallChoice("wait")
    version = _requested_version(cue, intent)
    if version == 0:
        return RecallChoice("clarify")

    eligible = [
        item
        for item in candidates
        if item.project_id
        and item.project_version is not None
        and item.next_step
        and (cue.person_id is None or item.person_id is None or item.person_id == cue.person_id)
        and (cue.project_id is None or item.project_id == cue.project_id)
    ]
    if cue.attachment_name and version is not None:
        eligible = [
            item
            for item in eligible
            if cue.attachment_name in _project_names(item) and item.project_version <= version
        ]
        if len({item.project_id for item in eligible}) > 1:
            return RecallChoice("clarify", tuple(eligible[:4]))
        if eligible:
            latest = max(item.project_version for item in eligible)
            eligible = [item for item in eligible if item.project_version == latest]
    elif cue.project_id is None:
        named = _named_candidates(phrase, eligible)
        if named:
            eligible = named
        elif (
            PROJECT_TITLE.search(phrase)
            or not is_resume_cue(phrase)
            or not _has_only_context(phrase)
        ):
            return RecallChoice("wait")
    # 先定项目再对版本，避免提到的项目缺少对应版本时，串到另一个同版本项目。
    if not cue.attachment_name:
        eligible = [item for item in eligible if version is None or item.project_version == version]

    if not eligible:
        return RecallChoice("wait")
    groups = {(item.project_id, item.project_version) for item in eligible}
    if len(groups) != 1 or len({item.next_step for item in eligible}) != 1:
        return RecallChoice("clarify", tuple(eligible[:4]))
    return RecallChoice("inspect_project", tuple(eligible[:2]))


def recall_project(
    connection: Connection, scope: MemoryScope, cue: MemoryCue, now: datetime
) -> RecallChoice:
    version = _requested_version(cue, _intent_text(_normalize(cue.phrase)))
    # 先限制项目、版本和可用下一步，避免普通聊天摘要挤掉项目候选。
    candidates = MemoryStore().visible(
        connection,
        scope,
        now,
        project_id=cue.project_id,
        project_version=version if cue.project_id is not None else None,
        limit=PROJECT_CANDIDATES_LIMIT + 1,
        resumable_only=True,
        person_id=cue.person_id,
    )
    if len(candidates) > PROJECT_CANDIDATES_LIMIT and (cue.project_id is None or version is None):
        return RecallChoice("clarify" if is_resume_cue(cue.phrase) else "wait")
    return choose_recall(cue, candidates[:PROJECT_CANDIDATES_LIMIT])
