"""真实 HTTP、PostgreSQL 和角色租约中的合成主动聊天回放。"""

import asyncio
import json
from dataclasses import asdict, replace
from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest
from conftest import START, fixture_header, start_http
from sqlalchemy import text

from digital_life.adapters.channels.connector import ChannelConnector, SqliteReceiptJournal
from digital_life.adapters.channels.models import Account, Conversation
from digital_life.adapters.channels.onebot import OneBotAdapter
from digital_life.adapters.channels.ports import CoreApiGateway
from digital_life.adapters.storage.personas import write_persona
from digital_life.adapters.storage.repository import utc_text
from digital_life.cognition.policy import Affect
from digital_life.cognition.runtime import maintain_memory
from digital_life.config import FIXTURE_CHANNEL, FIXTURE_CHARACTER
from digital_life.contracts import accepts_schema
from digital_life.runtime.life import advance_life
from digital_life.runtime.store import RuntimeTransaction
from digital_life.runtime.worker import RuntimeWorker
from digital_life.world.room import Room

ROOT = f"/v1/characters/{FIXTURE_CHARACTER}"
AGENDA = ROOT + "/social-agenda"
DELIVERIES = ROOT + "/deliveries"
CHAT = ROOT + "/chat-settings"
OWNER, READER, CONNECTOR = (fixture_header(i) for i in range(3))
GROUP = "group:3100"
PRIVATE = "private:6500"


class Scenario:
    def __init__(self, engine, client, clock):
        self.engine, self.client, self.clock = engine, client, clock
        self.worker = None
        self.lease = None

    def at(self, when):
        self.clock[0] = when

    def configuration(self, *, proactive, mode="all"):
        revision = self.client.get(CHAT, headers=OWNER).json()["accounts"][0]["revision"]
        response = self.client.put(
            f"{CHAT}/accounts/{FIXTURE_CHANNEL}/access",
            headers=OWNER,
            json={"mode": mode, "allow_proactive": proactive, "if_revision": revision},
        )
        assert response.status_code == 200, response.text

    def inbound(self, key, body, *, conversation=GROUP):
        message = {
            "channel_id": FIXTURE_CHANNEL,
            "conversation_id": conversation,
            "kind": "created",
            "source_event_id": key,
            "platform_message_id": key,
            "sender_id": "fixture-friend",
            "occurred_at": utc_text(self.clock[0]),
            "content": {"text": body, "media_refs": []},
        }
        response = self.client.post(ROOT + "/messages/inbound", headers=CONNECTOR, json=message)
        assert response.status_code == 202, response.text
        return response.json()

    def learn(self):
        with self.engine.begin() as connection:
            maintain_memory(connection, FIXTURE_CHARACTER, self.clock[0])

    def items(self, *, kind=None):
        response = self.client.get(AGENDA, headers=OWNER)
        assert response.status_code == 200, response.text
        result = response.json()
        assert accepts_schema("SocialAgendaPage", result), result
        return [item for item in result["items"] if kind is None or item["kind"] == kind]

    def make_room_idle(self):
        with self.engine.begin() as connection:
            tx = RuntimeTransaction(connection, FIXTURE_CHARACTER, self.clock[0])
            local = self.clock[0].astimezone(ZoneInfo(tx.state["world_timezone"]))
            room = Room.load(tx)
            day = local.date().isoformat()
            # 在末端回放中隔离吃饭与写稿的竞争，制作过程依然使用房间事件。
            room.project["checkpoints"] = [{"day": day} for _ in range(3)]
            room.objects["meal_day"] = room.objects["clean_day"] = day
            room.body["hunger"] = 10
            room.body["bathroom_need"] = 10
            room.save()

    def mood(self, affect=Affect(boredom=0.82, social_energy=0.83)):
        with self.engine.begin() as connection:
            connection.execute(
                text("""
                UPDATE cognition_state SET state=CAST(:state AS jsonb),updated_at=:before
                WHERE character_id=:character
            """),
                {
                    "character": FIXTURE_CHARACTER,
                    "state": json.dumps(asdict(affect)),
                    "before": self.clock[0] - timedelta(minutes=16),
                },
            )

    def wake(self):
        self.worker = RuntimeWorker(
            self.engine, FIXTURE_CHARACTER, lease_time=timedelta(hours=36), advance=advance_life
        )
        self.lease = self.worker.acquire(self.clock[0])
        assert self.lease
        self.make_room_idle()
        command = self.client.post(
            ROOT + "/commands",
            headers={**OWNER, "Idempotency-Key": "social-wake-" + utc_text(self.clock[0])},
            json={"type": "wake", "args": {}},
        )
        assert command.status_code == 202, command.text
        self.tick()
        assert (
            self.client.get(command.json()["status_url"], headers=OWNER).json()["status"]
            == "succeeded"
        )

    def tick(self):
        assert self.worker.tick(self.lease, self.clock[0])

    def claim(self):
        result = self.client.post(
            DELIVERIES + "/claim",
            headers=CONNECTOR,
            json={"channel_id": FIXTURE_CHANNEL, "limit": 10},
        )
        assert result.status_code == 200, result.text
        return result.json()["deliveries"]

    def begin(self, item):
        return self.client.post(
            DELIVERIES + "/" + item["delivery_id"] + "/begin",
            headers=CONNECTOR,
            json={"lease_id": item["lease_id"]},
        )

    def receipt(self, item, status):
        platform = {"platform_message_id": "6999"} if status == "delivered" else {}
        result = self.client.post(
            DELIVERIES + "/" + item["delivery_id"] + "/receipts",
            headers=CONNECTOR,
            json={
                "lease_id": item["lease_id"],
                "receipt_id": "social-receipt-" + item["delivery_id"],
                "status": status,
                "occurred_at": utc_text(self.clock[0]),
                **platform,
            },
        )
        assert result.status_code == 200, result.text
        return result.json()

    def control(self, item, action, until=None):
        body = {"action": action, "if_revision": item["revision"]}
        if until:
            body["until"] = utc_text(until)
        return self.client.post(
            AGENDA + "/" + item["agenda_id"] + "/control", headers=OWNER, json=body
        )

    def finish_activity(self, kind):
        with self.engine.begin() as connection:
            tx = RuntimeTransaction(connection, FIXTURE_CHARACTER, self.clock[0])
            room = Room.load(tx)
            for current in room.activities("primary"):
                room.pause(current)
            assert room.start(kind, "social-proof-" + kind)
            row = room.activities("primary")[0]
            assert row["kind"] == kind
            due_at = row["due_at"]
            room.save()
        self.at(due_at)


