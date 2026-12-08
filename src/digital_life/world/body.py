"""从已提交的动作与生理输入读取赛博躯体状态。"""

from collections.abc import Mapping

from sqlalchemy import text

from digital_life.world.policy import INITIAL_BODY

POSTURES = {
    "walk": "walking",
    "bathroom": "walking",
    "draft": "seated",
    "craft": "seated",
    "use_computer": "seated",
    "game": "seated",
    "assemble_model": "seated",
    "maintain_server": "seated",
    "eat_noodles": "seated",
    "eat_meal": "seated",
    "drink_water": "seated",
    "drink_milk": "seated",
    "care_rest": "lying",
    "consult_clinic": "seated",
    "feed_cat": "crouching",
    "play_with_cat": "crouching",
    "clean_litter": "crouching",
    "short_rest": "lying",
}


def read_body(connection, character: str, state: Mapping) -> dict:
    row = (
        connection.execute(
            text("""
        SELECT r.body, b.temperature_tenths, b.unwell
        FROM characters c LEFT JOIN room_states r USING (character_id)
        LEFT JOIN body_conditions b USING (character_id)
        WHERE c.character_id=:character
    """),
            {"character": character},
        )
        .mappings()
        .one()
    )
    temperature = (row["temperature_tenths"] or 367) / 10
    activity = state["activity"] or {}
    # 空闲期间客户端可播放小动作；核心只断言可追溯的动作姿态。
    posture = "resting"
    if state["sleep_phase"] != "awake":
        posture = "lying"
    elif activity.get("status") == "running":
        posture = POSTURES.get(activity["kind"], "standing")
    meters = row["body"] or INITIAL_BODY
    return {
        **{name: meters.get(name, default) for name, default in INITIAL_BODY.items()},
        "health": (
            "fever"
            if temperature >= 38
            else "ill"
            if row["unwell"] or meters.get("pain")
            else "healthy"
        ),
        "temperature_c": temperature,
        "posture": posture,
    }
