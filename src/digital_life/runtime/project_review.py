"""把已授权的本机项目检查交给确定性的 Markdown 执行器。"""

import json
import re
from collections import Counter
from dataclasses import asdict
from datetime import timedelta

from sqlalchemy import text

from digital_life.adapters.storage.outbox import DRAFT_PURPOSE, Outbox
from digital_life.cognition.runtime import record_decision
from digital_life.config import FIXTURE_DESKTOP, FIXTURE_DESKTOP_PRIVATE
from digital_life.errors import ApplicationError
from digital_life.memory.language import stable_key
from digital_life.memory.store import MemoryStore
from digital_life.memory.types import (
    BoundMemory,
    CueReference,
    MemoryRecord,
    MemoryReference,
    MemoryScope,
)
from digital_life.runtime.store import RuntimeTransaction

PURPOSE = "desktop_project_review"
OWNER_VISITOR = "sim-desktop-visitor"
REVIEW_REQUEST = re.compile(
    r"^(?:(?>那就|那|就|先|现在|帮我|请)\s*+)*+(?:核对|检查|查)(?:一下)?(脚注|目录)[。！!.\s]*$"
)
FOOTNOTE = re.compile(r"(?<!\\)\[\^([^\[\]\s]{1,80})\]")
DEFINITION = re.compile(r"^ {0,3}\[\^([^\[\]\s]{1,80})\]:")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
HEADING = re.compile(r"^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$")


def requested_review(phrase: str) -> str | None:
    match = REVIEW_REQUEST.fullmatch(phrase.strip())
    return {"脚注": "footnotes", "目录": "outline"}[match[1]] if match else None


def visible_lines(markdown: str):
    fence = ""
    for line in markdown.splitlines():
        marker = FENCE.match(line)
        if marker:
            run = marker[1]
            if not fence:
                fence = run
                continue
            if run.startswith(fence) and not line[marker.end() :].strip():
                fence = ""
                continue
        if not fence and not line.startswith(("    ", "\t")):
            yield line


def inspect_markdown(markdown: str, action: str) -> dict:
    lines = tuple(visible_lines(markdown))
    if action == "outline":
        levels = [len(heading[1]) for line in lines if (heading := HEADING.match(line))]
        return {
            "headings": len(levels),
            "level_jumps": sum(second > first + 1 for first, second in zip(levels, levels[1:])),
        }
    refs: Counter[str] = Counter()
    definitions: Counter[str] = Counter()
    for line in lines:
        if definition := DEFINITION.match(line):
            definitions[definition[1]] += 1
            line = line[definition.end() :]
        refs.update(FOOTNOTE.findall(re.sub(r"`[^`]*`", "", line)))
    return {
        "references": sum(refs.values()),
        "definitions": sum(definitions.values()),
        "missing": sorted(refs.keys() - definitions.keys())[:40],
        "duplicate": sorted(k for k, n in definitions.items() if n > 1)[:40],
    }


def queue_review(
    tx: RuntimeTransaction,
    scope: MemoryScope,
    plan: MemoryRecord,
    event_id: str,
    platform_message_id: str,
    action: str,
) -> bool:
    if (
        scope.channel_id != FIXTURE_DESKTOP
        or scope.conversation_id != FIXTURE_DESKTOP_PRIVATE
        or plan.person_id != OWNER_VISITOR
        or not plan.project_label
        or plan.plan_state != "active"
        or (plan.resume_at is not None and plan.resume_at > tx.now)
        or requested_review(plan.next_step or "") != action
    ):
        return False
    project = stable_key(plan.project_label)
    parameters = {"character": tx.character, "key": project, "version": plan.project_version}
    revision = tx.connection.execute(
        text("""
            SELECT revision FROM project_documents
            WHERE character_id=:character AND project_key=:key AND version=:version AND authorized
        """),
        parameters,
    ).scalar_one_or_none()
    if revision is None:
        return False
    binding = MemoryStore().bind(
        tx.connection, scope, (plan.reference,), PURPOSE, tx.now, cue_event_id=event_id
    )
    tx.connection.execute(
        text("""
            INSERT INTO project_reviews(
                character_id,event_id,project_key,version,document_revision,action,memory_binding,reply_to,due_at
            ) VALUES (:character,:event,:key,:version,:revision,:action,
                CAST(:binding AS jsonb),:reply_to,:due)
            ON CONFLICT (character_id,event_id) DO NOTHING
        """),
        {
            **parameters,
            "event": event_id,
            "revision": revision,
            "action": action,
            "binding": json.dumps(asdict(binding)),
            "reply_to": platform_message_id,
            "due": tx.now + timedelta(seconds=4),
        },
    )
    return True


