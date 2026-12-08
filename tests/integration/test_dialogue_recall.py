from dataclasses import replace
from datetime import timedelta

import pytest
from conftest import START, fixture_header, start_http
from sqlalchemy import text

from digital_life.adapters.storage.repository import utc_text
from digital_life.cognition.runtime import maintain_memory
from digital_life.config import FIXTURE_CHANNEL, FIXTURE_CHARACTER, FIXTURE_GROUP, FIXTURE_OWNER
from digital_life.contracts import accepts_schema
from digital_life.entrypoints.seed import seed_fixture
from digital_life.memory.store import MemoryStore
from digital_life.memory.types import MemoryDraft, MemoryScope
from digital_life.runtime.life import advance_life
from digital_life.runtime.store import RuntimeTransaction
from digital_life.runtime.worker import RuntimeWorker
from digital_life.world.room import Room

CHARACTER = f"/v1/characters/{FIXTURE_CHARACTER}"
DELIVERIES = CHARACTER + "/deliveries"
OWNER = fixture_header(0)
CHANNEL = fixture_header(2)
SCOPE = MemoryScope(FIXTURE_CHARACTER, FIXTURE_OWNER, FIXTURE_CHANNEL, FIXTURE_GROUP)


@pytest.fixture
def dialogue(database):
    _, engine, _, baseline = database
    clock = [START - timedelta(hours=4)]
    settings = replace(
        baseline,
        runtime_enabled=True,
        life_enabled=True,
        integrations_enabled=True,
        tokens=(*baseline.tokens, ("fixture-sensor", b"s" * 32)),
    )
    with engine.begin() as connection:
        seed_fixture(connection, integrations=True)
        connection.execute(
            text("""
            UPDATE actor_grants SET capabilities = ARRAY['channel.inbound', 'channel.outbound']
            WHERE subject_id = 'fixture-channel'
        """)
        )
    with start_http(settings, clock=lambda: clock[0], launch_worker=lambda _: None) as client:
        yield engine, client, clock


def inbound(
    client,
    now,
    key,
    body=None,
    *,
    conversation=FIXTURE_GROUP,
    kind="created",
    platform_id=None,
    sender_id="fixture-visitor",
    attachment_names=(),
):
    content = {"text": body, "media_refs": []}
    if attachment_names:
        content["attachment_names"] = list(attachment_names)
    response = client.post(
        CHARACTER + "/messages/inbound",
        headers=CHANNEL,
        json={
            "channel_id": FIXTURE_CHANNEL,
            "conversation_id": conversation,
            "source_event_id": key,
            "platform_message_id": platform_id or key,
            "kind": kind,
            "sender_id": sender_id if kind != "deleted" else None,
            "occurred_at": utc_text(now),
            "content": content,
        },
    )
    assert response.status_code == 202, response.text
    return response.json()


def seed_project(
    engine,
    client,
    now,
    project_version,
    step,
    *,
    conversation=FIXTURE_GROUP,
    project_id="reading-notes",
    project_label="读书清单",
):
    event = inbound(
        client,
        now,
        f"history-{conversation}-{project_id}-{project_version}",
        "已确认项目下一步",
        conversation=conversation,
    )
    draft = MemoryDraft(
        (event["event_id"],),
        "合成项目记录",
        kind="fact",
        evidence_kind="confirmed",
        project_id=project_id,
        project_label=project_label,
        project_version=project_version,
        fact_key="next-step",
        next_step=step,
    )
    with engine.begin() as connection:
        reference = MemoryStore().remember(
            connection, replace(SCOPE, conversation_id=conversation), draft, now
        )
    return reference, draft


def wake_worker(engine, client, now):
    worker = RuntimeWorker(
        engine,
        FIXTURE_CHARACTER,
        lease_time=timedelta(minutes=24),
        advance=lambda tx: advance_life(tx, simulated_social=True),
    )
    lease = worker.acquire(now)
    assert lease
    with engine.begin() as connection:
        room = Room.load(RuntimeTransaction(connection, FIXTURE_CHARACTER, now))
        room.project["checkpoints"] = [{"day": now.date().isoformat()} for _ in range(3)]
        room.save()
    command = client.post(
        CHARACTER + "/commands",
        headers={**OWNER, "Idempotency-Key": "wake-" + utc_text(now)},
        json={"type": "wake", "args": {}},
    )
    assert command.status_code == 202
    assert worker.tick(lease, now)
    assert client.get(command.json()["status_url"], headers=OWNER).json()["status"] == "succeeded"
    return worker, lease


