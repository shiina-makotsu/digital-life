from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta

from conftest import START, fixture_header, start_http
from sqlalchemy import text

from digital_life.config import FIXTURE_CHARACTER
from digital_life.contracts import BASELINE, accepts_schema
from digital_life.entrypoints import seed
from digital_life.entrypoints.seed import seed_fixture
from digital_life.plugins.contract import validate_manifest
from digital_life.plugins.presentation import PRESENTATION_PLUGINS
from digital_life.runtime.life import advance_life
from digital_life.runtime.store import RuntimeTransaction
from digital_life.runtime.worker import RuntimeWorker
from digital_life.world.room import Room, advance_room

ROOT = f"/v1/characters/{FIXTURE_CHARACTER}"
PET = {"Authorization": f"Bearer {'p' * 32}"}
WALLPAPER = {"Authorization": f"Bearer {'w' * 32}"}
OWNER = fixture_header(0)
READER = fixture_header(1)
CHANNEL = fixture_header(2)
PET_ID, WALL_ID = (plugin.plugin_id for plugin in PRESENTATION_PLUGINS)


def with_presentation(settings, engine):
    with engine.begin() as connection:
        seed_fixture(
            connection,
            presentation_subjects=tuple(plugin.subject for plugin in PRESENTATION_PLUGINS),
        )
    return replace(
        settings,
        life_enabled=True,
        tokens=(
            *settings.tokens,
            ("presentation-pet", b"p" * 32),
            ("presentation-wallpaper", b"w" * 32),
        ),
    )


def set_plugin(client, plugin, enabled, revision, *, auth=OWNER):
    return client.put(
        ROOT + f"/presentation-plugins/{plugin}",
        headers=auth,
        json={"enabled": enabled, "if_revision": revision},
    )


def read_life(client, *, auth=PET, **params):
    response = client.get(ROOT + "/life", headers=auth, params=params)
    assert response.status_code == 200, response.text
    result = response.json()
    assert accepts_schema("LifeProjection", result), result
    return result


def test_real_game_frames_are_shared_by_enabled_presentations(database):
    _, engine, _, previous = database
    settings = replace(with_presentation(previous, engine), integrations_enabled=True)
    now = START + timedelta(hours=9)
    worker = RuntimeWorker(
        engine, FIXTURE_CHARACTER, lease_time=timedelta(minutes=5), advance=advance_room
    )
    lease = worker.acquire(now)
    assert lease
    with engine.begin() as connection:
        tx = RuntimeTransaction(connection, FIXTURE_CHARACTER, now)
        tx.sleep("awake")
        room = Room.load(tx)
        assert room.start("game", "projection-game")
        room.save()
    with start_http(settings, clock=lambda: now) as client:
        assert set_plugin(client, PET_ID, True, 1).status_code == 200
        assert set_plugin(client, WALL_ID, True, 1).status_code == 200
        first = read_life(client)
        assert first["primary_activity"]["game"]["frame"] == 1
        now += timedelta(seconds=55)
        assert worker.tick(lease, now)
        pet = read_life(client, after=first["next_cursor"])
        wallpaper = read_life(client, auth=WALLPAPER)
        assert pet["state_revision"] == wallpaper["state_revision"]
        board = pet["primary_activity"]["game"]
        assert board == wallpaper["primary_activity"]["game"]
        assert board["frame"] == 12 and board["hand_inputs"] > 0
        assert pet["events"][-1]["data"]["game"] == board


