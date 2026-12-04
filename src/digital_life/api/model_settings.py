"""角色的模型设置与显式触发的能力测试。"""

import json
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import uuid4

from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import text

from digital_life.adapters.models.providers import (
    PRESETS,
    ROLES,
    discover_models,
    probe_model,
    provider_cipher,
    provider_endpoint,
)
from digital_life.errors import ApplicationError

ModelId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProviderForm(Form):
    preset: str = "custom"
    name: str = Field(default="", max_length=100)
    base_url: str = Field(default="", max_length=1024)
    key: str | None = Field(default=None, min_length=1, max_length=8192, repr=False)


class ModelEntry(Form):
    id: ModelId
    label: str = Field(default="", max_length=180)


class ImportForm(Form):
    models: list[ModelEntry] = Field(max_length=5000)


class ModelRef(Form):
    provider_id: str = Field(min_length=1, max_length=64)
    model_id: ModelId


class BindingsForm(Form):
    bindings: dict[str, ModelRef | None]


def effective_models(bindings: dict) -> dict:
    # 功能只保存明确选择的模型，运行时始终回查当前主模型，切换主模型无需逐项改写。
    return {role: bindings.get(role) or bindings.get("main") for role in ROLES}


def setup_model_routes(repository, authenticated_subject, encryption_material: bytes) -> APIRouter:
    router = APIRouter(prefix="/v1/characters/{character_id}/model-settings")
    cipher = provider_cipher(encryption_material)

    def provider(connection, character_id, provider_id):
        row = (
            connection.execute(
                text("""
            SELECT * FROM model_providers WHERE character_id=:character AND provider_id=:provider
        """),
                {"character": character_id, "provider": provider_id},
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise ApplicationError(404, "model_provider_not_found")
        return row

    def secret(row):
        try:
            return cipher.decrypt(row["key_ciphertext"]).decode()
        except InvalidToken:
            raise ApplicationError(409, "provider_key_unavailable") from None

    def admin(connection, character_id, subject):
        repository.get_grant(connection, character_id, subject, "character.admin")

    @router.get("", operation_id="getModelSettings")
    def list_settings(character_id: str, subject: str = Depends(authenticated_subject)):
        with repository.read() as connection:
            admin(connection, character_id, subject)
            fields = {"character": character_id}
            scopes = connection.execute(
                text("""
                SELECT provider_id, name, preset, base_url FROM model_providers
                WHERE character_id=:character ORDER BY name, provider_id
            """),
                fields,
            ).mappings()
            providers = [{**dict(scope), "has_key": True, "models": []} for scope in scopes]
            lookup = {item["provider_id"]: item for item in providers}
            for item in connection.execute(
                text("""
                SELECT provider_id, model_id, label, probes FROM provider_models
                WHERE character_id=:character ORDER BY label, model_id
            """),
                fields,
            ).mappings():
                lookup[item["provider_id"]]["models"].append(
                    {"id": item["model_id"], "label": item["label"], "probes": item["probes"]}
                )
            bindings = {
                item.role: {"provider_id": item.provider_id, "model_id": item.model_id}
                for item in connection.execute(
                    text("""
                SELECT role, provider_id, model_id FROM model_bindings WHERE character_id=:character
            """),
                    fields,
                )
            }
        return {
            "presets": [
                {"id": name, "label": preset.label, "base_url": preset.base_url}
                for name, preset in PRESETS.items()
            ],
            "roles": ROLES,
            "providers": providers,
            "bindings": bindings,
            "effective": effective_models(bindings),
        }

    def store_provider(character_id, form, subject, provider_id=None):
        preset = PRESETS.get(form.preset)
        if preset is None:
            raise ApplicationError(422, "invalid_provider_preset")
        url = provider_endpoint(form.base_url or preset.base_url)
        key = form.key.strip() if form.key else None
        if form.key and (not key or not key.isascii() or any(ch.isspace() for ch in key)):
            raise ApplicationError(422, "invalid_provider_key")
        with repository.engine.begin() as connection:
            admin(connection, character_id, subject)
            repository.lock_stream(connection, character_id)
            previous = provider(connection, character_id, provider_id) if provider_id else None
            if key is None and (
                previous is None or (previous["base_url"], previous["preset"]) != (url, form.preset)
            ):
                raise ApplicationError(422, "provider_key_required")
            provider_id = provider_id or uuid4().hex
            name = form.name.strip() or urlsplit(url).hostname
            connection.execute(
                text("""
                INSERT INTO model_providers (
                    character_id, provider_id, name, preset, base_url, key_ciphertext
                ) VALUES (:character,:provider,:name,:preset,:url,:key)
                ON CONFLICT (character_id, provider_id) DO UPDATE
                SET name=EXCLUDED.name, preset=EXCLUDED.preset, base_url=EXCLUDED.base_url,
                    key_ciphertext=EXCLUDED.key_ciphertext, revision=model_providers.revision+1
            """),
                {
                    "character": character_id,
                    "provider": provider_id,
                    "name": name,
                    "preset": form.preset,
                    "url": url,
                    "key": cipher.encrypt(key.encode()) if key else previous["key_ciphertext"],
                },
            )
            if previous is not None and key is not None:
                connection.execute(
                    text("""
                    UPDATE provider_models SET probes='{}'
                    WHERE character_id=:character AND provider_id=:provider
                """),
                    {"character": character_id, "provider": provider_id},
                )
            return {"provider_id": provider_id, "name": name, "base_url": url, "has_key": True}

    @router.post("/providers", operation_id="createModelProvider", status_code=201)
    def create_provider(
        character_id: str, form: ProviderForm, subject: str = Depends(authenticated_subject)
    ):
        return store_provider(character_id, form, subject)

    @router.put("/providers/{provider_id}", operation_id="updateModelProvider")
    def update_provider(
        character_id: str,
        provider_id: str,
        form: ProviderForm,
        subject: str = Depends(authenticated_subject),
    ):
        return store_provider(character_id, form, subject, provider_id)

    @router.get("/providers/{provider_id}/catalog", operation_id="listProviderModels")
    def catalog(character_id: str, provider_id: str, subject: str = Depends(authenticated_subject)):
        with repository.read() as connection:
            admin(connection, character_id, subject)
            row = provider(connection, character_id, provider_id)
        return {"models": discover_models(row["preset"], row["base_url"], secret(row))}

    @router.post("/providers/{provider_id}/models", operation_id="importProviderModels")
    def add_models(
        character_id: str,
        provider_id: str,
        form: ImportForm,
        subject: str = Depends(authenticated_subject),
    ):
        with repository.engine.begin() as connection:
            admin(connection, character_id, subject)
            repository.lock_stream(connection, character_id)
            provider(connection, character_id, provider_id)
            choices = {item.id: item.label.strip() or item.id for item in form.models}
            if choices:
                connection.execute(
                    text("""
                    INSERT INTO provider_models (character_id, provider_id, model_id, label)
                    VALUES (:character,:provider,:id,:label)
                    ON CONFLICT (character_id, provider_id, model_id) DO UPDATE SET label=EXCLUDED.label
                """),
                    [
                        {
                            "character": character_id,
                            "provider": provider_id,
                            "id": key,
                            "label": label,
                        }
                        for key, label in choices.items()
                    ],
                )
        return {"count": len(choices)}

    @router.put("/bindings", operation_id="setModelBindings")
    def save_bindings(
        character_id: str, form: BindingsForm, subject: str = Depends(authenticated_subject)
    ):
        if set(form.bindings) - ROLES.keys():
            raise ApplicationError(422, "invalid_model_role")
        with repository.engine.begin() as connection:
            admin(connection, character_id, subject)
            repository.lock_stream(connection, character_id)
            for role, ref in form.bindings.items():
                if ref is None:
                    connection.execute(
                        text(
                            "DELETE FROM model_bindings WHERE character_id=:character AND role=:role"
                        ),
                        {"character": character_id, "role": role},
                    )
                    continue
                params = {"character": character_id, "role": role, **ref.model_dump()}
                result = connection.execute(
                    text("""
                    INSERT INTO model_bindings (character_id, role, provider_id, model_id)
                    SELECT character_id, :role, provider_id, model_id FROM provider_models
                    WHERE character_id=:character AND provider_id=:provider_id AND model_id=:model_id
                    ON CONFLICT (character_id, role) DO UPDATE
                    SET provider_id=EXCLUDED.provider_id, model_id=EXCLUDED.model_id
                """),
                    params,
                )
                if result.rowcount == 0:
                    raise ApplicationError(404, "model_not_found")
        return {"saved": True}

    @router.post("/providers/{provider_id}/probe", operation_id="probeProviderModel")
    def test_model(
        character_id: str,
        provider_id: str,
        model_id: ModelId,
        medium: Literal["image", "video", "audio"],
        subject: str = Depends(authenticated_subject),
    ):
        params = {"character": character_id, "provider": provider_id, "model": model_id}
        with repository.read() as connection:
            admin(connection, character_id, subject)
            row = provider(connection, character_id, provider_id)
            found = connection.execute(
                text("""
                SELECT 1 FROM provider_models WHERE character_id=:character AND provider_id=:provider AND model_id=:model
            """),
                params,
            ).scalar_one_or_none()
            if not found:
                raise ApplicationError(404, "model_not_found")
        try:
            result = probe_model(row["preset"], row["base_url"], secret(row), model_id, medium)
        except (AttributeError, TypeError, ValueError):
            raise ApplicationError(502, "invalid_provider_response") from None
        with repository.engine.begin() as connection:
            admin(connection, character_id, subject)
            repository.lock_stream(connection, character_id)
            if provider(connection, character_id, provider_id)["revision"] != row["revision"]:
                raise ApplicationError(409, "provider_changed")
            connection.execute(
                text("""
                UPDATE provider_models SET probes=probes || CAST(:result AS jsonb)
                WHERE character_id=:character AND provider_id=:provider AND model_id=:model
            """),
                {**params, "result": json.dumps({medium: result["status"]})},
            )
        return result

    return router
