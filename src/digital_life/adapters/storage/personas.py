"""按角色存取人设。聊天和游戏只在各自需要时读取已保存内容。"""

import json
from datetime import datetime
from typing import Literal
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.engine import Connection, RowMapping

from digital_life.adapters.storage.repository import utc_text
from digital_life.cognition.persona import Persona, game_side
from digital_life.cognition.persona_fields import DEFAULT_FIELDS, field_groups, normalize_fields
from digital_life.errors import ApplicationError

BUILTIN = "builtin"
LEGACY = "legacy"
PRIMARY = "primary"


def read_persona(connection: Connection, character: str) -> RowMapping | None:
    return (
        connection.execute(
            text("""
            SELECT active.revision, preset.preset_id, preset.fields, preset.updated_at,
                preset.revision AS preset_revision, preset.portrait IS NOT NULL AS has_portrait
            FROM character_personas active JOIN character_persona_presets preset
            USING(character_id, preset_id) WHERE character_id=:character
        """),
            {"character": character},
        )
        .mappings()
        .one_or_none()
    )


def persona_revision(connection: Connection, character: str) -> int:
    return (
        connection.execute(
            text("SELECT revision FROM character_personas WHERE character_id=:character"),
            {"character": character},
        ).scalar_one_or_none()
        or 0
    )


def effective_persona(
    connection: Connection, character: str, fallback: Persona
) -> tuple[int, Persona]:
    row = read_persona(connection, character)
    return (row["revision"], Persona.from_fields(row["fields"])) if row else (0, fallback)


