"""验收网页登录、共享生活投影与内置插件的实际效果。"""

import asyncio
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from time import monotonic, sleep
from urllib.parse import parse_qs, urlsplit

from conftest import START, TOKENS, start_http
from sqlalchemy import text

from digital_life.adapters.channels.ports import JsonReply
from digital_life.adapters.channels.telegram import TelegramAdapter
from digital_life.adapters.models.budget import (
    BudgetLedger,
    BudgetLimits,
    BudgetRequest,
    Estimate,
    WindowLimit,
)
from digital_life.config import FIXTURE_CHARACTER
from digital_life.entrypoints.seed import seed_fixture
from digital_life.local_console import login_url
from digital_life.plugins.console import ACCOUNTS, SERVER, SKILLS
from digital_life.plugins.skills import matching_instructions
from digital_life.runtime.store import RuntimeTransaction
from digital_life.runtime.worker import RuntimeWorker
from digital_life.world.room import Room

BASE = "/console/api"
CHARACTER = f"/v1/characters/{FIXTURE_CHARACTER}"
WALLPAPER = {"Authorization": "Bearer " + "w" * 32}


def login(client, token=TOKENS[0][1].decode()):
    origin = {"Origin": str(client.base_url).rstrip("/")}
    response = client.post(
        BASE + "/session",
        headers=origin,
        json={"token": token, "character_id": FIXTURE_CHARACTER},
    )
    return response, origin


def test_local_startup_login_is_one_time_and_exit_requires_owner(database, tmp_path):
    *_, settings = database
    settings = replace(settings, life_enabled=True, local_console_dir=tmp_path)
    with start_http(settings) as client:
        origin = str(client.base_url).rstrip("/")
        headers = {"Origin": origin}
        url = login_url(origin, tmp_path)
        ticket = parse_qs(urlsplit(url).fragment)["ticket"][0]
        assert "?" not in url
        endpoint = BASE + "/session/local"
        assert client.post(BASE + "/application/exit", headers=headers).status_code == 401
        assert client.post(endpoint, json={"ticket": ticket}).status_code == 403
        response = client.post(endpoint, headers=headers, json={"ticket": ticket})
        assert response.status_code == 200 and "HttpOnly" in response.headers["Set-Cookie"]
        assert client.post(endpoint, headers=headers, json={"ticket": ticket}).status_code == 401
        assert client.get(BASE + "/session").json()["character_id"] == FIXTURE_CHARACTER
        assert client.post(BASE + "/application/exit", headers=headers).status_code == 200
        assert (tmp_path / "exit").is_file()


def test_storage_settings_require_local_owner_and_reject_existing_files(
    database, tmp_path, monkeypatch
):
    *_, settings = database
    home = tmp_path / "profile"
    original = home / "data"
    local_console = original / "console"
    local_console.mkdir(parents=True)
    settings = replace(
        settings,
        life_enabled=True,
        integrations_enabled=True,
        local_console_dir=local_console,
        portable_home=home,
    )
    target = tmp_path / "新的角色资料"
    monkeypatch.setattr("digital_life.api.portable_storage.choose_folder", lambda: str(target))
    with start_http(settings) as client:
        models_page = client.get("/console/settings")
        assert models_page.status_code == 200
        assert 'href="/console/settings?tab=storage">资料位置</a>' in models_page.text
        assert 'id="storage-move"' not in models_page.text
        storage_page = client.get("/console/settings?tab=storage")
        assert storage_page.status_code == 200
        assert "<h1>设置</h1>" in storage_page.text
        assert 'data-settings-tab="storage"' in storage_page.text
        assert 'id="storage-move"' in storage_page.text
        assert client.get("/console/storage").headers["Location"] == "/console/settings?tab=storage"
        endpoint = BASE + "/storage/"
        origin = {"Origin": str(client.base_url).rstrip("/")}
        assert client.post(endpoint + "status", headers=origin).status_code == 401
        assert login(client)[0].status_code == 200
        assert client.post(endpoint + "status").status_code == 403
        assert (
            client.post(endpoint + "choose", headers={"Origin": "https://other.test"}).status_code
            == 403
        )
        assert client.post(endpoint + "choose", headers=origin).json()["path"] == str(target)
        status = client.post(endpoint + "status", headers=origin)
        assert Path(status.json()["directory"]) == original
        target.mkdir()
        (target / "notes.md").touch()
        response = client.post(endpoint + "move", headers=origin, json={"path": str(target)})
        assert response.status_code == 409
        assert response.json()["code"] == "storage_destination_not_empty"
        (target / "notes.md").unlink()
        response = client.post(endpoint + "move", headers=origin, json={"path": str(target)})
        assert response.status_code == 202
        assert (
            client.post(endpoint + "status", headers=origin).json()["move"]["status"] == "pending"
        )


