"""只从带明确表态的短句提取计划与偏好，保留模糊消息供复核。"""

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from digital_life.memory.recall import EXPLICIT_VERSION, MAX_PROJECT_VERSION, parse_version_number

MAX_LEARNING_CHARS = 480

PREFERENCES = {
    "document_review": ("文档检查顺序", {"outline": "先核对目录", "footnotes": "先核对脚注"}),
    "drink": ("饮品", {"tea": "茶", "water": "水", "coffee": "咖啡"}),
    "leisure": ("休闲活动", {"reading": "阅读", "gaming": "打游戏", "crafting": "做手工"}),
}
UNCERTAIN = re.compile(
    r"假设|如果|也许|可能|大概|我猜|说不定|转述|有人说|他说|她说|只是举例|测试一下"
)
STEP = re.compile(r"^(?:下一步(?:是)?|接下来(?:要)?|待办(?:是)?|先)\s*[:：]?\s*(?P<step>.+)$")
CHANGE = re.compile(
    r"(?:^|[,，。;；])\s*(?:那就|就|我想)?\s*改(?:成|为|去)?\s*(?P<step>[^，,。!！?？;；\n]+)$"
)
PREF = re.compile(
    r"^我(?:平时|通常|一向|一直|以后|现在|更|改成|改为)?(?:习惯|偏好|喜欢|更喜欢|不再喜欢|现在不喜欢)(?P<value>.+)$"
)
PAUSE = re.compile(
    r"^(?:这件事?|这个项目|上次那件事?)?\s*(?P<when>明天|后天|周[一二三四五六日天]|星期[一二三四五六日天])\s*(?:再说|再做|再继续|处理)$"
)
STOP = re.compile(r"^(?:先暂停|暂缓|暂停|取消|恢复)(?:这件事?|这个项目|上次那件事?|吧)?$")
ACTION_VALUES = {
    label: (dimension, value)
    for dimension, (_, options) in PREFERENCES.items()
    for value, label in options.items()
}
ACTION_VALUES.update(
    {
        "核对目录": ("document_review", "outline"),
        "核对脚注": ("document_review", "footnotes"),
        "喝茶": ("drink", "tea"),
        "喝水": ("drink", "water"),
        "喝咖啡": ("drink", "coffee"),
        "看书": ("leisure", "reading"),
        "玩游戏": ("leisure", "gaming"),
    }
)


@dataclass(frozen=True)
class Intent:
    kind: str
    label: str | None = None
    version: int | None = None
    value: str | None = None
    key: str | None = None
    state: str = "active"
    resume_at: datetime | None = None
    note: str | None = None


def normalize_label(value: str) -> str:
    return unicodedata.normalize("NFKC", value).casefold().strip()


def stable_key(value: str) -> str:
    return hashlib.sha256(normalize_label(value).encode()).hexdigest()[:28]


def _clean(value: str) -> str:
    return value.strip().rstrip("。！？!?！…").strip()


def _resume_date(value: str, now: datetime, zone: str) -> datetime:
    local = now.astimezone(ZoneInfo(zone))
    if value in ("明天", "后天"):
        shift = 1 if value == "明天" else 2
    else:
        day = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}[value[-1]]
        shift = (day - local.weekday()) % 7
    candidate = datetime.combine(local.date() + timedelta(days=shift), time(9), local.tzinfo)
    return candidate if candidate > local else candidate + timedelta(days=7)


