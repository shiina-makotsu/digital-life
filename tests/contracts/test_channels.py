import asyncio
import hmac
import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from digital_life.adapters.channels.connector import (
    ChannelConnector,
    SqliteOffsetStore,
    SqliteReceiptJournal,
)
from digital_life.adapters.channels.ingress import (
    OneBotIngress,
    OneBotReverseTransport,
    TelegramIngress,
    channel_router,
)
from digital_life.adapters.channels.models import Account, ChannelError, Conversation, utc_text
from digital_life.adapters.channels.onebot import OneBotAdapter
from digital_life.adapters.channels.ports import CoreApiGateway, CoreRejectedError, JsonReply
from digital_life.adapters.channels.telegram import TelegramAdapter
from digital_life.contracts import accepts_schema

NOW = datetime(2026, 12, 3, 10, tzinfo=UTC)
CHARACTER = "test-roommate"
QQ = Account(
    CHARACTER,
    "sim-chat-account",
    "onebot",
    "11",
    (
        Conversation("sim-private", "private", "255", allow_outbound=True, allow_proactive=True),
        Conversation("sim-group", "group", "288", allow_outbound=True, allow_proactive=True),
    ),
)
TG = Account(
    CHARACTER,
    "sim-telegram-account",
    "telegram",
    "22",
    (
        Conversation("sim-telegram-private", "private", "255", allow_outbound=True),
        Conversation(
            "sim-telegram-group", "group", "-288", "5", allow_outbound=True, allow_proactive=True
        ),
    ),
)


class FakeCore:
    def __init__(self):
        self.inputs = {}
        self.queue = []
        self.claims = []
        self.begins = []
        self.receipts = {}
        self.deny_begin = False
        self.unavailable = False

    async def inbound(self, body):
        assert accepts_schema("InboundMessage", body)
        if self.unavailable:
            raise ChannelError("offline")
        key = body["channel_id"], body["source_event_id"]
        duplicate = key in self.inputs
        assert self.inputs.setdefault(key, body) == body
        return {"event_id": str(list(self.inputs).index(key)), "duplicate": duplicate}

    async def claim(self, channel_id, limit):
        self.claims.append(channel_id)
        return [row for row in self.queue if row["channel_id"] == channel_id][:limit]

    async def begin(self, delivery_id, lease_id):
        pair = delivery_id, lease_id
        if self.deny_begin or pair in self.begins:
            raise CoreRejectedError(409)
        self.begins.append(pair)
        return {
            "delivery_id": delivery_id,
            "dispatch_by_at": utc_text(NOW + timedelta(seconds=3)),
            "status": "in_flight",
        }

    async def receipt(self, delivery_id, body):
        assert accepts_schema("DeliveryReceipt", body)
        if self.unavailable:
            raise ChannelError("offline")
        key = delivery_id, body["receipt_id"]
        assert self.receipts.setdefault(key, body) == body
        return {}


class FakeOneBot:
    def __init__(self):
        self.calls = []

    async def request(self, action, params, echo):
        self.calls.append((action, params, echo))
        if action == "get_login_info":
            return {"status": "ok", "retcode": 0, "data": {"user_id": 11}}
        return {"status": "ok", "retcode": 0, "data": {"message_id": 77}, "echo": echo}


class FakeHttp:
    def __init__(self, *responses):
        self.calls = []
        self.responses = list(responses)

    async def post(self, url, payload, headers):
        self.calls.append((url, payload, headers))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def qq_event(*, private=False, message_id=8):
    return {
        "self_id": 11,
        "time": int(NOW.timestamp()),
        "post_type": "message",
        "message_type": "private" if private else "group",
        "sub_type": "friend" if private else "normal",
        "message_id": message_id,
        "user_id": 255,
        "group_id": 288,
        "message": [{"type": "text", "data": {"text": "你好"}}],
    }


def telegram_event(update_id=54, *, private=False, topic=5, edited=False):
    message = {
        "chat": {"id": 255 if private else -288, "type": "private" if private else "supergroup"},
        "from": {"id": 255},
        "text": "你好",
        "message_id": 8,
        "date": int(NOW.timestamp()),
    }
    if not private:
        message["message_thread_id"] = topic
    if edited:
        message["edit_date"] = int(NOW.timestamp()) + 200
    return {"update_id": update_id, "edited_message" if edited else "message": message}


