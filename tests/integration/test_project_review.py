from dataclasses import replace
from datetime import timedelta

import pytest
from conftest import START, fixture_header, start_http
from sqlalchemy import text

from digital_life.adapters.storage.repository import utc_text
from digital_life.config import FIXTURE_CHARACTER, FIXTURE_DESKTOP, FIXTURE_DESKTOP_PRIVATE
from digital_life.entrypoints.seed import seed_fixture
from digital_life.runtime.life import advance_life
from digital_life.runtime.project_review import OWNER_VISITOR
from digital_life.runtime.worker import RuntimeWorker

ROOT = f"/v1/characters/{FIXTURE_CHARACTER}"
PATH = "/console/api/projects"
TOKEN = b"d" * 32
DESKTOP = {"Authorization": f"Bearer {TOKEN.decode()}"}


def send(client, now, key, phrase):
    response = client.post(
        ROOT + "/messages/inbound",
        headers=DESKTOP,
        json={
            "channel_id": FIXTURE_DESKTOP,
            "conversation_id": FIXTURE_DESKTOP_PRIVATE,
            "source_event_id": key,
            "platform_message_id": key,
            "kind": "created",
            "sender_id": OWNER_VISITOR,
            "occurred_at": utc_text(now),
            "content": {"text": phrase, "media_refs": []},
        },
    )
    assert response.status_code == 202, response.text
    return response.json()["event_id"]


@pytest.mark.parametrize("interruption", [None, "revoke", "correct"])
def test_workspace_checks_a_real_version_after_restart_and_honors_interruption(
    database, interruption
):
    _, engine, _, baseline = database
    settings = replace(
        baseline,
        runtime_enabled=True,
        life_enabled=True,
        integrations_enabled=True,
        tokens=(*baseline.tokens, ("fixture-desktop", TOKEN)),
    )
    with engine.begin() as connection:
        seed_fixture(connection, integrations=True, desktop_chat=True)
    now = START
    worker = RuntimeWorker(
        engine,
        FIXTURE_CHARACTER,
        lease_time=timedelta(minutes=15),
        advance=lambda tx: advance_life(tx, simulated_social=True),
    )
    with start_http(settings, clock=lambda: now, launch_worker=lambda _: None) as client:
        origin = {"Origin": str(client.base_url).rstrip("/")}
        assert client.get(PATH).status_code == 401
        assert (
            client.post(
                "/console/api/session",
                headers=origin,
                json={"character_id": FIXTURE_CHARACTER, "token": "x" * 32},
            ).status_code
            == 200
        )
        uploaded = client.post(
            PATH,
            headers=origin,
            json={
                "title": "阅读表",
                "version": 2,
                "markdown": "# 阅读表\n正文[^ok] [^missing] `[^code]`\n[^ok]: 已有定义\n",
            },
        )
        assert uploaded.status_code == 201, uploaded.text
        grant = uploaded.json()
        # 计划来自昨天的普通聊天。先归档它，再用新的运行租约开始第二天的生活。
        lease = worker.acquire(now)
        assert lease
        plan = send(client, now, "old-plan", "阅读表第二版，下一步核对脚注")
        assert worker.tick(lease, now)
        worker.release(lease, now)
        now += timedelta(days=1)
        assert (
            client.post(
                "/console/api/session",
                headers=origin,
                json={"character_id": FIXTURE_CHARACTER, "token": "x" * 32},
            ).status_code
            == 200
        )
        lease = worker.acquire(now)
        assert lease
        command = client.post(
            ROOT + "/commands",
            headers={**fixture_header(0), "Idempotency-Key": "wake-for-project"},
            json={"type": "wake", "args": {}},
        )
        assert command.status_code == 202
        cue = send(client, now, "review-cue", "那就先查脚注")
        assert worker.tick(lease, now)
        (pending,) = client.get(PATH).json()["actions"]
        assert pending["event_id"] == cue and pending["status"] == "pending"
        if interruption == "revoke":
            revoked = client.post(
                f"{PATH}/{grant['project_key']}/revoke",
                headers=origin,
                json={"version": 2, "revision": grant["revision"]},
            )
            assert revoked.status_code == 200, revoked.text
        elif interruption == "correct":
            now += timedelta(seconds=1)
            send(client, now, "new-plan", "改成核对目录")
        now += timedelta(seconds=5)
        assert worker.tick(lease, now)
        assert worker.tick(lease, now)
        (review,) = client.get(PATH).json()["actions"]
        assert review["status"] == ("cancelled" if interruption else "completed")
        assert review["version"] == 2 and review["action"] == "footnotes"
        if not interruption:
            assert review["result"]["references"] == 2
            assert review["result"]["missing"] == ["missing"]

    with engine.connect() as connection:
        event = connection.execute(
            text("SELECT data FROM events WHERE event_id=:id AND type='workspace.review_result'"),
            {"id": review["result"]["receipt_event_id"]},
        ).scalar_one()
        assert event["decision_id"] == review["decision_id"]
        assert event["source_event_id"] == cue
        result_messages = (
            connection.execute(
                text("SELECT content FROM deliveries WHERE idempotency_key=:key"),
                {"key": f"project-review:{cue}"},
            )
            .scalars()
            .all()
        )
        if interruption:
            assert result_messages == [] and review["decision_id"] is None
        else:
            (result_message,) = result_messages
            assert "我检查了「阅读表」第 2 版" in result_message["text"]
            assert "missing" in result_message["text"]
            sources = (
                connection.execute(
                    text("SELECT event_id FROM memory_evidence WHERE event_id=:event"),
                    {"event": plan},
                )
                .scalars()
                .all()
            )
            assert plan in sources