def _preset(connection: Connection, character: str, preset_id: str) -> RowMapping:
    row = (
        connection.execute(
            text("""
            SELECT preset_id, fields, updated_at, revision AS preset_revision,
                portrait IS NOT NULL AS has_portrait
            FROM character_persona_presets WHERE character_id=:character AND preset_id=:preset
        """),
            {"character": character, "preset": preset_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApplicationError(404, "persona_preset_not_found")
    return row


def _presets(connection: Connection, character: str, legacy: Persona | None) -> list[dict]:
    entries = [
        {"id": BUILTIN, "name": DEFAULT_FIELDS["name"], "revision": 0, "has_portrait": False}
    ]
    if legacy:
        entries.append({"id": LEGACY, "name": legacy.name, "revision": 0, "has_portrait": False})
    records = connection.execute(
        text("""
        SELECT preset_id AS id, fields->>'name' AS name, revision,
            portrait IS NOT NULL AS has_portrait
        FROM character_persona_presets WHERE character_id=:character
        ORDER BY lower(fields->>'name'), preset_id
    """),
        {"character": character},
    ).mappings()
    entries.extend(dict(record) for record in records)
    index = {entry["id"]: entry for entry in entries}
    for entry in entries:
        entry["portraits"] = [{"id": PRIMARY, "has_portrait": entry["has_portrait"]}]
    variants = connection.execute(
        text("""
        SELECT preset_id, portrait_id, portrait IS NOT NULL AS has_portrait
        FROM character_persona_portrait_variants WHERE character_id=:character
        ORDER BY preset_id, position
    """),
        {"character": character},
    ).mappings()
    for item in variants:
        index[item["preset_id"]]["portraits"].append(
            {
                "id": item["portrait_id"],
                "has_portrait": item["has_portrait"],
            }
        )
    return entries


def persona_view(
    connection: Connection,
    character: str,
    legacy: Persona | None,
    preset_id: str | None = None,
) -> dict:
    active = read_persona(connection, character)
    active_id = active["preset_id"] if active else LEGACY if legacy else BUILTIN
    selected = preset_id or active_id
    row = None
    if selected == BUILTIN:
        values, source = DEFAULT_FIELDS, "builtin"
    elif selected == LEGACY and legacy:
        source = "markdown"
        values = {
            "name": legacy.name,
            "identity": legacy.sections.get("core", "")[:2400],
            "private_chat": legacy.sections.get("private", "")[:2400],
            "group_chat": legacy.sections.get("group", "")[:2400],
            "game": legacy.sections.get("game", "")[:2400],
            "writing": legacy.sections.get("writing", "")[:2400],
            "game_direction": legacy.preferred_game_side,
        }
    else:
        row = (
            active if active and selected == active_id else _preset(connection, character, selected)
        )
        values, source = row["fields"], "custom"
    return {
        "revision": active["revision"] if active else 0,
        "source": source,
        "preset_id": selected,
        "preset_revision": row["preset_revision"] if row else 0,
        "active_preset_id": active_id,
        "presets": _presets(connection, character, legacy),
        "fields": normalize_fields(values),
        "builtin": normalize_fields(DEFAULT_FIELDS),
        "groups": field_groups(),
        "has_portrait": bool(row and row["has_portrait"]),
        "updated_at": utc_text(row["updated_at"]) if row else None,
    }


def write_persona(
    connection: Connection,
    character: str,
    preset_id: str,
    fields: dict[str, str],
    now: datetime,
    *,
    portrait: bytes | None,
    replace_portrait: bool,
    variants: list[bytes | None] | None = None,
    promote_variant: str | None = None,
) -> None:
    previous = None
    if promote_variant is not None:
        previous = read_portrait(connection, character, preset_id, None, legacy=False)
    connection.execute(
        text("""
            INSERT INTO character_persona_presets(character_id, preset_id, fields, portrait, revision, updated_at)
            VALUES (:character, :preset, CAST(:fields AS jsonb), :portrait, 1, :now)
            ON CONFLICT(character_id, preset_id) DO UPDATE SET
                fields=EXCLUDED.fields,
                portrait=CASE WHEN :replace_portrait THEN EXCLUDED.portrait ELSE character_persona_presets.portrait END,
                revision=character_persona_presets.revision+1,
                updated_at=EXCLUDED.updated_at
        """),
        {
            "character": character,
            "preset": preset_id,
            "fields": json.dumps(fields, ensure_ascii=False),
            "portrait": portrait,
            "replace_portrait": replace_portrait,
            "now": now,
        },
    )
    connection.execute(
        text("""
            INSERT INTO character_personas(character_id, preset_id, revision)
            VALUES (:character, :preset, 1)
            ON CONFLICT(character_id) DO UPDATE SET preset_id=EXCLUDED.preset_id,
                revision=character_personas.revision+1
        """),
        {"character": character, "preset": preset_id},
    )
    if promote_variant is not None:
        # 切换这套预设已有的立绘时互换默认图和原来的备选图。
        connection.execute(
            text("""
            UPDATE character_persona_portrait_variants SET portrait=:portrait
            WHERE character_id=:character AND preset_id=:preset AND portrait_id=:portrait_id
        """),
            {
                "character": character,
                "preset": preset_id,
                "portrait_id": promote_variant,
                "portrait": previous,
            },
        )
    if variants is not None:
        key = {"character": character, "preset": preset_id}
        connection.execute(
            text("""
            DELETE FROM character_persona_portrait_variants
            WHERE character_id=:character AND preset_id=:preset
        """),
            key,
        )
        if variants:
            connection.execute(
                text("""
                INSERT INTO character_persona_portrait_variants(character_id, preset_id, portrait_id, position, portrait)
                VALUES (:character, :preset, :portrait_id, :position, :portrait)
            """),
                [
                    {**key, "portrait_id": uuid4().hex, "position": position, "portrait": data}
                    for position, data in enumerate(variants, start=1)
                ],
            )


def read_portrait(
    connection: Connection,
    character: str,
    preset_id: str | None,
    revision: int | None,
    *,
    legacy: bool,
    portrait_id: str = PRIMARY,
) -> bytes | None:
    if preset_id == BUILTIN or (preset_id == LEGACY and legacy):
        row = None
    elif preset_id:
        row = (
            connection.execute(
                text("""
                SELECT portrait, revision, preset_id FROM character_persona_presets
            WHERE character_id=:character AND preset_id=:preset
        """),
                {"character": character, "preset": preset_id},
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise ApplicationError(404, "persona_preset_not_found")
    else:
        row = (
            connection.execute(
                text("""
                SELECT preset.portrait, active.revision, preset.preset_id FROM character_personas active
            JOIN character_persona_presets preset USING(character_id, preset_id)
            WHERE character_id=:character
        """),
                {"character": character},
            )
            .mappings()
            .one_or_none()
        )
    if revision is not None and revision != (row["revision"] if row is not None else 0):
        raise ApplicationError(409, "persona_changed")
    if portrait_id != PRIMARY:
        if row is None:
            raise ApplicationError(404, "persona_preset_not_found")
        variant = connection.execute(
            text("""
            SELECT portrait FROM character_persona_portrait_variants
            WHERE character_id=:character AND preset_id=:preset AND portrait_id=:portrait_id
        """),
            {"character": character, "preset": row["preset_id"], "portrait_id": portrait_id},
        ).one_or_none()
        if variant is None:
            raise ApplicationError(404, "persona_preset_not_found")
        return variant[0]
    return row["portrait"] if row is not None else None


def preferred_game_side(
    connection: Connection,
    character: str,
    fallback: Literal["left", "right"],
) -> Literal["left", "right"]:
    row = (
        connection.execute(
            text("""
            SELECT preset.fields->>'game_direction' AS direction, preset.fields->>'game' AS game
            FROM character_personas JOIN character_persona_presets preset USING(character_id, preset_id)
            WHERE character_id=:character
        """),
            {"character": character},
        )
        .mappings()
        .one_or_none()
    )
    if not row:
        return fallback
    if row["direction"] == "right":
        return "right"
    return "left" if row["direction"] == "left" else game_side(row["game"] or "")