def test_twenty_projection_switches_do_not_change_48h_desktop_life(database, monkeypatch):
    _, engine, _, baseline = database
    settings = with_presentation(baseline, engine)
    comparison = "fixture-desktop-no-viewers"
    workers = []
    for character in (FIXTURE_CHARACTER, comparison):
        with monkeypatch.context() as fixture, engine.begin() as connection:
            fixture.setattr(seed, "FIXTURE_CHARACTER", character)
            seed_fixture(connection, default_desktop_pet=True)
            RuntimeTransaction(connection, character, START).sleep("awake")
        worker = RuntimeWorker(
            engine, character, lease_time=timedelta(minutes=11), advance=advance_life
        )
        lease = worker.acquire(START)
        assert lease
        workers.append((worker, lease))

    now = START
    switches = 0
    revision = 1
    owner_path = ROOT + "/presentation-plugins"
    with start_http(settings, clock=lambda: now) as client:
        pet_cursor = read_life(client)["next_cursor"]
        for minute in range(10, 48 * 60 + 1, 10):
            now = START + timedelta(minutes=minute)
            for worker, lease in workers:
                assert worker.tick(lease, now)
            if minute % 120 or switches >= 20:
                continue
            enabled = switches % 2 == 0
            saved = set_plugin(client, WALL_ID, enabled, revision)
            assert saved.status_code == 200
            revision = saved.json()["connection_revision"]
            current = read_life(client, after=pet_cursor)
            assert current["environment"] == "desktop"
            pet_cursor = current["next_cursor"]
            if enabled:
                page = read_life(client, auth=WALLPAPER)
                assert page["state_revision"] == current["state_revision"]
                assert page["primary_activity"] == current["primary_activity"]
                assert page["background_activities"] == current["background_activities"]
                assert page["scene"] is None
            else:
                closed = client.get(ROOT + "/life", headers=WALLPAPER)
                assert closed.status_code == 403 and closed.json()["code"] == "plugin_disabled"
            switches += 1
        assert switches == 20
        assert client.get(owner_path, headers=OWNER).json()["plugins"][0]["enabled"]

    queries = (
        "SELECT sleep_phase, activity->>'kind' FROM characters WHERE character_id=:id",
        """
        SELECT body, inventory, (SELECT jsonb_agg(item - 'activity_id' ORDER BY ordinal)
          FROM jsonb_array_elements(project->'checkpoints') WITH ORDINALITY AS steps(item, ordinal))
        FROM room_states WHERE character_id=:id
        """,
        """
        SELECT kind, status, started_at, due_at, completed_at, location_id
        FROM room_activities WHERE character_id=:id ORDER BY started_at, kind
        """,
        """
        SELECT lane, count(*), sum(input_tokens), sum(output_tokens) FROM model_budget_requests
        WHERE character_id=:id GROUP BY lane ORDER BY lane
        """,
        """
        SELECT started_at, ended_at FROM sleep_settlements
        WHERE character_id=:id ORDER BY started_at
        """,
    )
    with engine.connect() as connection:
        for query in queries:
            viewed = connection.execute(text(query), {"id": FIXTURE_CHARACTER}).all()
            unobserved = connection.execute(text(query), {"id": comparison}).all()
            assert viewed == unobserved


def test_switches_survive_restart_are_isolated_and_retire_prior_cursors(database):
    _, engine, _, previous = database
    settings = with_presentation(previous, engine)
    with start_http(settings) as client:
        assert client.get(ROOT + "/presentation-plugins", headers=PET).status_code == 403
        assert client.get(ROOT + "/life", headers=READER).status_code == 403
        assert client.get(ROOT + "/state", headers=PET).status_code == 403
        assert client.get(ROOT + "/events", headers=PET).status_code == 403
        assert client.get(ROOT + "/life", headers=PET).json()["code"] == "plugin_disabled"
        listing = client.get(ROOT + "/presentation-plugins", headers=OWNER).json()
        assert accepts_schema("PresentationPluginList", listing)
        assert [row["manifest"]["plugin_id"] for row in listing["plugins"]] == [
            item["id"] for item in BASELINE["presentation"]["plugins"]
        ]
        for plugin in listing["plugins"]:
            validate_manifest(plugin["manifest"])
            assert (plugin["enabled"], plugin["connection_revision"], plugin["changed_at"]) == (
                False,
                1,
                None,
            )
        assert set_plugin(client, PET_ID, True, 1, auth=READER).status_code == 403
        assert set_plugin(client, PET_ID, "yes", 1).status_code == 422
        assert set_plugin(client, "unknown", True, 1).status_code == 404
        with ThreadPoolExecutor(max_workers=2) as pool:
            changes = list(pool.map(lambda _: set_plugin(client, PET_ID, True, 1), range(2)))
        assert sorted(item.status_code for item in changes) == [200, 409]
        assert set_plugin(client, PET_ID, True, 2).json()["connection_revision"] == 2
        cursor = read_life(client)["next_cursor"]
        assert client.get(ROOT + "/life", headers=WALLPAPER).status_code == 403
        assert set_plugin(client, WALL_ID, True, 1).status_code == 200
        assert (
            client.get(ROOT + "/life", headers=WALLPAPER, params={"after": cursor}).status_code
            == 410
        )
    with start_http(settings) as client:
        original = read_life(client, after=cursor)
        assert not original["events"] and original["runtime_status"] == "offline"
        disabled = set_plugin(client, PET_ID, False, 2).json()
        assert disabled["connection_revision"] == 3 and not disabled["enabled"]
        assert client.get(ROOT + "/life", headers=PET).status_code == 403
        assert read_life(client, auth=WALLPAPER)["runtime_status"] == "offline"
        assert set_plugin(client, PET_ID, True, 2).status_code == 409
        assert set_plugin(client, PET_ID, True, 3).status_code == 200
        assert client.get(ROOT + "/life", headers=PET, params={"after": cursor}).status_code == 410
        assert read_life(client)["state_revision"] == original["state_revision"]


