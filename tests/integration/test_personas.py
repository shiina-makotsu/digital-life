import base64
from dataclasses import replace
from io import BytesIO

from conftest import START, fixture_header, start_http
from PIL import Image
from sqlalchemy import text

from digital_life.adapters.models import providers
from digital_life.adapters.storage.personas import effective_persona, preferred_game_side
from digital_life.cognition.persona import Persona
from digital_life.config import FIXTURE_CHARACTER
from digital_life.contracts import accepts_schema

URI = f"/v1/characters/{FIXTURE_CHARACTER}/persona"
OWNER = fixture_header(0)


def test_profile_import_edit_portrait_and_character_isolation(database):
    _, engine, _, baseline = database
    with engine.begin() as connection:
        connection.execute(
            text("""
            INSERT INTO characters (character_id,state_revision,mode,runtime_status,world_anchor,
                world_timezone,sleep_since,last_state_at)
            VALUES ('another-character',1,'normal','offline',:now,'Asia/Shanghai',:now,:now)
        """),
            {"now": START},
        )
        connection.execute(
            text("INSERT INTO character_streams(character_id) VALUES ('another-character')")
        )
        connection.execute(
            text("""
            INSERT INTO actor_grants(character_id,subject_id,capabilities,conversation_ids)
            VALUES ('another-character','fixture-owner',ARRAY['character.admin'],ARRAY[]::text[])
        """)
        )
    with start_http(replace(baseline, life_enabled=True)) as client:
        assert client.get(URI).status_code == 401
        assert client.get(URI, headers=fixture_header(1)).status_code == 403
        assert client.get("/console/persona").status_code == 200
        default = client.get(URI, headers=OWNER).json()
        assert accepts_schema("CharacterPersonaView", default) and default["revision"] == 0
        assert default["fields"]["name"] == "Makotsu"
        built_in_art = client.get(URI + "/portrait", headers=OWNER).content
        draft = client.post(
            URI + "/recognize",
            headers=OWNER,
            json={
                "text": "角色名：雾璃\n性格：安静友善\n说话口吻：平和\n经历：曾住在灯塔\n优先方向：右",
            },
        ).json()
        assert accepts_schema("CharacterPersonaRecognition", draft)
        assert draft["fields"]["speech"] == "平和" and draft["fields"]["history"] == "曾住在灯塔"
        assert client.get(URI, headers=OWNER).json()["revision"] == 0
        image = BytesIO()
        full_body = Image.new("RGB", (32, 80), "purple")
        full_body.paste("red", (0, 0, 32, 20))
        full_body.paste("blue", (0, 60, 32, 80))
        full_body.save(image, "PNG")
        portrait = "data:image/png;base64," + base64.b64encode(image.getvalue()).decode()
        saved = client.put(
            URI,
            headers=OWNER,
            json={
                "if_revision": 0,
                "fields": draft["fields"],
                "portrait": portrait,
            },
        ).json()
        assert accepts_schema("CharacterPersonaView", saved)
        assert saved["revision"] == 1 and saved["has_portrait"]
        assert client.get(URI + "/portrait?revision=0", headers=OWNER).status_code == 409
        current_art = client.get(URI + "/portrait?revision=1", headers=OWNER)
        assert (
            current_art.headers["content-type"] == "image/webp"
            and current_art.content != built_in_art
        )
        thumbnail = client.get(URI + "/portrait?revision=1&thumbnail=true", headers=OWNER)
        with Image.open(BytesIO(thumbnail.content)) as reduced:
            assert reduced.size == (180, 180)
            assert reduced.getpixel((90, 12))[0] > 220
            assert reduced.getpixel((90, 168))[2] > 220
            assert reduced.getpixel((12, 90))[3] == 0
        assert (
            client.put(
                URI, headers=OWNER, json={"if_revision": 0, "fields": draft["fields"]}
            ).status_code
            == 409
        )
        assert (
            client.get("/v1/characters/another-character/persona", headers=OWNER).json()["fields"][
                "name"
            ]
            == "Makotsu"
        )
        with engine.connect() as connection:
            rev, persona = effective_persona(connection, FIXTURE_CHARACTER, Persona())
            assert rev == 1 and persona.name == "雾璃"
            assert preferred_game_side(connection, FIXTURE_CHARACTER, "left") == "right"
        edited = client.put(
            URI,
            headers=OWNER,
            json={"if_revision": 1, "fields": {**saved["fields"], "speech": "温和"}},
        ).json()
        assert edited["has_portrait"] and edited["fields"]["speech"] == "温和"
        copy = client.put(
            URI,
            headers=OWNER,
            json={
                "if_revision": 2,
                "preset_id": None,
                "fields": {**edited["fields"], "name": "夜航"},
                "portrait_from": {
                    "preset_id": edited["preset_id"],
                    "revision": edited["preset_revision"],
                },
            },
        ).json()
        assert (
            copy["preset_id"] != edited["preset_id"]
            and copy["revision"] == 3
            and copy["has_portrait"]
        )
        assert {item["name"] for item in copy["presets"]} == {"Makotsu", "雾璃", "夜航"}
        source = client.get(URI, headers=OWNER, params={"preset_id": edited["preset_id"]}).json()
        assert (
            source["fields"]["name"] == "雾璃" and source["active_preset_id"] == copy["preset_id"]
        )
        assert (
            client.get(URI + "/portrait?revision=3", headers=OWNER).content == current_art.content
        )
        reset = client.put(
            URI,
            headers=OWNER,
            json={"if_revision": 3, "fields": copy["fields"], "portrait": None},
        ).json()
        assert (
            not reset["has_portrait"]
            and client.get(URI + "/portrait", headers=OWNER).content == built_in_art
        )
        assert (
            client.get(
                URI + "/portrait",
                headers=OWNER,
                params={
                    "preset_id": edited["preset_id"],
                    "revision": edited["preset_revision"],
                },
            ).content
            == current_art.content
        )

        multiple = client.put(
            URI,
            headers=OWNER,
            json={
                "if_revision": reset["revision"],
                "preset_id": reset["preset_id"],
                "fields": reset["fields"],
                "portraits": [
                    {"preset_id": "builtin", "revision": 0},
                    {"preset_id": edited["preset_id"], "revision": edited["preset_revision"]},
                ],
            },
        ).json()
        assert accepts_schema("CharacterPersonaView", multiple)
        active = next(item for item in multiple["presets"] if item["id"] == multiple["preset_id"])
        assert len(active["portraits"]) == 2 and active["portraits"][0]["id"] == "primary"
        variant = client.get(
            URI + "/portrait",
            headers=OWNER,
            params={
                "preset_id": active["id"],
                "revision": active["revision"],
                "portrait_id": active["portraits"][1]["id"],
            },
        )
        assert variant.content == current_art.content
        assert client.get(URI + "/portrait", headers=OWNER).content == built_in_art


