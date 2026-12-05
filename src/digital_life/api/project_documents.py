"""在所有者控制台授权和审阅角色可操作的项目文档。"""

from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.responses import Response
from pydantic import Field, StringConstraints
from sqlalchemy import text

from digital_life.api.model_settings import Form
from digital_life.errors import ApplicationError
from digital_life.memory.language import stable_key
from digital_life.plugins.console import WORKSPACE, enabled, require_enabled
from digital_life.plugins.workspace import latest_export, verified_note

PATH = "/console/api/projects"
KEY = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{28}$")]


class DocumentForm(Form):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    version: int = Field(ge=1, le=1_000_000, strict=True)
    markdown: str = Field(min_length=1, max_length=100_000)


class RevokeForm(Form):
    version: int = Field(ge=1, le=1_000_000, strict=True)
    revision: int = Field(ge=1, strict=True)


def mount_project_documents(app: FastAPI, repository, require_session, workspace_dir) -> None:
    owner = Depends(require_session)

    @app.get(PATH + "/workspace", include_in_schema=False)
    def get_workspace(session: dict = owner) -> dict:
        character = session["character_id"]
        with repository.read() as connection:
            active = workspace_dir is not None and enabled(connection, character, WORKSPACE)
            latest = latest_export(connection, character) if active else None
            return {
                "configured": workspace_dir is not None,
                "enabled": active,
                "latest": dict(latest) if latest else None,
            }

    @app.get(PATH + "/workspace/draft", include_in_schema=False)
    def download_note(session: dict = owner) -> Response:
        character = session["character_id"]
        if workspace_dir is None:
            raise ApplicationError(404, "workspace_unavailable")
        with repository.read() as connection:
            require_enabled(connection, character, WORKSPACE)
            latest = latest_export(connection, character)
        if latest is None or latest["result"] != "written":
            raise ApplicationError(404, "workspace_unavailable")
        try:
            data = verified_note(workspace_dir, character, latest)
        except OSError:
            raise ApplicationError(409, "workspace_file_changed") from None
        return Response(
            data,
            media_type="text/markdown",
            headers={
                "Cache-Control": "no-store",
                "Content-Disposition": f"attachment; filename=project-notebook-r{latest['revision']:04}.md",
            },
        )

    @app.get(PATH, include_in_schema=False)
    def list_documents(session: dict = owner) -> dict:
        params = {"character": session["character_id"]}
        with repository.read() as connection:
            documents = (
                connection.execute(
                    text("""
                    SELECT project_key, version, title, revision, authorized FROM project_documents
                    WHERE character_id=:character ORDER BY title, version DESC LIMIT 100
                """),
                    params,
                )
                .mappings()
                .all()
            )
            actions = (
                connection.execute(
                    text("""
                    SELECT r.event_id, d.title, r.version, r.action, r.status, r.result, r.decision_id,
                        r.due_at FROM project_reviews r
                    JOIN project_documents d USING (character_id, project_key, version)
                    WHERE r.character_id=:character ORDER BY r.due_at DESC, r.event_id DESC LIMIT 24
                """),
                    params,
                )
                .mappings()
                .all()
            )
        return {
            "documents": [dict(row) for row in documents],
            "actions": [dict(row) for row in actions],
        }

    @app.post(PATH, status_code=201, include_in_schema=False)
    def authorize_document(form: DocumentForm, session: dict = owner) -> dict:
        if "\x00" in form.markdown or len(form.markdown.encode()) > 250_000:
            raise ApplicationError(422, "project_document_invalid")
        character = session["character_id"]
        key = stable_key(form.title)
        with repository.engine.begin() as connection:
            repository.lock_stream(connection, character)
            repository.get_grant(connection, character, session["subject_id"], "character.admin")
            row = (
                connection.execute(
                    text("""
                    INSERT INTO project_documents(character_id, project_key, version, title, markdown, revision, authorized)
                    VALUES (:character,:key,:version,:title,:markdown,1,true)
                    ON CONFLICT (character_id,project_key,version) DO UPDATE
                        SET authorized=true, revision=project_documents.revision+1
                    WHERE NOT project_documents.authorized AND project_documents.markdown=EXCLUDED.markdown
                    RETURNING project_key, title, version, revision, authorized
                """),
                    {
                        "character": character,
                        "key": key,
                        "version": form.version,
                        "title": form.title,
                        "markdown": form.markdown,
                    },
                )
                .mappings()
                .one_or_none()
            )
        if row is None:
            raise ApplicationError(409, "project_version_exists")
        return dict(row)

    @app.post(PATH + "/{project_key}/revoke", include_in_schema=False)
    def revoke_document(project_key: KEY, form: RevokeForm, session: dict = owner) -> dict:
        character = session["character_id"]
        with repository.engine.begin() as connection:
            repository.lock_stream(connection, character)
            repository.get_grant(connection, character, session["subject_id"], "character.admin")
            changed = connection.execute(
                text("""
                    UPDATE project_documents SET authorized=false, revision=revision+1
                    WHERE character_id=:character AND project_key=:key
                      AND version=:version AND revision=:revision AND authorized
                    RETURNING revision
                """),
                {"character": character, "key": project_key, **form.model_dump()},
            ).scalar_one_or_none()
        if changed is None:
            raise ApplicationError(409, "project_grant_changed")
        return {"revision": changed, "authorized": False}
