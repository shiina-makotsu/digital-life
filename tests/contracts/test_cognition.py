from dataclasses import replace
from datetime import datetime, timedelta, timezone

from digital_life.cognition.policy import (
    Affect,
    DecisionContext,
    MockModel,
    SocialTarget,
    choose_action,
)
from digital_life.memory.recall import choose_recall
from digital_life.memory.types import MemoryCue, MemoryRecord, MemoryReference

NOW = datetime(2026, 12, 3, tzinfo=timezone.utc)


def test_affect_changes_chat_and_cooldown_and_sleep_still_apply():
    same_target = SocialTarget("channel", "group", allowed=True, has_conversation_evidence=True)
    context = DecisionContext(
        Affect(boredom=0.91, social_energy=0.9), now=NOW, targets=(same_target,)
    )
    high = choose_action(context)
    assert high.action.kind == "chat_candidate" and high.action.target == same_target
    low = choose_action(replace(context, affect=replace(context.affect, social_energy=0.12)))
    assert low.action.kind == "read"
    assert choose_action(replace(context, sleep_phase="forced_sleep")).action.kind == "wait"
    assert choose_action(replace(context, activity="game")).action.kind != "chat_candidate"
    for blocked in (
        replace(same_target, last_sent_at=NOW - timedelta(minutes=1)),
        replace(same_target, quiet_hours=True),
        replace(same_target, allowed=False),
        replace(same_target, recent_sends=3),
        replace(same_target, has_conversation_evidence=False),
    ):
        assert choose_action(replace(context, targets=(blocked,))).action.target is None


def test_mock_model_chooses_only_presented_candidates():
    class InvalidModel:
        def choose(self, candidates):
            return len(candidates)

    context = DecisionContext(Affect(), now=NOW, project_available=True, allow_model=True)
    assert choose_action(context, MockModel()).executor == "mock_model"
    assert choose_action(context, InvalidModel()) == choose_action(context)
    fatigued = replace(context, affect=replace(context.affect, fatigue=1))
    assert choose_action(fatigued, MockModel()).executor == "rules"
    original = Affect(fatigue=0.70)
    assert original.decay(timedelta(hours=-1)) == original
    assert original.decay(timedelta(hours=3), sleeping=True).fatigue < original.fatigue


def test_half_sentence_does_not_resolve_two_namesakes_by_recency():
    one = MemoryRecord(
        MemoryReference("m1", 1),
        ("ev1",),
        "检查稿件记录",
        "first",
        "同名稿件",
        2,
        "confirmed",
        "打开旧草稿核对目录",
        NOW,
    )
    two = replace(
        one,
        reference=MemoryReference("m2", 1),
        project_id="second",
        project_version=3,
        valid_from=NOW + timedelta(minutes=1),
    )
    assert choose_recall(MemoryCue("继续昨天的同名稿件"), [two, one]).action == "clarify"
    exact = choose_recall(
        MemoryCue("继续昨天的稿件", project_id="first", project_version=2), [two, one]
    )
    assert exact.action == "inspect_project" and exact.records == (one,)
    assert choose_recall(MemoryCue("今天的天气"), [one]).action == "wait"