def extract_memory(phrase: str, now: datetime, zone: str) -> Intent | None:
    if not phrase or len(phrase) > MAX_LEARNING_CHARS:
        return None
    clean = _clean(phrase)
    if not clean or "\n" in clean or clean.startswith((">", "“", '"', "`")):
        return None
    question = phrase.rstrip().endswith(("？", "?"))
    if UNCERTAIN.search(clean):
        return Intent("candidate", note="语句含有假设或转述信号，须有后续证据")
    for match in EXPLICIT_VERSION.finditer(normalize_label(clean)):
        # NFKC 也可能改变字符长度。用同一份规范文本定位版本，显示标签从可对齐的原文读取。
        norm = unicodedata.normalize("NFKC", clean).casefold()
        if len(norm) != len(clean):
            return Intent("candidate", note="项目版本和标题需要核对")
        raw_label = clean[: match.start()].strip(" 《》「」『』")
        if not raw_label or len(raw_label) > 64 or re.search(r"[,，:：。;；?？]", raw_label):
            continue
        # 「继续阅读表第二版」是召回请求，不能被写成一个名叫「继续阅读表」的新项目。
        if raw_label.startswith(
            ("继续", "接着", "接上", "续上", "取消", "暂停", "不是", "想问", "那就")
        ):
            continue
        label = re.sub(r"^(?:项目(?:叫|是|名为)|先定一下)\s*", "", raw_label).strip()
        ending = clean[match.end() :].lstrip(" ，,：:；;")
        version = parse_version_number(match[1] or match[2])
        if not label or not 1 <= version <= MAX_PROJECT_VERSION or question:
            return Intent("candidate", note="计划的项目或版本需要确认")
        if not ending:
            return Intent("anchor", label, version, note="已识别项目版本，等待明确下一步")
        if step := STEP.fullmatch(ending):
            value = _clean(step["step"])
            if value and len(value) <= 240:
                return Intent("project", label, version, value)
        return Intent("candidate", note="已识别项目版本，尚未找到明确的下一步")
    if question:
        return None
    if change := CHANGE.search(clean):
        value = _clean(change["step"])
        if value and len(value) <= 240:
            return Intent("update_step", value=value)
    if pause := PAUSE.fullmatch(clean):
        return Intent(
            "plan_state", state="paused", resume_at=_resume_date(pause["when"], now, zone)
        )
    if STOP.fullmatch(clean):
        state = (
            "cancelled"
            if clean.startswith("取消")
            else "active"
            if clean.startswith("恢复")
            else "paused"
        )
        return Intent("plan_state", state=state)
    if step := STEP.fullmatch(clean):
        value = _clean(step["step"])
        if clean.startswith(("接下来", "下一步", "待办")) and value and len(value) <= 240:
            return Intent("update_step", value=value)
    if preference := PREF.fullmatch(clean):
        value = _clean(re.split(r"[,，。;；]", preference["value"], maxsplit=1)[0])
        if not value or len(value) > 120:
            return Intent("candidate", note="偏好内容需要确认")
        negative = "不再喜欢" in clean or "现在不喜欢" in clean
        known = ACTION_VALUES.get(value)
        if known:
            dimension, choice = known
            return Intent(
                "preference",
                value=value,
                key=dimension,
                state="cancelled" if negative else "active",
                note=choice,
            )
        # 不对明示的个人喜欢对象补分类，不把表态扩展成关于人的特征推断。
        return Intent(
            "preference",
            value=value,
            key="stated:" + stable_key(value),
            state="cancelled" if negative else "active",
        )
    return None


def preference_query(phrase: str) -> str | None:
    phrase = _clean(phrase)
    if re.fullmatch(
        r"我(?:平时|通常|一般)(?:(?:喜欢)?喝什么(?:饮品|饮料)?|喜欢什么(?:饮品|饮料))(?:呢|来着)?",
        phrase,
    ):
        return "drink"
    if re.fullmatch(
        r"我(?:平时|通常|一般)(?:先)?(?:核对|检查|看)(?:哪块|哪一项|哪里|什么)(?:呢|来着)?", phrase
    ):
        return "document_review"
    if re.fullmatch(r"我(?:平时|通常|一般)(?:闲下来|休息时)?喜欢做什么(?:呢|来着)?", phrase):
        return "leisure"
    if re.fullmatch(r"我(?:平时|通常|一般)?(?:更)?喜欢什么(?:呢|来着)?", phrase):
        return "any"
    return None
