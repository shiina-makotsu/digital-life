"""把已确认的草稿检查点写入角色专用目录，保存独立的文件回执。"""

from datetime import timedelta
from hashlib import sha256
from pathlib import Path

from sqlalchemy import text

from digital_life.adapters.blog.draft import BlogConflictError, write_markdown
from digital_life.adapters.storage.outbox import ready
from digital_life.adapters.storage.presentation import read_setting
from digital_life.adapters.storage.repository import utc_text
from digital_life.plugins.console import WORKSPACE

MAX_NOTE_BYTES = 64_000
EXPORT_WINDOW = timedelta(minutes=10)


def _note_path(root: Path, character: str, revision: int, *, create=False) -> Path:
    directory = root / sha256(character.encode()).hexdigest()[:24]
    if root.resolve() != root:
        raise OSError("workspace root changed")
    if create:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        directory.mkdir(mode=0o700, exist_ok=True)
    if not directory.is_dir() or directory.resolve() != directory:
        raise OSError("workspace directory changed")
    return directory / f"project-notebook-r{revision:04}.md"


def export_checkpoint(tx, directory: Path) -> None:
    grant = read_setting(tx.connection, tx.character, WORKSPACE, default_enabled=True)
    if not grant["enabled"] or not ready(tx, tx.now):
        return
    checkpoint = (
        tx.connection.execute(
            text("""
        SELECT e.event_id, e.data, e.recorded_at, r.project
        FROM events e JOIN room_states r USING (character_id)
        WHERE e.character_id=:character AND e.type='room.draft_checkpoint' AND e.source='runtime'
          AND e.recorded_at>:since
          AND (CAST(:grant_start AS timestamptz) IS NULL OR e.recorded_at>=CAST(:grant_start AS timestamptz))
          AND r.project->>'id'=e.data->>'project_id'
          AND NOT EXISTS (
            SELECT 1 FROM workspace_exports x WHERE x.character_id=e.character_id
              AND x.action_id=e.event_id
          )
        ORDER BY e.sequence LIMIT 1
        """),
            {
                "character": tx.character,
                "since": tx.now - EXPORT_WINDOW,
                "grant_start": grant["changed_at"],
            },
        )
        .mappings()
        .one_or_none()
    )
    if checkpoint is None:
        return
    action = checkpoint["event_id"]
    revision = checkpoint["data"]["revision"]
    project = checkpoint["project"]
    sections = [
        f"## 第 {item['revision']} 次检查点 · {item['day']}\n\n{item['text']}"
        for item in project["checkpoints"]
        if item["revision"] <= revision
    ]
    markdown = f"# {project['title']}\n\n" + "\n\n".join(sections) + "\n"
    intent = {
        "action_id": action,
        "capability_id": "workspace.write_note",
        "workspace_id": "character-drafts",
        "device_id": "control-service-workspace",
        "grant_revision": grant["connection_revision"],
        "expected_input_version": revision,
        "expires_at": utc_text(checkpoint["recorded_at"] + EXPORT_WINDOW),
    }
    tx.emit("workspace.intent", intent, source="workspace")
    fingerprint = None
    try:
        if not sections or len(markdown.encode()) > MAX_NOTE_BYTES:
            raise OSError("workspace note too large")
        path = _note_path(directory, tx.character, revision, create=True)
        write_markdown(path, markdown)
        fingerprint = sha256(markdown.encode()).hexdigest()
        result = "written"
    except BlogConflictError:
        result = "name_conflict"
    except OSError:
        result = "storage_unavailable"
    receipt = tx.emit(
        "workspace.receipt",
        {**intent, "result": result, "evidence_ref": fingerprint},
        source="workspace",
    )
    # 文件写入后若数据库提交失败，新事务可以核对并复用完全相同的文件。
    tx.connection.execute(
        text("""
        INSERT INTO workspace_exports
            (character_id, action_id, revision, grant_revision, result, digest, receipt_id)
        VALUES (:character, :action, :revision, :grant, :result, :digest, :receipt)
        """),
        {
            "character": tx.character,
            "action": action,
            "revision": revision,
            "grant": grant["connection_revision"],
            "result": result,
            "digest": fingerprint,
            "receipt": receipt,
        },
    )


def latest_export(connection, character: str):
    return (
        connection.execute(
            text("""
        SELECT revision, result, digest, receipt_id FROM workspace_exports
        WHERE character_id=:character ORDER BY revision DESC LIMIT 1
        """),
            {"character": character},
        )
        .mappings()
        .one_or_none()
    )


def verified_note(root: Path, character: str, result) -> bytes:
    path = _note_path(root, character, result["revision"])
    if path.is_symlink() or not path.is_file():
        raise OSError("workspace note unavailable")
    with path.open("rb") as stream:
        data = stream.read(MAX_NOTE_BYTES + 1)
    if len(data) > MAX_NOTE_BYTES or sha256(data).hexdigest() != result["digest"]:
        raise OSError("workspace note changed")
    return data
