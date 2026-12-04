"""立绘动作的内置版本、用户修订和隐藏状态。"""

from sqlalchemy import text

from digital_life.cognition.portrait_motion import Motion, builtin_clips, builtin_motion


def summary(action_id: str, motion: Motion) -> dict:
    return {
        "id": action_id,
        "name": motion.name,
        "revision": motion.revision,
        "durations": list(motion.durations),
        "total_ms": sum(motion.durations),
        "hidden": motion.hidden,
    }


def action_list(connection, character, portrait) -> list[dict]:
    records = connection.execute(
        text("""
        SELECT action_id, name, durations, revision, hidden
        FROM character_portrait_actions WHERE character_id=:character AND portrait_key=:portrait
        ORDER BY name, action_id
    """),
        {"character": character, "portrait": portrait},
    ).mappings()
    actions = {}
    if portrait == "builtin":
        for action_id, clip in builtin_clips().items():
            durations = tuple(max(20, round(delay / 10) * 10) for delay in clip["durations"])
            actions[action_id] = summary(action_id, Motion(clip["name"], (), durations, b""))
    for row in records:
        action_id = row["action_id"]
        actions[action_id] = summary(
            action_id,
            Motion(
                row["name"],
                (),
                tuple(row["durations"]),
                b"",
                row["revision"],
                row["hidden"],
            ),
        )
    return [action for action in actions.values() if not action["hidden"]]


def get_action(connection, character, portrait, action_id) -> Motion | None:
    row = (
        connection.execute(
            text("""
        SELECT * FROM character_portrait_actions
        WHERE character_id=:character AND portrait_key=:portrait AND action_id=:action
    """),
            {"character": character, "portrait": portrait, "action": action_id},
        )
        .mappings()
        .one_or_none()
    )
    if row:
        return Motion(
            row["name"],
            tuple(row["frames"]),
            tuple(row["durations"]),
            row["preview"],
            row["revision"],
            row["hidden"],
        )
    return builtin_motion(action_id) if portrait == "builtin" else None


def action_revision(connection, character, portrait, action_id) -> int:
    return (
        connection.execute(
            text("""
        SELECT revision FROM character_portrait_actions
        WHERE character_id=:character AND portrait_key=:portrait AND action_id=:action
    """),
            {"character": character, "portrait": portrait, "action": action_id},
        ).scalar_one_or_none()
        or 0
    )


def write_action(connection, character, portrait, action_id, motion) -> None:
    connection.execute(
        text("""
        INSERT INTO character_portrait_actions
            (character_id, portrait_key, action_id, name, frames, durations, preview, hidden, revision)
        VALUES (:character,:portrait,:action,:name,:frames,:durations,:preview,:hidden,:revision)
        ON CONFLICT(character_id, portrait_key, action_id) DO UPDATE SET
            name=EXCLUDED.name, frames=EXCLUDED.frames, durations=EXCLUDED.durations,
            preview=EXCLUDED.preview, hidden=EXCLUDED.hidden, revision=EXCLUDED.revision
    """),
        {
            "character": character,
            "portrait": portrait,
            "action": action_id,
            "name": motion.name,
            "frames": list(motion.frames),
            "durations": list(motion.durations),
            "preview": motion.preview,
            "hidden": motion.hidden,
            "revision": motion.revision,
        },
    )
