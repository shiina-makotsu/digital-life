import asyncio
from dataclasses import replace
from datetime import timedelta
from threading import Event

from conftest import START, fixture_header, start_http
from sqlalchemy import text
from test_connection_settings import MODELS, add_model, create_provider

from digital_life.adapters.channels.connector import ChannelConnector, SqliteReceiptJournal
from digital_life.adapters.channels.models import Account, Conversation
from digital_life.adapters.channels.ports import CoreApiGateway, HttpJsonTransport, JsonReply
from digital_life.adapters.channels.telegram import TelegramAdapter
from digital_life.adapters.channels.typing import TypingPulse
from digital_life.adapters.models import providers
from digital_life.adapters.models.policy import LOCAL_ACK
from digital_life.adapters.storage.outbox import DRAFT_PURPOSE, Outbox
from digital_life.config import FIXTURE_CHARACTER, FIXTURE_OWNER, FIXTURE_TELEGRAM
from digital_life.entrypoints.seed import seed_fixture
from digital_life.memory.store import MemoryStore
from digital_life.memory.types import MemoryScope
from digital_life.runtime.store import RuntimeTransaction

OWNER = fixture_header(0)
TG = {"Authorization": "Bearer " + "t" * 32}
ROOT = f"/v1/characters/{FIXTURE_CHARACTER}"
CHAT = ROOT + "/chat-settings"
ACTIVITY = ROOT + "/deliveries/reply-activity"
TOPIC = "fixture-isolated-topic"


def test_queued_heartbeat_rechecks_generation_when_its_thread_is_released(monkeypatch):
    opening = Event()
    resume = Event()
    requests = []

    class Opener:
        def open(self, request, timeout):
            requests.append(request)
            raise AssertionError("the obsolete heartbeat must not submit to the network")

    def build(*_handlers):
        opening.set()
        assert resume.wait(3)
        return Opener()

    monkeypatch.setattr("digital_life.adapters.channels.ports.build_opener", build)

    async def exercise():
        old = TypingPulse("first", 5)
        next_pulse = TypingPulse("second", 5)
        post = asyncio.create_task(
            HttpJsonTransport().post_guarded("https://example.invalid/typing", {}, old.submit)
        )
        try:
            assert await asyncio.to_thread(opening.wait, 2)
            old.close()
            assert next_pulse.submit()
            assert not next_pulse.submit()
        finally:
            resume.set()
        assert await asyncio.wait_for(post, 2) is None and not requests

    asyncio.run(exercise())


