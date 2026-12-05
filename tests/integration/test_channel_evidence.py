from dataclasses import replace
from datetime import timedelta
from uuid import uuid4

from conftest import START, fixture_header, start_http
from sqlalchemy import text

from digital_life.adapters.storage.channel_evidence import CHANNEL_EVIDENCE_PREFIX
from digital_life.adapters.storage.repository import utc_text
from digital_life.cognition.social import advance_social
from digital_life.config import FIXTURE_CHANNEL, FIXTURE_CHARACTER, FIXTURE_TELEGRAM
from digital_life.contracts import accepts_schema
from digital_life.entrypoints.seed import seed_fixture
from digital_life.runtime.life import advance_life
from digital_life.runtime.store import RuntimeTransaction
from digital_life.world.room import Room

ROOT = f"/v1/characters/{FIXTURE_CHARACTER}"
CHAT = ROOT + "/chat-settings"
EVIDENCE = CHAT + "/diagnostics"
OWNER, READER, QQ = (fixture_header(index) for index in range(3))
TG = {"Authorization": "Bearer " + "t" * 32}


def test_connection_evidence_survives_restart_and_revalidates_delivery(database):
    _, engine, _, baseline = database
    settings = replace(
        baseline,
        integrations_enabled=True,
        runtime_enabled=True,
        tokens=(*baseline.tokens, ("fixture-telegram", b"t" * 32)),
    )
    now = START
    with engine.begin() as connection:
        seed_fixture(connection, integrations=True)
        connection.execute(
            text("""
            UPDATE actor_grants SET capabilities=ARRAY['channel.inbound','channel.outbound']
            WHERE subject_id='fixture-channel'
        """)
        )
        connection.execute(
            text("""
            UPDATE characters SET runtime_status='running', runtime_owner='channel-evidence-fixture',
                runtime_lease_until=:until, sleep_phase='awake', sleep_since=NULL,
                sleep_cycle=NULL, sleep_cause=NULL
        """),
            {"until": START + timedelta(hours=4)},
        )
        room = Room.load(RuntimeTransaction(connection, FIXTURE_CHARACTER, START))
        room.project["checkpoints"] = [{"day": START.date().isoformat()}] * 3
        room.save()

    def observe(client, *, code, kind="check", channel=FIXTURE_CHANNEL):
        operation = {
            "operation_id": uuid4().hex,
            "kind": kind,
            "code": code,
            "observed_at": utc_text(now),
        }
        is_qq = channel == FIXTURE_CHANNEL
        payload = {
            "channel_id": channel,
            "platform": "onebot" if is_qq else "telegram",
            "account_id": "11" if is_qq else "22",
            "observations": [operation],
        }
        for _ in range(2):
            result = client.post(
                EVIDENCE + "/observations", headers=QQ if is_qq else TG, json=payload
            )
            assert result.status_code == 200, result.text
        wrong = client.post(EVIDENCE + "/observations", headers=TG if is_qq else QQ, json=payload)
        assert wrong.status_code == 404
        return operation["operation_id"]

    def diagnostic(client):
        result = client.get(EVIDENCE, headers=OWNER).json()
        assert accepts_schema("ChannelEvidence", result), result
        return next(item for item in result["connections"] if item["channel_id"] == FIXTURE_CHANNEL)

    def send_question(client, number, destination="private:52"):
        reply = client.post(
            ROOT + "/messages/inbound",
            headers=TG,
            json={
                "channel_id": FIXTURE_TELEGRAM,
                "conversation_id": destination,
                "source_event_id": f"question-{number}",
                "platform_message_id": str(number),
                "sender_id": "52",
                "kind": "created",
                "occurred_at": utc_text(now),
                "content": {"text": "QQ 又断了吗，之前有尝试恢复吗？", "media_refs": []},
            },
        )
        assert reply.status_code == 202, reply.text
        with engine.begin() as connection:
            advance_life(RuntimeTransaction(connection, FIXTURE_CHARACTER, now))
        result = client.post(
            ROOT + "/deliveries/claim",
            headers=TG,
            json={"channel_id": FIXTURE_TELEGRAM, "limit": 5},
        )
        assert result.is_success
        return next(
            item
            for item in result.json()["deliveries"]
            if item.get("reply_to_platform_message_id") == str(number)
        )

    def begin_and_receive(client, draft, *, status="submitted"):
        path = ROOT + f"/deliveries/{draft['delivery_id']}"
        accepted = client.post(path + "/begin", headers=TG, json={"lease_id": draft["lease_id"]})
        assert accepted.is_success, accepted.text
        result = client.post(
            path + "/receipts",
            headers=TG,
            json={
                "receipt_id": uuid4().hex,
                "lease_id": draft["lease_id"],
                "status": status,
                "occurred_at": utc_text(now),
                "platform_message_id": str(100 + now.second),
            },
        )
        assert result.is_success, result.text

    with start_http(settings, clock=lambda: now, launch_worker=lambda _: None) as client:
        for channel, platform, identifier, auth, entries in (
            (FIXTURE_CHANNEL, "onebot", "11", QQ, []),
            (
                FIXTURE_TELEGRAM,
                "telegram",
                "22",
                TG,
                [
                    {"kind": "private", "platform_chat_id": "52"},
                    {"kind": "group", "platform_chat_id": "-288"},
                ],
            ),
        ):
            response = client.post(
                CHAT + "/directory/sync",
                headers=auth,
                json={
                    "platform": platform,
                    "channel_id": channel,
                    "account_id": identifier,
                    "entries": entries,
                },
            )
            assert response.is_success, response.text
        assert client.put(
            f"{CHAT}/accounts/{FIXTURE_TELEGRAM}/access",
            headers=OWNER,
            json={
                "if_revision": 1,
                "mode": "selected",
                "selected": ["private:52", "group:-288"],
                "allow_diagnostics": True,
                "allow_proactive": True,
            },
        ).is_success
        assert client.get(EVIDENCE, headers=READER).status_code == 403
        episode = observe(client, code="onebot_waiting_api_socket")
        initial = diagnostic(client)
        assert initial["episode_id"] == episode and initial["last_ready_at"] is None
        assert initial["reconnect_id"] is None
        assert initial["version"] == 1
        observed = observe(client, code="ready", channel=FIXTURE_TELEGRAM)
        assert observed

        now += timedelta(seconds=1)
        group_denial = send_question(client, 1, "group:-288")
        assert group_denial["content"]["text"] == "这个会话没有连接诊断权限。"
        begin_and_receive(client, group_denial)
        now += timedelta(seconds=1)
        private = send_question(client, 2)
        assert (
            episode[:8] in private["content"]["text"]
            and "未见恢复尝试" in private["content"]["text"]
        )
        begin_and_receive(client, private)
        assert diagnostic(client)["last_reported_at"] == utc_text(now)

    with start_http(settings, clock=lambda: now, launch_worker=lambda _: None) as client:
        now += timedelta(seconds=45)
        second = observe(client, code="onebot_waiting_api_socket")
        continuous = diagnostic(client)
        assert continuous["episode_id"] == episode and continuous["version"] == 1
        assert continuous["since"] == initial["since"] and continuous["check_id"] == second
        assert continuous["reconnect_id"] is None and continuous["last_reported_at"] is not None

        now += timedelta(seconds=1)
        actual_attempt = observe(client, code="socket_attached", kind="reconnect")
        attempted = diagnostic(client)
        assert attempted["episode_id"] == episode and attempted["version"] == 2
        assert attempted["reconnect_id"] == actual_attempt and attempted["last_reported_at"] is None
        now += timedelta(seconds=1)
        observe(client, code="onebot_waiting_api_socket")
        failed = diagnostic(client)
        assert failed["version"] == 3 and failed["episode_id"] == episode
        now += timedelta(seconds=1)
        retry = send_question(client, 3)
        assert "重连后检查仍未通过" in retry["content"]["text"]
        assert actual_attempt[:8] in retry["content"]["text"]
        now += timedelta(seconds=1)
        observe(client, code="ready")
        assert diagnostic(client)["episode_id"] is None
        assert (
            client.post(
                ROOT + f"/deliveries/{retry['delivery_id']}/begin",
                headers=TG,
                json={"lease_id": retry["lease_id"]},
            ).status_code
            == 409
        )

        now += timedelta(minutes=31)
        new_episode = observe(client, code="onebot_waiting_event_socket")
        observe(client, code="ready", channel=FIXTURE_TELEGRAM)
        latest = diagnostic(client)
        assert latest["episode_id"] == new_episode and latest["last_ready_at"] is not None
        with engine.begin() as connection:
            advance_social(RuntimeTransaction(connection, FIXTURE_CHARACTER, now), incoming=False)
            keys = (
                connection.execute(
                    text(
                        "SELECT idempotency_key FROM deliveries WHERE idempotency_key LIKE :prefix"
                    ),
                    {"prefix": CHANNEL_EVIDENCE_PREFIX + "notice:%"},
                )
                .scalars()
                .all()
            )
        assert keys == [f"{CHANNEL_EVIDENCE_PREFIX}notice:{new_episode}:{latest['version']}"]
        notice = client.post(
            ROOT + "/deliveries/claim",
            headers=TG,
            json={
                "channel_id": FIXTURE_TELEGRAM,
                "limit": 5,
            },
        ).json()["deliveries"]
        assert len(notice) == 1 and "确认可用" in notice[0]["content"]["text"]
        begin_and_receive(client, notice[0])
        now += timedelta(seconds=30)
        observe(client, code="onebot_waiting_event_socket")
        with engine.begin() as connection:
            advance_social(RuntimeTransaction(connection, FIXTURE_CHARACTER, now), incoming=False)
            notices = connection.execute(
                text("SELECT count(*) FROM deliveries WHERE idempotency_key LIKE :prefix"),
                {"prefix": CHANNEL_EVIDENCE_PREFIX + "notice:%"},
            ).scalar_one()
        assert notices == 1
        now += timedelta(minutes=3)
        assert diagnostic(client)["stale"]
        stale_reply = send_question(client, 4)
        assert (
            "当前待确认" in stale_reply["content"]["text"]
            and "上次检查未通过" in stale_reply["content"]["text"]
        )
