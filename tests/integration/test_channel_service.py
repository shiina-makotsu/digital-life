"""用发布入口、真实核心与合成平台联调 Telegram 和 OneBot。"""

import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import monotonic, sleep

from conftest import fixture_header, start_http
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator, FormatChecker
from sqlalchemy import text

from digital_life.adapters.channels.ports import JsonReply
from digital_life.adapters.channels.telegram import TelegramAdapter
from digital_life.adapters.storage.outbox import Outbox
from digital_life.config import FIXTURE_CHANNEL, FIXTURE_CHARACTER, FIXTURE_TELEGRAM
from digital_life.entrypoints.channel import create_channel_service
from digital_life.entrypoints.seed import seed_fixture
from digital_life.runtime.store import RuntimeTransaction

ROOT = f"/v1/characters/{FIXTURE_CHARACTER}"
OWNER = fixture_header(0)
QQ = fixture_header(2)
TG = {"Authorization": "Bearer " + "t" * 32}
SCHEMA_FILE = Path(__file__).resolve().parents[2] / "schemas/channel-diagnostics.v1.schema.json"
DIAGNOSTIC = Draft202012Validator(
    json.loads(SCHEMA_FILE.read_text()), format_checker=FormatChecker()
)


def eventually(get, predicate):
    deadline = monotonic() + 12
    while monotonic() < deadline:
        value = get()
        if predicate(value):
            return value
        sleep(0.06)
    raise AssertionError(f"Condition timed out: {value}")


def channel_status(client, channel, headers):
    item = client.get(f"/channels/status/{channel}", headers=headers)
    assert item.status_code == 200, item.text
    value = item.json()
    DIAGNOSTIC.validate(value)
    return value


