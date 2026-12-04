"""受角色所有者管理的场景导入接口。"""

import json
from typing import Annotated

from fastapi import Depends, FastAPI, Path, Request, Response
from pydantic import Field, ValidationError, field_validator
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool

from digital_life.adapters.models.scene_vision import SceneVision
from digital_life.api.model_settings import Form
from digital_life.api.presentation import presentation_grant
from digital_life.errors import ApplicationError
from digital_life.plugins.scene_objects import OBJECTS
from digital_life.plugins.scenes import (
    DEFAULT_ANCHORS,
    MAX_BASE64,
    SCENE_ID_PATTERN,
    SCENE_NAMES,
    configuration,
    lock_preferences,
    prepare_image,
    scene_enabled,
)

SCENE_ROOT = "/v1/characters/{character_id}"
SceneId = Annotated[str, Path(pattern=SCENE_ID_PATTERN)]
Digest = Annotated[str, Path(pattern=r"^[a-f0-9]{64}$")]


class Revision(Form):
    if_revision: int = Field(strict=True, ge=1)


class SceneSelection(Revision):
    selection: str = Field(pattern=SCENE_ID_PATTERN)


class Point(Form):
    x: int = Field(strict=True, ge=0, le=100)
    y: int = Field(strict=True, ge=0, le=100)


class AnchorSet(Form):
    center: Point
    desk: Point
    counter: Point
    rest: Point


class SceneImport(Revision):
    name: str = Field(default="", max_length=80)
    image_base64: str | None = Field(default=None, max_length=MAX_BASE64, repr=False)
    anchors: AnchorSet | None = None
    sprite_scale: int = Field(default=34, strict=True, ge=10, le=60)
    objects: list[str] | None = Field(default=None, max_length=len(OBJECTS))
    detect_objects: bool = Field(default=True, strict=True)

    @field_validator("objects")
    @classmethod
    def validate_objects(cls, values):
        if values is None:
            return None
        if any(value not in OBJECTS for value in values) or len(set(values)) != len(values):
            raise ValueError("Invalid scene objects")
        return [kind for kind in OBJECTS if kind in values]


async def read_import(request: Request) -> SceneImport:
    # 分块读取，避免无 Content-Length 的上传先占满内存。
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_BASE64 + 8192:
            raise ApplicationError(413, "scene_image_too_large")
        data.extend(chunk)
    try:
        return SceneImport.model_validate_json(data)
    except ValidationError:
        raise ApplicationError(422, "invalid_scene_import") from None


