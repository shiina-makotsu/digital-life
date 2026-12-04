"""运行模块按功能查找模型，留空时读取当下的主模型。"""

from sqlalchemy import text
from sqlalchemy.engine import Connection

from digital_life.adapters.models.providers import ROLES


def resolve_model_binding(connection: Connection, character_id: str, role: str):
    if role not in ROLES:
        raise ValueError("unknown model role")
    return (
        connection.execute(
            text("""
        SELECT p.provider_id, p.preset, p.base_url, p.key_ciphertext, p.revision, b.model_id
        FROM model_bindings b JOIN model_providers p USING (character_id, provider_id)
        WHERE b.character_id=:character AND b.role IN (:role, 'main')
        ORDER BY (b.role=:role) DESC LIMIT 1
        """),
            {"character": character_id, "role": role},
        )
        .mappings()
        .one_or_none()
    )
