"""验证场景启停、角色级素材访问与核心身体状态的隔离。"""

import base64
from dataclasses import replace
from datetime import timedelta
from hashlib import sha256
from io import BytesIO

from conftest import START, TOKENS, fixture_header, start_http
from PIL import Image, features

from digital_life.config import FIXTURE_CHARACTER
from digital_life.contracts import accepts_schema
from digital_life.entrypoints.seed import seed_fixture
from digital_life.plugins.scenes import SCENES
from digital_life.runtime.store import RuntimeTransaction
from digital_life.runtime.worker import RuntimeWorker
from digital_life.world.room import Room, advance_room

ROOT = f"/v1/characters/{FIXTURE_CHARACTER}"
OWNER = fixture_header(0)
READER = fixture_header(1)
WALLPAPER = {"Authorization": "Bearer " + "w" * 32}


def image_payload(name="晚茶小屋", color="#8566b2", dimensions=(300, 150)):
    output = BytesIO()
    with Image.new("RGB", dimensions, color) as image:
        image.save(output, "PNG")
    return {"name": name, "image_base64": base64.b64encode(output.getvalue()).decode()}


def login(client):
    response = client.post(
        "/console/api/session",
        headers={"Origin": str(client.base_url).rstrip("/")},
        json={"character_id": FIXTURE_CHARACTER, "token": TOKENS[0][1].decode()},
    )
    assert response.status_code == 200


def test_import_preserves_activity_and_allows_more_compatible_scene_ids(database):
    _, engine, _, settings = database
    assert features.check("webp")
    settings = replace(
        settings,
        life_enabled=True,
        tokens=(*settings.tokens, ("presentation-wallpaper", b"w" * 32)),
    )
    now = START + timedelta(hours=4)
    with engine.begin() as connection:
        seed_fixture(connection, presentation_subjects=("presentation-wallpaper",))
    worker = RuntimeWorker(
        engine, FIXTURE_CHARACTER, lease_time=timedelta(minutes=15), advance=advance_room
    )
    assert worker.acquire(now)
    with engine.begin() as connection:
        tx = RuntimeTransaction(connection, FIXTURE_CHARACTER, now)
        tx.sleep("awake")
        room = Room.load(tx)
        assert room.start("game", "independent-of-scene")
        room.save()

    with start_http(settings, clock=lambda: now) as client:
        login(client)
        console = "/console/api/snapshot"
        settings_path = ROOT + "/scenes"
        client.put(
            ROOT + "/presentation-plugins/builtin.life-wallpaper",
            headers=OWNER,
            json={"enabled": True, "if_revision": 1},
        ).raise_for_status()
        before = client.get(console).json()
        current = client.get(settings_path)
        assert accepts_schema("SceneSettings", current.json())
        assert set(current.json()["slots"]) == {"room", "corridor"}
        assert before["life"]["scene"]["asset"] is None
        assert client.get(settings_path, headers=READER).status_code == 403
        data = {**image_payload(), "if_revision": 1, "objects": ["computer"]}
        result = client.put(settings_path + "/room", json=data)
        assert result.status_code == 403  # 同一个浏览器会话必须使用同源写请求。
        response = client.put(settings_path + "/room", json=data, headers=OWNER)
        assert response.status_code == 200, response.text
        saved = response.json()
        assert saved["revision"] == 2
        assert "image_base64" not in response.text
        assert client.put(settings_path + "/room", json=data, headers=OWNER).status_code == 409
        web = client.get(console).json()["life"]
        wall = client.get(ROOT + "/life", headers=WALLPAPER).json()
        assert accepts_schema("LifeProjection", wall)
        assert web["scene"] == wall["scene"] and web["scene"]["name"] == "晚茶小屋"
        assert web["state_revision"] == wall["state_revision"] == before["life"]["state_revision"]
        assert web["body"] == before["life"]["body"]
        assert web["primary_activity"] == before["life"]["primary_activity"]
        digest = wall["scene"]["asset"]["digest"]
        asset_path = ROOT + "/life/scene-assets/" + digest
        asset = client.get(asset_path, headers=WALLPAPER)
        assert asset.headers["content-type"] == "image/webp"
        assert sha256(asset.content).hexdigest() == digest
        assert client.get(asset_path, headers=READER).status_code == 403

        invalid = client.put(
            settings_path + "/room",
            headers=OWNER,
            json={**data, "if_revision": 2, "image_base64": "PHN2Zz4="},
        )
        assert invalid.status_code == 422
        assert client.get(console).json()["life"]["scene"]["asset"]["digest"] == digest

        library = client.put(
            settings_path + "/library",
            headers=OWNER,
            json={**image_payload("图书馆", "#95b2a2"), "if_revision": 2, "objects": ["computer"]},
        ).json()
        assert library["slots"]["library"]["name"] == "图书馆"
        payload = {"selection": "library", "if_revision": library["revision"]}
        active = client.put(settings_path + "/selection", headers=OWNER, json=payload).json()
        assert client.get(console).json()["life"]["scene"]["scene_id"] == "library"
        removed = client.request(
            "DELETE",
            settings_path + "/library",
            headers=OWNER,
            json={"if_revision": active["revision"]},
        ).json()
        assert removed["selection"] == "auto" and "library" not in removed["slots"]
        assert client.get(console).json()["life"]["scene"]["asset"]["digest"] == digest
        replaced = client.put(
            settings_path + "/room",
            headers=OWNER,
            json={**image_payload("新背景", "#cf7966"), "if_revision": removed["revision"]},
        ).json()
        assert replaced["slots"]["room"]["asset"]["digest"] != digest
        assert client.get(asset_path, headers=WALLPAPER).status_code == 404