def test_life_projection_replays_real_activity_and_omits_private_events(database):
    _, engine, _, previous = database
    settings = with_presentation(previous, engine)
    now = START
    worker = RuntimeWorker(
        engine, FIXTURE_CHARACTER, lease_time=timedelta(minutes=25), advance=advance_room
    )
    with start_http(settings, clock=lambda: now) as client:
        assert set_plugin(client, PET_ID, True, 1).status_code == 200
        assert set_plugin(client, WALL_ID, True, 1).status_code == 200
        initial = read_life(client)
        assert initial["sleep_phase"] == "forced_sleep" and initial["events"] == []
        lease = worker.acquire(now)
        assert lease
        with engine.begin() as connection:
            tx = RuntimeTransaction(connection, FIXTURE_CHARACTER, now)
            tx.sleep("awake")
            room = Room.load(tx)
            assert room.start("draft", "core-draft")
            assert room.start("boil_water", "core-kettle")
            room.save()
            tx.emit("room.draft_checkpoint", {"draft_text": "excluded-draft-synthetic"})
        running = read_life(client)
        assert running["primary_activity"]["kind"] == "draft"
        assert [activity["kind"] for activity in running["background_activities"]] == ["boil_water"]
        assert read_life(client, auth=WALLPAPER)["events"] == running["events"]
        assert (
            client.post(
                ROOT + "/messages/inbound",
                headers=CHANNEL,
                json={
                    "channel_id": "sim-chat-account",
                    "conversation_id": "sim-group",
                    "source_event_id": "private-chat",
                    "kind": "created",
                    "platform_message_id": "private-chat",
                    "sender_id": "fixture",
                    "occurred_at": now.isoformat(),
                    "content": {"text": "excluded-chat-synthetic", "media_refs": []},
                },
            ).status_code
            == 202
        )
        now += timedelta(minutes=8)
        assert worker.tick(lease, now)
        worker.release(lease, now)

        cursor = initial["next_cursor"]
        trace = []
        for _ in range(20):
            page = read_life(client, after=cursor, limit=1)
            cursor = page["next_cursor"]
            trace.extend(page["events"])
            if not page["has_more"]:
                break
        else:
            raise AssertionError("Projection cursor did not advance")
        assert len({item["event_id"] for item in trace}) == len(trace)
        assert trace[0]["data"] == {"status": "running"}
        assert trace[-1]["data"] == {"status": "offline"}
        assert [
            event["data"]["status"] for event in trace if event["type"] == "room.background_changed"
        ] == ["running", "completed"]
        assert all(
            "excluded-" not in str(event) and "result_summary" not in event["data"]
            for event in trace
        )
        assert page["runtime_status"] == "offline" and page["sleep_phase"] == "forced_sleep"
        assert (
            page["primary_activity"]["status"] == "completed"
            and page["background_activities"] == []
        )
        truncated = read_life(client, limit=2)
        assert truncated["history_truncated"] and not truncated["has_more"]
        assert truncated["events"] == trace[-2:]
        assert read_life(client, after=truncated["next_cursor"])["events"] == []


