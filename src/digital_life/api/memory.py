"""角色所有者的记忆审阅与授权观察者的行为回执接口。"""

from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime, StringConstraints
from sqlalchemy import text

from digital_life.adapters.storage.repository import Repository, utc_text
from digital_life.api.model_settings import Form
from digital_life.errors import ApplicationError
from digital_life.memory.behavior import WINDOW, refresh_behavior
from digital_life.memory.language import PREFERENCES
from digital_life.memory.store import MemoryStore, _scope_params
from digital_life.memory.types import MemoryScope
from digital_life.runtime.store import RuntimeTransaction

Identifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
ConversationId = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=512)
]


class BehaviorScope(Form):
    channel_id: ConversationId
    conversation_id: ConversationId
    person_id: Identifier


class BehaviorSource(BehaviorScope):
    source_id: Identifier
    enabled: bool


class BehaviorReceipt(BehaviorScope):
    action_id: Identifier
    dimension: Identifier
    choice: Identifier
    occurred_at: AwareDatetime


def conversation_open(connection, params):
    return connection.execute(
        text("""
        SELECT EXISTS (
          SELECT 1 FROM actor_grants WHERE character_id=:character AND channel_id=:channel
            AND :conversation=ANY(conversation_ids) AND 'channel.inbound'=ANY(capabilities)
        )
    """),
        params,
    ).scalar_one()


