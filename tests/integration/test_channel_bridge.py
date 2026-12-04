"""用真实接入服务和运行器验收两条合成聊天渠道。"""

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
from digital_life.adapters.games.replay import replay_minigame
from digital_life.adapters.storage.outbox import Outbox
from digital_life.config import (
    FIXTURE_CHANNEL,
    FIXTURE_CHARACTER,
    FIXTURE_GROUP,
    FIXTURE_PRIVATE,
    FIXTURE_TELEGRAM,
    FIXTURE_TELEGRAM_GROUP,
)
from digital_life.entrypoints.seed import seed_fixture
from digital_life.runtime.life import advance_life
from digital_life.runtime.store import RuntimeTransaction
from digital_life.runtime.worker import RuntimeWorker
from digital_life.world.room import Room


def test_chat_adapters_through_real_core_isolate_delivery_outcomes(database, tmp_path):
    _, engine, _, previous = database
    telegram_token = "t" * 32
    clock = [START]
    settings = replace(
        previous,
        runtime_enabled=True,
        integrations_enabled=True,
        life_enabled=True,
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
    worker = RuntimeWorker(
        engine,
        FIXTURE_CHARACTER,
        lease_time=timedelta(seconds=8),
        advance=lambda tx: advance_life(tx, simulated_social=True),
    )
    lease = worker.acquire(START)
    assert lease
    qq_route = Conversation(
        FIXTURE_GROUP, "group", "288", allow_outbound=True, allow_proactive=True
    )
    qq_private = Conversation(
        FIXTURE_PRIVATE, "private", "256", allow_outbound=True, private_established=True
    )
    tg_route = Conversation(
        FIXTURE_TELEGRAM_GROUP, "group", "-288", "5", allow_outbound=True, allow_proactive=True
    )
    qq_account = Account(FIXTURE_CHARACTER, FIXTURE_CHANNEL, "onebot", "11", (qq_route, qq_private))
    tg_account = Account(FIXTURE_CHARACTER, FIXTURE_TELEGRAM, "telegram", "22", (tg_route,))

    class QQTransport:
        calls = 0

        async def request(self, action, params, echo):
            self.calls += 1
            assert params["message"][0] == {"type": "reply", "data": {"id": "8"}}
            if self.calls == 1:
                assert action == "send_group_msg" and params["group_id"] == 288
            else:
                assert action == "send_private_msg" and params["user_id"] == 256
            return {
                "status": "ok",
                "retcode": 0,
                "data": {"message_id": 87 + self.calls},
                "echo": echo,
            }

    class TGTransport:
        def __init__(self):
            self.calls = 0
            self.requested = asyncio.Event()
            self.release = asyncio.Event()

        async def post(self, url, payload, headers):
            self.calls += 1
            assert url.endswith("/sendMessage")
            assert payload["chat_id"] == -288 and payload["message_thread_id"] == 5
            assert payload["reply_parameters"] == {"message_id": 8}
            self.requested.set()
            await asyncio.wait_for(self.release.wait(), timeout=6)
            return JsonReply(502, {})

    qq_wire, tg_wire = QQTransport(), TGTransport()
    prefix = f"/v1/characters/{FIXTURE_CHARACTER}"
    owner = fixture_header(0)
    with start_http(settings, clock=lambda: clock[0], launch_worker=lambda _: None) as client:
        # 回放从空闲开始，确保发件由收到的合成消息触发。
        with engine.begin() as connection:
            room = Room.load(RuntimeTransaction(connection, FIXTURE_CHARACTER, START))
            room.project["checkpoints"] = [{"day": START.date().isoformat()} for _ in range(3)]
            room.save()
        wake = client.post(
            prefix + "/commands",
            headers={**owner, "Idempotency-Key": "bridge-wake"},
            json={"type": "wake", "args": {}},
        )
        assert wake.status_code == 202
        assert worker.tick(lease, START)

        core_base = str(client.base_url).rstrip("/")
        journal = SqliteReceiptJournal(tmp_path / "receipts.sqlite")
        qq = ChannelConnector(
            OneBotAdapter(qq_account, qq_wire),
            CoreApiGateway(core_base, FIXTURE_CHARACTER, previous.tokens[2][1].decode()),
            journal,
            clock=lambda: clock[0],
            enabled=True,
        )
        tg = ChannelConnector(
            TelegramAdapter(tg_account, "22:synthetic", tg_wire),
            CoreApiGateway(core_base, FIXTURE_CHARACTER, telegram_token),
            journal,
            clock=lambda: clock[0],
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
            assert worker.tick(lease, clock[0])
            update = {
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
            updated = await tg.ingest(update)
            assert accepted["event_id"] != updated["event_id"]
            assert worker.tick(lease, clock[0])
            delayed = asyncio.create_task(tg.deliver_once())
            try:
                await asyncio.wait_for(tg_wire.requested.wait(), timeout=5)
                # 平台调用尚未返回时，虚拟手部仍能独立执行并释放按键。
                game = await asyncio.to_thread(replay_minigame, 42, ticks=60)
                assert game.hand_executions > 0 and game.hand_model_calls == 0
                assert game.released_all_keys and 0 <= game.p50_latency_ms <= game.p95_latency_ms
                await qq.deliver_once()
                assert not delayed.done()
            finally:
                tg_wire.release.set()
                await delayed
            await asyncio.gather(qq.deliver_once(), tg.deliver_once())
            assert qq_wire.calls == tg_wire.calls == 1

            clock[0] += timedelta(seconds=1)
            with engine.begin() as connection:
                tx = RuntimeTransaction(connection, FIXTURE_CHARACTER, clock[0])
                Outbox.set_channel_enabled(tx, FIXTURE_TELEGRAM, False)
            blocked = {**update, "update_id": 9, "message": {**update["message"], "message_id": 9}}
            assert (await tg.ingest(blocked))["duplicate"] is False
            private = {**incoming, "message_type": "private", "sub_type": "friend", "user_id": 256}
            assert (await qq.ingest(private))["duplicate"] is False
            assert worker.tick(lease, clock[0])
            await asyncio.gather(qq.deliver_once(), tg.deliver_once())

        asyncio.run(exercise())
        assert (qq_wire.calls, tg_wire.calls) == (2, 1)
        response = client.get(prefix + "/deliveries", headers=owner)
        assert response.status_code == 200
        deliveries = {row["conversation_id"]: row for row in response.json()["deliveries"]}
        assert set(deliveries) == {FIXTURE_GROUP, FIXTURE_PRIVATE, FIXTURE_TELEGRAM_GROUP}
        assert deliveries[FIXTURE_GROUP]["status"] == "submitted"
        assert deliveries[FIXTURE_PRIVATE]["status"] == "submitted"
        assert deliveries[FIXTURE_TELEGRAM_GROUP]["status"] == "unknown"
        assert deliveries[FIXTURE_TELEGRAM_GROUP]["reconciliation_status"] == "pending"