@pytest.fixture
def scenario(database):
    _, engine, _, baseline = database
    with engine.begin() as connection:
        connection.execute(
            text("""
            UPDATE actor_grants SET capabilities=ARRAY['channel.inbound','channel.outbound']
            WHERE subject_id='fixture-channel'
        """)
        )
    clock = [START]
    config = replace(baseline, runtime_enabled=True, life_enabled=True, integrations_enabled=True)
    with start_http(config, clock=lambda: clock[0], launch_worker=lambda _: None) as client:
        registered = client.post(
            CHAT + "/directory/sync",
            headers=CONNECTOR,
            json={
                "channel_id": FIXTURE_CHANNEL,
                "account_id": "900",
                "platform": "onebot",
                "entries": [
                    {"kind": "group", "platform_chat_id": "3100"},
                    {"kind": "private", "platform_chat_id": "6500"},
                ],
            },
        )
        assert registered.status_code == 200, registered.text
        fixture = Scenario(engine, client, clock)
        fixture.configuration(proactive=True)
        yield fixture


def make_agreement(scenario):
    scenario.inbound("project", "阅读表第二版，下一步核对目录")
    scenario.at(START + timedelta(seconds=1))
    note = scenario.inbound("resume-tomorrow", "这件明天再说")
    scenario.learn()
    return note


