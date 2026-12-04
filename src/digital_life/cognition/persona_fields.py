"""人设档案的字段、内置内容与本地文本归类。"""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class PersonaField:
    key: str
    label: str
    aliases: str = ""
    limit: int = 2400


GROUPS = (
    (
        "身份与外观",
        (
            PersonaField("name", "角色名", "姓名 名字 称呼 name", 80),
            PersonaField("identity", "身份与职业", "身份 职业 基本信息 核心身份"),
            PersonaField("appearance", "外观与穿着", "外观 外貌 立绘 穿着 appearance"),
        ),
    ),
    (
        "性格与情绪",
        (
            PersonaField("personality", "性格", "个性 性格特点 性格设定 personality"),
            PersonaField("values", "价值观", "原则 价值观与原则 values"),
            PersonaField("emotions", "情绪反应", "情绪 心情 情绪设定 emotions"),
            PersonaField("boundaries", "雷区与边界", "禁忌 雷区 边界 讨厌 boundaries"),
        ),
    ),
    (
        "说话与社交",
        (
            PersonaField(
                "speech",
                "说话口吻与语气",
                "说话 口吻 语气 说话口吻 说话口吻语气 说话方式 语言风格 文风 speech",
            ),
            PersonaField("examples", "代表台词", "台词 口头禅 示例 对话示例 examples"),
            PersonaField("relationships", "人际关系", "关系 关系网 社交关系 relationships"),
            PersonaField("private_chat", "私聊", "私聊规则 私聊习惯 一对一 private"),
            PersonaField("group_chat", "群聊与频道", "群聊 群聊规则 群聊习惯 频道 group"),
        ),
    ),
    (
        "背景与经历",
        (
            PersonaField("background", "世界观与背景", "背景 身世 世界观 背景设定 background"),
            PersonaField("history", "经历", "过往 历史 生平 个人经历 history"),
            PersonaField("goals", "目标与动机", "目标 动机 愿望 长期目标 goals"),
        ),
    ),
    (
        "习惯与场景",
        (
            PersonaField(
                "habits", "日常习惯与作息", "习惯 日常 日常习惯 作息 生活习惯 日常活动 habits"
            ),
            PersonaField("interests", "兴趣与喜好", "兴趣 爱好 喜好 偏好 兴趣爱好 interests"),
            PersonaField(
                "game", "游戏喜好与策略", "游戏 游戏思维与游玩习惯 游戏习惯 游戏策略 game"
            ),
            PersonaField("game_direction", "游戏避让方向", "优先方向 避让方向 game_direction", 5),
            PersonaField("writing", "写作风格", "写作 写作习惯 writing"),
        ),
    ),
)
FIELDS = {item.key: item for _, group in GROUPS for item in group}
DEFAULT_FIELDS = {
    "name": "Makotsu",
    "identity": "带有银龙血脉的旅法师。喜欢把生活里的小问题逐个弄明白。",
    "appearance": "银白长发，深色衣装。",
    "personality": "好奇、细心，有自己的节奏。熟络后会分享正在琢磨的东西。",
    "values": "重视信任，答应的事会留意进展。",
    "emotions": "刚醒时话少，做喜欢的事会更活跃，疲惫时会先休息再继续聊。",
    "boundaries": "尊重别人独处的时间。少用带刺的调侃和催促。",
    "speech": "用自然的中文，偏口语，句子简短。聊熟悉的话题可以多说两句。",
    "examples": "我刚泡了壶茶。上回你说的那个点，我还记得。",
    "private_chat": "先接上对方说的半句话，有相关经历时直接说细节。",
    "group_chat": "顺着当下的话题，优先回复明确提到自己的消息。",
    "background": "从不同地方旅行回来，暂时在自己的房间安顿下来。",
    "habits": "会泡茶、看书、写笔记、整理桌面，也给自己留出午休时间。",
    "interests": "喜欢读书、做手工、研究程序和玩策略游戏。",
    "game": "先观察规则和对局节奏，在能稳住局面的基础上尝试新思路。",
    "game_direction": "left",
    "writing": "从具体的人、事和画面写起，少堆形容词。",
}

DIRECTIONS = {"左": "left", "右": "right", "left": "left", "right": "right", "": ""}


def field_groups() -> list[dict]:
    return [
        {
            "label": label,
            "fields": [
                {"key": item.key, "label": item.label, "max_length": item.limit} for item in group
            ],
        }
        for label, group in GROUPS
    ]


