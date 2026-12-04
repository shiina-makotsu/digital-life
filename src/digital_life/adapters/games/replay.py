from dataclasses import dataclass
from random import Random
from threading import Lock
from time import perf_counter_ns
from typing import Literal

from digital_life.adapters.games.hand import (
    GameHand,
    GameObservation,
    KeyAction,
    VirtualKeyboard,
)


@dataclass(frozen=True)
class GameStrategy:
    revision: int
    preferred_side: Literal["left", "right"] = "left"

    def __post_init__(self):
        if self.revision < 1 or self.preferred_side not in ("left", "right"):
            raise ValueError("Invalid game strategy")


class FastBrain:
    def __init__(self, strategy: GameStrategy) -> None:
        self._lock = Lock()
        self._active = strategy
        self._pending: GameStrategy | None = None

    @property
    def strategy_revision(self) -> int:
        with self._lock:
            return self._active.revision

    def stage_strategy(self, strategy: GameStrategy) -> bool:
        with self._lock:
            latest = self._pending or self._active
            if strategy.revision <= latest.revision:
                return False
            self._pending = strategy
            return True

    def react(self, observation: GameObservation, *, checkpoint: bool = False) -> KeyAction | None:
        with self._lock:
            if checkpoint and self._pending is not None:
                self._active = self._pending
                self._pending = None
            strategy = self._active
        if observation.lanes < 2 or observation.lane != observation.blocked_lane:
            return None
        if observation.lane == 0:
            side = "right"
        elif observation.lane == observation.lanes - 1:
            side = "left"
        else:
            side = strategy.preferred_side
        session = observation.session
        return KeyAction(
            action_id=f"{session.session_id}:{session.revision}:{observation.revision}",
            session=session,
            observation_revision=observation.revision,
            dispatch_by_monotonic_ms=observation.observed_monotonic_ms + 50,
            key=side,
            hold_ms=12,
            expected_lane=observation.lane,
        )


@dataclass(frozen=True)
class ReplayReport:
    seed: int
    ticks: int
    collisions: int
    hand_executions: int
    hand_model_calls: int
    rejected_actions: int
    released_all_keys: bool
    p50_latency_ms: float
    p95_latency_ms: float


@dataclass(frozen=True)
class FrameWindow:
    lane: int
    blocked_lane: int
    report: ReplayReport


def _percentile_ms(samples_ns: list[int], percentile: int) -> float:
    ordered = sorted(samples_ns)
    index = (len(ordered) * percentile + 99) // 100 - 1
    return ordered[index] / 1_000_000


def replay_minigame(seed: int, *, ticks: int = 60) -> ReplayReport:
    """完整回放沿用和角色运行器相同的脑、手与虚拟键盘。"""
    return play_frames(seed, ticks=ticks).report


def play_frames(
    seed: int,
    *,
    ticks: int,
    start: int = 0,
    lane: int = 1,
    preferred_side: Literal["left", "right"] = "left",
) -> FrameWindow:
    """从已提交帧继续；批次结束时释放按键，恢复时不需要继承内存中的租约。"""
    if ticks < 1 or start < 0 or not 0 <= lane < 3:
        raise ValueError("Invalid frame window")
    obstacles = Random(seed)
    for _ in range(start):
        obstacles.randrange(3)
    clock_ms = start * 20
    keyboard = VirtualKeyboard()
    hand = GameHand(keyboard, clock=lambda: clock_ms)
    brain = FastBrain(GameStrategy(1, preferred_side))
    session = hand.open_session(f"virtual-race-{seed}")
    collisions = 0
    latency_samples = []
    try:
        for revision in range(start + 1, start + ticks + 1):
            blocked_lane = obstacles.randrange(3)
            if not hand.renew_lease(session):
                raise RuntimeError("Virtual game session lost its lease")
            observation = GameObservation(session, revision, clock_ms, lane, blocked_lane, 3)
            if not hand.accept_observation(observation):
                raise RuntimeError("Virtual game rejected its current observation")
            started_ns = perf_counter_ns()
            action = brain.react(observation, checkpoint=revision % 20 == 0)
            if action is not None:
                receipt = hand.execute(action)
                if receipt.status != "succeeded":
                    raise RuntimeError("Virtual game hand rejected a current action")
            latency_samples.append(perf_counter_ns() - started_ns)
            held = keyboard.held_keys
            lane += int("right" in held) - int("left" in held)
            lane = min(2, max(0, lane))
            collisions += int(lane == blocked_lane)
            clock_ms += 20
            hand.watchdog_tick()
    finally:
        hand.close_session(session)
    return FrameWindow(
        lane,
        blocked_lane,
        ReplayReport(
            seed=seed,
            ticks=ticks,
            collisions=collisions,
            hand_executions=hand.execution_count,
            hand_model_calls=hand.model_calls,
            rejected_actions=hand.rejection_count,
            released_all_keys=not keyboard.held_keys,
            p50_latency_ms=_percentile_ms(latency_samples, 50),
            p95_latency_ms=_percentile_ms(latency_samples, 95),
        ),
    )