def claim(client):
    response = client.post(
        DELIVERIES + "/claim", headers=CHANNEL, json={"channel_id": FIXTURE_CHANNEL, "limit": 5}
    )
    assert response.status_code == 200, response.text
    return response.json()["deliveries"]


def begin(client, draft):
    return client.post(
        DELIVERIES + f"/{draft['delivery_id']}/begin",
        headers=CHANNEL,
        json={"lease_id": draft["lease_id"]},
    )


def acknowledge(client, draft, now):
    assert begin(client, draft).status_code == 200
    receipt = client.post(
        DELIVERIES + f"/{draft['delivery_id']}/receipts",
        headers=CHANNEL,
        json={
            "lease_id": draft["lease_id"],
            "receipt_id": "receipt-" + draft["delivery_id"],
            "status": "delivered",
            "platform_message_id": "sim-out-" + draft["delivery_id"],
            "occurred_at": utc_text(now),
        },
    )
    assert receipt.status_code == 200 and receipt.json()["status"] == "delivered"


def test_named_new_attachment_resumes_the_same_project_in_scope(dialogue):
    engine, client, clock = dialogue
    seed_project(engine, client, clock[0], 1, "查旧版本")
    seed_project(engine, client, clock[0], 2, "核对已确认的目录")
    seed_project(engine, client, clock[0], 3, "仅在私聊出现的线索", conversation="sim-private")
    clock[0] = START
    worker, lease = wake_worker(engine, client, clock[0])
    assert claim(client) == []
    clock[0] += timedelta(seconds=1)
    inbound(client, clock[0], "attachment-r3", attachment_names=("读书清单-v3.docx",))
    assert worker.tick(lease, clock[0])
    (delivery,) = claim(client)
    assert "第 3 版收到了" in delivery["content"]["text"]
    assert "核对已确认的目录" in delivery["content"]["text"]
    assert "仅在私聊出现的线索" not in delivery["content"]["text"]
    assert delivery["reply_to_platform_message_id"] == "attachment-r3"


def test_dialogue_resumes_corrected_project_after_worker_restart(dialogue):
    engine, client, clock = dialogue
    reference, draft = seed_project(engine, client, clock[0], 1, "核对原来的阅读表")
    seed_project(engine, client, clock[0], 1, "私聊的隐私线索", conversation="sim-private")
    clock[0] = START
    worker, lease = wake_worker(engine, client, clock[0])
    assert claim(client) == []

    clock[0] += timedelta(seconds=1)
    message = inbound(client, clock[0], "continue-1", "接着做吧")
    # 固定为接入服务先归档的顺序，避免依赖后台线程的调度时机。
    with engine.begin() as connection:
        maintain_memory(connection, FIXTURE_CHARACTER, clock[0])
    assert worker.tick(lease, clock[0])
    (first,) = claim(client)
    assert "核对原来的阅读表" in first["content"]["text"]
    assert "私聊的隐私线索" not in first["content"]["text"]
    acknowledge(client, first, clock[0])
    assert inbound(client, clock[0], "continue-1", "接着做吧") == {**message, "duplicate": True}
    assert worker.tick(lease, clock[0])
    assert claim(client) == []
    worker.release(lease, clock[0])

    clock[0] += timedelta(minutes=21)
    correction = inbound(client, clock[0], "correction", "改成先核对我整理的新表")
    with engine.begin() as connection:
        corrected = MemoryStore().correct(
            connection,
            SCOPE,
            reference,
            replace(draft, sources=(correction["event_id"],), next_step="核对整理后的新表"),
            clock[0],
        )
    clock[0] += timedelta(seconds=1)
    second = inbound(client, clock[0], "continue-2", "那就继续吧")
    resumed_worker, resumed_lease = wake_worker(engine, client, clock[0])
    assert resumed_worker.tick(resumed_lease, clock[0])
    (current,) = claim(client)
    assert "核对整理后的新表" in current["content"]["text"]
    assert "核对原来的阅读表" not in current["content"]["text"]
    acknowledge(client, current, clock[0])
    with engine.connect() as connection:
        replies = (
            connection.execute(
                text("""
            SELECT idempotency_key, memory_binding, status FROM deliveries ORDER BY delivery_order
        """)
            )
            .mappings()
            .all()
        )
    assert [row["status"] for row in replies] == ["delivered", "delivered"]
    assert [row["memory_binding"]["cue"]["event_id"] for row in replies] == [
        message["event_id"],
        second["event_id"],
    ]
    assert replies[-1]["memory_binding"]["records"] == [
        {"record_id": corrected.record_id, "revision": corrected.revision}
    ]


