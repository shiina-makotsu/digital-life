"""会话目录、白名单与按会话隔离的存档读取。"""

from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import Field
from sqlalchemy import text

from digital_life.adapters.channels.models import numeric_id
from digital_life.adapters.storage.channel_evidence import (
    OBSERVATION_CODES,
    connection_evidence,
    evidence_view,
    record_observation,
)
from digital_life.adapters.storage.repository import utc_text
from digital_life.api.model_settings import Form
from digital_life.errors import ApplicationError

PLATFORM_NAMES = {"onebot": "QQ", "telegram": "Telegram", "discord": "Discord"}
CONVERSATION_TYPES = {"private": "私聊", "group": "群聊", "channel": "频道"}


class Entry(Form):
    conversation_id: str | None = Field(default=None, min_length=1, max_length=512)
    kind: Literal["private", "group", "channel"]
    platform_chat_id: str = Field(max_length=24)
    topic_id: str | None = Field(default=None, max_length=24)
    title: str = Field(default="", max_length=160)

    def identity(self, platform):
        if (
            numeric_id(self.platform_chat_id) != self.platform_chat_id
            or self.platform_chat_id == "0"
            or (
                (platform != "telegram" or self.kind == "private")
                and self.platform_chat_id.startswith("-")
            )
            or (platform == "onebot" and self.kind == "channel")
            or (platform == "discord" and self.kind == "group")
            or (
                self.topic_id is not None
                and (
                    platform != "telegram"
                    or numeric_id(self.topic_id) != self.topic_id
                    or int(self.topic_id) <= 0
                )
            )
        ):
            raise ApplicationError(422, "invalid_conversation")
        return self.conversation_id or f"{self.kind}:{self.platform_chat_id}" + (
            f":{self.topic_id}" if self.topic_id else ""
        )


class Directory(Form):
    channel_id: str = Field(min_length=1, max_length=512)
    account_id: str = Field(min_length=1, max_length=24)
    platform: Literal["onebot", "telegram", "discord"]
    entries: list[Entry] = Field(default_factory=list, max_length=2000)


class Selection(Form):
    mode: Literal["closed", "all", "selected"]
    selected: list[str] = Field(default_factory=list, max_length=10000)
    allow_proactive: bool = False
    allow_diagnostics: bool | None = None
    if_revision: int = Field(ge=1)


class Observation(Form):
    operation_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    kind: Literal["check", "reconnect"]
    code: str = Field(max_length=80)
    observed_at: datetime


class ObservationBatch(Form):
    channel_id: str = Field(min_length=1, max_length=512)
    account_id: str = Field(min_length=1, max_length=24)
    platform: Literal["onebot", "telegram", "discord"]
    observations: list[Observation] = Field(min_length=1, max_length=40)


