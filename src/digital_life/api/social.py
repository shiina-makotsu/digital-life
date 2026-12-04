"""让所有者查阅主动发言依据及实际回执，并控制待发计划。"""

from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime, Field
from sqlalchemy import text

from digital_life.adapters.storage.repository import utc_text
from digital_life.api.model_settings import Form
from digital_life.cognition.social import control_agenda
from digital_life.errors import ApplicationError
from digital_life.runtime.store import RuntimeTransaction


class SocialControl(Form):
    action: Literal["defer", "cancel"]
    if_revision: int = Field(ge=1)
    until: AwareDatetime | None = None


def mount_social_routes(repository, authenticate, clock):
    router = APIRouter(prefix="/v1/characters/{character_id}/social-agenda")

    @router.get("", operation_id="getSocialAgenda")
    def list_agenda(
        character_id: str,
        channel_id: str | None = Query(default=None, min_length=1, max_length=512),
        conversation_id: str | None = Query(default=None, min_length=1, max_length=512),
        limit: int = Query(default=30, ge=1, le=100),
        subject: str = Depends(authenticate),
    ):
        if bool(channel_id) != bool(conversation_id):
            raise ApplicationError(422, "invalid_social_scope")
        with repository.read() as connection:
            repository.get_grant(connection, character_id, subject, "character.admin")
            rows = connection.execute(
                text("""
                SELECT a.agenda_id,a.channel_id,a.conversation_id,a.kind,a.status,a.reason,a.revision,
                 a.ready_at,a.expires_at,a.changed_at,a.evidence_event_id,a.contact_event_id,
                 a.memory_record_id,a.delivery_id,d.status AS delivery_status,d.reconciliation_status
                FROM social_agenda a LEFT JOIN deliveries d USING (character_id,delivery_id)
                WHERE a.character_id=:character AND (CAST(:channel AS text) IS NULL OR
                  (a.channel_id=:channel AND a.conversation_id=:conversation))
                ORDER BY a.changed_at DESC,a.agenda_id LIMIT :limit
            """),
                {
                    "character": character_id,
                    "channel": channel_id,
                    "conversation": conversation_id,
                    "limit": limit,
                },
            ).mappings()
            return {"items": [dict(row) for row in rows], "observed_at": utc_text(clock())}

    @router.post("/{agenda_id}/control", operation_id="controlSocialAgenda")
    def control(
        character_id: str, agenda_id: str, body: SocialControl, subject: str = Depends(authenticate)
    ):
        if body.action == "cancel" and body.until is not None:
            raise ApplicationError(422, "invalid_social_deferral")
        with repository.engine.begin() as connection:
            tx = RuntimeTransaction(connection, character_id, clock())
            repository.get_grant(connection, character_id, subject, "character.admin")
            return control_agenda(tx, agenda_id, body.if_revision, body.action, body.until)

    return router
