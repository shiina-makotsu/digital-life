"""Extract explicit, grounded preferences for the local life scheduler."""

import re
from collections.abc import Mapping
from dataclasses import dataclass

SUBJECTS = {
    "milk": ("热牛奶", "牛奶", "热奶", "warm milk", "hot milk", "milk"),
    "coffee": ("咖啡", "coffee"),
    "tea": ("茶", "tea"),
    "water": ("白开水", "喝水", "白水", "water"),
    "chat": ("找人聊天", "聊天", "交谈", "社交", "chatting", "chat", "socializing"),
    "read": ("读书", "阅读", "看书", "reading"),
    "craft": ("手工", "做手工", "crafting"),
    "game": ("打游戏", "策略游戏", "游戏", "gaming"),
    "draft": ("写草稿", "写作", "写东西", "writing"),
    "assemble_model": ("拼胶", "组装模型", "模型制作"),
    "walk": ("走路", "散步", "walking"),
    "shower": ("洗澡", "淋浴", "showering"),
}

STANCE = {
    "必须喝": 2,
    "禁忌": -2,
    "不能": -2,
    "绝不": -2,
    "禁止": -2,
    "不可": -2,
    "must not": -2,
    "不太喜欢": -1,
    "不喜欢": -1,
    "不爱": -1,
    "讨厌": -1,
    "回避": -1,
    "避免": -1,
    "dislikes": -1,
    "dislike": -1,
    "does not like": -1,
    "最喜欢": 1,
    "喜欢": 1,
    "偏好": 1,
    "爱喝": 1,
    "爱好": 1,
    "爱聊天": 1,
    "爱": 1,
    "prefers": 1,
    "prefer": 1,
    "likes": 1,
    "like": 1,
}
MARKER = re.compile("|".join(re.escape(word) for word in sorted(STANCE, key=len, reverse=True)))
CLAUSE = re.compile(r"[。！？；;\n]+")
ALIAS_PATTERNS = {
    subject: re.compile(
        "|".join(
            r"\b" + re.escape(alias) + r"\b" if alias.isascii() else re.escape(alias)
            for alias in sorted(aliases, key=len, reverse=True)
        )
    )
    for subject, aliases in SUBJECTS.items()
}


@dataclass(frozen=True)
class Preference:
    subject: str
    stance: int
    field: str
    excerpt: str


def explicit_preferences(fields: Mapping[str, str]) -> dict[str, Preference]:
    result: dict[str, Preference] = {}
    for field in ("core", "personality", "habits", "interests", "boundaries"):
        for clause in CLAUSE.split(fields.get(field, "")):
            phrase = clause.casefold()
            spans = tuple(MARKER.finditer(phrase))
            for i, span in enumerate(spans):
                stop = spans[i + 1].start() if i + 1 < len(spans) else len(phrase)
                # A marker scopes over the listed objects until the next stance or contrast.
                objects = re.split(r"但|不过|而是|然而|\bbut\b", phrase[span.start() : stop], 1)[0]
                stance = STANCE[span.group()]
                for subject, pattern in ALIAS_PATTERNS.items():
                    if not pattern.search(objects):
                        continue
                    prior = result.get(subject)
                    if prior is None or prior.stance != -2:
                        result[subject] = Preference(
                            subject, stance, field, clause[span.start() : stop].strip()[:160]
                        )
    return result
