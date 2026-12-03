"""Drive both built-in adapters through the real HTTP API and PostgreSQL outbox."""

import asyncio
from dataclasses import replace
from datetime import timedelta

from conftest import START, fixture_header, start_http
from sqlalchemy import text

from digital_life.adapters.channels.connector import ChannelConnector, SqliteReceiptJournal
from digital_life.adapters.channels.models import Account, Conversation
from digital_life.adapters.channels.onebot import OneBotAdapter
from digital_life.adapters.channels.ports import CoreApiGateway, JsonReply
from digital_life.adapters.channels.telegram import TelegramAdapter
from digital_life.adapters.storage.outbox import Outbox
from digital_life.config import (
    FIXTURE_CHANNEL,
    FIXTURE_CHARACTER,
    FIXTURE_GROUP,
    FIXTURE_TELEGRAM,
    FIXTURE_TELEGRAM_GROUP,
)
from digital_life.entrypoints.seed import seed_fixture
from digital_life.runtime.store import RuntimeTransaction
from digital_life.runtime.worker import RuntimeWorker


def test_chat_adapters_through_real_core_isolate_delivery_outcomes(database, tmp_path):
    _, engine, _, previous = database
    telegram_token = "t" * 32
    settings = replace(
        previous,
        runtime_enabled=True,
        integrations_enabled=True,
        poll_seconds=0.03,
        tokens=(*previous.tokens, ("fixture-telegram", telegram_token.encode())),
    )
    with engine.begin() as connection:
        seed_fixture(connection, integrations=True)
        connection.execute(
            text("""
            UPDATE actor_grants SET capabilities = ARRAY['channel.inbound', 'channel.outbound']
            WHERE subject_id = 'fixture-channel'
        """)
        )
    worker = RuntimeWorker(engine, FIXTURE_CHARACTER, lease_time=timedelta(seconds=8))
    lease = worker.acquire(START)
    assert lease
    qq_route = Conversation(
        FIXTURE_GROUP, "group", "288", allow_outbound=True, allow_proactive=True
    )
    tg_route = Conversation(
        FIXTURE_TELEGRAM_GROUP, "group", "-288", "5", allow_outbound=True, allow_proactive=True
    )
    qq_account = Account(FIXTURE_CHARACTER, FIXTURE_CHANNEL, "onebot", "11", (qq_route,))
    tg_account = Account(FIXTURE_CHARACTER, FIXTURE_TELEGRAM, "telegram", "22", (tg_route,))

    class QQTransport:
        calls = 0

        async def request(self, action, params, echo):
            self.calls += 1
            assert action == "send_group_msg" and params["group_id"] == 288
            return {"status": "ok", "retcode": 0, "data": {"message_id": 88}, "echo": echo}

    class TGTransport:
        calls = 0

        async def post(self, url, payload, headers):
            self.calls += 1
            assert url.endswith("/sendMessage")
            assert payload["chat_id"] == -288 and payload["message_thread_id"] == 5
            return JsonReply(502, {})

    qq_wire, tg_wire = QQTransport(), TGTransport()
    prefix = f"/v1/characters/{FIXTURE_CHARACTER}"
    owner = fixture_header(0)
    with start_http(settings, launch_worker=lambda _: None) as client:
        wake = client.post(
            prefix + "/commands",
            headers={**owner, "Idempotency-Key": "bridge-wake"},
            json={"type": "wake", "args": {}},
        )
        assert wake.status_code == 202
        assert worker.tick(lease, START)
        with engine.begin() as connection:
            tx = RuntimeTransaction(connection, FIXTURE_CHARACTER, START)
            outbox = Outbox(engine)
            for account, route in ((qq_account, qq_route), (tg_account, tg_route)):
                outbox.enqueue(
                    tx,
                    channel_id=account.channel_id,
                    conversation_id=route.conversation_id,
                    idempotency_key=account.channel_id,
                    content={"text": "合成应答", "media_refs": []},
                    expires_at=START + timedelta(minutes=1),
                )

        core_base = str(client.base_url).rstrip("/")
        journal = SqliteReceiptJournal(tmp_path / "receipts.sqlite")
        qq = ChannelConnector(
            OneBotAdapter(qq_account, qq_wire),
            CoreApiGateway(core_base, FIXTURE_CHARACTER, previous.tokens[2][1].decode()),
            journal,
            clock=lambda: START,
            enabled=True,
        )
        tg = ChannelConnector(
            TelegramAdapter(tg_account, "22:synthetic", tg_wire),
            CoreApiGateway(core_base, FIXTURE_CHARACTER, telegram_token),
            journal,
            clock=lambda: START,
            enabled=True,
        )

        async def exercise():
            incoming = {
                "self_id": 11,
                "time": int(START.timestamp()),
                "post_type": "message",
                "message_type": "group",
                "sub_type": "normal",
                "message_id": 8,
                "user_id": 255,
                "group_id": 288,
                "message": [{"type": "text", "data": {"text": "合成消息"}}],
            }
            accepted = await qq.ingest(incoming)
            assert await qq.ingest(incoming) == {**accepted, "duplicate": True}
            updated = await tg.ingest(
                {
                    "update_id": 8,
                    "message": {
                        "message_id": 8,
                        "date": int(START.timestamp()),
                        "message_thread_id": 5,
                        "chat": {"id": -288, "type": "supergroup"},
                        "from": {"id": 255},
                        "text": "合成消息",
                    },
                }
            )
            assert accepted["event_id"] != updated["event_id"]
            await asyncio.gather(qq.deliver_once(), tg.deliver_once())
            await asyncio.gather(qq.deliver_once(), tg.deliver_once())

        asyncio.run(exercise())
        assert qq_wire.calls == tg_wire.calls == 1
        response = client.get(prefix + "/deliveries", headers=owner)
        assert response.status_code == 200
        deliveries = {row["channel_id"]: row for row in response.json()["deliveries"]}
        assert deliveries[FIXTURE_CHANNEL]["status"] == "submitted"
        assert deliveries[FIXTURE_TELEGRAM]["status"] == "unknown"
        assert deliveries[FIXTURE_TELEGRAM]["reconciliation_status"] == "pending"
