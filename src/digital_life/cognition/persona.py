"""从本地 Markdown 选取当前场景的角色设定。"""

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

HEAD = re.compile(r"^(#{1,3})\s+(.+?)\s*#*$")
SCENES = {"核心": "core", "私聊": "private", "群聊": "group", "游戏": "game", "写作": "writing"}


def utf8_prefix(value: str, limit: int) -> str:
    return value.encode()[: max(0, limit)].decode(errors="ignore").strip()


@dataclass(frozen=True)
class Persona:
    sections: dict[str, str] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path | None) -> "Persona":
        if path is None:
            return cls()
        with path.open("rb") as source:
            content = source.read(131_073)
        if len(content) > 131_072:
            raise ValueError("人设文件超过 128 KiB")
        return cls.from_markdown(content.decode("utf-8-sig"))

    @classmethod
    def from_markdown(cls, content: str) -> "Persona":
        sections: dict[str, list[str]] = {}
        current = None
        depth = 0
        for line in content.splitlines():
            header = HEAD.fullmatch(line)
            if header:
                rank, label = len(header[1]), header[2].strip()
                scene = next(
                    (key for prefix, key in SCENES.items() if label.startswith(prefix)), None
                )
                if scene:
                    current, depth = scene, rank
                    sections.setdefault(scene, [])
                    continue
                if rank <= depth:
                    current = None
            if current:
                sections[current].append(line)
        return cls({key: "\n".join(lines).strip() for key, lines in sections.items()})

    def chat_context(self, scene: str, limit: int) -> str:
        # 身份在前，当前场景在后。群聊规则与游戏手记不会在私聊里占窗口。
        core = utf8_prefix(self.sections.get("core", ""), max(0, limit // 2))
        specific = utf8_prefix(self.sections.get(scene, ""), limit - len(core.encode()) - 1)
        return "\n".join(part for part in (core, specific) if part)

    @property
    def preferred_game_side(self) -> Literal["left", "right"]:
        side = re.search(
            r"^\s*[-*]?\s*优先方向\s*[:：]\s*([左右])\s*$", self.sections.get("game", ""), re.M
        )
        return "right" if side and side[1] == "右" else "left"