def task(delivery_id, account, route, reply_to=None):
    row = {
        "delivery_id": delivery_id,
        "channel_id": account.channel_id,
        "conversation_id": route,
        "lease_id": "lease",
        "lease_until": utc_text(NOW + timedelta(seconds=30)),
        "expires_at": utc_text(NOW + timedelta(minutes=3)),
        "idempotency_key": "task-key",
        "content": {"text": "测试应答", "media_refs": []},
    }
    if reply_to is not None:
        row["reply_to_platform_message_id"] = reply_to
    return row


def test_dual_ingress_deduplicates_per_account_and_rejects_unbound_events(tmp_path):
    core = FakeCore()
    journal = SqliteReceiptJournal(tmp_path / "journal.sqlite")
    qq = ChannelConnector(OneBotAdapter(QQ, FakeOneBot()), core, journal, enabled=True)
    tg = ChannelConnector(TelegramAdapter(TG, "22:synthetic"), core, journal, enabled=True)

    async def exercise():
        first = await qq.ingest(qq_event())
        second = await qq.ingest(qq_event())
        assert second == {"event_id": first["event_id"], "duplicate": True}
        tel = await tg.ingest(telegram_event())
        assert tel["event_id"] != first["event_id"]
        assert await tg.ingest(telegram_event(55, topic=9)) is None
        assert await qq.ingest({**qq_event(), "self_id": 999}) is None
        assert await qq.ingest({**qq_event(), "post_type": "message_sent", "user_id": 11}) is None
        await tg.ingest(telegram_event(56, edited=True))
        await qq.ingest(
            {
                "time": int(NOW.timestamp()),
                "self_id": 11,
                "post_type": "notice",
                "notice_type": "group_recall",
                "message_id": 8,
                "user_id": 255,
                "group_id": 288,
            }
        )
        assert [message["kind"] for message in core.inputs.values()] == [
            "created",
            "created",
            "edited",
            "deleted",
        ]
        assert len({message["conversation_id"] for message in core.inputs.values()}) == 2

    asyncio.run(exercise())


def test_delivery_needs_established_private_scope_and_fresh_core_permit(tmp_path):
    core, wire = FakeCore(), FakeOneBot()
    path = tmp_path / "journal.sqlite"
    journal = SqliteReceiptJournal(path)
    connector = ChannelConnector(
        OneBotAdapter(QQ, wire),
        core,
        journal,
        clock=lambda: NOW,
        enabled=True,
    )
    closed = task("private", QQ, "sim-private")
    wrong_scope = task("wrong_scope", QQ, "sim-group", reply_to="8")
    matching = task("matching", QQ, "sim-private", reply_to="8")

    async def exercise():
        await connector.dispatch_task(closed)
        assert not core.begins and not wire.calls
        await connector.ingest(qq_event(private=True))
        await connector.dispatch_task(wrong_scope)
        core.deny_begin = True
        await connector.dispatch_task(matching)
        core.deny_begin = False
        assert not wire.calls and not core.begins
        await connector.dispatch_task(matching)
        await connector.dispatch_task(matching)
        assert len(wire.calls) == len(core.begins) == 1
        assert wire.calls[0][:2] == (
            "send_private_msg",
            {
                "user_id": 255,
                "message": [
                    {"type": "reply", "data": {"id": "8"}},
                    {"type": "text", "data": {"text": "测试应答"}},
                ],
            },
        )
        assert journal.pending(QQ.channel_id)[0].body["status"] == "submitted"
        core.unavailable = True
        with pytest.raises(ChannelError):
            await connector.flush()
        core.unavailable = False
        recovered = ChannelConnector(OneBotAdapter(QQ, wire), core, SqliteReceiptJournal(path))
        await recovered.deliver_once()  # disabled still publishes prior receipts
        assert len(core.receipts) == 1
        assert not core.claims
        assert not journal.pending(QQ.channel_id)

    asyncio.run(exercise())


def test_telegram_specific_rate_limit_and_timeout_do_not_stop_onebot(tmp_path):
    core, wire = FakeCore(), FakeOneBot()
    journal = SqliteReceiptJournal(tmp_path / "journal.sqlite")
    telegram_transport = FakeHttp(
        JsonReply(429, {"ok": False, "error_code": 429, "parameters": {"retry_after": 60}}),
        TimeoutError(),
    )
    telegram = ChannelConnector(
        TelegramAdapter(TG, "22:synthetic", telegram_transport),
        core,
        journal,
        clock=lambda: NOW,
        enabled=True,
    )
    onebot = ChannelConnector(
        OneBotAdapter(QQ, wire),
        core,
        journal,
        clock=lambda: NOW,
        enabled=True,
    )
    core.queue = [
        task("rate", TG, "sim-telegram-group"),
        task("after", TG, "sim-telegram-group"),
        task("independent", QQ, "sim-group"),
    ]

    async def exercise():
        await telegram.deliver_once(limit=2)
        assert telegram.resume_after == NOW + timedelta(seconds=60)
        assert len(telegram_transport.calls) == 1
        assert telegram_transport.calls[0][1]["message_thread_id"] == 5
        assert "sendMessage" in telegram_transport.calls[0][0]
        await onebot.deliver_once()
        assert wire.calls[0][0] == "send_group_msg"
        assert {row["status"] for row in core.receipts.values()} == {"submitted", "failed"}
        telegram.resume_after = None  # advance the scripted provider's local cooldown
        await telegram.dispatch_task(core.queue[1])
        await telegram.flush()
        assert (
            next(body for (delivery, _), body in core.receipts.items() if delivery == "after")[
                "status"
            ]
            == "unknown"
        )

    asyncio.run(exercise())