@pytest.mark.parametrize("delete_cue", [False, True], ids=["撤回记忆来源", "撤回当前来信"])
def test_selected_reply_is_stopped_when_its_authority_is_deleted(dialogue, delete_cue):
    engine, client, clock = dialogue
    _, draft = seed_project(engine, client, clock[0], 1, "核对第一版")
    clock[0] = START
    worker, lease = wake_worker(engine, client, clock[0])
    clock[0] += timedelta(seconds=1)
    cue = inbound(client, clock[0], "active-cue", "接着做读书清单")
    assert worker.tick(lease, clock[0])
    (prepared,) = claim(client)
    assert "核对第一版" in prepared["content"]["text"]

    clock[0] += timedelta(seconds=1)
    source = "active-cue" if delete_cue else f"history-{FIXTURE_GROUP}-reading-notes-1"
    inbound(client, clock[0], "deletion", kind="deleted", platform_id=source)
    blocked = begin(client, prepared)
    assert blocked.status_code == 409 and blocked.json()["code"] == "delivery_source_invalid"
    clock[0] += timedelta(seconds=30)
    assert claim(client) == []
    with engine.connect() as connection:
        row = (
            connection.execute(text("SELECT status, memory_binding FROM deliveries"))
            .mappings()
            .one()
        )
        assert row["status"] == "revoked"
        assert row["memory_binding"]["cue"]["event_id"] == cue["event_id"]
        assert (
            connection.execute(
                text("SELECT COUNT(*) FROM delivery_attempts WHERE began_at IS NOT NULL")
            ).scalar_one()
            == 0
        )
    with engine.begin() as connection:
        visible = MemoryStore().visible(connection, SCOPE, clock[0], resumable_only=True)
        assert bool(visible) is delete_cue
        if visible:
            assert visible[0].sources == draft.sources

    clock[0] = START + timedelta(minutes=21)
    inbound(client, clock[0], "after-delete", "继续读书清单吧")
    assert worker.tick(lease, clock[0])
    (next_reply,) = claim(client)
    assert ("核对第一版" in next_reply["content"]["text"]) is delete_cue
    assert ("给我一点线索" in next_reply["content"]["text"]) is (not delete_cue)


def test_ambiguous_versions_prompt_confirmation_and_preclaim_correction_blocks_old_text(dialogue):
    engine, client, clock = dialogue
    seed_project(engine, client, clock[0], 1, "核对第一版")
    current, draft = seed_project(engine, client, clock[0], 2, "核对第二版")
    clock[0] = START
    worker, lease = wake_worker(engine, client, clock[0])
    clock[0] += timedelta(seconds=1)
    inbound(client, clock[0], "ambiguous", "接着做读书清单")
    assert worker.tick(lease, clock[0])
    (needs_confirmation,) = claim(client)
    assert "哪个版本" in needs_confirmation["content"]["text"]
    assert "核对" not in needs_confirmation["content"]["text"]
    acknowledge(client, needs_confirmation, clock[0])

    clock[0] += timedelta(minutes=21)
    inbound(client, clock[0], "explicit", "第二版那个呢？")
    assert worker.tick(lease, clock[0])
    with engine.connect() as connection:
        queued = connection.execute(
            text("SELECT content FROM deliveries WHERE status = 'queued'")
        ).scalar_one()
        assert "核对第二版" in queued["text"]
    updated = inbound(client, clock[0], "correct-preclaim", "改第二版的下一步")
    with engine.begin() as connection:
        MemoryStore().correct(
            connection,
            SCOPE,
            current,
            replace(draft, sources=(updated["event_id"],), next_step="第二版改为核对目录"),
            clock[0],
        )
    assert claim(client) == []
    with engine.connect() as connection:
        statuses = (
            connection.execute(text("SELECT status FROM deliveries ORDER BY delivery_order"))
            .scalars()
            .all()
        )
    assert statuses == ["delivered", "revoked"]


def test_reading_list_version_cannot_resolve_to_another_projects_next_step(dialogue):
    engine, client, clock = dialogue
    seed_project(engine, client, clock[0], 1, "核对原来的阅读表")
    seed_project(
        engine, client, clock[0], 2, "检查联机权限", project_id="guide", project_label="联机手册"
    )
    clock[0] = START
    worker, lease = wake_worker(engine, client, clock[0])
    clock[0] += timedelta(seconds=1)
    inbound(client, clock[0], "missing-version", "继续《读书清单》第二版吧")
    assert worker.tick(lease, clock[0])
    (reply,) = claim(client)
    assert "给我一点线索" in reply["content"]["text"]
    assert "检查联机权限" not in reply["content"]["text"]
    acknowledge(client, reply, clock[0])