@pytest.mark.parametrize("proactive", [True, False])
def test_chat_persona_competes_with_room_actions(scenario, proactive):
    second_private = "private:6501"
    registered = scenario.client.post(
        CHAT + "/directory/sync",
        headers=CONNECTOR,
        json={
            "channel_id": FIXTURE_CHANNEL,
            "account_id": "900",
            "platform": "onebot",
            "entries": [
                {"kind": "group", "platform_chat_id": "3100"},
                {"kind": "private", "platform_chat_id": "6500"},
                {"kind": "private", "platform_chat_id": "6501"},
            ],
        },
    )
    assert registered.status_code == 200, registered.text
    scenario.inbound("first-private", "上次聊的书我买到了。", conversation=PRIVATE)
    scenario.inbound("first-group", "最近有人读推理小说吗？")
    scenario.at(START + timedelta(days=1))
    scenario.inbound("second-private", "我刚看完第一章。", conversation=PRIVATE)
    scenario.inbound("another-contact", "想一起做点手工吗？", conversation=second_private)
    scenario.at(START + timedelta(days=2, hours=1))
    scenario.configuration(proactive=proactive)
    with scenario.engine.begin() as connection:
        tx = RuntimeTransaction(connection, FIXTURE_CHARACTER, scenario.clock[0])
        tx.sleep("awake")
        write_persona(
            connection,
            FIXTURE_CHARACTER,
            "social-persona",
            {"name": "Makotsu", "interests": "喜欢聊天，也喜欢读书"},
            tx.now,
            portrait=None,
            replace_portrait=False,
        )
        connection.execute(
            text("""
                INSERT INTO cognition_state(character_id,state,updated_at)
                VALUES (:character,CAST(:state AS jsonb),:now)
            """),
            {
                "character": FIXTURE_CHARACTER,
                "state": json.dumps(asdict(Affect(boredom=0.80, social_energy=0.88))),
                "now": tx.now,
            },
        )
    with scenario.engine.begin() as connection:
        tx = RuntimeTransaction(connection, FIXTURE_CHARACTER, scenario.clock[0])
        advance_life(tx, strategy="desire")
        decisions = connection.execute(
            text("""
            SELECT kind,reason FROM cognition_decisions WHERE policy_version='desire-life-v1'
        """)
        ).all()
        routes = connection.execute(text("SELECT conversation_id,content FROM deliveries")).all()
        assert len(decisions) == 1
        if proactive:
            assert decisions[0].kind == "social"
            assert [item.conversation_id for item in routes] == [PRIVATE]
            assert "推理小说" not in routes[0].content["text"]
            assert (tx.state.get("activity") or {}).get("status") != "running"
        else:
            assert decisions[0].reason == "no_suitable_contact"
            assert not routes and tx.state["activity"]["status"] == "running"
    if proactive:
        with scenario.engine.begin() as connection:
            write_persona(
                connection,
                FIXTURE_CHARACTER,
                "social-persona",
                {"name": "Makotsu", "boundaries": "禁止主动找人聊天"},
                scenario.clock[0],
                portrait=None,
                replace_portrait=False,
            )
        assert scenario.claim() == []


def start_due_agreement(scenario, when=START + timedelta(days=1)):
    note = make_agreement(scenario)
    scenario.at(START + timedelta(hours=4))
    scenario.wake()
    scenario.at(when)
    scenario.make_room_idle()
    scenario.mood()
    scenario.tick()
    return note


def test_w5_agreement_survives_night_and_restart_and_sends_only_once(scenario, tmp_path):
    make_agreement(scenario)
    scenario.at(START + timedelta(hours=4))
    scenario.wake()
    (waiting,) = scenario.items(kind="agreement")
    assert waiting["status"] == "waiting" and not scenario.claim()
    assert scenario.client.get(AGENDA, headers=READER).status_code == 403
    scenario.at(START + timedelta(hours=15))
    scenario.tick()
    assert not scenario.claim()
    scenario.worker.release(scenario.lease, scenario.clock[0])

    scenario.at(START + timedelta(days=1, minutes=1))
    scenario.mood()
    scenario.wake()

    # 模拟平台真正通过群聊连接器领取、开始和回传受理，7 天内的老会话足以作为依据。
    class Wire:
        def __init__(self):
            self.calls = []

        async def request(self, action, params, echo):
            self.calls.append((action, params))
            return {"retcode": 0, "status": "ok", "data": {"message_id": 999}, "echo": echo}

    wire = Wire()
    account = Account(
        FIXTURE_CHARACTER,
        FIXTURE_CHANNEL,
        "onebot",
        "900",
        (Conversation(GROUP, "group", "3100", allow_outbound=True, allow_proactive=True),),
    )
    gateway = CoreApiGateway(str(scenario.client.base_url).rstrip("/"), FIXTURE_CHARACTER, "z" * 32)
    connector = ChannelConnector(
        OneBotAdapter(account, wire),
        gateway,
        SqliteReceiptJournal(tmp_path / "social-receipts.sqlite"),
        enabled=True,
        clock=lambda: scenario.clock[0],
    )
    asyncio.run(connector.deliver_once())
    assert len(wire.calls) == 1
    action, argument = wire.calls[0]
    assert action == "send_group_msg" and argument["group_id"] == 3100
    assert (
        argument["message"][0]["type"] == "text"
        and "核对目录" in argument["message"][0]["data"]["text"]
    )
    (reported,) = scenario.items(kind="agreement")
    assert (reported["agenda_id"], reported["delivery_status"]) == (
        waiting["agenda_id"],
        "submitted",
    )
    scenario.at(START + timedelta(days=1, hours=3))
    scenario.tick()
    asyncio.run(connector.deliver_once())
    assert len(wire.calls) == 1


