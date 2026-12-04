"""按立绘管理 GIF、动作帧、时长及可撤销的删除。"""

from dataclasses import replace
from hashlib import sha256

from fastapi import Depends, FastAPI, Path, Query, Response
from PIL import Image
from pydantic import Field

from digital_life.adapters.storage.personas import PRIMARY, read_portrait
from digital_life.adapters.storage.portrait_actions import (
    action_list,
    action_revision,
    get_action,
    summary,
    write_action,
)
from digital_life.api.model_settings import Form
from digital_life.api.personas import PORTRAIT_ID, PRESET_ID
from digital_life.cognition.portrait_motion import (
    MAX_FRAMES,
    MAX_TOTAL,
    Motion,
    image_input,
    loop_gif,
    retime,
)
from digital_life.errors import ApplicationError

BASE = "/v1/characters/{character_id}/persona/actions"
ACTION_ID = r"^[a-z0-9][a-z0-9_-]{0,47}$"
IMAGE_DATA_LIMIT = 11_184_840


class FrameEdit(Form):
    source: int | None = Field(default=None, strict=True, ge=0, lt=MAX_FRAMES)
    data: str | None = Field(default=None, max_length=IMAGE_DATA_LIMIT)
    duration_ms: int = Field(ge=20, le=MAX_TOTAL, strict=True)


class ActionEdit(Form):
    if_revision: int = Field(ge=0, strict=True)
    name: str = Field(min_length=1, max_length=80)
    frames: list[FrameEdit] | None = Field(default=None, min_length=1, max_length=MAX_FRAMES)
    animation: str | None = Field(default=None, max_length=IMAGE_DATA_LIMIT)
    total_ms: int | None = Field(default=None, ge=20, le=MAX_TOTAL, strict=True)


class VisibilityEdit(Form):
    if_revision: int = Field(ge=0, strict=True)
    hidden: bool = Field(strict=True)


def target_view(
    preset_id: str = Query(pattern=PRESET_ID),
    revision: int = Query(ge=0),
    portrait_id: str = Query(default=PRIMARY, pattern=PORTRAIT_ID),
) -> tuple[str, int, str]:
    return preset_id, revision, portrait_id


def compile_action(form: ActionEdit, current: Motion | None) -> Motion:
    name = form.name.strip()
    if not name or "\x00" in name or bool(form.animation) == bool(form.frames):
        raise ValueError("action body")
    if form.animation:
        frames, durations = image_input(form.animation, animation=True)
    else:
        if sum(len(item.data or "") for item in form.frames) > 28_000_000:
            raise ValueError("action upload size")
        images = []
        for item in form.frames:
            if item.data is not None and item.source is None:
                parsed, _ = image_input(item.data, animation=False)
                images.append(parsed[0])
            elif (
                item.data is None
                and item.source is not None
                and current
                and item.source < len(current.frames)
            ):
                images.append(current.frames[item.source])
            else:
                raise ValueError("unknown frame")
        frames = tuple(images)
        durations = tuple(item.duration_ms for item in form.frames)
    timings = retime(durations, form.total_ms)
    return Motion(name, frames, timings, loop_gif(frames, timings), form.if_revision + 1)


def mount_portrait_actions(
    app: FastAPI, repository, authenticated_subject, *, legacy: bool
) -> None:
    owner = Depends(authenticated_subject)
    target = Depends(target_view)
    named = Path(pattern=ACTION_ID)

    def scope(connection, character, subject, selected):
        repository.get_grant(connection, character, subject, "character.admin")
        preset, revision, portrait_id = selected
        data = read_portrait(
            connection, character, preset, revision, legacy=legacy, portrait_id=portrait_id
        )
        return sha256(data).hexdigest() if data is not None else "builtin"

    def current(connection, character, portrait, action_id, *, include_hidden=False):
        value = get_action(connection, character, portrait, action_id)
        if value is None or (value.hidden and not include_hidden):
            raise ApplicationError(404, "portrait_action_not_found")
        return value

    @app.get(BASE, operation_id="listPortraitActions")
    def list_actions(character_id: str, selected: tuple = target, subject: str = owner) -> dict:
        with repository.read() as connection:
            key = scope(connection, character_id, subject, selected)
            return {"actions": action_list(connection, character_id, key)}

    @app.get(BASE + "/{action_id}", operation_id="getPortraitAction")
    def action_detail(
        character_id: str, action_id: str = named, selected: tuple = target, subject: str = owner
    ) -> dict:
        with repository.read() as connection:
            key = scope(connection, character_id, subject, selected)
            return summary(action_id, current(connection, character_id, key, action_id))

    @app.get(BASE + "/{action_id}/media", operation_id="getPortraitActionMedia")
    def action_media(
        character_id: str,
        action_id: str = named,
        selected: tuple = target,
        subject: str = owner,
        action_revision: int | None = Query(default=None, ge=0),
        frame: int | None = Query(default=None, ge=0, lt=MAX_FRAMES),
    ) -> Response:
        with repository.read() as connection:
            key = scope(connection, character_id, subject, selected)
            value = current(connection, character_id, key, action_id)
            if action_revision is not None and value.revision != action_revision:
                raise ApplicationError(409, "portrait_action_changed")
        if frame is not None and frame >= len(value.frames):
            raise ApplicationError(404, "portrait_action_not_found")
        return Response(
            value.preview if frame is None else value.frames[frame],
            media_type="image/gif" if frame is None else "image/png",
            headers={"X-Content-Type-Options": "nosniff"},
        )

    @app.put(BASE + "/{action_id}", operation_id="savePortraitAction")
    def save_action(
        character_id: str,
        form: ActionEdit,
        action_id: str = named,
        selected: tuple = target,
        subject: str = owner,
    ) -> dict:
        with repository.read() as connection:
            key = scope(connection, character_id, subject, selected)
            old = get_action(connection, character_id, key, action_id)
            if (old.revision if old else 0) != form.if_revision:
                raise ApplicationError(409, "portrait_action_changed")
        try:
            value = compile_action(form, old)
        except (ValueError, OSError, Image.DecompressionBombError):
            raise ApplicationError(422, "invalid_portrait_action") from None
        with repository.engine.begin() as connection:
            repository.lock_stream(connection, character_id)
            key = scope(connection, character_id, subject, selected)
            if action_revision(connection, character_id, key, action_id) != form.if_revision:
                raise ApplicationError(409, "portrait_action_changed")
            write_action(connection, character_id, key, action_id, value)
            return summary(action_id, value)

    @app.post(BASE + "/{action_id}/visibility", operation_id="setPortraitActionVisibility")
    def change_visibility(
        character_id: str,
        form: VisibilityEdit,
        action_id: str = named,
        selected: tuple = target,
        subject: str = owner,
    ) -> dict:
        with repository.engine.begin() as connection:
            repository.lock_stream(connection, character_id)
            key = scope(connection, character_id, subject, selected)
            value = current(connection, character_id, key, action_id, include_hidden=True)
            if value.revision != form.if_revision:
                raise ApplicationError(409, "portrait_action_changed")
            if value.hidden != form.hidden:
                value = replace(value, hidden=form.hidden, revision=value.revision + 1)
                write_action(connection, character_id, key, action_id, value)
            return summary(action_id, value)