def test_provider_routes_authenticate_before_ingress_and_ack_after_core(tmp_path):
    core = FakeCore()
    journal = SqliteReceiptJournal(tmp_path / "journal.sqlite")
    qq = ChannelConnector(OneBotAdapter(QQ, FakeOneBot()), core, journal, enabled=True)
    tg = ChannelConnector(TelegramAdapter(TG, "22:synthetic"), core, journal, enabled=True)
    app = FastAPI()
    app.include_router(
        channel_router(
            onebot=(OneBotIngress(qq, post_secret=b"qq"),), telegram=(TelegramIngress(tg, "tg"),)
        )
    )
    onebot_path = f"/channels/onebot/{QQ.channel_id}/events"
    telegram_path = f"/channels/telegram/{TG.channel_id}/webhook"
    with TestClient(app) as client:
        raw = json.dumps(qq_event(), ensure_ascii=False).encode()
        assert client.post(onebot_path, content=raw).status_code == 401
        assert client.post(telegram_path, json=telegram_event()).status_code == 401
        assert not core.inputs
        signature = "sha1=" + hmac.digest(b"qq", raw, "sha1").hex()
        assert (
            client.post(onebot_path, content=raw, headers={"X-Signature": signature}).status_code
            == 204
        )
        tg_headers = {"X-Telegram-Bot-Api-Secret-Token": "tg"}
        core.unavailable = True
        assert (
            client.post(telegram_path, json=telegram_event(), headers=tg_headers).status_code == 503
        )
        core.unavailable = False
        assert (
            client.post(telegram_path, json=telegram_event(), headers=tg_headers).status_code == 204
        )
        assert len(core.inputs) == 2
        qq.enabled = False
        assert (
            client.post(onebot_path, content=raw, headers={"X-Signature": signature}).status_code
            == 404
        )
        assert (
            client.post(telegram_path, json=telegram_event(55), headers=tg_headers).status_code
            == 204
        )


def test_reverse_websocket_binds_api_result_to_echo_and_account(tmp_path):
    core = FakeCore()
    reverse = OneBotReverseTransport()
    connector = ChannelConnector(
        OneBotAdapter(QQ, reverse),
        core,
        SqliteReceiptJournal(tmp_path / "journal.sqlite"),
        clock=lambda: NOW,
        enabled=True,
    )
    app = FastAPI()
    app.include_router(channel_router(onebot=(OneBotIngress(connector, access_token="key"),)))
    path = f"/channels/onebot/{QQ.channel_id}/reverse"
    headers = {"X-Self-ID": "11", "X-Client-Role": "Universal", "Authorization": "Bearer key"}
    with TestClient(app) as client:
        with (
            pytest.raises(WebSocketDisconnect),
            client.websocket_connect(path, headers={**headers, "X-Self-ID": "99"}),
        ):
            ...
        with client.websocket_connect(path, headers=headers) as socket:
            future = client.portal.start_task_soon(reverse.request, "get_login_info", {}, "probe")
            assert socket.receive_json() == {
                "action": "get_login_info",
                "params": {},
                "echo": "probe",
            }
            socket.send_json({"status": "ok", "retcode": 0, "echo": "unknown"})
            socket.send_json({"status": "ok", "retcode": 0, "echo": "probe"})
            assert future.result(timeout=2)["echo"] == "probe"