def test_dual_channel_service_routes_and_reports_live_shape(database, tmp_path, monkeypatch):
    _, engine, _, baseline = database
    now = datetime.now(UTC)
    settings = replace(
        baseline,
        integrations_enabled=True,
        runtime_enabled=True,
        tokens=(*baseline.tokens, ("fixture-telegram", b"t" * 32)),
    )
    with engine.begin() as connection:
        seed_fixture(connection, integrations=True)
        connection.execute(
            text(
                "UPDATE actor_grants SET capabilities=ARRAY['channel.inbound','channel.outbound'] WHERE subject_id='fixture-channel'"
            )
        )
        connection.execute(
            text("""UPDATE characters SET runtime_status='running',runtime_owner='wire-fixture',
                            runtime_epoch=1,runtime_lease_until=:until,sleep_phase='awake',sleep_since=NULL,
                            sleep_cycle=NULL,sleep_cause=NULL"""),
            {"until": now + timedelta(hours=1)},
        )

    telegram_out = []
    updates = []

    async def telegram_api(self, method, args):
        if method == "getMe":
            data = {"id": 22, "is_bot": True}
        elif method == "getWebhookInfo":
            data = {"url": ""}
        elif method == "getUpdates":
            await asyncio.sleep(0.04)
            data = [item for item in updates if item["update_id"] >= args["offset"]]
        else:
            assert method == "sendMessage"
            telegram_out.append(args)
            data = {"message_id": 42, "chat": {"id": args["chat_id"]}}
        return JsonReply(200, {"ok": True, "result": data})

    monkeypatch.setattr(TelegramAdapter, "_request", telegram_api)
    monkeypatch.setenv("DL_TEST_WIRE_TG_CORE", "t" * 32)
    monkeypatch.setenv("DL_TEST_WIRE_QQ_CORE", "z" * 32)
    monkeypatch.setenv("DL_TEST_WIRE_QQ", "dummy-onebot-auth")
    monkeypatch.setenv("DL_TEST_WIRE_TG", "22:synthetic")
    with start_http(
        settings, clock=lambda: datetime.now(UTC), launch_worker=lambda _: None
    ) as core:
        config = tmp_path / "channels.toml"
        config.write_text(
            f'''[[channels]]
enabled = true
platform = "onebot"
character_id = "{FIXTURE_CHARACTER}"
channel_id = "{FIXTURE_CHANNEL}"
bot_account_id = "11"
core_url = "{core.base_url}"
core_token_env = "DL_TEST_WIRE_QQ_CORE"
transport = "reverse_ws"
access_token_env = "DL_TEST_WIRE_QQ"

[[channels]]
enabled = true
platform = "telegram"
character_id = "{FIXTURE_CHARACTER}"
channel_id = "{FIXTURE_TELEGRAM}"
bot_account_id = "22"
core_url = "{core.base_url}"
core_token_env = "DL_TEST_WIRE_TG_CORE"
ingress = "polling"
bot_token_env = "DL_TEST_WIRE_TG"

[[channels.routes]]
conversation_id = "tg-topic-test"
kind = "group"
platform_chat_id = "-288"
topic_id = "5"
''',
            encoding="utf-8",
        )
        with TestClient(create_channel_service(config)) as service:
            assert (
                service.get(f"/channels/status/{FIXTURE_TELEGRAM}", headers=QQ).status_code == 401
            )
            eventually(
                lambda: channel_status(service, FIXTURE_TELEGRAM, TG), lambda value: value["ready"]
            )
            initial = eventually(
                lambda: channel_status(service, FIXTURE_CHANNEL, QQ),
                lambda value: value["checks"]["platform"]["code"] == "onebot_waiting_api_socket",
            )
            assert initial["checks"]["platform"]["last_ready_at"] is None

            headers = {
                "Authorization": "Bearer dummy-onebot-auth",
                "X-Self-ID": "11",
                "X-Client-Role": "Universal",
            }
            with service.websocket_connect(
                f"/channels/onebot/{FIXTURE_CHANNEL}/reverse", headers=headers
            ) as wire:
                # 一个 Universal 连接既接受查询，也送出真实 OneBot 结构。
                data = {
                    "get_login_info": {"user_id": 11},
                    "get_friend_list": [],
                    "get_group_list": [{"group_id": 288, "group_name": "合成测试群"}],
                }
                for _ in range(3):
                    command = wire.receive_json()
                    wire.send_json(
                        {
                            "status": "ok",
                            "retcode": 0,
                            "data": data.pop(command["action"]),
                            "echo": command["echo"],
                        }
                    )
                assert not data
                eventually(
                    lambda: channel_status(service, FIXTURE_CHANNEL, QQ),
                    lambda value: value["ready"],
                )
                evidence = eventually(
                    lambda: core.get(ROOT + "/chat-settings/diagnostics", headers=OWNER).json(),
                    lambda value: any(
                        state["platform"] == "onebot" and state["code"] == "ready"
                        for state in value.get("connections", [])
                    ),
                )
                state = next(
                    item for item in evidence["connections"] if item["platform"] == "onebot"
                )
                assert [item["kind"] for item in state["recent_operations"]][:3] == [
                    "check",
                    "reconnect",
                    "check",
                ]

                def accounts():
                    return {
                        a["channel_id"]: a
                        for a in core.get(ROOT + "/chat-settings", headers=OWNER).json()["accounts"]
                    }

                directory = accounts()
                assert [c["display"] for c in directory[FIXTURE_TELEGRAM]["conversations"]] == [
                    "Telegram · 群聊 · -288/5"
                ]
                assert all(a["access_mode"] == "closed" for a in directory.values())
                for channel, cid in (
                    (FIXTURE_CHANNEL, "group:288"),
                    (FIXTURE_TELEGRAM, "tg-topic-test"),
                ):
                    response = core.put(
                        ROOT + f"/chat-settings/accounts/{channel}/access",
                        headers=OWNER,
                        json={
                            "mode": "selected",
                            "selected": [cid],
                            "if_revision": directory[channel]["revision"],
                        },
                    )
                    assert response.status_code == 200, response.text

                # 新目录项触发连接器同步当前白名单，再在两个平台录入同号来信。
                updates.append(
                    {
                        "update_id": 90,
                        "message": {
                            "message_id": 8,
                            "date": int(now.timestamp()),
                            "message_thread_id": 5,
                            "chat": {"id": -288, "type": "supergroup", "title": "论坛测试群"},
                            "from": {"id": 255},
                            "text": "Telegram 合成来信",
                        },
                    }
                )
                wire.send_json(
                    {
                        "self_id": 11,
                        "time": int(now.timestamp()),
                        "post_type": "message",
                        "message_type": "group",
                        "sub_type": "normal",
                        "message_id": 8,
                        "user_id": 255,
                        "group_id": 288,
                        "message": [{"type": "text", "data": {"text": "OneBot 合成来信"}}],
                    }
                )
                for channel, conversation in (
                    (FIXTURE_CHANNEL, "group:288"),
                    (FIXTURE_TELEGRAM, "tg-topic-test"),
                ):
                    query = {"channel_id": channel, "conversation_id": conversation}
                    eventually(
                        lambda: core.get(
                            ROOT + "/chat-settings/archive", params=query, headers=OWNER
                        ).json(),
                        lambda value: len(value.get("messages", [])) == 1,
                    )
                    with engine.begin() as connection:
                        tx = RuntimeTransaction(connection, FIXTURE_CHARACTER, datetime.now(UTC))
                        Outbox(engine).enqueue(
                            tx,
                            channel_id=channel,
                            conversation_id=conversation,
                            idempotency_key=f"two-wires-{channel}",
                            content={"text": "合成验收回复", "media_refs": []},
                            expires_at=tx.now + timedelta(minutes=2),
                            reply_to_platform_message_id="8",
                        )

                reply = wire.receive_json()
                assert reply["action"] == "send_group_msg" and reply["params"]["group_id"] == 288
                wire.send_json(
                    {
                        "status": "ok",
                        "retcode": 0,
                        "data": {"message_id": 42},
                        "echo": reply["echo"],
                    }
                )
                final = eventually(
                    lambda: core.get(ROOT + "/deliveries", headers=OWNER).json()["deliveries"],
                    lambda rows: (
                        len(rows) == 2 and all(row["status"] == "submitted" for row in rows)
                    ),
                )
                assert {row["channel_id"] for row in final} == {FIXTURE_CHANNEL, FIXTURE_TELEGRAM}
                assert len(telegram_out) == 1 and telegram_out[0]["message_thread_id"] == 5
                assert telegram_out[0]["reply_parameters"] == {"message_id": 8}

            after = eventually(
                lambda: channel_status(service, FIXTURE_CHANNEL, QQ),
                lambda value: value["checks"]["platform"]["code"] == "onebot_waiting_api_socket",
            )
            assert after["checks"]["platform"]["last_ready_at"]
            assert channel_status(service, FIXTURE_TELEGRAM, TG)["ready"]