def account(connection, params):
    row = (
        connection.execute(
            text("""
        SELECT * FROM channel_accounts WHERE character_id=:character AND channel_id=:channel
    """),
            params,
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApplicationError(404, "channel_account_not_found")
    return row


def add_entries(connection, params, platform, items):
    for item in items:
        connection.execute(
            text("""
            INSERT INTO channel_conversations (
                character_id, channel_id, conversation_id, kind, platform_chat_id, topic_id, title
            ) VALUES (:character,:channel,:id,:kind,:chat,:topic,:title)
            ON CONFLICT (character_id, channel_id, kind, platform_chat_id, topic_id)
            DO UPDATE SET title=COALESCE(NULLIF(EXCLUDED.title, ''), channel_conversations.title)
        """),
            {
                **params,
                "id": item.identity(platform),
                "kind": item.kind,
                "chat": item.platform_chat_id,
                "topic": item.topic_id,
                "title": item.title.strip(),
            },
        )


def entries(connection, params, mode):
    values = connection.execute(
        text("""
        SELECT conversation_id, kind, platform_chat_id, topic_id, title, selected
        FROM channel_conversations WHERE character_id=:character AND channel_id=:channel
        ORDER BY kind, title, platform_chat_id, topic_id
    """),
        params,
    ).mappings()
    return [
        {**dict(row), "open": mode == "all" or (mode == "selected" and row["selected"])}
        for row in values
    ]


def sync_grant(connection, params, state):
    # 角色事件流锁把白名单更新与收件、领取、递送许可串联起来。关闭后旧租约会失效。
    allowed = sorted(
        row["conversation_id"]
        for row in entries(connection, params, state["access_mode"])
        if row["open"]
    )
    connection.execute(
        text("""
        UPDATE actor_grants SET conversation_ids=:routes, scope_revision=scope_revision+1
        WHERE character_id=:character AND subject_id=:subject AND channel_id=:channel
          AND conversation_ids IS DISTINCT FROM CAST(:routes AS text[])
    """),
        {**params, "subject": state["connector_subject"], "routes": allowed},
    )


def setup_chat_routes(repository, authenticated_subject, clock) -> APIRouter:
    router = APIRouter(prefix="/v1/characters/{character_id}/chat-settings")

    def admin(connection, character, subject):
        repository.get_grant(connection, character, subject, "character.admin")

    @router.post("/diagnostics/observations", operation_id="recordChannelObservations")
    def record_observations(
        character_id: str, form: ObservationBatch, subject: str = Depends(authenticated_subject)
    ):
        now = clock().astimezone(UTC)
        if any(
            item.observed_at.tzinfo is None
            or item.observed_at > now + timedelta(seconds=30)
            or (item.kind == "check" and item.code not in OBSERVATION_CODES)
            or (
                item.kind == "reconnect"
                and (form.platform, item.code) != ("onebot", "socket_attached")
            )
            for item in form.observations
        ):
            raise ApplicationError(422, "invalid_channel_observation")
        params = {"character": character_id, "channel": form.channel_id}
        with repository.engine.begin() as connection:
            repository.lock_stream(connection, character_id)
            grant = repository.get_grant(connection, character_id, subject, "channel.inbound")
            if grant["channel_id"] != form.channel_id:
                raise ApplicationError(404, "channel_account_not_found")
            state = account(connection, params)
            if (state["connector_subject"], state["platform"], state["account_id"]) != (
                subject,
                form.platform,
                form.account_id,
            ):
                raise ApplicationError(404, "channel_account_not_found")
            for operation in sorted(form.observations, key=lambda item: item.observed_at):
                record_observation(connection, params, operation)
        return {"accepted": True}

    @router.get("/diagnostics", operation_id="getChannelEvidence")
    def get_diagnostics(character_id: str, subject: str = Depends(authenticated_subject)):
        with repository.read() as connection:
            admin(connection, character_id, subject)
            return {
                "connections": [
                    evidence_view(connection, row, clock())
                    for row in connection_evidence(connection, character_id)
                ]
            }

    @router.post("/directory/sync", operation_id="syncChannelDirectory")
    def sync_directory(
        character_id: str, form: Directory, subject: str = Depends(authenticated_subject)
    ):
        if numeric_id(form.account_id) != form.account_id or int(form.account_id) <= 0:
            raise ApplicationError(422, "invalid_channel_account")
        params = {"character": character_id, "channel": form.channel_id}
        with repository.engine.begin() as connection:
            repository.lock_stream(connection, character_id)
            grant = repository.get_grant(connection, character_id, subject, "channel.inbound")
            if grant["channel_id"] != form.channel_id:
                raise ApplicationError(404, "channel_account_not_found")
            connection.execute(
                text("""
                INSERT INTO channel_accounts (character_id, channel_id, connector_subject, platform, account_id)
                VALUES (:character,:channel,:subject,:platform,:id)
                ON CONFLICT DO NOTHING
            """),
                {**params, "subject": subject, "platform": form.platform, "id": form.account_id},
            )
            state = account(connection, params)
            if (state["connector_subject"], state["platform"], state["account_id"]) != (
                subject,
                form.platform,
                form.account_id,
            ):
                raise ApplicationError(409, "channel_account_mismatch")
            add_entries(connection, params, form.platform, form.entries)
            sync_grant(connection, params, state)
            return {
                "routes": [
                    item
                    for item in entries(connection, params, state["access_mode"])
                    if item["open"]
                ],
                "allow_proactive": state["allow_proactive"],
            }

    @router.get("", operation_id="getChatDirectory")
    def list_directory(character_id: str, subject: str = Depends(authenticated_subject)):
        with repository.read() as connection:
            admin(connection, character_id, subject)
            rows = connection.execute(
                text("""
                SELECT channel_id, platform, account_id, access_mode, allow_proactive,
                    allow_diagnostics, revision
                FROM channel_accounts WHERE character_id=:character ORDER BY platform, channel_id
            """),
                {"character": character_id},
            ).mappings()
            return {
                "accounts": [
                    {
                        **dict(row),
                        "label": PLATFORM_NAMES[row["platform"]],
                        "conversations": [
                            {
                                **item,
                                "display": " · ".join(
                                    (
                                        PLATFORM_NAMES[row["platform"]],
                                        CONVERSATION_TYPES[item["kind"]],
                                        item["platform_chat_id"]
                                        + ("/" + item["topic_id"] if item["topic_id"] else ""),
                                    )
                                ),
                            }
                            for item in entries(
                                connection,
                                {"character": character_id, "channel": row["channel_id"]},
                                row["access_mode"],
                            )
                        ],
                    }
                    for row in rows
                ]
            }

    @router.post("/accounts/{channel_id}/conversations", operation_id="addChannelConversation")
    def manual_add(
        character_id: str,
        channel_id: str,
        entry: Entry,
        subject: str = Depends(authenticated_subject),
    ):
        params = {"character": character_id, "channel": channel_id}
        with repository.engine.begin() as connection:
            admin(connection, character_id, subject)
            repository.lock_stream(connection, character_id)
            state = account(connection, params)
            add_entries(
                connection,
                params,
                state["platform"],
                [entry.model_copy(update={"conversation_id": None})],
            )
            sync_grant(connection, params, state)
        return {"saved": True}

    @router.put("/accounts/{channel_id}/access", operation_id="setChannelAccess")
    def set_access(
        character_id: str,
        channel_id: str,
        form: Selection,
        subject: str = Depends(authenticated_subject),
    ):
        params = {"character": character_id, "channel": channel_id}
        with repository.engine.begin() as connection:
            admin(connection, character_id, subject)
            repository.lock_stream(connection, character_id)
            before = account(connection, params)
            if before["revision"] != form.if_revision:
                raise ApplicationError(409, "channel_access_changed")
            known = {
                row["conversation_id"] for row in entries(connection, params, before["access_mode"])
            }
            if not set(form.selected) <= known:
                raise ApplicationError(422, "unknown_conversation")
            connection.execute(
                text("""
                UPDATE channel_conversations SET selected=(conversation_id=ANY(CAST(:selected AS text[])))
                WHERE character_id=:character AND channel_id=:channel
            """),
                {**params, "selected": form.selected},
            )
            connection.execute(
                text("""
                UPDATE channel_accounts SET access_mode=:mode, allow_proactive=:proactive,
                    allow_diagnostics=COALESCE(:diagnostics, allow_diagnostics), revision=revision+1
                WHERE character_id=:character AND channel_id=:channel
            """),
                {
                    **params,
                    "mode": form.mode,
                    "proactive": form.allow_proactive,
                    "diagnostics": form.allow_diagnostics,
                },
            )
            sync_grant(connection, params, account(connection, params))
            if before["allow_proactive"] != form.allow_proactive:
                connection.execute(
                    text("""
                    UPDATE actor_grants SET scope_revision=scope_revision+1
                    WHERE character_id=:character AND channel_id=:channel AND subject_id=:subject
                """),
                    {**params, "subject": before["connector_subject"]},
                )
        return {"revision": form.if_revision + 1}

    @router.get("/archive", operation_id="getChatArchive")
    def archive(
        character_id: str,
        channel_id: str,
        conversation_id: str,
        view: Literal["all", "bot"] = "all",
        limit: int = Query(default=50, ge=1, le=100),
        before: str | None = Query(default=None, max_length=120),
        subject: str = Depends(authenticated_subject),
    ):
        at, separator, previous = (before or "").partition("|")
        try:
            at_time = datetime.fromisoformat(at) if separator else None
            if before and (at_time is None or at_time.tzinfo is None or not previous):
                raise ValueError
        except ValueError:
            raise ApplicationError(422, "invalid_archive_cursor") from None
        params = {
            "character": character_id,
            "channel": channel_id,
            "conversation": conversation_id,
            "all": view == "all",
            "at": at_time,
            "previous": previous,
            "limit": limit + 1,
        }
        with repository.read() as connection:
            admin(connection, character_id, subject)
            history = (
                connection.execute(
                    text("""
                SELECT * FROM (
                  SELECT e.occurred_at AS at, 'in:' || e.event_id AS id, 'human' AS speaker,
                         i.payload #>> '{content,text}' AS text, i.payload->>'sender_id' AS sender_id,
                         false AS has_reasoning, NULL::text AS delivery_id
                  FROM inbox i JOIN events e USING (event_id)
                  LEFT JOIN memory_sources m ON m.character_id=i.character_id AND m.event_id=i.event_id
                  WHERE :all AND i.character_id=:character AND i.channel_id=:channel
                    AND e.conversation_id=:conversation AND i.update_kind <> 'deleted'
                    AND m.deleted_at IS NULL AND m.raw_pruned_at IS NULL
                  UNION ALL
                  SELECT d.created_at, 'out:' || d.delivery_id, 'bot', d.content->>'text',
                         NULL, r.delivery_id IS NOT NULL, d.delivery_id
                  FROM deliveries d LEFT JOIN delivery_reasoning r USING (character_id, delivery_id)
                  WHERE d.character_id=:character AND d.channel_id=:channel AND d.conversation_id=:conversation
                    AND d.status IN ('submitted','delivered')
                ) history
                WHERE CAST(:at AS timestamptz) IS NULL OR (at, id) < (CAST(:at AS timestamptz), :previous)
                ORDER BY at DESC, id DESC LIMIT :limit
            """),
                    params,
                )
                .mappings()
                .all()
            )
        messages = [{**dict(item), "at": utc_text(item["at"])} for item in history[:limit]]
        cursor = messages[-1]["at"] + "|" + messages[-1]["id"] if len(history) > limit else None
        return {"messages": messages, "before": cursor}

    @router.get("/archive/{delivery_id}/reasoning", operation_id="getChatReasoning")
    def reasoning(
        character_id: str, delivery_id: str, subject: str = Depends(authenticated_subject)
    ):
        with repository.read() as connection:
            admin(connection, character_id, subject)
            row = (
                connection.execute(
                    text("""
                SELECT r.kind, r.content FROM delivery_reasoning r JOIN deliveries d USING (character_id, delivery_id)
                WHERE r.character_id=:character AND r.delivery_id=:delivery
                  AND d.status IN ('submitted','delivered')
            """),
                    {"character": character_id, "delivery": delivery_id},
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise ApplicationError(404, "reasoning_not_available")
            return dict(row)

    return router
