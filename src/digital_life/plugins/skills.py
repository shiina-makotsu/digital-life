"""Build a bounded context from matching, enabled owner-managed instructions."""

from sqlalchemy import text

from digital_life.cognition.persona import utf8_prefix
from digital_life.plugins.console import SKILLS, enabled


def matching_instructions(connection, character_id: str, message: str, limit: int) -> str:
    if limit <= 0 or not message or not enabled(connection, character_id, SKILLS):
        return ""
    rows = connection.execute(
        text("""
            SELECT name, instructions FROM console_skills
            WHERE character_id=:character AND enabled
              AND EXISTS (SELECT 1 FROM unnest(triggers) AS term WHERE strpos(:phrase, lower(term)) > 0)
            ORDER BY skill_id LIMIT 2
        """),
        {"character": character_id, "phrase": message.lower()},
    ).mappings()
    parts = [f"技能「{row['name']}」\n{row['instructions']}" for row in rows]
    if not parts:
        return ""
    return utf8_prefix("\n\n".join(parts), limit)
