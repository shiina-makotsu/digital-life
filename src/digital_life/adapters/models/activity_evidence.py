"""只把和当前问题有关的虚拟场景回执交给正式对话。"""

import json

from sqlalchemy import text

KEYWORDS = {
    "game": ("打游戏", "玩游戏", "那局", "这局"),
    "maintain_server": ("服务器", "虚拟维护"),
    "assemble_model": ("拼胶", "模型板件"),
    "use_phone": ("手机", "刷手机"),
    "use_computer": ("电脑", "笔记", "进度"),
    "feed_cat": ("猫粮", "喂猫"),
    "play_with_cat": ("逗猫",),
    "wash_up": ("洗漱",),
    "short_rest": ("小憩", "午休"),
    "stretch": ("拉伸", "伸懒腰"),
    "grind_coffee": ("咖啡", "磨豆"),
    "brew_coffee": ("咖啡", "磨豆"),
    "drink_coffee": ("咖啡", "磨豆"),
}


def attach_room_evidence(tx, message: str) -> str:
    kinds = [kind for kind, words in KEYWORDS.items() if any(word in message for word in words)]
    if not kinds:
        return message
    lines = []
    current = tx.state.get("activity") or {}
    if "game" in kinds and current.get("status") == "running" and current.get("game"):
        game = current["game"]
        lines.append(
            f"game 进行中 [{current['activity_id']}]，已提交第 {game['frame']} 帧；已执行 {game['hand_inputs']} 次方向输入"
        )
        kinds.remove("game")
    rows = tx.connection.execute(
        text("""
        SELECT recent.event_id, recent.data
        FROM (
            SELECT DISTINCT ON (data->>'activity_kind') event_id,data,sequence
            FROM events WHERE character_id=:character AND type='room.operation_recorded'
              AND source='runtime' AND data->>'environment' IN ('virtual_room', 'virtual_desktop')
              AND data->>'activity_kind'=ANY(CAST(:kinds AS text[]))
            ORDER BY data->>'activity_kind',sequence DESC
        ) recent
        ORDER BY recent.sequence DESC LIMIT :limit
    """),
        {"character": tx.character, "kinds": kinds, "limit": 2 - len(lines)},
    ).mappings()
    for row in rows:
        receipt = row["data"]
        values = ", ".join(f"{key}={value}" for key, value in receipt["result"].items())
        location = receipt.get("location_id")
        place = f" 地点={location}" if location else ""
        if name := receipt.get("location_name"):
            # 作为数据字段引用当时的地点名称。
            place += f" 名称={json.dumps(name, ensure_ascii=False)}"
        lines.append(
            f"{receipt['activity_kind']} {receipt['phase']} [{row['event_id']}]{place}: {values}"
        )
    if not lines:
        return message + "\n本次未找到上述虚拟活动的操作回执。请如实表述。"
    return message + "\n本地模拟活动的操作回执：\n" + "\n".join(lines)