def mount_scene_routes(
    app: FastAPI, repository, authenticate, clock, vision: SceneVision | None
) -> None:
    authorized = Depends(authenticate)

    def admin(connection, character: str, subject: str) -> None:
        repository.get_grant(connection, character, subject, "character.admin")
        if not scene_enabled(connection, character):
            raise ApplicationError(403, "console_plugin_disabled")

    def update_revision(connection, character: str) -> None:
        connection.execute(
            text("UPDATE scene_preferences SET revision=revision+1 WHERE character_id=:character"),
            {"character": character},
        )

    def forget_unused_scan(connection, character: str, digest: str) -> None:
        connection.execute(
            text("""
                DELETE FROM scene_image_scans WHERE character_id=:character AND digest=:digest
                AND NOT EXISTS (
                    SELECT 1 FROM scene_imports WHERE character_id=:character AND digest=:digest
                )
            """),
            {"character": character, "digest": digest},
        )

    def run_detection(character: str, digest: str) -> dict:
        vision.inspect(character, digest, clock)
        with repository.read() as connection:
            return configuration(connection, character)

    @app.get(SCENE_ROOT + "/scenes", operation_id="getSceneSettings")
    def get_scenes(character_id: str, subject: str = authorized) -> dict:
        with repository.read() as connection:
            admin(connection, character_id, subject)
            return configuration(connection, character_id)

    @app.put(SCENE_ROOT + "/scenes/selection", operation_id="setSceneSelection")
    def select_scene(character_id: str, form: SceneSelection, subject: str = authorized) -> dict:
        with repository.engine.begin() as connection:
            repository.lock_stream(connection, character_id)
            admin(connection, character_id, subject)
            previous = lock_preferences(connection, character_id, form.if_revision)
            if (
                form.selection != "auto"
                and form.selection not in configuration(connection, character_id)["slots"]
            ):
                raise ApplicationError(404, "scene_not_found")
            if previous["selection"] != form.selection:
                connection.execute(
                    text("""
                    UPDATE scene_preferences SET selection=:selection, revision=revision+1
                    WHERE character_id=:character
                """),
                    {"character": character_id, "selection": form.selection},
                )
            return configuration(connection, character_id)

    def save_scene(character: str, scene_id: SceneId, form: SceneImport, subject: str) -> dict:
        material = prepare_image(form.image_base64) if form.image_base64 is not None else None
        if scene_id in {"auto", "selection"}:
            raise ApplicationError(422, "invalid_scene_import")
        name = form.name.strip() or SCENE_NAMES.get(scene_id, scene_id)
        values = {
            "character": character,
            "id": scene_id,
            "name": name,
            "anchors": json.dumps(form.anchors.model_dump() if form.anchors else DEFAULT_ANCHORS),
            "scale": form.sprite_scale,
        }
        with repository.engine.begin() as connection:
            repository.lock_stream(connection, character)
            admin(connection, character, subject)
            lock_preferences(connection, character, form.if_revision)
            previous = (
                connection.execute(
                    text("""
                    SELECT digest, objects, recognition FROM scene_imports
                    WHERE character_id=:character AND scene_id=:id
                """),
                    values,
                )
                .mappings()
                .one_or_none()
            )
            if material is None and previous is None:
                raise ApplicationError(422, "scene_image_required")
            same_image = previous is not None and (
                material is None or previous["digest"] == material["digest"]
            )
            if form.objects is not None:
                objects, recognition = form.objects, "manual"
            elif same_image:
                objects, recognition = previous["objects"], previous["recognition"]
            elif not form.detect_objects:
                objects, recognition = [], "unscanned"
            else:
                objects, recognition = [], "recognizing" if vision else "unavailable"
            values.update(objects=objects, recognition=recognition)
            if material is None:
                connection.execute(
                    text("""
                        UPDATE scene_imports SET name=:name, anchors=CAST(:anchors AS jsonb),
                            sprite_scale=:scale, objects=:objects, recognition=:recognition
                        WHERE character_id=:character AND scene_id=:id
                    """),
                    values,
                )
            else:
                connection.execute(
                    text("""
                        INSERT INTO scene_imports(
                            character_id, scene_id, name, digest, width, height, image,
                            anchors, sprite_scale, objects, recognition
                        ) VALUES (
                            :character, :id, :name, :digest, :width, :height, :image,
                            CAST(:anchors AS jsonb), :scale, :objects, :recognition
                        )
                        ON CONFLICT(character_id, scene_id) DO UPDATE SET name=EXCLUDED.name,
                            digest=EXCLUDED.digest, width=EXCLUDED.width, height=EXCLUDED.height,
                            image=EXCLUDED.image, anchors=EXCLUDED.anchors, sprite_scale=EXCLUDED.sprite_scale,
                            objects=EXCLUDED.objects, recognition=EXCLUDED.recognition
                    """),
                    {**values, **material},
                )
                if previous is not None and not same_image:
                    forget_unused_scan(connection, character, previous["digest"])
            update_revision(connection, character)
            if recognition != "recognizing" or same_image:
                return configuration(connection, character)
        return run_detection(character, material["digest"])

    def check_import(character: str, subject: str) -> None:
        with repository.read() as connection:
            admin(connection, character, subject)

    @app.put(SCENE_ROOT + "/scenes/{scene_id}", operation_id="importScene")
    async def import_scene(
        character_id: str, scene_id: SceneId, request: Request, subject: str = authorized
    ) -> dict:
        await run_in_threadpool(check_import, character_id, subject)
        form = await read_import(request)
        return await run_in_threadpool(save_scene, character_id, scene_id, form, subject)

    @app.post(SCENE_ROOT + "/scenes/{scene_id}/recognize", operation_id="recognizeSceneObjects")
    def recognize_scene(
        character_id: str, scene_id: SceneId, form: Revision, subject: str = authorized
    ) -> dict:
        with repository.engine.begin() as connection:
            repository.lock_stream(connection, character_id)
            admin(connection, character_id, subject)
            lock_preferences(connection, character_id, form.if_revision)
            digest = connection.execute(
                text("""
                    UPDATE scene_imports SET recognition=:status
                    WHERE character_id=:character AND scene_id=:id RETURNING digest
                """),
                {
                    "character": character_id,
                    "id": scene_id,
                    "status": "recognizing" if vision else "unavailable",
                },
            ).scalar_one_or_none()
            if digest is None:
                raise ApplicationError(404, "scene_not_found")
            update_revision(connection, character_id)
            if vision is None:
                return configuration(connection, character_id)
            # 手动重新识别允许用更新后的视觉模型，已在运行的识别仍然共用。
            connection.execute(
                text("""
                    DELETE FROM scene_image_scans
                    WHERE character_id=:character AND digest=:digest AND objects IS NOT NULL
                """),
                {"character": character_id, "digest": digest},
            )
        return run_detection(character_id, digest)

    @app.delete(SCENE_ROOT + "/scenes/{scene_id}", operation_id="resetScene")
    def reset_scene(
        character_id: str, scene_id: SceneId, form: Revision, subject: str = authorized
    ) -> dict:
        with repository.engine.begin() as connection:
            repository.lock_stream(connection, character_id)
            admin(connection, character_id, subject)
            lock_preferences(connection, character_id, form.if_revision)
            key = {"character": character_id, "id": scene_id}
            digest = connection.execute(
                text("""
                    DELETE FROM scene_imports WHERE character_id=:character AND scene_id=:id
                    RETURNING digest
                """),
                key,
            ).scalar_one_or_none()
            if digest is not None:
                forget_unused_scan(connection, character_id, digest)
                connection.execute(
                    text("""
                    UPDATE scene_preferences SET revision=revision+1,
                        selection=CASE WHEN selection=:id AND :custom THEN 'auto' ELSE selection END
                    WHERE character_id=:character
                """),
                    {**key, "custom": scene_id not in SCENE_NAMES},
                )
            return configuration(connection, character_id)

    @app.get(SCENE_ROOT + "/life/scene-assets/{digest}", operation_id="getSceneImage")
    def get_image(character_id: str, digest: Digest, subject: str = authorized) -> Response:
        with repository.read() as connection:
            if subject == "presentation-wallpaper":
                presentation_grant(connection, repository, character_id, subject)
            else:
                repository.get_grant(connection, character_id, subject, "character.admin")
            if not scene_enabled(connection, character_id):
                raise ApplicationError(403, "console_plugin_disabled")
            image = connection.execute(
                text("""
                SELECT image FROM scene_imports WHERE character_id=:character AND digest=:digest LIMIT 1
            """),
                {"character": character_id, "digest": digest},
            ).scalar_one_or_none()
            if image is None:
                raise ApplicationError(404, "not_found")
            return Response(
                bytes(image), media_type="image/webp", headers={"X-Content-Type-Options": "nosniff"}
            )
