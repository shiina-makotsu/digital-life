"""在角色运行事务内推进情绪和决策。"""

import json
from dataclasses import asdict, replace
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
    Thought,
    choose_action,
)
from digital_life.memory.behavior import refresh_expired_behaviors
from digital_life.memory.learning import learn_conversations
from digital_life.memory.store import MemoryStore
from digital_life.runtime.store import RuntimeTransaction
from digital_life.world.room import ActivityIntent, Room

RECHECK_INTERVAL = timedelta(minutes=15)
ACTIVITY_POLICY = "room-intents-v1"


def record_decision(
    tx: RuntimeTransaction, kind: str, reason: str, version: str, inputs: dict, when: datetime
) -> str:
    decision_id = uuid4().hex
    tx.connection.execute(
        text("""
            INSERT INTO cognition_decisions (
                character_id, decision_id, kind, reason, policy_version, input, decided_at
            ) VALUES (:character, :decision, :kind, :reason, :version, CAST(:input AS jsonb), :now)
        """),
        {
            "character": tx.character,
            "decision": decision_id,
            "kind": kind,
            "reason": reason,
            "version": version,
            "input": json.dumps(inputs),
            "now": when,
        },
    )
    return decision_id


def choose_room_activity(room: Room, choices: tuple[ActivityIntent, ...]) -> bool:
    # 房间提供可用场地、物料和当前进度。认知层挑出有效意图，执行器再核对资源。
    feasible = tuple(candidate for candidate in choices if room.can_execute(candidate))
    if not feasible:
        return False
    selected = feasible[0]
    affect = room.affect()
    if affect is not None and affect.pressure >= 0.75 and selected.kind in {"game", "craft"}:
        selected = next((item for item in feasible if item.kind in {"read", "use_phone"}), selected)
    reason = "resume_checkpoint" if selected.resume else "routine"
    if selected.interrupt:
        reason = "body_need"
    identifier = record_decision(
        room.tx,
        selected.kind,
        reason,
        ACTIVITY_POLICY,
        {
            "candidate_activities": [item.kind for item in feasible],
            "body": {"energy": room.body["energy"], "hunger": room.body["hunger"]},
            "affect": asdict(affect) if affect else None,
            "mode": room.tx.state["mode"],
            "executor": "rules",
        },
        room.tx.now,
    )
    return room.execute(selected, identifier)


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
    social_only: bool = False,
) -> Decision | None:
    """更新情绪并筛选候选，房间和递送分别提交实际结果。"""
    ingested, _ = maintain_memory(tx.connection, tx.character, tx.now, memory)
    current = (
        tx.connection.execute(
            text("""
        SELECT state, updated_at, last_activity_marker, last_dialogue_sequence, last_room_receipt
        FROM cognition_state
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
    previous_receipt = current["last_room_receipt"] if current else 0
    receipts = (
        tx.connection.execute(
            text("""
            SELECT sequence, event_id, data FROM events
            WHERE character_id=:character AND sequence>:after
              AND type='room.action_result' AND source='runtime' AND data->>'result'='completed'
            ORDER BY sequence LIMIT 16
        """),
            {"character": tx.character, "after": previous_receipt},
        )
        .mappings()
        .all()
    )
    if current is not None:
        after = max(tx.now, current["updated_at"])
        elapsed = after - current["updated_at"]
        if (
            not ingested
            and not receipts
            and newest_incoming <= previous_incoming
            and marker == current["last_activity_marker"]
            and elapsed < RECHECK_INTERVAL
        ):
            return None
        previous = Affect(**current["state"])
        affect = previous.decay(elapsed, phase != "awake")
    else:
        after, previous, affect = tx.now, Affect(), Affect()
    for receipt in receipts:
        affect = affect.observe(receipt["data"]["activity_kind"], "completed")
    if (
        activity.get("status") in {"completed", "failed"}
        and (current is None or marker != current["last_activity_marker"])
        and not any(item["data"]["activity_id"] == activity["activity_id"] for item in receipts)
    ):
        # 旧数据或手动状态变化没有动作回执，仍按原来的状态证据处理。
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
            social_only=social_only,
        ),
        model,
    )
    if social_only and decision.action.kind not in {"chat_candidate", "wait"}:
        # 本轮这里只处理是否开口。真正的生活动作由房间意图执行并记录。
        decision = replace(
            decision, action=Thought("wait", "keep_attention", decision.action.score)
        )
    # 接入服务可能先巩固来信。用已判定序号驱动决策，重启后也能区分归档和处理。
    tx.connection.execute(
        text("""
        INSERT INTO cognition_state (
            character_id, state, updated_at, last_activity_marker, last_dialogue_sequence, last_room_receipt
        ) VALUES (:character, CAST(:state AS jsonb), :now, :marker, :dialogue, :receipt)
        ON CONFLICT (character_id) DO UPDATE SET state = EXCLUDED.state,
          updated_at = EXCLUDED.updated_at, last_activity_marker = EXCLUDED.last_activity_marker,
          last_dialogue_sequence = EXCLUDED.last_dialogue_sequence,
          last_room_receipt = EXCLUDED.last_room_receipt
    """),
        {
            "character": tx.character,
            "state": json.dumps(asdict(affect)),
            "now": after,
            "marker": marker,
            "dialogue": max(previous_incoming, newest_incoming),
            "receipt": receipts[-1]["sequence"] if receipts else previous_receipt,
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
        "observed_room_receipts": [item["event_id"] for item in receipts],
    }
    target = decision.action.target
    if target is not None and target.incoming_event_id is not None:
        inputs["incoming_event_id"] = target.incoming_event_id
    record_decision(
        tx, decision.action.kind, decision.action.reason, decision.policy_version, inputs, after
    )
    return decision