MEMORY = CHARACTER + "/memory"
SENSOR = {"Authorization": "Bearer " + "s" * 32}
MEMORY_SCOPE = {
    "channel_id": FIXTURE_CHANNEL,
    "conversation_id": FIXTURE_GROUP,
    "person_id": "fixture-visitor",
}


def review(client, **scope):
    response = client.get(MEMORY, headers=OWNER, params={**MEMORY_SCOPE, **scope})
    assert response.status_code == 200, response.text
    assert accepts_schema("MemoryReview", response.json()), response.text
    return response.json()


def learn_at(engine, clock):
    with engine.begin() as connection:
        maintain_memory(connection, FIXTURE_CHARACTER, clock)


def test_a_learns_from_chat_then_remembers_corrects_pauses_and_withdraws(dialogue):
    engine, client, clock = dialogue
    original = inbound(client, clock[0], "learn-project", "阅读表第二版，接下来把目录对一遍")
    learn_at(engine, clock[0])
    first = review(client)["records"][0]
    assert first["next_step"] == "把目录对一遍" and first["revision"] == 1
    assert first["sources"][0]["event_id"] == original["event_id"]
    assert first["sources"][0]["raw_available"]
    assert client.get(MEMORY, headers=fixture_header(1), params=MEMORY_SCOPE).status_code == 403

    clock[0] = START
    worker, lease = wake_worker(engine, client, clock[0])
    worker.release(lease, clock[0])
    clock[0] += timedelta(days=1)
    resumed, fresh = wake_worker(engine, client, clock[0])
    clock[0] += timedelta(seconds=1)
    inbound(client, clock[0], "short-cue", "继续上次那个")
    assert resumed.tick(fresh, clock[0])
    (reply,) = claim(client)
    assert "第 2 版" in reply["content"]["text"] and "把目录对一遍" in reply["content"]["text"]
    acknowledge(client, reply, clock[0])

    clock[0] += timedelta(minutes=21)
    adjust = inbound(client, clock[0], "change-step", "先别做目录，改核对脚注")
    inbound(client, clock[0], "schedule-hold", "这件明天再说")
    inbound(client, clock[0], "hypothesis", "如果阅读表第二版，下一步全部改成附录")
    learn_at(engine, clock[0])
    latest = review(client)
    assert len(latest["candidates"]) == 1
    plan = latest["records"][0]
    assert (plan["revision"], plan["status"], plan["next_step"]) == (3, "paused", "核对脚注")
    assert adjust["event_id"] in {source["event_id"] for source in plan["sources"]}
    inbound(client, clock[0], "paused-cue", "继续上次那个")
    (hold,) = claim_after_tick(client, resumed, fresh, clock[0])
    assert "暂缓到" in hold["content"]["text"] and "目录" not in hold["content"]["text"]

    # 撤回更正来源后，已领取的暂停回复同样无法获得下一步的发送许可。
    assert client.delete(MEMORY + "/sources/" + adjust["event_id"], headers=OWNER).json() == {
        "deleted": True
    }
    assert begin(client, hold).json()["code"] == "delivery_source_invalid"
    assert review(client)["records"][0]["status"] == "deleted"


def claim_after_tick(client, worker, lease, now):
    assert worker.tick(lease, now)
    return claim(client)


def test_a_learns_split_context_but_keeps_speakers_rooms_and_late_history_isolated(dialogue):
    engine, client, clock = dialogue
    inbound(client, clock[0], "title-only", "《阅读表》第二版")
    clock[0] += timedelta(seconds=1)
    inbound(client, clock[0], "step", "下一步核对目录")
    inbound(client, clock[0], "someone-else", "接下来重写脚注", sender_id="other-person")
    inbound(
        client,
        clock[0],
        "other-room",
        "图书表第一版，下一步隐藏私聊内容",
        conversation="sim-private",
    )
    learn_at(engine, clock[0])
    assert review(client)["records"][0]["next_step"] == "核对目录"
    assert review(client, person_id="other-person")["records"] == []
    assert (
        review(client, conversation_id="sim-private")["records"][0]["next_step"] == "隐藏私聊内容"
    )
    clock[0] += timedelta(days=1)
    inbound(client, clock[0], "current-change", "改为核对脚注")
    learn_at(engine, clock[0])
    inbound(client, clock[0] - timedelta(hours=2), "out-of-order", "阅读表第二版，下一步恢复旧计划")
    learn_at(engine, clock[0])
    assert review(client)["records"][0]["next_step"] == "核对脚注"
    clock[0] += timedelta(days=8)
    learn_at(engine, clock[0])
    live = review(client)["records"][0]
    assert live["status"] == "active" and len(live["sources"]) >= 2
    assert all(not slot["raw_available"] for slot in live["sources"])


