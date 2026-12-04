"""在角色运行事务内推进情绪和决策。"""

import json
from dataclasses import asdict
from datetime import datetime, timedelta
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.engine import Connection

from digital_life.cognition.policy import (
    Affect,
    Decision,
    DecisionContext,
    MockModel,
    SocialTarget,
    choose_action,
)
from digital_life.memory.behavior import refresh_expired_behaviors
from digital_life.memory.learning import learn_conversations
from digital_life.memory.store import MemoryStore
from digital_life.runtime.store import RuntimeTransaction

RECHECK_INTERVAL = timedelta(minutes=15)


def maintain_memory(
    connection: Connection, character_id: str, now: datetime, store: MemoryStore | None = None
) -> tuple[int, int]:
    store = store or MemoryStore()
    ingested = store.consolidate_inbox(connection, character_id, now)
    expired = store.expire_originals(connection, character_id, now)
    learned = learn_conversations(connection, store, character_id, now)
    refresh_expired_behaviors(connection, character_id, now)
    return ingested + learned, expired


def advance_cognition(
    tx: RuntimeTransaction,
    *,
    memory: MemoryStore | None = None,
    model: MockModel | None = None,
    targets: tuple[SocialTarget, ...] = (),
) -> Decision | None:
    """更新情绪并筛选候选，房间和递送分别提交实际结果。"""
    ingested, _ = maintain_memory(tx.connection, tx.character, tx.now, memory)
    current = (
        tx.connection.execute(
            text("""
        SELECT state, updated_at, last_activity_marker, last_dialogue_sequence FROM cognition_state
        WHERE character_id = :character
    """),
            {"character": tx.character},
        )
        .mappings()
        .one_or_none()
    )
    activity = tx.state.get("activity") or {}
    phase = tx.state["sleep_phase"]
    marker = ":".join(
        str(value)
        for value in (
            phase,
            tx.state["mode"],
            activity.get("activity_id", ""),
            activity.get("status", ""),
        )
    )
    newest_incoming = max((target.incoming_sequence for target in targets), default=0)
    previous_incoming = current["last_dialogue_sequence"] if current else 0
    if current is not None:
        after = max(tx.now, current["updated_at"])
        elapsed = after - current["updated_at"]
        if (
            not ingested
            and newest_incoming <= previous_incoming
            and marker == current["last_activity_marker"]
            and elapsed < RECHECK_INTERVAL
        ):
            return None
        previous = Affect(**current["state"])
        affect = previous.decay(elapsed, phase != "awake")
    else:
        after, previous, affect = tx.now, Affect(), Affect()
    if activity.get("status") in {"completed", "failed"} and (
        current is None or marker != current["last_activity_marker"]
    ):
        affect = affect.observe(activity["kind"], activity["status"])
    decision = choose_action(
        DecisionContext(
            affect=affect,
            now=after,
            sleep_phase=phase,
            activity=activity.get("kind"),
            project_available=activity.get("kind") in {"draft", "project"},
            food_available=activity.get("kind") in {"eat", "meal", "eat_noodles"},
            targets=targets,
            # 模式许可由带预算的模型端口判断，节能模式仍可择机处理用户来信。
            allow_model=model is not None,
        ),
        model,
    )
    # 接入服务可能先巩固来信。用已判定序号驱动决策，重启后也能区分归档和处理。
    tx.connection.execute(
        text("""
        INSERT INTO cognition_state (
            character_id, state, updated_at, last_activity_marker, last_dialogue_sequence
        ) VALUES (:character, CAST(:state AS jsonb), :now, :marker, :dialogue)
        ON CONFLICT (character_id) DO UPDATE SET state = EXCLUDED.state,
          updated_at = EXCLUDED.updated_at, last_activity_marker = EXCLUDED.last_activity_marker,
          last_dialogue_sequence = EXCLUDED.last_dialogue_sequence
    """),
        {
            "character": tx.character,
            "state": json.dumps(asdict(affect)),
            "now": after,
            "marker": marker,
            "dialogue": max(previous_incoming, newest_incoming),
        },
    )
    inputs = {
        "previous_affect": asdict(previous),
        "affect": asdict(affect),
        "activity": activity.get("kind"),
        "sleep_phase": phase,
        "mode": tx.state["mode"],
        "executor": decision.executor,
        "source_events_merged": ingested,
    }
    target = decision.action.target
    if target is not None and target.incoming_event_id is not None:
        inputs["incoming_event_id"] = target.incoming_event_id
    tx.connection.execute(
        text("""
        INSERT INTO cognition_decisions (
            character_id, decision_id, kind, reason, policy_version, input, decided_at
        ) VALUES (:character, :decision, :kind, :reason, :version, CAST(:input AS jsonb), :now)
    """),
        {
            "character": tx.character,
            "decision": uuid4().hex,
            "kind": decision.action.kind,
            "reason": decision.action.reason,
            "version": decision.policy_version,
            "input": json.dumps(inputs),
            "now": after,
        },
    )
    return decision
