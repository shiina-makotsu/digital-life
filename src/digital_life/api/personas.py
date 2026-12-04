"""所有者的人设档案、文本导入和立绘。"""

import base64
from binascii import Error as DecodeError
from importlib.resources import files
from io import BytesIO
from uuid import uuid4

from fastapi import Depends, FastAPI, Query, Response
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import Field, StrictStr

from digital_life.adapters.models.persona_recognition import PersonaRecognition
from digital_life.adapters.storage.personas import (
    PRIMARY,
    persona_view,
    read_persona,
    read_portrait,
    write_persona,
)
from digital_life.api.model_settings import Form
from digital_life.cognition.persona import Persona
from digital_life.cognition.persona_fields import normalize_fields, recognize_locally
from digital_life.errors import ApplicationError

PATH = "/v1/characters/{character_id}/persona"
DEFAULT_PORTRAIT = files(__package__).joinpath("monitor_assets", "makotsu-portrait.webp")
DEFAULT_THUMBNAIL = files(__package__).joinpath("monitor_assets", "makotsu-face.webp")
PRESET_ID = r"^(?:builtin|legacy|[a-f0-9]{32})$"
PORTRAIT_ID = r"^(?:primary|[a-f0-9]{32})$"
IMAGE_DATA_LIMIT = 2_796_256


class PortraitPreset(Form):
    preset_id: str = Field(pattern=PRESET_ID)
    revision: int = Field(ge=0, strict=True)
    portrait_id: str = Field(default=PRIMARY, pattern=PORTRAIT_ID)


class PortraitDraft(Form):
    data: str = Field(max_length=IMAGE_DATA_LIMIT)


class SavePersona(Form):
    if_revision: int = Field(ge=0, strict=True)
    fields: dict[str, StrictStr] = Field(max_length=20)
    portrait: str | None = Field(default=None, max_length=IMAGE_DATA_LIMIT)
    preset_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    portrait_from: PortraitPreset | None = None
    portraits: list[PortraitPreset | PortraitDraft] | None = Field(default=None, min_length=1)


class RecognizePersona(Form):
    text: str = Field(min_length=1, max_length=12000)
    assist_with_model: bool = Field(default=False, strict=True)


def prepare_portrait(data: str) -> bytes:
    prefix, _, encoded = data.partition(",")
    if prefix not in {"data:image/png;base64", "data:image/jpeg;base64", "data:image/webp;base64"}:
        raise ApplicationError(422, "invalid_persona_portrait")
    try:
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) > 2 * 1024 * 1024:
            raise ValueError("portrait too large")
        with Image.open(BytesIO(raw), formats=("PNG", "JPEG", "WEBP")) as picture:
            if (
                max(picture.size) > 4096
                or picture.width * picture.height > 8_000_000
                or picture.is_animated
            ):
                raise ValueError("invalid portrait dimensions")
            sanitized = ImageOps.exif_transpose(picture).convert("RGBA")
            sanitized.thumbnail((620, 960), Image.Resampling.LANCZOS)
            out = BytesIO()
            sanitized.save(out, "WEBP", quality=88, method=5)
            return out.getvalue()
    except (DecodeError, UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError):
        raise ApplicationError(422, "invalid_persona_portrait") from None


def thumbnail_image(portrait: bytes) -> bytes:
    with Image.open(BytesIO(portrait), formats=("WEBP",)) as picture:
        if picture.height > picture.width * 1.23:
            # 全身图取上方居中的头部区域。完整立绘独立保留。
            size = round(picture.width * 0.62)
            left = (picture.width - size) // 2
            top = round(picture.height * 0.055)
            picture = picture.crop((left, top, left + size, top + size))
        thumb = ImageOps.fit(picture, (180, 180), method=Image.Resampling.LANCZOS)
        output = BytesIO()
        thumb.save(output, "WEBP", quality=85)
        return output.getvalue()


