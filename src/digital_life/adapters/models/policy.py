from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

Mode = Literal["brain_only", "on_demand", "normal", "eco"]
Execution = Literal["local", "mock_model", "defer"]
Lane = Literal["background", "human"]

SAFE_LOCAL = frozenset({"clock", "control", "ingress", "release_keys", "record_fact"})
LOCAL_ACK = "我看到了。手头这件做完，我再回来聊。"
TEXT_CAPABILITIES = frozenset({"brain.decide", "memory.search", "memory.summarize"})
GAME_CAPABILITIES = frozenset({"game.observe", "brain.react", "hand.execute"})


@dataclass(frozen=True)
class ModePolicy:
    context_limit: int
    background_steps: int
    background_handoffs: int
    allow_low_priority_model: bool


POLICIES: dict[Mode, ModePolicy] = {
    "brain_only": ModePolicy(1_800, 5, 1, True),
    "on_demand": ModePolicy(2_600, 5, 1, True),
    "normal": ModePolicy(4_500, 5, 1, True),
    "eco": ModePolicy(900, 2, 0, False),
}


@dataclass(frozen=True)
class Task:
    capability: str
    scene: str
    lane: Lane = "background"
    needs_model: bool = False
    important: bool = False


@dataclass(frozen=True)
class CallPlan:
    execution: Execution
    reason: str
    lane: Lane
    context_limit: int


def plan_call(
    mode: Mode,
    task: Task,
    *,
    available: Iterable[str],
    required_by_activity: Iterable[str] = (),
    sleeping: bool = False,
) -> CallPlan:
    """Authorize one local or mock path using the existing role mode names."""
    policy = POLICIES[mode]
    capability = task.capability

    def result(execution: Execution, reason: str) -> CallPlan:
        return CallPlan(execution, reason, task.lane, policy.context_limit)

    if capability in SAFE_LOCAL:
        return result("local", "essential")
    if sleeping:
        return result("defer", "sleeping")
    if capability not in available:
        return result("defer", "capability_unavailable")
    if mode == "brain_only" and capability not in TEXT_CAPABILITIES:
        return result("defer", "mode_disabled_capability")
    if mode in ("on_demand", "eco") and capability not in required_by_activity:
        return result("defer", "not_required_by_activity")
    if capability in GAME_CAPABILITIES or not task.needs_model:
        return result("local", "deterministic")
    if not policy.allow_low_priority_model and task.lane == "background" and not task.important:
        return result("defer", "eco_background")
    return result("mock_model", "simulated_provider")
