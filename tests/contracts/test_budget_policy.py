from digital_life.adapters.models.budget import RateCard, TokenUsage
from digital_life.adapters.models.policy import Task, plan_call

AVAILABLE = ("brain.decide", "hand.execute", "brain.react", "vision.perceive")


def test_four_modes_gate_model_work_and_keep_safe_local_paths():
    game = Task("hand.execute", "game", needs_model=True)
    vision = Task("vision.perceive", "room", needs_model=True)
    human = Task("brain.decide", "private_chat", "human", needs_model=True)
    chores = Task("brain.decide", "domestic", needs_model=True)

    assert plan_call("brain_only", game, available=AVAILABLE).execution == "defer"
    assert plan_call("brain_only", human, available=AVAILABLE).execution == "mock_model"
    assert plan_call("on_demand", vision, available=AVAILABLE).reason == "not_required_by_activity"
    assert plan_call("normal", vision, available=AVAILABLE).execution == "mock_model"
    assert (
        plan_call(
            "on_demand", game, available=AVAILABLE, required_by_activity=("hand.execute",)
        ).execution
        == "local"
    )
    assert (
        plan_call("eco", chores, available=AVAILABLE, required_by_activity=("brain.decide",)).reason
        == "eco_background"
    )
    assert (
        plan_call(
            "eco", human, available=AVAILABLE, required_by_activity=("brain.decide",)
        ).execution
        == "mock_model"
    )
    assert (
        plan_call("eco", Task("release_keys", "game"), available=(), sleeping=True).execution
        == "local"
    )
    assert plan_call("normal", human, available=AVAILABLE, sleeping=True).reason == "sleeping"


def test_cost_uses_cached_input_and_only_separately_billed_reasoning():
    rates = RateCard(
        uncached_input=1_000_000, cached_input=200_000, output=3_000_000, separate_reasoning=500_000
    )
    usage = TokenUsage(50, 20, cached_input_tokens=20, separate_reasoning_tokens=2, latency_ms=10)

    assert usage.total_tokens == 72
    assert rates.charge(usage) == 95
    assert RateCard().charge(usage) == 0