def test_combined_package_defaults_and_uninstall_do_not_affect_core(database):
    _, engine, _, previous = database
    settings = with_presentation(previous, engine)
    master_path = ROOT + "/desktop-plugin"
    pet_path = ROOT + f"/presentation-plugins/{PET_ID}"
    with engine.begin() as connection:
        seed_fixture(connection, default_desktop_pet=True)
    with start_http(settings) as client:
        listing = client.get(ROOT + "/presentation-plugins", headers=OWNER).json()
        assert 'data-integrations="0" data-presentation="1"' in client.get("/settings").text
        assert [item["installed"] for item in listing["plugins"]] == [True, True]
        assert [item["enabled"] for item in listing["plugins"]] == [True, False]
        assert listing["desktop"] == {"enabled": True, "connection_revision": 1, "changed_at": None}
        assert client.get(master_path, headers=PET).status_code == 403
        cursor = read_life(client)["next_cursor"]

        def set_master(enabled, revision):
            return client.put(
                master_path, headers=OWNER, json={"enabled": enabled, "if_revision": revision}
            )

        stopped = set_master(False, 1).json()
        assert accepts_schema("DesktopPluginView", stopped)
        assert not stopped["enabled"] and stopped["connection_revision"] == 2
        assert client.get(ROOT + "/life", headers=PET).status_code == 403
        assert client.get(ROOT + "/state", headers=OWNER).status_code == 200
        assert set_master(True, 1).json()["code"] == "plugin_connection_changed"
        assert set_master(True, 2).status_code == 200
        assert client.get(ROOT + "/life", headers=PET, params={"after": cursor}).status_code == 410

        removed = client.put(
            pet_path, headers=OWNER, json={"enabled": False, "installed": False, "if_revision": 1}
        ).json()
        assert not removed["installed"] and removed["connection_revision"] == 2
        assert set_plugin(client, PET_ID, True, 2).json()["code"] == "plugin_not_installed"
        assert client.get(ROOT + "/life", headers=PET).status_code == 403
        assert set_plugin(client, WALL_ID, True, 1).status_code == 200
        assert read_life(client, auth=WALLPAPER)["runtime_status"] == "offline"
    with engine.begin() as connection:
        seed_fixture(connection, default_desktop_pet=True)
    with start_http(settings) as client:
        plugin, wallpaper = client.get(ROOT + "/presentation-plugins", headers=OWNER).json()[
            "plugins"
        ]
        assert not plugin["installed"] and wallpaper["enabled"]
        restored = client.put(
            pet_path, headers=OWNER, json={"enabled": False, "installed": True, "if_revision": 2}
        ).json()
        assert restored["installed"] and not restored["enabled"]
        assert set_plugin(client, PET_ID, True, 3).status_code == 200
        assert read_life(client)["runtime_status"] == "offline"


def test_application_update_controls_are_owner_only_and_persistent(database, tmp_path):
    _, _, _, previous = database
    settings = replace(previous, update_directory=tmp_path, release_version="0.4.0")
    path = ROOT + "/application-updates"
    with start_http(settings) as client:
        assert (
            "application_updates"
            in client.get("/v1/capabilities", headers=OWNER).json()["enabled_features"]
        )
        assert client.get(path, headers=READER).status_code == 403
        defaults = client.get(path, headers=OWNER).json()
        assert accepts_schema("ApplicationUpdate", defaults)
        assert defaults["automatic_check"] and defaults["automatic_update"]
        changed = client.put(
            path, headers=OWNER, json={"automatic_check": False, "automatic_update": True}
        ).json()
        assert not changed["automatic_check"] and changed["automatic_update"]
        assert client.post(path, headers=OWNER, json={"action": "check"}).status_code == 202
        assert (tmp_path / "request-check").is_file()
        assert client.post(path, headers=READER, json={"action": "download"}).status_code == 403
        assert not (tmp_path / "request-download").exists()
    with start_http(settings) as client:
        status = client.get(path, headers=OWNER).json()
        assert not status["automatic_check"] and status["automatic_update"]