def mount_persona_routes(app: FastAPI, repository, authenticated_subject, settings, clock) -> None:
    legacy = Persona.load(settings.persona_path) if settings.persona_path else None
    recognition = PersonaRecognition(
        repository, settings.cursor_key, settings.model_day_cost, settings.model_rate_ceiling
    )
    owner = Depends(authenticated_subject)

    @app.get(PATH, operation_id="getCharacterPersona")
    def get_persona(
        character_id: str,
        preset_id: str | None = Query(default=None, pattern=PRESET_ID),
        subject: str = owner,
    ) -> dict:
        with repository.read() as connection:
            repository.get_grant(connection, character_id, subject, "character.admin")
            return persona_view(connection, character_id, legacy, preset_id)

    @app.put(PATH, operation_id="saveCharacterPersona")
    def save_persona(character_id: str, form: SavePersona, subject: str = owner) -> dict:
        with repository.read() as connection:
            repository.get_grant(connection, character_id, subject, "character.admin")
        try:
            data = normalize_fields(form.fields)
        except ValueError:
            raise ApplicationError(422, "invalid_persona_fields") from None
        if not data["name"]:
            raise ApplicationError(422, "invalid_persona_fields")
        portrait = prepare_portrait(form.portrait) if form.portrait is not None else None
        replace_portrait = "portrait" in form.model_fields_set
        if (replace_portrait and form.portrait_from is not None) or (
            form.portraits and (replace_portrait or form.portrait_from is not None)
        ):
            raise ApplicationError(422, "invalid_persona_portrait")
        batch = (
            [
                prepare_portrait(item.data) if isinstance(item, PortraitDraft) else item
                for item in form.portraits
            ]
            if form.portraits
            else None
        )
        variants = None
        promotion = None
        with repository.engine.begin() as connection:
            repository.lock_stream(connection, character_id)
            repository.get_grant(connection, character_id, subject, "character.admin")
            current = read_persona(connection, character_id)
            if (current["revision"] if current else 0) != form.if_revision:
                raise ApplicationError(409, "persona_changed")
            target = form.preset_id
            if "preset_id" not in form.model_fields_set and current:
                target = current["preset_id"]
            if form.preset_id is not None:
                read_portrait(connection, character_id, target, None, legacy=bool(legacy))

            def use(reference: PortraitPreset) -> bytes | None:
                return read_portrait(
                    connection,
                    character_id,
                    reference.preset_id,
                    reference.revision,
                    portrait_id=reference.portrait_id,
                    legacy=bool(legacy),
                )

            if batch is not None:
                portrait, *variants = [
                    use(item) if isinstance(item, PortraitPreset) else item for item in batch
                ]
                replace_portrait = True
            elif form.portrait_from is not None:
                portrait = use(form.portrait_from)
                replace_portrait = True
                reference = form.portrait_from
                if target == reference.preset_id and reference.portrait_id != PRIMARY:
                    promotion = reference.portrait_id
            if (
                current
                and target == current["preset_id"]
                and not replace_portrait
                and current["fields"] == data
            ):
                return persona_view(connection, character_id, legacy)
            write_persona(
                connection,
                character_id,
                target or uuid4().hex,
                data,
                clock(),
                portrait=portrait,
                replace_portrait=replace_portrait,
                variants=variants,
                promote_variant=promotion,
            )
            return persona_view(connection, character_id, legacy)

    @app.post(PATH + "/recognize", operation_id="recognizeCharacterPersona")
    def recognize_persona(character_id: str, form: RecognizePersona, subject: str = owner) -> dict:
        with repository.read() as connection:
            repository.get_grant(connection, character_id, subject, "character.admin")
        if not form.text.strip() or "\x00" in form.text:
            raise ApplicationError(422, "invalid_persona_text")
        fields, unmatched = recognize_locally(form.text)
        status = "skipped"
        if form.assist_with_model and settings.integrations_enabled:
            status, suggestions = recognition.recognize(
                character_id, subject, unmatched, fields, clock()
            )
            fields.update(suggestions)
            for excerpt in suggestions.values():
                unmatched = unmatched.replace(excerpt, "", 1)
        elif form.assist_with_model:
            status = "unavailable"
        return {"fields": fields, "unmatched": unmatched.strip(), "model_status": status}

    @app.get(PATH + "/portrait", operation_id="getCharacterPersonaPortrait")
    def get_portrait(
        character_id: str,
        revision: int | None = Query(default=None, ge=0),
        preset_id: str | None = Query(default=None, pattern=PRESET_ID),
        subject: str = owner,
        thumbnail: bool = False,
        portrait_id: str = Query(default=PRIMARY, pattern=PORTRAIT_ID),
    ) -> Response:
        with repository.read() as connection:
            repository.get_grant(connection, character_id, subject, "character.admin")
            portrait = read_portrait(
                connection,
                character_id,
                preset_id,
                revision,
                legacy=bool(legacy),
                portrait_id=portrait_id,
            )
        if thumbnail:
            portrait = thumbnail_image(portrait) if portrait else DEFAULT_THUMBNAIL.read_bytes()
        return Response(
            portrait or DEFAULT_PORTRAIT.read_bytes(),
            media_type="image/webp",
            headers={"X-Content-Type-Options": "nosniff"},
        )
