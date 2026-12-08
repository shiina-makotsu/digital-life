"""Read-only presentation state and committed life events from one database snapshot."""

from collections.abc import Mapping
from datetime import datetime, timedelta

from sqlalchemy import text
from sqlalchemy.engine import Connection, RowMapping

from digital_life.adapters.storage.repository import utc_text
from digital_life.cognition.motivation import goal_projection
from digital_life.cursors import CursorCodec, CursorScope
from digital_life.errors import ApplicationError
from digital_life.runtime.store import world_time_at
from digital_life.world.body import read_body
from digital_life.world.domestic import noodle_product
from digital_life.world.policy import ACTIVITIES, NIGHT_BATHROOM_PREFIX


def activity_view(activity: Mapping) -> dict:
    started = activity["started_at"]
    view = {
        "activity_id": activity["activity_id"],
        "kind": activity["kind"],
        "status": activity["status"],
        "started_at": utc_text(started) if isinstance(started, datetime) else started,
    }
    if activity.get("location_id") is not None:
        view["location_id"] = activity["location_id"]
    if activity.get("kind") == "game" and activity.get("game"):
        view["game"] = activity["game"]
    return view


def project_current_activity(connection: Connection, character: str, activity: dict) -> dict:
    view = activity_view(activity)
    if view["kind"] == "bathroom" and view["status"] == "running":
        key = connection.execute(
            text(
                "SELECT action_key FROM room_activities WHERE character_id=:id AND activity_id=:activity"
            ),
            {"id": character, "activity": view["activity_id"]},
        ).scalar_one_or_none()
        if key and key.startswith(NIGHT_BATHROOM_PREFIX):
            view["night_trip"] = True
    elif view["kind"] in ("prepare_noodles", "eat_noodles") and view["status"] == "running":
        current = connection.execute(
            text("""
                SELECT activity.due_at,
                       state.objects->'noodles'->'activities'->>activity.activity_id AS product_id
                FROM room_activities AS activity JOIN room_states AS state USING (character_id)
                WHERE character_id = :character AND activity_id = :activity AND status = 'running'
                """),
            {"character": character, "activity": view["activity_id"]},
        ).one_or_none()
        if current is not None:
            duration = timedelta(seconds=ACTIVITIES[view["kind"]].duration)
            view["noodle_timeline"] = {
                "starts_at": utc_text(current.due_at - duration),
                "ends_at": utc_text(current.due_at),
                "product": noodle_product(current.product_id),
            }
    return view


def life_event_view(row: RowMapping) -> dict:
    kind = row["type"]
    raw = row["data"]
    if kind in ("activity.changed", "room.background_changed"):
        data = activity_view(raw)
    elif kind in ("room.action_result", "life.goal_changed"):
        data = raw
    elif kind == "sleep.changed":
        data = {"phase": raw["phase"]}
    else:
        data = {"status": raw["status"] if kind == "runtime.status_changed" else "offline"}
    return {
        "event_id": row["event_id"],
        "type": kind,
        "occurred_at": utc_text(row["occurred_at"]),
        "recorded_at": utc_text(row["recorded_at"]),
        "state_revision": row["state_revision"],
        "data": data,
    }


def read_life_page(
    connection: Connection,
    character: str,
    state: Mapping,
    *,
    scope: CursorScope,
    codec: CursorCodec,
    now: datetime,
    cursor: str | None,
    limit: int,
) -> dict:
    low, high = state["retained_through"], state["high_water"]
    position = low if cursor is None else codec.decode(cursor, scope, now)
    if position is None or not low <= position <= high:
        raise ApplicationError(410, "cursor_expired")

    order = "DESC" if cursor is None else "ASC"
    rows = (
        connection.execute(
            text(f"""
        SELECT sequence, event_id, type, occurred_at, recorded_at, state_revision, data
        FROM events
        WHERE character_id = :character AND sequence > :position AND sequence <= :high
          AND channel_id IS NULL AND type IN ('activity.changed', 'room.background_changed', 'room.action_result',
              'sleep.changed', 'runtime.status_changed', 'runtime.restored', 'life.goal_changed')
        ORDER BY sequence {order} LIMIT :limit
        """),
            {"character": character, "position": position, "high": high, "limit": limit + 1},
        )
        .mappings()
        .all()
    )
    page = rows[:limit]
    has_more = cursor is not None and len(rows) > limit
    next_position = page[-1]["sequence"] if has_more else high
    if cursor is None:
        page.reverse()

    background = connection.execute(
        text("""
        SELECT activity_id, kind, status, started_at, location_id FROM room_activities
        WHERE character_id = :character AND lane = 'background' AND status = 'running'
        ORDER BY started_at, activity_id
        """),
        {"character": character},
    ).mappings()
    goal = goal_projection(connection, character)
    return {
        "projection_version": 1,
        "character_id": character,
        "state_revision": state["state_revision"],
        "observed_at": utc_text(now),
        "world_time": utc_text(world_time_at(state, now)),
        "world_timezone": state["world_timezone"],
        "runtime_status": state["runtime_status"],
        "sleep_phase": state["sleep_phase"],
        **(
            {"sleep_since": utc_text(state["sleep_since"])}
            if state["sleep_since"] is not None
            else {}
        ),
        "body": read_body(connection, character, state),
        **({"goal": goal} if goal else {}),
        "primary_activity": project_current_activity(connection, character, state["activity"])
        if state["activity"]
        else None,
        "background_activities": [activity_view(row) for row in background],
        "events": [life_event_view(row) for row in page],
        "has_more": has_more,
        "history_truncated": cursor is None and (low > 0 or len(rows) > limit),
        "next_cursor": codec.encode(scope, next_position, now),
    }