def test_owner_login_and_projection_switch_match_wallpaper(database):
    _, engine, _, settings = database
    settings = replace(
        settings,
        life_enabled=True,
        tokens=(*settings.tokens, ("presentation-wallpaper", b"w" * 32)),
    )
    with engine.begin() as connection:
        seed_fixture(connection, presentation_subjects=("presentation-wallpaper",))
    worker = RuntimeWorker(engine, FIXTURE_CHARACTER, lease_time=timedelta(minutes=5))
    assert worker.acquire(START)
    with engine.begin() as connection:
        tx = RuntimeTransaction(connection, FIXTURE_CHARACTER, START)
        tx.sleep("awake")
        room = Room.load(tx)
        assert room.start("read", "console-read")
        assert room.start("boil_water", "console-kettle")
        room.save()

    with start_http(settings) as client:
        assert client.get("/").headers["location"] == "/console"
        assert client.get(BASE + "/snapshot").status_code == 401
        assert login(client, TOKENS[1][1].decode())[0].status_code == 403
        response, origin = login(client)
        assert response.status_code == 200
        assert (
            "HttpOnly" in response.headers["set-cookie"]
            and "SameSite=strict" in response.headers["set-cookie"]
        )
        assert TOKENS[0][1].decode() not in response.text
        assert client.get("/console/scene/room.js").status_code == 200
        for asset in (
            "desktop-props.js",
            "desktop-props-art.js",
            "desktop-prop-actions.js",
            "room-wardrobe.js",
            "room-wardrobe-art.js",
            "assets/objects/desktop-props.webp",
            "assets/makotsu/pet-nightwear-pajamas-robe.webp",
            "assets/makotsu/pet-night-actions-underwear-bone.webp",
        ):
            assert client.get("/console/scene/" + asset).status_code == 200, asset
        assert client.get("/console/assets/console.js").status_code == 200
        assert client.get("/console/scene/assets/makotsu/makotsu_idle_front.png").status_code == 200
        assert client.get("/console/scene/assets/makotsu/README.md").status_code == 404
        plugin = CHARACTER + "/presentation-plugins/builtin.life-wallpaper"
        body = {"enabled": True, "if_revision": 1}
        assert (
            client.put(plugin, json=body, headers={"Origin": "https://other.invalid"}).status_code
            == 403
        )
        assert client.put(plugin, json=body, headers=origin).status_code == 200
        wallpaper = client.get(CHARACTER + "/life", headers=WALLPAPER).json()
        response = client.get(BASE + "/snapshot").json()
        assert response["display"] == "room"
        assert response["profile"] == {"name": "Makotsu", "revision": 0}
        assert response["counts"] == {"activities": 0, "memories": 0}
        assert response["wake"]["alarm_at"] is None
        assert 'id="today-track"' in client.get("/console").text
        assert response["wellbeing"]["body"]["energy"] >= 0
        for key in (
            "state_revision",
            "world_time",
            "primary_activity",
            "background_activities",
            "events",
        ):
            assert response["life"][key] == wallpaper[key]
        assert response["life"]["primary_activity"]["kind"] == "read"
        assert (
            client.put(
                CHARACTER + "/presentation-plugins/builtin.desktop-pet", json=body, headers=origin
            ).status_code
            == 200
        )
        switched = client.get(BASE + "/snapshot").json()
        assert switched["display"] == "desktop"
        assert switched["life"]["state_revision"] == wallpaper["state_revision"]
        assert client.delete(BASE + "/session", headers=origin).status_code == 200
        assert client.get(BASE + "/snapshot").status_code == 401