def _binding(data: dict, purpose: str = PURPOSE) -> BoundMemory:
    return BoundMemory(
        MemoryScope(**data["scope"]),
        data["scope_revision"],
        purpose,
        tuple(MemoryReference(**reference) for reference in data["records"]),
        CueReference(**data["cue"]),
    )


def _reply(title: str, version: int, action: str, result: dict) -> str:
    label = f"「{title}」第 {version} 版"
    if action == "outline":
        return f"我检查了{label}的标题结构，共 {result['headings']} 处标题，发现 {result['level_jumps']} 次层级跳跃。"
    count = f"共 {result['references']} 处引用、{result['definitions']} 条定义"
    missing = "。缺少定义的编号有 " + "、".join(result["missing"][:6]) if result["missing"] else ""
    duplicate = "。有重复定义，详见项目记录" if result["duplicate"] else ""
    return f"我检查了{label}的脚注，{count}{missing}{duplicate}。"


def advance_project_review(tx: RuntimeTransaction) -> None:
    if tx.state["sleep_phase"] != "awake":
        return
    task = (
        tx.connection.execute(
            text("""
            SELECT r.*, d.title, d.markdown, d.authorized, d.revision AS current_revision
            FROM project_reviews r JOIN project_documents d USING(character_id, project_key, version)
            WHERE r.character_id=:character AND r.status='pending' AND r.due_at<=:now
            ORDER BY r.due_at, r.event_id LIMIT 1
        """),
            {"character": tx.character, "now": tx.now},
        )
        .mappings()
        .one_or_none()
    )
    if task is None:
        return
    binding = _binding(task["memory_binding"])
    valid = (
        task["authorized"]
        and task["document_revision"] == task["current_revision"]
        and MemoryStore.validate_refs(tx.connection, binding, tx.now, purpose=PURPOSE)
    )
    decision, result = None, {"reason": "authorization_or_memory_changed"}
    status = "cancelled"
    if valid:
        decision = record_decision(
            tx,
            task["action"],
            "confirmed_project_next_step",
            PURPOSE,
            {"event_id": task["event_id"], "references": task["memory_binding"]["records"]},
            tx.now,
        )
        result = inspect_markdown(task["markdown"], task["action"])
        status = "completed"
        try:
            Outbox(tx.connection.engine).enqueue(
                tx,
                channel_id=binding.scope.channel_id,
                conversation_id=binding.scope.conversation_id,
                idempotency_key=f"project-review:{task['event_id']}",
                content={
                    "text": _reply(task["title"], task["version"], task["action"], result),
                    "media_refs": [],
                },
                expires_at=tx.now + timedelta(minutes=2),
                memory_binding=_binding(task["memory_binding"], DRAFT_PURPOSE),
                reply_to_platform_message_id=task["reply_to"],
            )
        except ApplicationError as error:
            if error.status not in {403, 404, 409}:
                raise
    result_event = tx.emit(
        "workspace.review_result",
        {
            "decision_id": decision,
            "action": task["action"],
            "status": status,
            "project_version": task["version"],
            "source_event_id": task["event_id"],
        },
        channel_id=binding.scope.channel_id,
        conversation_id=binding.scope.conversation_id,
    )
    tx.connection.execute(
        text("""
            UPDATE project_reviews SET status=:status, decision_id=:decision, result=CAST(:result AS jsonb)
            WHERE character_id=:character AND event_id=:event
        """),
        {
            "character": tx.character,
            "event": task["event_id"],
            "status": status,
            "decision": decision,
            "result": json.dumps({**result, "receipt_event_id": result_event}),
        },
    )
