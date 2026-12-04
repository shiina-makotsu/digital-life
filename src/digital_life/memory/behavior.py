"""根据授权范围内的实际选择记录形成可过期、可撤回的偏好。"""

from collections import Counter
from datetime import timedelta

from sqlalchemy import text

from digital_life.config import FIXTURE_OWNER
from digital_life.contracts import BASELINE
from digital_life.memory.language import PREFERENCES
from digital_life.memory.learning import learned_params, retire_learning, save_learned
from digital_life.memory.store import MemoryStore, _scope_params
from digital_life.memory.types import MemoryDraft, MemoryScope

POLICY = BASELINE["memory_learning"]
WINDOW = timedelta(days=POLICY["behavior_window_days"])
MAX_VOTES = POLICY["max_distinct_days"]


def refresh_behavior(connection, scope, person, dimension, now):
    params = learned_params(scope, person, "preference", dimension)
    explicit = connection.execute(
        text("""
        SELECT 1 FROM memory_records
        WHERE character_id=:character AND channel_id=:channel AND conversation_id=:conversation
          AND person_id=:person AND category=:category AND fact_key=:key
          AND valid_until IS NULL AND deleted_at IS NULL LIMIT 1
    """),
        params,
    ).scalar_one_or_none()
    if explicit:
        # 用户明确表态具有更高优先级，已发出的行为推断草稿也要使其证据版本失效。
        retire_learning(connection, scope, person, "behavior", dimension, now)
        return None

    votes = (
        connection.execute(
            text("""
        WITH per_day AS (
          SELECT DISTINCT ON (b.local_day) b.event_id,b.choice,b.occurred_at
          FROM memory_behavior_observations b
          JOIN memory_behavior_sources a USING (character_id,channel_id,conversation_id,person_id,source_id)
          JOIN memory_sources s USING (character_id,event_id)
          JOIN events e ON e.event_id=b.event_id
          WHERE b.character_id=:character AND b.channel_id=:channel AND b.conversation_id=:conversation
            AND b.person_id=:person AND b.dimension=:key AND a.enabled
            AND b.occurred_at>:since AND b.occurred_at<=:now AND s.deleted_at IS NULL
            AND e.sequence > a.start_sequence
          ORDER BY b.local_day DESC,b.occurred_at DESC,e.sequence DESC
          LIMIT :limit
        )
        SELECT * FROM per_day ORDER BY occurred_at DESC,event_id
    """),
            {**params, "since": now - WINDOW, "now": now, "limit": MAX_VOTES},
        )
        .mappings()
        .all()
    )
    if votes:
        winner, count = Counter(row["choice"] for row in votes).most_common(1)[0]
        if (
            count >= POLICY["minimum_support_days"]
            and count * 100 >= len(votes) * POLICY["minimum_share_percent"]
        ):
            category, options = PREFERENCES[dimension]
            draft = MemoryDraft(
                tuple(row["event_id"] for row in votes),
                f"最近 {len(votes)} 个有记录的日期中，有 {count} 天选择了「{options[winner]}」（{category}）",
                kind="fact",
                evidence_kind="observed",
                fact_key=dimension,
                person_id=person,
                category="behavior",
                memory_value=winner,
                summarizer_version="behavior-days-v1",
                evidence_at=votes[0]["occurred_at"],
                effective_until=votes[-1]["occurred_at"] + WINDOW,
            )
            return save_learned(connection, scope, draft, now)
    retire_learning(connection, scope, person, "behavior", dimension, now)
    return None


def refresh_expired_behaviors(connection, character_id, now):
    rows = connection.execute(
        text("""
        SELECT channel_id,conversation_id,person_id,fact_key FROM memory_records
        WHERE character_id=:character AND category='behavior' AND valid_until IS NULL
          AND deleted_at IS NULL AND effective_until<=:now
        ORDER BY effective_until LIMIT 16
    """),
        {"character": character_id, "now": now},
    ).all()
    for channel, chat, person, dimension in rows:
        refresh_behavior(
            connection,
            MemoryScope(character_id, FIXTURE_OWNER, channel, chat),
            person,
            dimension,
            now,
        )


def scoped_preference(connection, scope, person, dimension, now):
    rows = (
        connection.execute(
            text("""
        SELECT record_id,revision,category,fact_key,summary,memory_value,plan_state
        FROM memory_records
        WHERE character_id=:character AND channel_id=:channel AND conversation_id=:conversation
          AND person_id=:person AND category IN ('preference','behavior') AND deleted_at IS NULL
          AND valid_from<=:now AND (valid_until IS NULL OR valid_until>:now)
          AND (effective_until IS NULL OR effective_until>:now)
          AND (:dimension='any' OR fact_key=:dimension)
        ORDER BY (category='preference') DESC, valid_from DESC LIMIT 2
    """),
            {**_scope_params(scope), "person": person, "dimension": dimension, "now": now},
        )
        .mappings()
        .all()
    )
    if len(rows) == 1 and MemoryStore._visible(
        connection, scope, now, None, None, None, 1, (rows[0]["record_id"],)
    ):
        return rows[0]
    return None