def test_runtime_settings_apply_to_real_ledger_and_disabled_plugins(database):
    _, engine, _, settings = database
    settings = replace(settings, runtime_enabled=True, life_enabled=True)
    capacity = WindowLimit(Estimate(10_000))
    ledger = BudgetLedger(engine, BudgetLimits(capacity, capacity, capacity))
    worker = RuntimeWorker(engine, FIXTURE_CHARACTER, lease_time=timedelta(minutes=5))
    lease = worker.acquire(START)
    assert lease

    def model_request(index: int):
        return BudgetRequest(
            str(index),
            "test-round",
            "human",
            "normal",
            "brain.decide",
            "chat",
            "mock",
            "mock-v1",
            Estimate(1),
        )

    with start_http(settings, launch_worker=lambda _: None) as client:
        response, origin = login(client)
        assert response.status_code == 200
        limits = client.get(BASE + "/server").json()
        assert limits["max_calls_per_round"] == 5
        payload = {"max_calls_per_round": 1, "if_revision": limits["revision"]}
        assert client.put(BASE + "/server/limits", json=payload, headers=origin).status_code == 200
        assert client.put(BASE + "/server/limits", json=payload, headers=origin).status_code == 409
        assert ledger.reserve(FIXTURE_CHARACTER, model_request(1), START).status == "reserved"
        assert ledger.reserve(FIXTURE_CHARACTER, model_request(1), START).status == "existing"
        assert ledger.reserve(FIXTURE_CHARACTER, model_request(2), START).reason == "round_calls"

        headers = {**origin, "Idempotency-Key": "enable-eco"}
        response = client.post(
            BASE + "/server/commands",
            json={"type": "set_mode", "args": {"mode": "eco"}},
            headers=headers,
        )
        assert response.status_code == 202
        assert worker.tick(lease, START)
        assert client.get(response.json()["status_url"]).json()["status"] == "succeeded"
        assert client.get(BASE + "/server").json()["mode"] == "eco"

        form = {
            "name": "泡茶习惯",
            "triggers": ["泡茶", "Tea"],
            "instructions": "习惯用白瓷茶杯。",
            "enabled": True,
            "description": "",
            "if_revision": 0,
        }
        result = client.put(BASE + "/skills/tea", json=form, headers=origin)
        assert result.status_code == 200, result.text
        with engine.connect() as connection:
            assert "白瓷茶杯" in matching_instructions(
                connection, FIXTURE_CHARACTER, "Try TEA", 128
            )
            assert not matching_instructions(connection, FIXTURE_CHARACTER, "吃饭", 128)
        for key in (SERVER, SKILLS):
            assert (
                client.put(
                    BASE + "/plugins/" + key,
                    json={"enabled": False, "if_revision": 1},
                    headers=origin,
                ).status_code
                == 200
            )
        assert client.get(BASE + "/skills").status_code == 403
        assert client.get(BASE + "/server").status_code == 403
        headers = {**origin, "Idempotency-Key": "disabled-command"}
        response = client.post(
            BASE + "/server/commands", json={"type": "wake", "args": {}}, headers=headers
        )
        assert response.status_code == 403
        assert client.get(BASE + "/snapshot").status_code == 200
    with engine.connect() as connection:
        assert not matching_instructions(connection, FIXTURE_CHARACTER, "泡茶", 128)


def test_web_channel_credentials_are_protected_and_reload_without_core_restart(
    database, tmp_path, monkeypatch
):
    _, engine, _, settings = database
    settings = replace(
        settings,
        integrations_enabled=True,
        managed_channel_dir=tmp_path,
        tokens=(*settings.tokens, ("fixture-telegram", b"t" * 32)),
    )
    with engine.begin() as connection:
        seed_fixture(connection, integrations=True)

    async def telegram_api(self, method, args):
        if method == "getMe":
            data = {"id": 22, "is_bot": True}
        elif method == "getWebhookInfo":
            data = {"url": ""}
        elif method == "getUpdates":
            await asyncio.sleep(0.05)
            data = []
        else:
            raise AssertionError(method)
        return JsonReply(200, {"ok": True, "result": data})

    monkeypatch.setattr(TelegramAdapter, "_request", telegram_api)
    with start_http(settings) as client:
        response, origin = login(client)
        assert response.status_code == 200
        assert client.get(BASE + "/accounts").json()["managed"]
        onebot_secret, telegram_secret = "synthetic-onebot-credential", "22:" + "x" * 24
        for platform, body in (
            ("onebot", {"account_id": "11", "credential": onebot_secret}),
            ("telegram", {"credential": telegram_secret}),
        ):
            result = client.put(
                BASE + "/accounts/" + platform,
                json={**body, "if_revision": 0, "display_name": platform},
                headers=origin,
            )
            assert result.status_code == 200, result.text
            assert body["credential"] not in result.text
        deadline = monotonic() + 8
        while monotonic() < deadline:
            response = client.get(BASE + "/accounts")
            accounts = {row["platform"]: row for row in response.json()["accounts"]}
            if (
                accounts["telegram"]["status"] == "ready"
                and accounts["onebot"]["status"] == "waiting"
            ):
                break
            sleep(0.05)
        else:
            raise AssertionError(accounts)
        assert accounts["onebot"]["code"] == "onebot_waiting_api_socket"
        assert onebot_secret not in response.text and telegram_secret not in response.text
        assert response.json()["onebot_endpoint"].startswith("ws://127.0.0.1:")
        with engine.connect() as connection:
            for ciphertext in connection.execute(
                text("SELECT credential FROM console_channel_accounts")
            ).scalars():
                assert (
                    onebot_secret.encode() not in ciphertext
                    and telegram_secret.encode() not in ciphertext
                )
        assert (
            client.put(
                BASE + "/plugins/" + ACCOUNTS,
                json={"enabled": False, "if_revision": 1},
                headers=origin,
            ).status_code
            == 200
        )
        assert client.get(BASE + "/accounts").status_code == 403
        assert client.get(BASE + "/snapshot").status_code == 200