def test_telegram_poll_offset_is_persisted_only_after_each_accepted_update(tmp_path):
    first, second = telegram_event(100), telegram_event(101)
    path = tmp_path / "connections.sqlite"
    offsets = SqliteOffsetStore(path)

    class FailOnceCore(FakeCore):
        async def inbound(self, body):
            if body["source_event_id"] == "telegram:101" and self.unavailable:
                raise ChannelError("offline")
            self.unavailable, original = False, self.unavailable
            try:
                return await super().inbound(body)
            finally:
                self.unavailable = original

    core = FailOnceCore()
    core.unavailable = True
    wire = FakeHttp(
        JsonReply(200, {"ok": True, "result": [second, first]}),
        JsonReply(200, {"ok": True, "result": [second]}),
    )
    telegram = ChannelConnector(
        TelegramAdapter(TG, "22:synthetic", wire, ingress_mode="polling"),
        core,
        SqliteReceiptJournal(path),
        enabled=True,
    )

    async def exercise():
        with pytest.raises(ChannelError):
            await telegram.poll_telegram(offsets)
        assert offsets.load(TG.channel_id) == 101
        core.unavailable = False
        await telegram.poll_telegram(SqliteOffsetStore(path))
        assert offsets.load(TG.channel_id) == 102
        assert wire.calls[-1][1]["offset"] == 101
        assert len(core.inputs) == 2

    asyncio.run(exercise())


def test_core_gateway_preserves_auth_and_path_for_receipts():
    wire = FakeHttp(
        JsonReply(200, {"delivery_id": "abc", "status": "submitted", "duplicate": False})
    )
    core = CoreApiGateway("http://127.0.0.1:8080", "one/role", "local-token", wire)
    asyncio.run(core.receipt("abc", {}))
    url, _, headers = wire.calls[0]
    assert url.endswith("/v1/characters/one%2Frole/deliveries/abc/receipts")
    assert headers == {"Authorization": "Bearer local-token"}


def test_telegram_polling_checks_webhook_conflicts_and_renewed_offsets(tmp_path):
    from datetime import UTC, datetime, timedelta

    at = datetime(2026, 12, 4, tzinfo=UTC)
    store = SqliteOffsetStore(tmp_path / "tg.sqlite")
    store.save(TG.channel_id, 900, at)
    assert store.load(TG.channel_id, at + timedelta(days=5)) == 900
    assert store.load(TG.channel_id, at + timedelta(days=7)) == 0
    store.save(TG.channel_id, 13, at + timedelta(days=7))
    assert (
        SqliteOffsetStore(tmp_path / "tg.sqlite").load(TG.channel_id, at + timedelta(days=7)) == 13
    )

    async def verify():
        wire = FakeHttp(
            JsonReply(200, {"ok": True, "result": {"url": "https://existing.invalid/telegram"}}),
            JsonReply(409, {"ok": False, "error_code": 409}),
        )
        telegram = TelegramAdapter(TG, "22:synthetic", wire, ingress_mode="polling")
        with pytest.raises(ChannelError, match="telegram_webhook_already_registered"):
            await telegram.verify_ingress()
        assert [call[0].rsplit("/", 1)[1] for call in wire.calls] == ["getWebhookInfo"]
        with pytest.raises(ChannelError, match="telegram_polling_conflict"):
            await telegram.poll(13)

    asyncio.run(verify())


def test_standalone_service_sample_is_disabled_and_requires_no_credentials():
    from pathlib import Path

    from digital_life.entrypoints.channel import create_channel_service

    example = Path(__file__).resolve().parents[2] / "config" / "channel.example.toml"
    with TestClient(create_channel_service(example)) as client:
        assert (
            client.post("/channels/telegram/sim-telegram-account/webhook", json={}).status_code
            == 404
        )


def test_durable_private_establishment_and_quote_tombstones(tmp_path):
    from digital_life.adapters.channels.history import SqliteConversationHistory

    path = tmp_path / "state.sqlite"
    history = SqliteConversationHistory(path)
    core, wire = FakeCore(), FakeOneBot()
    journal = SqliteReceiptJournal(path)
    first = ChannelConnector(OneBotAdapter(QQ, wire), core, journal, history=history, enabled=True)
    event = qq_event(private=True)
    matching = task("matching", QQ, "sim-private", reply_to="8")

    async def exercise():
        await first.ingest(event)
        restarted = ChannelConnector(
            OneBotAdapter(QQ, wire),
            core,
            journal,
            history=SqliteConversationHistory(path),
            clock=lambda: NOW,
            enabled=True,
        )
        await restarted.dispatch_task(matching)
        assert len(wire.calls) == 1
        await restarted.ingest(
            {
                "time": int(NOW.timestamp()),
                "self_id": 11,
                "post_type": "notice",
                "notice_type": "friend_recall",
                "message_id": 8,
                "user_id": 255,
            }
        )
        await restarted.ingest(event)
        await restarted.dispatch_task({**matching, "delivery_id": "deleted-reply"})
        assert len(wire.calls) == 1

    asyncio.run(exercise())