def test_c_accumulates_authorized_behavior_then_obeys_conflicts_withdrawal_and_explicit_preference(
    dialogue,
):
    engine, client, clock = dialogue
    start = clock[0]
    opt_in = {**MEMORY_SCOPE, "source_id": "fixture-sensor", "enabled": True}

    def record(key, choice="outline", *, now=None):
        return client.post(
            MEMORY + "/behaviors",
            headers=SENSOR,
            json={
                **MEMORY_SCOPE,
                "action_id": key,
                "dimension": "document_review",
                "choice": choice,
                "occurred_at": utc_text(now or clock[0]),
            },
        )

    assert record("permission-first").status_code == 403
    assert client.put(MEMORY + "/behavior-source", json=opt_in, headers=OWNER).status_code == 200
    observed = record("day-1").json()
    assert record("day-1").json() == {**observed, "duplicate": True}
    assert record("same-day").status_code == 202
    assert review(client)["records"] == []
    clock[0] = start + timedelta(days=1)
    assert record("day-2").status_code == 202
    assert review(client)["records"] == []
    clock[0] = start + timedelta(days=2)
    third = record("day-3").json()
    inferred = review(client)["records"][0]
    assert inferred["status"] == "active" and inferred["category"] == "behavior"
    assert len(inferred["sources"]) == 3
    clock[0] = start + timedelta(days=3)
    assert record("day-4", "footnotes").status_code == 202
    assert "4 个" in review(client)["records"][0]["summary"]
    clock[0] = start + timedelta(days=4)
    contrary = record("day-5", "footnotes").json()
    assert all(row["status"] != "active" for row in review(client)["records"])
    assert (
        client.delete(MEMORY + "/sources/" + contrary["event_id"], headers=OWNER).status_code == 200
    )
    assert review(client)["records"][0]["status"] == "active"
    assert client.delete(MEMORY + "/sources/" + third["event_id"], headers=OWNER).status_code == 200
    assert all(row["status"] != "active" for row in review(client)["records"])
    clock[0] = START + timedelta(days=5)
    assert record("again").status_code == 202
    assert review(client)["records"][0]["status"] == "active"
    worker, lease = wake_worker(engine, client, clock[0])
    clock[0] += timedelta(seconds=1)
    inbound(client, clock[0], "preference-query", "我平时先核对哪块？")
    (choice,) = claim_after_tick(client, worker, lease, clock[0])
    assert "先核对目录" in choice["content"]["text"] and "3 天" in choice["content"]["text"]
    acknowledge(client, choice, clock[0])
    inbound(client, clock[0], "explicit-user", "我习惯先核对脚注")
    learn_at(engine, clock[0])
    current = [item for item in review(client)["records"] if item["status"] == "active"]
    assert len(current) == 1 and current[0]["category"] == "preference"
    assert "脚注" in current[0]["summary"]
    # 开关跨过两次授权代次后，旧观察不会参与新偏好。
    assert (
        client.put(
            MEMORY + "/behavior-source", headers=OWNER, json={**opt_in, "enabled": False}
        ).status_code
        == 200
    )
    assert record("blocked").status_code == 403
    assert client.put(MEMORY + "/behavior-source", headers=OWNER, json=opt_in).status_code == 200
    assert (
        client.delete(
            MEMORY + "/records/" + current[0]["record_id"],
            headers=OWNER,
            params={"if_revision": current[0]["revision"]},
        ).status_code
        == 200
    )
    clock[0] += timedelta(days=1)
    assert record("new-generation").status_code == 202
    assert all(row["status"] != "active" for row in review(client)["records"])
    for day in (1, 2):
        clock[0] += timedelta(days=1)
        assert record(f"generation-day-{day}").status_code == 202
    assert review(client)["records"][0]["status"] == "active"
    clock[0] += timedelta(days=31)
    learn_at(engine, clock[0])
    assert "expired" in {row["status"] for row in review(client)["records"]}
    assert all(row["status"] != "active" for row in review(client)["records"])
