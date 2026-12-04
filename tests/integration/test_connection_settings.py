from dataclasses import replace
from datetime import timedelta

from conftest import START, fixture_header, start_http
from sqlalchemy import text

from digital_life.adapters.models import providers
from digital_life.adapters.storage.repository import utc_text
from digital_life.config import FIXTURE_CHANNEL, FIXTURE_CHARACTER
from digital_life.contracts import accepts_schema
from digital_life.runtime.life import advance_life
from digital_life.runtime.store import RuntimeTransaction
from digital_life.runtime.worker import RuntimeWorker
from digital_life.world.room import Room

ROOT = f"/v1/characters/{FIXTURE_CHARACTER}"
MODELS = ROOT + "/model-settings"
CHAT = ROOT + "/chat-settings"
OWNER, READER, CONNECTOR = (fixture_header(index) for index in range(3))


def create_provider(client, name="", preset="custom", base_url="https://example.invalid/v1"):
    response = client.post(
        MODELS + "/providers",
        headers=OWNER,
        json={
            "preset": preset,
            "name": name,
            "base_url": base_url,
            "key": "provider-secret",
        },
    )
    assert response.status_code == 201, response.text
    assert "provider-secret" not in response.text
    return response.json()


def add_model(client, provider, model):
    response = client.post(
        f"{MODELS}/providers/{provider}/models",
        headers=OWNER,
        json={"models": [{"id": model, "label": "同名模型"}]},
    )
    assert response.status_code == 200


def register(client, chat="12345"):
    return client.post(
        CHAT + "/directory/sync",
        headers=CONNECTOR,
        json={
            "platform": "onebot",
            "channel_id": FIXTURE_CHANNEL,
            "account_id": "10001",
            "entries": [{"kind": "group", "platform_chat_id": chat, "title": "开发测试群"}],
        },
    )


def inbound(client, clock, message="今天过得怎样"):
    return client.post(
        ROOT + "/messages/inbound",
        headers=CONNECTOR,
        json={
            "channel_id": FIXTURE_CHANNEL,
            "conversation_id": "group:12345",
            "kind": "created",
            "source_event_id": "test-message",
            "platform_message_id": "550",
            "sender_id": "777",
            "occurred_at": utc_text(clock),
            "content": {"text": message, "media_refs": []},
        },
    )


def test_provider_catalog_import_fallback_media_and_keys(database, monkeypatch):
    _, engine, _, baseline = database
    calls = []

    def remote(url, headers, payload=None):
        calls.append((url, headers, payload))
        if url.endswith("/models"):
            return {"data": [{"id": "shared"}, {"id": "shared"}, {"id": "x2"}]}
        if url.endswith("/chat/completions"):
            media_part = payload["messages"][0]["content"][1]
            word = {"image_url": "ORBIT", "video_url": "LANTERN", "input_audio": "CEDAR"}[
                media_part["type"]
            ]
            return {"choices": [{"message": {"content": "<think>媒体样本推理</think>" + word}}]}
        raise AssertionError(url)

    monkeypatch.setattr(providers, "request_json", remote)
    with start_http(replace(baseline, integrations_enabled=True)) as client:
        assert client.get(MODELS, headers=READER).status_code == 403
        first = create_provider(client)
        pair = create_provider(client, "另一个供应商", "google", "")
        assert first["name"] == "example.invalid"
        assert pair["base_url"] == "https://generativelanguage.googleapis.com/v1beta"
        for item in (first, pair):
            add_model(client, item["provider_id"], "shared")
        first_path = f"{MODELS}/providers/{first['provider_id']}"
        listing = client.get(first_path + "/catalog", headers=OWNER)
        assert listing.json()["models"] == [
            {"id": "shared", "label": "shared"},
            {"id": "x2", "label": "x2"},
        ]
        assert calls[0][1] == {"Authorization": "Bearer provider-secret"}
        main = {"provider_id": first["provider_id"], "model_id": "shared"}
        vision = {"provider_id": pair["provider_id"], "model_id": "shared"}
        settings = client.put(
            MODELS + "/bindings",
            headers=OWNER,
            json={"bindings": {"main": main, "vision": vision, "hand": None}},
        )
        assert settings.status_code == 200
        probe = client.post(
            first_path + "/probe", headers=OWNER, params={"model_id": "shared", "medium": "image"}
        )
        assert probe.json() == {
            "status": "verified",
            "reasoning": "媒体样本推理",
            "reasoning_kind": "reasoning",
        }
        assert calls[-1][2]["messages"][0]["content"][1]["image_url"]["url"].startswith(
            "data:image/png;base64,"
        )
        for medium, key in (("video", "video_url"), ("audio", "input_audio")):
            result = client.post(
                first_path + "/probe",
                headers=OWNER,
                params={"model_id": "shared", "medium": medium},
            )
            assert result.json()["status"] == "verified"
            assert key in calls[-1][2]["messages"][0]["content"][1]
        view = client.get(MODELS, headers=OWNER)
        assert "provider-secret" not in view.text
        assert accepts_schema("ModelSettingsView", view.json())
        effective = view.json()["effective"]
        assert effective["vision"] == vision and effective["hand"] == effective["audio"] == main
        denied = client.put(
            first_path, headers=OWNER, json={"base_url": "https://another.invalid/v1"}
        )
        assert denied.status_code == 422
    with engine.connect() as connection:
        secrets = (
            connection.execute(text("SELECT key_ciphertext FROM model_providers")).scalars().all()
        )
        assert all(b"provider-secret" not in encrypted for encrypted in secrets)