def test_owner_model_recognition_runs_once_for_unknown_text_and_does_not_write_profile(
    database, monkeypatch
):
    _, _, _, baseline = database
    calls = []

    def model(url, headers, payload):
        calls.append(payload)
        return {
            "choices": [
                {"message": {"content": '{"history":"灯塔是她曾经的家", "goals":"她要发明飞船"}'}}
            ],
            "usage": {"prompt_tokens": 80, "completion_tokens": 20},
        }

    monkeypatch.setattr(providers, "request_json", model)
    model_settings = URI.removesuffix("/persona") + "/model-settings"
    with start_http(replace(baseline, integrations_enabled=True)) as client:
        provider = client.post(
            model_settings + "/providers",
            headers=OWNER,
            json={
                "preset": "custom",
                "base_url": "http://127.0.0.1:8764/v1",
                "key": "test-key",
            },
        ).json()["provider_id"]
        assert (
            client.post(
                f"{model_settings}/providers/{provider}/models",
                headers=OWNER,
                json={"models": [{"id": "fixture-model"}]},
            ).status_code
            == 200
        )
        assert (
            client.put(
                model_settings + "/bindings",
                headers=OWNER,
                json={
                    "bindings": {"main": {"provider_id": provider, "model_id": "fixture-model"}},
                },
            ).status_code
            == 200
        )
        data = {"text": "性格：开朗\n灯塔是她曾经的家"}
        assert (
            client.post(URI + "/recognize", headers=OWNER, json=data).json()["model_status"]
            == "skipped"
        )
        assert not calls
        classified = client.post(
            URI + "/recognize", headers=OWNER, json={**data, "assist_with_model": True}
        ).json()
        assert len(calls) == 1 and calls[0]["messages"][-1]["content"] == "灯塔是她曾经的家"
        assert classified == {
            "fields": {"personality": "开朗", "history": "灯塔是她曾经的家"},
            "unmatched": "",
            "model_status": "used",
        }
        assert client.get(URI, headers=OWNER).json()["revision"] == 0
