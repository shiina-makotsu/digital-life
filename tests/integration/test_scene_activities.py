"""从场景导入、模型预算到角色在可用地点完成活动的联调验收。"""

import base64
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from io import BytesIO
from threading import Event

from conftest import START, start_http
from PIL import Image
from sqlalchemy import text
from test_connection_settings import MODELS, add_model, create_provider
from test_scene_import import OWNER, READER, ROOT, image_payload, login

from digital_life.adapters.models import providers
from digital_life.adapters.models.activity_evidence import attach_room_evidence
from digital_life.config import FIXTURE_CHARACTER
from digital_life.contracts import accepts_schema
from digital_life.entrypoints.seed import seed_fixture
from digital_life.plugins.presentation import DESKTOP_PET, SCENES
from digital_life.runtime.life import advance_life
from digital_life.runtime.store import RuntimeTransaction
from digital_life.runtime.worker import RuntimeWorker
from digital_life.world.policy import DRAFT_NOTES
from digital_life.world.room import Room

SCENE_ROOT = ROOT + "/scenes"


def save(client, scene_id, body):
    response = client.put(SCENE_ROOT + "/" + scene_id, headers=OWNER, json=body)
    assert response.status_code == 200, response.text
    assert accepts_schema("SceneSettings", response.json())
    return response.json()


def bind(client, role, endpoint):
    supplier = create_provider(client, base_url=endpoint)
    add_model(client, supplier["provider_id"], "vision-test")
    client.put(
        MODELS + "/bindings",
        headers=OWNER,
        json={
            "bindings": {role: {"provider_id": supplier["provider_id"], "model_id": "vision-test"}}
        },
    ).raise_for_status()


def test_vision_recognizes_once_and_respects_concurrent_manual_correction(database, monkeypatch):
    _, engine, _, settings = database
    calls = []
    waiting, finish = Event(), Event()

    def classifier(url, headers, body):
        assert url == "http://127.0.0.1:8084/v1/chat/completions"
        parts = body["messages"][0]["content"]
        mime, encoded = parts[1]["image_url"]["url"].split(",", 1)
        assert mime == "data:image/jpeg;base64"
        with Image.open(BytesIO(base64.b64decode(encoded))) as image:
            assert image.width == 768 and image.format == "JPEG"
        calls.append(body["model"])
        if len(calls) == 1:
            waiting.set()
            assert finish.wait(10)
        answer = '["coffee_machine","chair"]' if len(calls) == 1 else '["unknown"]'
        return {
            "choices": [{"message": {"content": answer}}],
            "usage": {"prompt_tokens": 410, "completion_tokens": 8},
        }

    monkeypatch.setattr(providers, "request_json", classifier)
    with start_http(replace(settings, life_enabled=True, integrations_enabled=True)) as client:
        bind(client, "main", "https://example.invalid/v1")
        bind(client, "vision", "http://127.0.0.1:8084/v1")
        image = image_payload("咖啡馆", dimensions=(1350, 700))
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(save, client, "cafe", {**image, "if_revision": 1})
            try:
                assert waiting.wait(8)
                pending_state = client.get(SCENE_ROOT, headers=OWNER).json()
                assert pending_state["slots"]["cafe"]["recognition"] == "recognizing"
                duplicate = save(
                    client, "second-cafe", {**image, "if_revision": pending_state["revision"]}
                )
                assert duplicate["slots"]["second-cafe"]["recognition"] == "recognizing"
                save(client, "cafe", {"if_revision": duplicate["revision"], "objects": ["table"]})
            finally:
                finish.set()
            result = pending.result(timeout=8)
        assert calls == ["vision-test"]
        assert result["slots"]["cafe"]["objects"] == ["table"]
        other = result["slots"]["second-cafe"]
        assert other["recognition"] == "vision" and other["objects"] == ["coffee_machine", "chair"]
        cached = save(client, "third-cafe", {**image, "if_revision": result["revision"]})
        assert cached["slots"]["third-cafe"]["objects"] == ["coffee_machine", "chair"]
        assert len(calls) == 1
        path = SCENE_ROOT + "/cafe/recognize"
        assert (
            client.post(path, headers=READER, json={"if_revision": cached["revision"]}).status_code
            == 403
        )
        rescan = client.post(path, headers=OWNER, json={"if_revision": cached["revision"]})
        assert rescan.status_code == 200, rescan.text
        assert rescan.json()["slots"]["cafe"]["recognition"] == "failed"
        assert rescan.json()["slots"]["cafe"]["objects"] == ["table"]
        assert len(calls) == 2
    with engine.connect() as connection:
        rows = connection.execute(
            text("SELECT status, actual_cost, actual_tokens FROM model_budget_requests")
        ).all()
        assert rows == [("settled", 0, 418)] * 2


def test_hosted_scan_obeys_budget_and_preserves_uploaded_image(database, monkeypatch):
    _, _, _, settings = database

    def should_not_call(*args):
        raise AssertionError("Vision model called without a configured budget")

    monkeypatch.setattr(providers, "request_json", should_not_call)
    with start_http(replace(settings, life_enabled=True, integrations_enabled=True)) as client:
        unbound = save(client, "cafe", {**image_payload(), "if_revision": 1})
        assert unbound["slots"]["cafe"]["recognition"] == "unavailable"
        bind(client, "main", "https://example.invalid/v1")
        saved = save(
            client, "library", {**image_payload("图书馆"), "if_revision": unbound["revision"]}
        )
        scene = saved["slots"]["library"]
        assert scene["recognition"] == "budget"
        assert scene["objects"] == [] and scene["asset"]["digest"]
        manual = save(
            client,
            "library",
            {"name": scene["name"], "if_revision": saved["revision"], "objects": ["books"]},
        )
        assert manual["slots"]["library"]["recognition"] == "manual"