def normalize_fields(fields: dict[str, str]) -> dict[str, str]:
    for key, value in fields.items():
        if key not in FIELDS or len(value.strip()) > FIELDS[key].limit or "\x00" in value:
            raise ValueError("invalid persona field")
    chosen = {key: fields.get(key, "").strip() for key in FIELDS}
    if chosen["game_direction"] not in DIRECTIONS:
        raise ValueError("invalid game direction")
    chosen["game_direction"] = DIRECTIONS[chosen["game_direction"]]
    return chosen


def _label(text: str) -> str:
    return re.sub(r"[\s*_／/]", "", text).casefold()


ALIASES = {
    _label(alias): item.key
    for item in FIELDS.values()
    for alias in (item.label, item.key, *item.aliases.split())
}
LABELED = re.compile(r"^(.{1,32}?)[：:]\s*(.*)$")
PREFIX = re.compile(r"^(?:#{1,6}\s+|[-*•]\s+|\d+[.、]\s*)")
CLAUSE = re.compile(
    r"(?<=[。！？；;!?])\s*|[，,]\s*(?=(?:她|他|角色|我)?(?:性格|说话|喜欢|不喜欢|曾|习惯|目标|擅长|遇到))"
)
PROSE_NAME = re.compile(r"^(?:她|他|角色|我)?(?:名叫|叫作|叫)\s*(.{1,80}?)(?:[，,。！？!?]|$)")
PROSE = tuple(
    (key, re.compile(r"^(?:她|他|角色|我)?(?:平时|通常)?" + pattern))
    for key, pattern in (
        ("speech", r"(?:说话|讲话|发言|语气|口吻)"),
        ("personality", r"(?:性格|个性|为人|看上去很|外冷内热)"),
        ("identity", r"(?:本是|身份是|职业是|是一名|是个)"),
        ("appearance", r"(?:有一头|长着|身穿|留着|戴着|外表)"),
        ("history", r"(?:曾|过去曾|以前|小时候|童年|后来)"),
        ("emotions", r"(?:开心时|疲惫时|生气时|难过时|紧张时|遇到.{1,16}时)"),
        ("goals", r"(?:目标|梦想|立志|希望成为|希望能)"),
        ("habits", r"(?:习惯|每天|每晚|每周|早上总会)"),
        ("boundaries", r"(?:讨厌|不喜欢|忌讳|不能接受|不愿提及)"),
        ("interests", r"(?:喜欢|热衷|爱好|最爱|擅长)"),
        ("game", r"(?:打游戏|玩游戏|游玩|打牌|打游戏时)"),
        ("relationships", r"(?:她的朋友|他的朋友|和.{1,18}是朋友|与.{1,18}关系)"),
    )
)


def recognize_locally(source: str) -> tuple[dict[str, str], str]:
    """识别标题、标签和明显的散文线索，保留未分类原文。"""
    fields: dict[str, str] = {}
    unmatched = []
    active = None

    def assign(key: str, value: str) -> None:
        value = value.strip()
        if not value:
            return
        if key == "game_direction":
            value = DIRECTIONS.get(value.removesuffix("。"), "")
            if not value:
                return
        previous = fields.get(key, "")
        if value == previous:
            return
        if key in {"name", "game_direction"} and previous:
            unmatched.append(value)
            return
        room = FIELDS[key].limit - len(previous) - bool(previous)
        if room > 0:
            fields[key] = "\n".join(part for part in (previous, value[:room].strip()) if part)
        if len(value) > room:
            unmatched.append(value[max(0, room) :])

    for original in source.splitlines():
        line = original.strip()
        if not line:
            continue
        content = PREFIX.sub("", line).replace("**", "").strip()
        tagged = LABELED.fullmatch(content)
        label = tagged[1] if tagged else content
        if key := ALIASES.get(_label(label.rstrip(":："))):
            active = key if not tagged or not tagged[2].strip() or line.startswith("#") else None
            if tagged:
                assign(key, tagged[2])
            continue
        if line.startswith("#") or tagged:
            active = None
        if active:
            assign(active, content)
            continue
        for clause in CLAUSE.split(content):
            if name := PROSE_NAME.match(clause):
                assign("name", name[1])
            elif key := next((key for key, pattern in PROSE if pattern.match(clause)), None):
                assign(key, clause)
            elif clause.strip():
                unmatched.append(clause.strip())
    return fields, "\n".join(unmatched)
