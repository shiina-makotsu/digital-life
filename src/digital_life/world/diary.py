"""The character's private pages, grounded in committed life receipts."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.engine import Connection, RowMapping

from digital_life.adapters.storage.repository import utc_text
from digital_life.runtime.store import RuntimeTransaction, json_value

WRITING_TOPICS = {"draft", "craft", "assemble_model"}
RECALL_TOPICS = WRITING_TOPICS | {"read"}
DIARY_ACTIVITIES = {"write_diary", "read_diary"}
REFLECTIONS = {
    "draft": "我把草稿往前写了一段。下次可以接着这个进度写。",
    "craft": "我把手上的手工做完了一小步。能把进度留下来，心里踏实些。",
    "assemble_model": "我又做了一段模型。慢慢拼下去，成品就会离我近一点。",
    "read": "我往下读了几页。合上书时，我还想看看后面会写些什么。",
    "drink_milk": "我喝了一杯热牛奶，想把那阵暖意记下来。",
    "drink_coffee": "我今天喝了咖啡。想记下那会儿喝了什么，改天也好试试别的。",
    "shower": "洗过澡以后，我觉得清爽了些。",
    "walk": "我出去走了一小圈，想把这段换换心情的时间也留在今天。",
    "short_rest": "我歇了一会儿，想给自己多留一点喘口气的时间。",
}
REST_LESSON = "歇过以后，我的体力回来了一些。下次累着做事时，我想先歇一会儿。"


def diary_page(
    connection: Connection,
    character: str,
    *,
    day: date | None = None,
    before: date | None = None,
    topic: str | None = None,
) -> RowMapping | None:
    return (
        connection.execute(
            text("""
            SELECT entry_day, revision, finalized, recorded_at, topics, content
            FROM life_diary_revisions
            WHERE character_id=:character
              AND (CAST(:day AS date) IS NULL OR entry_day=:day)
              AND (CAST(:before AS date) IS NULL OR entry_day<:before)
              AND (CAST(:topic AS text) IS NULL OR topics @> ARRAY[CAST(:topic AS text)])
            ORDER BY entry_day DESC, revision DESC LIMIT 1
        """),
            {"character": character, "day": day, "before": before, "topic": topic},
        )
        .mappings()
        .one_or_none()
    )


def date_bounds(day: date, zone: ZoneInfo) -> tuple[datetime, datetime]:
    return datetime.combine(day, time.min, zone), datetime.combine(
        day + timedelta(days=1), time.min, zone
    )


def receipts(tx: RuntimeTransaction, day: date, zone: ZoneInfo) -> list[RowMapping]:
    since, until = date_bounds(day, zone)
    return list(
        tx.connection.execute(
            text("""
            SELECT DISTINCT ON (e.data->>'activity_kind')
                e.event_id, e.data->>'activity_kind' AS kind, e.data, e.occurred_at,
                r.content AS activity_content, d.reason, d.input->'body' AS decided_body
            FROM events e
            JOIN room_activities r ON r.character_id=e.character_id
                AND r.activity_id=e.data->>'activity_id'
            LEFT JOIN cognition_decisions d ON d.character_id=r.character_id
                AND d.decision_id=r.decision_id
            WHERE e.character_id=:character AND e.occurred_at>=:since AND e.occurred_at<:until
                AND e.type='room.action_result' AND e.source='runtime' AND e.channel_id IS NULL
                AND e.data->>'result'='completed'
                AND e.data->>'activity_kind'=ANY(CAST(:topics AS text[]))
            ORDER BY e.data->>'activity_kind', e.occurred_at DESC, e.sequence DESC
        """),
            {
                "character": tx.character,
                "since": since,
                "until": until,
                "topics": [*REFLECTIONS, "read_diary"],
            },
        ).mappings()
    )


def reflection(row: RowMapping) -> tuple[str, bool]:
    kind = row["kind"]
    content = row["activity_content"] or {}
    energy = row["data"].get("body_change", {}).get("energy")
    if kind == "short_rest" and energy and energy["after"] > energy["before"]:
        return REST_LESSON, True
    if kind == "read_diary":
        line = f"我翻回了 {content['diary_day']} 的那一页。"
        if content["learned_rest"] and content["cue"] in WRITING_TOPICS:
            line += "读到以前累的时候怎么照顾自己，我又想起了休息过后的感觉。"
        return line, False
    if kind == "read" and content.get("title"):
        return f"我读了几页《{content['title']}》。合上书时，我还想着后面的内容。", False
    if kind == "drink_coffee" and row["reason"] == "only_available_drink":
        return "我口渴时手边只剩咖啡。下次想早点备好平时愿意喝的东西。", False
    if kind in WRITING_TOPICS and (row["decided_body"] or {}).get("energy", 100) <= 42:
        return REFLECTIONS[
            kind
        ] + "开始前我已经有些累了，写到这里想起当时只想先收好手头这一步。", False
    return REFLECTIONS[kind], False


def next_diary_write(
    tx: RuntimeTransaction, local: datetime, first_day: date
) -> tuple[date, bool] | None:
    today = local.date()
    day = tx.connection.execute(
        text("""
            SELECT CAST(days.day AS date)
            FROM generate_series(CAST(:first AS timestamp), CAST(:today AS timestamp),
                                 interval '1 day') AS days(day)
            WHERE NOT EXISTS (
                SELECT 1 FROM life_diary_revisions d
                WHERE d.character_id=:character AND d.entry_day=CAST(days.day AS date)
                    AND d.finalized
            )
            ORDER BY days.day LIMIT 1
        """),
        {"character": tx.character, "first": first_day, "today": today},
    ).scalar_one_or_none()
    if day is None:
        return None
    if day < today or local.hour == 22 and local.minute <= 55:
        return day, True
    if (
        18 <= local.hour < 22
        and diary_page(tx.connection, tx.character, day=day) is None
        and any(row["kind"] in RECALL_TOPICS for row in receipts(tx, day, local.tzinfo))
    ):
        return day, False
    return None


def write_diary_revision(
    tx: RuntimeTransaction, day: date, zone: ZoneInfo, *, finalized: bool
) -> dict:
    existing = diary_page(tx.connection, tx.character, day=day)
    if existing and (existing["finalized"] or not finalized):
        return diary_content(existing)
    previous = existing["content"] if existing else {}
    topics = set(existing["topics"]) if existing else set()
    sections = list(previous.get("sections", ()))
    sources = list(previous.get("sources", ()))
    learned_rest = previous.get("learned_rest", False)
    known = {source["id"] for source in sources}
    since, until = date_bounds(day, zone)
    cycle = tx.connection.execute(
        text("""
            SELECT cycle_id FROM sleep_settlements WHERE character_id=:character
                AND started_at<=:since AND ended_at>=:until LIMIT 1
        """),
        {"character": tx.character, "since": since, "until": until},
    ).scalar_one_or_none()
    if cycle and not sources:
        sections = ["这一天我一直在休眠。醒来以后，我把它补进了日记。"]
        sources.append({"kind": "sleep_cycle", "id": cycle})
    elif not cycle:
        candidates = sorted(
            (row for row in receipts(tx, day, zone) if row["event_id"] not in known),
            key=lambda row: (
                row["kind"] not in RECALL_TOPICS | {"short_rest", "read_diary"},
                -row["occurred_at"].timestamp(),
            ),
        )[:4]
        for row in sorted(candidates, key=lambda item: item["occurred_at"]):
            kind = row["kind"]
            line, rest_helped = reflection(row)
            learned_rest = learned_rest or rest_helped
            if kind != "read_diary":
                topics.add(kind)
            if line not in sections:
                sections.append(line)
            sources.append({"kind": kind, "id": row["event_id"]})
    if not sections:
        sections = [
            "那天的记忆有些零散。我现在能记起来的很少，先把这一页留在原来的日期。"
            if day < tx.now.astimezone(zone).date()
            else "今天我想安静地留几句话。先记下这平常的一天，明天再看看想做什么。"
        ]
    content = {"sections": sections, "sources": sources, "learned_rest": learned_rest}
    revision = existing["revision"] + 1 if existing else 1
    tx.connection.execute(
        text("""
            INSERT INTO life_diary_revisions
                (character_id, entry_day, revision, finalized, recorded_at, topics, content)
            VALUES (:character, :day, :revision, :finalized, :now, :topics, CAST(:content AS jsonb))
        """),
        {
            "character": tx.character,
            "day": day,
            "revision": revision,
            "finalized": finalized,
            "now": tx.now,
            "topics": sorted(topics),
            "content": json_value(content),
        },
    )
    return {
        "diary_day": day.isoformat(),
        "diary_revision": revision,
        "title": f"{day.isoformat()} 的日记",
        "sections": sections,
    }


def diary_content(page: RowMapping) -> dict:
    day = page["entry_day"].isoformat()
    return {
        "diary_day": day,
        "diary_revision": page["revision"],
        "title": f"{day} 的日记",
        "sections": page["content"]["sections"],
    }


def remember_page(page: RowMapping, cue: str | None) -> dict:
    return {**diary_content(page), "cue": cue, "learned_rest": page["content"]["learned_rest"]}


def recall_reference(content: dict, activity_id: str, now: datetime) -> dict:
    return {
        "diary_day": content["diary_day"],
        "diary_revision": content["diary_revision"],
        "reading_activity_id": activity_id,
        "cue": content["cue"],
        "learned_rest": content["learned_rest"],
        "at": utc_text(now),
    }
