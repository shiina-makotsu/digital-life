from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from digital_life.cognition.policy import (
    Affect,
    DecisionContext,
    MockModel,
    SocialTarget,
    choose_action,
)
from digital_life.memory.recall import choose_recall, is_resume_cue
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


@pytest.mark.parametrize(
    ("phrase", "expected"),
    [
        ("第二版那个呢？", True),
        ("那就接上昨天那块吧", True),
        ("Ｖ２。", True),
        ("我昨天吃了泡面", False),
        ("先不要继续写手册", False),
        ("她说“继续吧”，然后就睡了", False),
        ("> 继续写手册\n这只是原话", False),
        ("v2.1", False),
    ],
)
def test_resume_cue_distinguishes_context_from_mentions(phrase, expected):
    assert is_resume_cue(phrase) is expected


def test_recall_uses_explicit_names_and_preserves_conflicting_evidence():
    short = MemoryRecord(
        MemoryReference("m1", 1),
        ("ev1",),
        "我还看过另一份 beta 手册。",
        "manual",
        "手册",
        2,
        "confirmed",
        "检查通用设置",
        NOW,
    )
    full = replace(
        short,
        reference=MemoryReference("m2", 1),
        project_id="beta",
        project_label="联机手册",
        project_version=12,
        next_step="验证跨机同步",
    )
    candidates = [short, full]
    for cue in ("接着看联机手册第十二版", "继续《联机手册》v12", "继续 beta 第12版"):
        choice = choose_recall(MemoryCue(cue), candidates)
        assert choice.action == "inspect_project" and choice.records == (full,)
    for cue in (
        "继续联机手册第二版",
        "接着做旅游攻略",
        "继续《旅游攻略》第2版",
        "继续《手册》和《旅游攻略》",
        "别接着写手册",
        "继续" + "， " * 160 + "旅游攻略",
    ):
        assert choose_recall(MemoryCue(cue), candidates).action == "wait"
    assert choose_recall(MemoryCue("继续手册和联机手册"), candidates).action == "clarify"
    conflict = replace(full, reference=MemoryReference("m3", 1), next_step="先保留离线方案")
    assert choose_recall(MemoryCue("续上联机手册"), [full, conflict]).action == "clarify"