def test_scene_activities_choose_equipment_and_desktop_replaces_places(database):
    _, engine, _, settings = database
    now = START
    worker = RuntimeWorker(
        engine, FIXTURE_CHARACTER, lease_time=timedelta(days=1), advance=advance_life
    )
    lease = worker.acquire(now)
    assert lease
    with engine.begin() as connection:
        tx = RuntimeTransaction(connection, FIXTURE_CHARACTER, now)
        tx.sleep("awake")
    with start_http(replace(settings, life_enabled=True), clock=lambda: now) as client:
        login(client)
        origin = {"Origin": str(client.base_url).rstrip("/")}
        cafe = save(
            client,
            "cafe",
            {
                **image_payload("咖啡馆"),
                "if_revision": 1,
                "objects": ["coffee_machine", "chair", "table"],
            },
        )
        home = save(
            client,
            "home",
            {
                **image_payload("家", "#1796ad"),
                "if_revision": cafe["revision"],
                "objects": ["computer", "bed", "desk"],
            },
        )
        client.put(
            SCENE_ROOT + "/selection",
            headers=OWNER,
            json={"selection": "cafe", "if_revision": home["revision"]},
        ).raise_for_status()

        def life():
            projection = client.get("/console/api/snapshot").json()["life"]
            assert accepts_schema("LifeProjection", projection)
            return projection

        def tick(seconds=0):
            nonlocal now
            now += timedelta(seconds=seconds)
            assert worker.tick(lease, now)
            return life()

        for kind, duration in (("grind_coffee", 90), ("brew_coffee", 180), ("drink_coffee", 240)):
            projection = tick(1)
            assert projection["scene"]["scene_id"] == "cafe"
            activity = projection["primary_activity"]
            assert (activity["kind"], activity["location_id"], activity["status"]) == (
                kind,
                "cafe",
                "running",
            )
            assert tick(duration)["primary_activity"]["status"] == "completed"
        with engine.begin() as connection:
            tx = RuntimeTransaction(connection, FIXTURE_CHARACTER, now)
            evidence = attach_room_evidence(tx, "喝咖啡了吗")
            assert "drink_coffee completed" in evidence
            assert '地点=cafe 名称="咖啡馆"' in evidence
            records = connection.execute(
                text("""
                SELECT data->>'activity_kind', data->>'location_id' FROM events
                WHERE type='room.operation_recorded' ORDER BY sequence
            """)
            ).all()
            assert records == [
                (name, "cafe") for name in ("grind_coffee", "brew_coffee", "drink_coffee")
            ]

        now = START + timedelta(hours=9)
        with engine.begin() as connection:
            room = Room.load(RuntimeTransaction(connection, FIXTURE_CHARACTER, now))
            day = "2026-12-03"
            room.last_meter_at = now
            room.objects.update(clean_day=day, tea_day=day, meal_day=day)
            room.inventory["tea"] = 0
            room.project["checkpoints"] = [{"day": day, "note": note} for note in DRAFT_NOTES]
            room.save()
        login(client)
        game = tick(1)
        assert game["scene"]["scene_id"] == "home"
        assert game["primary_activity"]["kind"] == "game"
        assert game["primary_activity"]["location_id"] == "home"

        client.put(
            ROOT + "/presentation-plugins/" + DESKTOP_PET,
            headers=OWNER,
            json={"if_revision": 1, "enabled": True},
        ).raise_for_status()
        desktop = life()
        assert desktop["scene"] is None and desktop["environment"] == "desktop"
        assert desktop["primary_activity"] is None
        asset = cafe["slots"]["cafe"]["asset"]["digest"]
        assert client.get(ROOT + "/life/scene-assets/" + asset, headers=OWNER).status_code == 403
        assert client.get(SCENE_ROOT, headers=OWNER).status_code == 403
        resumed = tick(1)["primary_activity"]
        assert resumed["kind"] == "game" and resumed["location_id"] == "@desktop"

        plugin_path = "/console/api/plugins/" + SCENES
        revision = next(
            item["connection_revision"]
            for item in client.get("/console/api/plugins").json()["plugins"]
            if item["plugin_id"] == SCENES
        )
        client.put(
            plugin_path, headers=origin, json={"if_revision": revision, "enabled": True}
        ).raise_for_status()
        enabled = client.get(ROOT + "/presentation-plugins", headers=OWNER).json()
        assert not next(
            item for item in enabled["plugins"] if item["manifest"]["plugin_id"] == DESKTOP_PET
        )["enabled"]
        assert client.get(SCENE_ROOT, headers=OWNER).json()["slots"]["cafe"]["objects"] == [
            "coffee_machine",
            "chair",
            "table",
        ]
        assert tick(1)["primary_activity"]["location_id"] == "home"

        now = START + timedelta(hours=14)
        login(client)
        nightly = tick(1)
        assert nightly["sleep_phase"] == "sleeping"
        assert nightly["scene"]["scene_id"] == "home"


def test_bundled_pet_does_not_enable_again_after_switching_to_scenes(database):
    _, engine, _, settings = database
    with engine.begin() as connection:
        seed_fixture(connection, default_desktop_pet=True)
    with start_http(replace(settings, life_enabled=True)) as client:
        login(client)
        assert client.get("/console/api/snapshot").json()["life"]["environment"] == "desktop"
        origin = {"Origin": str(client.base_url).rstrip("/")}
        client.put(
            "/console/api/plugins/" + SCENES,
            headers=origin,
            json={"if_revision": 1, "enabled": True},
        ).raise_for_status()
        with engine.begin() as connection:
            seed_fixture(connection, default_desktop_pet=True)
        assert client.get("/console/api/snapshot").json()["life"]["environment"] == "scenes"