def mount_memory_routes(repository, authenticate, clock):
    router = APIRouter(prefix="/v1/characters/{character_id}/memory")

    @router.put("/behavior-source", operation_id="setMemoryBehaviorSource")
    def allow_observer(
        character_id: str, body: BehaviorSource, subject: str = Depends(authenticate)
    ):
        now = clock()
        scope = MemoryScope(character_id, subject, body.channel_id, body.conversation_id)
        with repository.engine.begin() as connection:
            sequence = Repository.lock_stream(connection, character_id)
            repository.get_grant(connection, character_id, subject, "character.admin")
            repository.get_grant(connection, character_id, body.source_id, "sensor.write")
            params = {
                **_scope_params(scope),
                "person": body.person_id,
                "source": body.source_id,
                "enabled": body.enabled,
                "sequence": sequence,
            }
            if body.enabled and not conversation_open(connection, params):
                raise ApplicationError(409, "memory_conversation_closed")
            connection.execute(
                text("""
                INSERT INTO memory_behavior_sources (
                  character_id,channel_id,conversation_id,person_id,source_id,enabled,start_sequence
                ) VALUES (:character,:channel,:conversation,:person,:source,:enabled,:sequence)
                ON CONFLICT (character_id,channel_id,conversation_id,person_id,source_id)
                DO UPDATE SET enabled=EXCLUDED.enabled,
                  start_sequence=CASE WHEN memory_behavior_sources.enabled IS DISTINCT FROM EXCLUDED.enabled
                    THEN EXCLUDED.start_sequence ELSE memory_behavior_sources.start_sequence END
            """),
                params,
            )
            for dimension in PREFERENCES:
                refresh_behavior(connection, scope, body.person_id, dimension, now)
        return {"enabled": body.enabled}

    @router.post("/behaviors", status_code=202, operation_id="recordMemoryBehavior")
    def record_behavior(
        character_id: str, body: BehaviorReceipt, subject: str = Depends(authenticate)
    ):
        now = clock()
        scope = MemoryScope(character_id, subject, body.channel_id, body.conversation_id)
        if body.dimension not in PREFERENCES or body.choice not in PREFERENCES[body.dimension][1]:
            raise ApplicationError(422, "invalid_behavior_choice")
        params = {
            **_scope_params(scope),
            "person": body.person_id,
            "source": subject,
            "action": body.action_id,
            "dimension": body.dimension,
            "choice": body.choice,
            "occurred": body.occurred_at,
        }
        with repository.engine.begin() as connection:
            tx = RuntimeTransaction(connection, character_id, now)
            repository.get_grant(connection, character_id, subject, "sensor.write")
            authorized = connection.execute(
                text("""
                SELECT enabled FROM memory_behavior_sources
                WHERE character_id=:character AND channel_id=:channel AND conversation_id=:conversation
                  AND person_id=:person AND source_id=:source
            """),
                params,
            ).scalar_one_or_none()
            if not authorized or not conversation_open(connection, params):
                raise ApplicationError(403, "behavior_source_not_allowed")
            previous = (
                connection.execute(
                    text("""
                SELECT b.*,s.deleted_at FROM memory_behavior_observations b
                JOIN memory_sources s USING (character_id,event_id)
                WHERE b.character_id=:character AND b.source_id=:source AND b.action_id=:action
            """),
                    params,
                )
                .mappings()
                .one_or_none()
            )
            if previous:
                fields = {
                    "channel_id": body.channel_id,
                    "conversation_id": body.conversation_id,
                    "person_id": body.person_id,
                    "dimension": body.dimension,
                    "choice": body.choice,
                    "occurred_at": body.occurred_at,
                }
                if previous["deleted_at"] or any(
                    previous[key] != value for key, value in fields.items()
                ):
                    raise ApplicationError(409, "behavior_receipt_conflict")
                return {"event_id": previous["event_id"], "duplicate": True}
            if not tx.now - WINDOW < body.occurred_at <= tx.now:
                raise ApplicationError(422, "invalid_behavior_time")
            zone = ZoneInfo(tx.state["world_timezone"])
            local_day = body.occurred_at.astimezone(zone).date()
            # 选择型回执由授权观察者提交，聊天正文和 Bot 自己的输出不能计作人的行为。
            event = tx.emit(
                "memory.behavior_observed",
                {
                    "person_id": body.person_id,
                    "source_id": subject,
                    "action_id": body.action_id,
                    "dimension": body.dimension,
                    "choice": body.choice,
                    "occurred_at": utc_text(body.occurred_at),
                },
                source="sensor",
                channel_id=body.channel_id,
                conversation_id=body.conversation_id,
            )
            connection.execute(
                text("""
                INSERT INTO memory_behavior_observations (
                  event_id,character_id,channel_id,conversation_id,person_id,source_id,action_id,
                  dimension,choice,occurred_at,local_day
                ) VALUES (:event,:character,:channel,:conversation,:person,:source,:action,
                          :dimension,:choice,:occurred,:day)
            """),
                {**params, "event": event, "day": local_day},
            )
            store = MemoryStore()
            store._register_source(connection, scope, event)
            refresh_behavior(connection, scope, body.person_id, body.dimension, tx.now)
        return {"event_id": event, "duplicate": False}

    @router.get("", operation_id="getMemoryReview")
    def review(
        character_id: str,
        channel_id: ConversationId,
        conversation_id: ConversationId,
        person_id: Identifier | None = None,
        limit: int = Query(default=30, ge=1, le=100),
        subject: str = Depends(authenticate),
    ):
        now = clock()
        scope = MemoryScope(character_id, subject, channel_id, conversation_id)
        params = {**_scope_params(scope), "person": person_id, "limit": limit, "now": now}
        with repository.read() as connection:
            repository.get_grant(connection, character_id, subject, "character.admin")
            records = (
                connection.execute(
                    text("""
                SELECT r.record_id,r.revision,r.person_id,r.category,r.evidence_kind,r.summary,r.next_step,
                  r.project_label,r.project_version,r.plan_state,r.resume_at,r.valid_from,
                  CASE WHEN r.deleted_at IS NOT NULL THEN 'deleted'
                       WHEN r.effective_until<=:now
                         AND (r.valid_until IS NULL OR r.valid_until>=r.effective_until) THEN 'expired'
                       WHEN r.valid_until IS NOT NULL THEN 'superseded'
                       WHEN r.plan_state='paused' AND r.resume_at<=:now THEN 'active'
                       ELSE r.plan_state END AS status,
                  jsonb_agg(jsonb_build_object(
                    'event_id', e.event_id, 'occurred_at', e.occurred_at, 'type', e.type,
                    'source_id', b.source_id, 'action_id', b.action_id,
                    'deleted', s.deleted_at IS NOT NULL,
                    'raw_available', e.type='message.received' AND s.raw_pruned_at IS NULL
                                     AND s.deleted_at IS NULL AND s.raw_expires_at>:now
                  ) ORDER BY e.sequence) AS sources
                FROM memory_records r JOIN memory_evidence m USING (record_id)
                JOIN memory_sources s USING (event_id) JOIN events e USING (event_id)
                LEFT JOIN memory_behavior_observations b USING(event_id)
                WHERE r.character_id=:character AND r.channel_id=:channel AND r.conversation_id=:conversation
                  AND r.category IS NOT NULL AND (CAST(:person AS text) IS NULL OR r.person_id=:person)
                GROUP BY r.record_id
                ORDER BY (r.deleted_at IS NULL AND r.valid_until IS NULL
                  AND (r.effective_until IS NULL OR r.effective_until>:now)) DESC,
                  max(e.sequence) DESC,r.revision DESC LIMIT :limit
            """),
                    params,
                )
                .mappings()
                .all()
            )
            candidates = (
                connection.execute(
                    text("""
                SELECT e.event_id,e.occurred_at,i.payload->>'sender_id' AS person_id,m.learning_note AS note
                FROM memory_sources m JOIN events e USING (event_id) JOIN inbox i USING (event_id)
                WHERE e.character_id=:character AND e.channel_id=:channel AND e.conversation_id=:conversation
                  AND m.learning_status='candidate' AND m.learning_note IS NOT NULL AND m.deleted_at IS NULL
                  AND m.raw_pruned_at IS NULL AND m.raw_expires_at>:now
                  AND (CAST(:person AS text) IS NULL OR i.payload->>'sender_id'=:person)
                ORDER BY e.sequence DESC LIMIT :limit
            """),
                    params,
                )
                .mappings()
                .all()
            )
            observers = (
                connection.execute(
                    text("""
                SELECT source_id,person_id,enabled FROM memory_behavior_sources
                WHERE character_id=:character AND channel_id=:channel AND conversation_id=:conversation
                  AND (CAST(:person AS text) IS NULL OR person_id=:person)
                ORDER BY person_id,source_id LIMIT :limit
            """),
                    params,
                )
                .mappings()
                .all()
            )
        return {
            "records": [dict(row) for row in records],
            "candidates": [dict(row) for row in candidates],
            "behavior_sources": [dict(row) for row in observers],
        }

    @router.delete("/records/{record_id}", operation_id="discardLearnedMemory")
    def discard(
        character_id: str,
        record_id: Identifier,
        if_revision: int = Query(ge=1),
        subject: str = Depends(authenticate),
    ):
        with repository.engine.begin() as connection:
            Repository.lock_stream(connection, character_id)
            repository.get_grant(connection, character_id, subject, "character.admin")
            row = (
                connection.execute(
                    text("""
                SELECT revision,deleted_at FROM memory_records
                WHERE character_id=:character AND record_id=:record AND category IS NOT NULL
            """),
                    {"character": character_id, "record": record_id},
                )
                .mappings()
                .one_or_none()
            )
            if not row:
                raise ApplicationError(404, "learned_memory_not_found")
            if row["revision"] != if_revision:
                raise ApplicationError(409, "memory_revision_conflict")
            if row["deleted_at"] is None:
                connection.execute(
                    text("""
                    UPDATE memory_records SET discarded=true, deleted_at=:now,
                      summary=NULL,next_step=NULL,project_label=NULL,memory_value=NULL
                    WHERE record_id=:record AND character_id=:character
                """),
                    {"now": clock(), "record": record_id, "character": character_id},
                )
        return {"deleted": True}

    @router.delete("/sources/{event_id}", operation_id="withdrawLearnedMemorySource")
    def withdraw(character_id: str, event_id: Identifier, subject: str = Depends(authenticate)):
        now = clock()
        with repository.engine.begin() as connection:
            Repository.lock_stream(connection, character_id)
            repository.get_grant(connection, character_id, subject, "character.admin")
            event = (
                connection.execute(
                    text("""
                SELECT e.channel_id,e.conversation_id,b.person_id,b.dimension FROM events e
                LEFT JOIN memory_behavior_observations b USING (event_id)
                WHERE e.character_id=:character AND e.event_id=:event
                  AND e.type IN ('message.received','memory.behavior_observed')
            """),
                    {"character": character_id, "event": event_id},
                )
                .mappings()
                .one_or_none()
            )
            if not event or event["channel_id"] is None or event["conversation_id"] is None:
                raise ApplicationError(404, "memory_source_not_found")
            scope = MemoryScope(
                character_id, subject, event["channel_id"], event["conversation_id"]
            )
            changed = MemoryStore().delete_source(connection, scope, event_id, now)
            if changed and event["dimension"] is not None:
                connection.execute(
                    text("""
                    UPDATE memory_behavior_observations SET choice='removed' WHERE event_id=:event
                """),
                    {"event": event_id},
                )
                connection.execute(
                    text("""
                    UPDATE events SET data=jsonb_build_object('deleted',true) WHERE event_id=:event
                """),
                    {"event": event_id},
                )
                refresh_behavior(connection, scope, event["person_id"], event["dimension"], now)
        return {"deleted": changed}

    return router