def test_real_claim_has_topic_typing_closes_and_allows_a_new_generation(
    database, tmp_path, monkeypatch
):
    _, engine, _, baseline = database
    with engine.begin() as connection:
        seed_fixture(connection, integrations=True)
        connection.execute(
            text("""
            UPDATE characters SET runtime_status='running', runtime_owner='typing-fixture',
                runtime_lease_until=:deadline, sleep_phase='awake', sleep_since=NULL,
                sleep_cycle=NULL, sleep_cause=NULL
            """),
            {"deadline": START + timedelta(minutes=2)},
        )
    settings = replace(
        baseline,
        integrations_enabled=True,
        runtime_enabled=True,
        tokens=(*baseline.tokens, ("fixture-telegram", b"t" * 32)),
        model_day_cost=2000,
        model_rate_ceiling=1000,
    )
    generated = [Event(), Event(), Event()]
    release = [Event(), Event(), Event()]
    rounds = []
    claims = []

    class Gateway(CoreApiGateway):
        async def claim(self, channel_id, limit, *, claim_id=None):
            claims.append(claim_id)
            return await super().claim(channel_id, limit, claim_id=claim_id)

    def model(url, headers, payload=None):
        number = len(rounds)
        rounds.append(payload["messages"][-1]["content"])
        generated[number].set()
        assert release[number].wait(4)
        return {
            "choices": [{"message": {"content": "演练回复"}}],
            "usage": {"prompt_tokens": 15, "completion_tokens": 3},
        }

    monkeypatch.setattr(providers, "request_json", model)
    monkeypatch.setattr("digital_life.adapters.channels.connector.TYPING_FIRST_CHECK_SECONDS", 0.05)
    monkeypatch.setattr("digital_life.adapters.channels.connector.TYPING_SEARCH_SECONDS", 0.05)
    monkeypatch.setattr("digital_life.adapters.channels.connector.TYPING_HEARTBEAT_SECONDS", 0.10)

    with start_http(settings, launch_worker=lambda _: None) as client:
        directory = {
            "channel_id": FIXTURE_TELEGRAM,
            "platform": "telegram",
            "account_id": "22",
            "entries": [
                {
                    "conversation_id": TOPIC,
                    "platform_chat_id": "-288",
                    "topic_id": "5",
                    "kind": "group",
                }
            ],
        }
        assert client.post(CHAT + "/directory/sync", headers=TG, json=directory).is_success
        assert client.put(
            f"{CHAT}/accounts/{FIXTURE_TELEGRAM}/access",
            headers=OWNER,
            json={"if_revision": 1, "mode": "selected", "selected": [TOPIC]},
        ).is_success
        provider = create_provider(client)["provider_id"]
        add_model(client, provider, "typing-fixture")
        assert client.put(
            MODELS + "/bindings",
            headers=OWNER,
            json={"bindings": {"main": {"provider_id": provider, "model_id": "typing-fixture"}}},
        ).is_success

        sent = []
        pulsed = [Event(), Event(), Event()]

        class Platform:
            async def post(self, url, args, _headers):
                method = url.rsplit("/", 1)[-1]
                sent.append((method, args))
                if method == "sendChatAction":
                    assert args == {"chat_id": -288, "message_thread_id": 5, "action": "typing"}
                    pulsed[len(rounds) - 1].set()
                    # 模拟平台尚未返回的一次心跳。最终正文仍需提交，余下心跳应取消。
                    await asyncio.sleep(10)
                return JsonReply(
                    200,
                    {"ok": True, "result": {"message_id": 99 + len(rounds), "chat": {"id": -288}}},
                )

        connector = ChannelConnector(
            TelegramAdapter(
                Account(
                    FIXTURE_CHARACTER,
                    FIXTURE_TELEGRAM,
                    "telegram",
                    "22",
                    (Conversation(TOPIC, "group", "-288", "5", allow_outbound=True),),
                ),
                "22:synthetic-test-account",
                Platform(),
            ),
            Gateway(str(client.base_url), FIXTURE_CHARACTER, "t" * 32),
            SqliteReceiptJournal(tmp_path / "channel.db"),
            clock=lambda: START,
            enabled=True,
        )

        async def queue(number):
            event = {
                "update_id": number,
                "message": {
                    "message_id": number,
                    "date": int(START.timestamp()),
                    "message_thread_id": 5,
                    "chat": {"id": -288, "type": "supergroup", "is_forum": True},
                    "from": {"id": 52},
                    "text": f"演练来信 {number}",
                },
            }
            accepted = await connector.ingest(event)
            assert accepted and not accepted["duplicate"]
            scope = MemoryScope(FIXTURE_CHARACTER, FIXTURE_OWNER, FIXTURE_TELEGRAM, TOPIC)
            with engine.begin() as connection:
                tx = RuntimeTransaction(connection, FIXTURE_CHARACTER, START)
                binding = MemoryStore().bind(
                    connection,
                    scope,
                    (),
                    DRAFT_PURPOSE,
                    START,
                    cue_event_id=accepted["event_id"],
                )
                Outbox(engine).enqueue(
                    tx,
                    channel_id=FIXTURE_TELEGRAM,
                    conversation_id=TOPIC,
                    idempotency_key=f"typing:{number}",
                    content={"text": LOCAL_ACK, "media_refs": []},
                    expires_at=START + timedelta(minutes=1),
                    reply_to_platform_message_id=str(number),
                    memory_binding=binding,
                )
            return event

        async def play():
            first = await queue(1)
            delivered = asyncio.create_task(connector.deliver_once())
            assert await asyncio.to_thread(generated[0].wait, 3)
            assert await asyncio.to_thread(pulsed[0].wait, 3)

            def active(auth=TG, channel=FIXTURE_TELEGRAM, claim=None):
                return client.post(
                    ACTIVITY,
                    headers=auth,
                    json={"channel_id": channel, "claim_id": claim or claims[-1]},
                )

            result = await asyncio.to_thread(active)
            original = result.json()["rounds"][0]
            assert original["conversation_id"] == TOPIC
            assert original["reply_to_platform_message_id"] == "1"
            assert (await asyncio.to_thread(active, OWNER)).status_code in (403, 404)
            assert (await asyncio.to_thread(active, TG, "foreign-channel")).status_code == 404
            assert (await asyncio.to_thread(active, claim="a" * 32)).json() == {"rounds": []}
            assert (await connector.ingest(first))["duplicate"]
            assert (await asyncio.to_thread(active)).json()["rounds"][0] == original
            await queue(2)
            assert (await asyncio.to_thread(active)).json() == {"rounds": []}
            release[0].set()
            await asyncio.wait_for(delivered, 4)
            assert [method for method, _ in sent] == ["sendChatAction", "sendMessage"]

            delivered = asyncio.create_task(connector.deliver_once())
            assert await asyncio.to_thread(pulsed[1].wait, 3)
            next_round = (await asyncio.to_thread(active)).json()["rounds"][0]
            assert next_round["generation"] != original["generation"]
            release[1].set()
            await asyncio.wait_for(delivered, 4)
            assert (await asyncio.to_thread(active)).json() == {"rounds": []}
            assert not connector.typing_pulses
            assert [method for method, _ in sent] == [
                "sendChatAction",
                "sendMessage",
                "sendChatAction",
                "sendMessage",
            ]

            # 撤回授权时停止当前代次，即使模型请求已经在途，旧回复也不能递送。
            await queue(3)
            delivered = asyncio.create_task(connector.deliver_once())
            assert await asyncio.to_thread(pulsed[2].wait, 3)
            revoked = await asyncio.to_thread(
                client.put,
                f"{CHAT}/accounts/{FIXTURE_TELEGRAM}/access",
                headers=OWNER,
                json={"if_revision": 2, "mode": "closed"},
            )
            assert revoked.is_success
            assert (await asyncio.to_thread(active)).json() == {"rounds": []}
            release[2].set()
            await asyncio.wait_for(delivered, 4)
            assert not connector.typing_pulses
            assert len([method for method, _ in sent if method == "sendMessage"]) == 2

        try:
            asyncio.run(play())
        finally:
            for finish in release:
                finish.set()