def test_body_walks_and_reports_health_with_scene_plugin_off(database):
    _, engine, _, settings = database
    settings = replace(settings, life_enabled=True)
    now = START
    worker = RuntimeWorker(
        engine, FIXTURE_CHARACTER, lease_time=timedelta(minutes=10), advance=advance_room
    )
    lease = worker.acquire(now)
    assert lease
    with engine.begin() as connection:
        tx = RuntimeTransaction(connection, FIXTURE_CHARACTER, now)
        tx.sleep("awake")
        room = Room.load(tx)
        assert room.start("walk", "scene-optional-walk")
        room.save()
    with start_http(settings, clock=lambda: now) as client:
        login(client)
        path = "/console/api/snapshot"
        assert client.get(path).json()["life"]["scene"]["scene_id"] == "corridor"
        control = "/console/api/plugins/" + SCENES
        origin = {"Origin": str(client.base_url).rstrip("/")}
        assert (
            client.put(
                control, json={"if_revision": 1, "enabled": False}, headers=origin
            ).status_code
            == 200
        )
        assert client.get(ROOT + "/scenes", headers=OWNER).status_code == 403
        condition = {"temperature_c": 39.2, "unwell": True}
        body = client.put(ROOT + "/body", headers=OWNER, json=condition).json()
        assert accepts_schema("BodyState", body)
        assert body["health"] == "fever" and body["posture"] == "walking"
        view = client.get(path).json()
        assert view["life"]["scene"] is None and view["wellbeing"]["body"] == body
        assert view["life"]["primary_activity"]["kind"] == "walk"
        now += timedelta(minutes=4)
        assert worker.tick(lease, now)
        result = client.get(path).json()
        assert result["life"]["scene"] is None and result["wellbeing"]["body"]["health"] == "fever"
        assert result["life"]["primary_activity"]["status"] == "completed"
        assert (
            client.put(
                control, json={"if_revision": 2, "enabled": True}, headers=origin
            ).status_code
            == 200
        )
        assert client.get(path).json()["life"]["scene"]["scene_id"] == "room"