def test_w5_can_defer_leased_reminder_and_cancel_before_second_dispatch(scenario):
    start_due_agreement(scenario)
    (leased,) = scenario.claim()
    (queued,) = scenario.items(kind="agreement")
    postponed = scenario.clock[0] + timedelta(hours=1)
    response = scenario.control(queued, "defer", postponed)
    assert response.status_code == 200, response.text
    assert scenario.begin(leased).status_code == 409
    assert scenario.control(queued, "cancel").status_code == 409
    (pending,) = scenario.items(kind="agreement")
    assert (pending["status"], pending["reason"]) == ("deferred", "owner_deferred")
    scenario.at(postponed - timedelta(minutes=1))
    scenario.mood()
    scenario.tick()
    for other in scenario.items(kind="activity"):
        if other["status"] == "queued" and other["delivery_status"] == "queued":
            assert scenario.control(other, "cancel").status_code == 200
    assert not scenario.claim()
    scenario.at(postponed + timedelta(minutes=15))
    scenario.mood()
    scenario.tick()
    (second,) = scenario.claim()
    assert second["delivery_id"] != leased["delivery_id"]
    (queued_again,) = scenario.items(kind="agreement")
    assert scenario.control(queued_again, "cancel").status_code == 200
    assert scenario.begin(second).status_code == 409
    assert scenario.items(kind="agreement")[0]["status"] == "cancelled"


@pytest.mark.parametrize("change", ["withdraw", "new_message", "permission"])
def test_w5_changed_source_or_new_message_fences_old_dispatch_permission(scenario, change):
    source = start_due_agreement(scenario)
    (leased,) = scenario.claim()
    if change == "withdraw":
        result = scenario.client.delete(
            ROOT + "/memory/sources/" + source["event_id"], headers=OWNER
        )
        assert result.status_code == 200, result.text
    elif change == "new_message":
        # 同一时间戳的新事件仍靠序号围栏识别。
        scenario.inbound("incoming-before-send", "先别继续，明天再说")
    else:
        scenario.configuration(proactive=False)
        scenario.configuration(proactive=True)
    code = "lease_conflict" if change == "permission" else "delivery_source_invalid"
    assert scenario.begin(leased).json()["code"] == code
    scenario.at(scenario.clock[0] + timedelta(minutes=3))
    assert not scenario.claim()


def test_w5_quiet_hours_revoke_a_claim_made_just_before_23(scenario):
    quiet = START + timedelta(days=1, hours=14)
    start_due_agreement(scenario, quiet - timedelta(seconds=15))
    (leased,) = scenario.claim()
    scenario.at(quiet + timedelta(seconds=1))
    result = scenario.begin(leased)
    assert result.status_code == 409 and result.json()["code"] == "delivery_source_invalid"
    (agenda,) = scenario.items(kind="agreement")
    assert agenda["delivery_status"] == "revoked"


def test_w5_completed_activity_and_relationship_have_separate_targets(scenario):
    # 群聊最近有往来，私聊同一联系人有多日往来。群聊的一条消息不算熟人关系。
    scenario.inbound("contact-1", "今天工作怎么样", conversation=PRIVATE)
    scenario.at(START + timedelta(days=1))
    scenario.inbound("contact-2", "来看看今天的进度", conversation=PRIVATE)
    scenario.at(START + timedelta(days=1, hours=1))
    scenario.inbound("group-contact", "今天群聊的合成交流")
    scenario.at(START + timedelta(days=1, hours=6))
    scenario.wake()
    scenario.at(scenario.clock[0] + timedelta(minutes=30))
    scenario.mood(Affect(boredom=0.38, social_energy=0.86))
    scenario.finish_activity("clean")
    scenario.tick()
    (share,) = scenario.claim()
    assert share["conversation_id"] == GROUP and "收拾" in share["content"]["text"]
    assert scenario.begin(share).status_code == 200
    assert scenario.receipt(share, "delivered")["status"] == "delivered"
    assert scenario.items(kind="activity")[0]["evidence_event_id"]

    scenario.at(scenario.clock[0] + timedelta(hours=1))
    scenario.mood()
    scenario.tick()
    assert not scenario.claim()
    (contact,) = scenario.items(kind="relationship")
    assert (contact["status"], contact["reason"], contact["conversation_id"]) == (
        "deferred",
        "cooldown",
        PRIVATE,
    )
    scenario.at(scenario.clock[0] + timedelta(hours=2))
    scenario.mood()
    scenario.tick()
    (opening,) = scenario.claim()
    assert opening["conversation_id"] == PRIVATE and "阵子没聊" in opening["content"]["text"]
    assert scenario.begin(opening).status_code == 200
    assert scenario.receipt(opening, "unknown")["status"] == "unknown"
    scenario.at(scenario.clock[0] + timedelta(minutes=31))
    scenario.mood()
    scenario.tick()
    assert not scenario.claim()
    assert scenario.items(kind="relationship")[0]["delivery_status"] == "unknown"