def test_default_closed_directory_then_live_reply_archive_and_reasoning(
    database, monkeypatch, tmp_path
):
    _, engine, _, baseline = database
    persona = tmp_path / "makotsu.md"
    persona.write_text(
        "## 核心身份\n银龙旅法师\n## 游戏习惯\n只打单人\n## 群聊\n简洁自然\n## 私聊\n慢慢聊",
        encoding="utf-8",
    )
    settings = replace(
        baseline,
        runtime_enabled=True,
        life_enabled=True,
        integrations_enabled=True,
        model_day_cost=2000,
        model_rate_ceiling=1000,
        persona_path=persona,
    )
    with engine.begin() as connection:
        connection.execute(
            text("""
            UPDATE actor_grants SET capabilities = ARRAY['channel.inbound', 'channel.outbound']
            WHERE subject_id = 'fixture-channel'
        """)
        )
    current = [START]
    calls = []

    def remote(url, headers, payload=None):
        calls.append((url, payload))
        return {
            "choices": [
                {"message": {"content": "泡了杯茶。", "reasoning_content": "供应商独立返回的思考"}}
            ],
            "usage": {"prompt_tokens": 63, "completion_tokens": 12},
        }

    monkeypatch.setattr(providers, "request_json", remote)

    with start_http(settings, clock=lambda: current[0], launch_worker=lambda _: None) as client:
        assert register(client).json() == {"routes": [], "allow_proactive": False}
        directory = client.get(CHAT, headers=OWNER).json()
        assert accepts_schema("ChannelDirectoryView", directory)
        account = directory["accounts"][0]
        assert account["access_mode"] == "closed"
        item = account["conversations"][0]
        assert item["display"] == "QQ · 群聊 · 12345" and not item["open"]
        assert inbound(client, current[0]).status_code == 404

        path = f"{CHAT}/accounts/{FIXTURE_CHANNEL}/access"
        allowed = client.put(path, headers=OWNER, json={"if_revision": 1, "mode": "all"})
        assert allowed.status_code == 200
        sync = register(client).json()
        assert accepts_schema("ChannelDirectorySyncResult", sync) and len(sync["routes"]) == 1
        provider = create_provider(client)["provider_id"]
        add_model(client, provider, "chat-model")
        assert (
            client.put(
                MODELS + "/bindings",
                headers=OWNER,
                json={
                    "bindings": {
                        "main": {"provider_id": provider, "model_id": "chat-model"},
                    }
                },
            ).status_code
            == 200
        )
        assert not calls

        worker = RuntimeWorker(
            engine, FIXTURE_CHARACTER, lease_time=timedelta(minutes=2), advance=advance_life
        )
        lease = worker.acquire(current[0])
        assert lease
        with engine.begin() as connection:
            room = Room.load(RuntimeTransaction(connection, FIXTURE_CHARACTER, current[0]))
            room.project["checkpoints"] = [{"day": START.date().isoformat()} for _ in range(3)]
            room.save()
        control = client.post(
            ROOT + "/commands",
            headers={**OWNER, "Idempotency-Key": "wake-connected"},
            json={"type": "wake", "args": {}},
        )
        assert control.status_code == 202
        assert worker.tick(lease, current[0])
        current[0] += timedelta(seconds=1)
        assert inbound(client, current[0]).status_code == 202
        assert worker.tick(lease, current[0])
        reply = client.post(
            ROOT + "/deliveries/claim",
            headers=CONNECTOR,
            json={"channel_id": FIXTURE_CHANNEL, "limit": 5},
        )
        assert reply.status_code == 200, reply.text
        (draft,) = reply.json()["deliveries"]
        assert draft["content"]["text"] == "泡了杯茶。" and "供应商独立" not in reply.text
        assert calls[0][1]["messages"][-1]["content"] == "今天过得怎样"
        system = calls[0][1]["messages"][0]["content"]
        assert "银龙旅法师" in system and "简洁自然" in system
        assert "只打单人" not in system and "慢慢聊" not in system
        base = ROOT + "/deliveries/" + draft["delivery_id"]
        assert (
            client.post(
                base + "/begin", headers=CONNECTOR, json={"lease_id": draft["lease_id"]}
            ).status_code
            == 200
        )
        assert (
            client.post(
                base + "/receipts",
                headers=CONNECTOR,
                json={
                    "lease_id": draft["lease_id"],
                    "receipt_id": "report-1",
                    "status": "delivered",
                    "platform_message_id": "331",
                    "occurred_at": utc_text(current[0]),
                },
            ).status_code
            == 200
        )
        archive = CHAT + "/archive"
        query = {"channel_id": FIXTURE_CHANNEL, "conversation_id": "group:12345"}
        all_messages = client.get(archive, headers=OWNER, params=query)
        assert all_messages.status_code == 200, all_messages.text
        assert accepts_schema("ChatArchivePage", all_messages.json())
        assert {msg["speaker"] for msg in all_messages.json()["messages"]} == {"human", "bot"}
        assert "供应商独立" not in all_messages.text
        bot = client.get(archive, headers=OWNER, params={**query, "view": "bot"}).json()["messages"]
        assert len(bot) == 1 and bot[0]["has_reasoning"]
        trace = archive + "/" + draft["delivery_id"] + "/reasoning"
        assert client.get(trace, headers=OWNER).json() == {
            "kind": "reasoning",
            "content": "供应商独立返回的思考",
        }
        assert client.get(trace, headers=READER).status_code == 403

        pause = client.put(
            path, headers=OWNER, json={"if_revision": 2, "mode": "selected", "selected": []}
        )
        assert pause.status_code == 200 and register(client).json()["routes"] == []
        assert inbound(client, current[0]).status_code == 404
        assert len(calls) == 1


def test_provider_returned_thoughts_are_separated_from_sendable_content():
    assert providers.decode_reply(
        "xai",
        {
            "choices": [
                {
                    "message": {
                        "content": "<thinking>旧网关标签</thinking>实际答复",
                    }
                }
            ]
        },
    ) == providers.Reply("实际答复", "旧网关标签")
    assert (
        providers.decode_reply("xai", {"choices": [{"message": {"content": "<think>未完成"}}]}).text
        == ""
    )
    assert providers.decode_reply(
        "openai",
        {
            "output": [
                {
                    "type": "reasoning",
                    "summary": [{"text": "摘要"}],
                    "encrypted_content": "never-displayed",
                },
                {"type": "message", "content": [{"text": "正文"}]},
            ]
        },
    ) == providers.Reply("正文", "摘要", "summary")
    assert providers.decode_reply(
        "google",
        {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"text": "摘要", "thought": True},
                            {"text": "正文"},
                        ]
                    }
                }
            ]
        },
    ) == providers.Reply("正文", "摘要", "summary")
