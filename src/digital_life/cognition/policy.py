"""Local, replayable cognition and an injectable model port."""

import math
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Protocol

POLICY_VERSION = "local-cognition-v1"


def _clamp(value: float, low: float = 0, high: float = 1) -> float:
    return max(low, min(high, value))


@dataclass(frozen=True)
class Affect:
    hunger: float = 0.32
    fatigue: float = 0.18
    boredom: float = 0.30
    pressure: float = 0.15
    social_energy: float = 0.60
    mood: float = 0.0

    def __post_init__(self):
        for field in ("hunger", "fatigue", "boredom", "pressure", "social_energy", "mood"):
            value = getattr(self, field)
            low = -1 if field == "mood" else 0
            if not math.isfinite(value) or not low <= value <= 1:
                raise ValueError(f"{field} outside its normalized range")

    def decay(self, elapsed: timedelta, sleeping: bool = False) -> "Affect":
        hours = max(0, min(24, elapsed.total_seconds() / 3600))
        return Affect(
            hunger=_clamp(self.hunger + hours * 0.055),
            fatigue=_clamp(self.fatigue + hours * (-0.16 if sleeping else 0.06)),
            boredom=_clamp(self.boredom + hours * (0.0 if sleeping else 0.04)),
            pressure=_clamp(self.pressure - hours * (0.12 if sleeping else 0.035)),
            social_energy=_clamp(self.social_energy + hours * (0.07 if sleeping else 0.035)),
            mood=self.mood * (0.90**hours),
        )

    def observe(self, kind: str, outcome: str) -> "Affect":
        if outcome == "failed":
            return replace(
                self, pressure=_clamp(self.pressure + 0.20), mood=_clamp(self.mood - 0.12, -1, 1)
            )
        if outcome != "completed":
            return self
        if kind in {"eat", "eat_noodles", "eat_meal", "meal"}:
            return replace(
                self, hunger=_clamp(self.hunger - 0.38), mood=_clamp(self.mood + 0.12, -1, 1)
            )
        if kind in {"draft", "project", "writing"}:
            return replace(
                self,
                pressure=_clamp(self.pressure - 0.10),
                boredom=_clamp(self.boredom - 0.15),
                mood=_clamp(self.mood + 0.08, -1, 1),
            )
        if kind == "short_rest":
            return replace(self, fatigue=_clamp(self.fatigue - 0.23))
        if kind == "stretch":
            return replace(self, pressure=_clamp(self.pressure - 0.12))
        return self


@dataclass(frozen=True)
class SocialTarget:
    channel_id: str
    conversation_id: str
    allowed: bool
    warmth: float = 0.45
    muted: bool = False
    quiet_hours: bool = False
    last_sent_at: datetime | None = None
    topic_valid_until: datetime | None = None
    recent_sends: int = 0
    incoming: bool = False
    has_conversation_evidence: bool = False
    incoming_event_id: str | None = None
    incoming_sequence: int = 0
    managed_reply: bool = False

    def eligible(self, now: datetime) -> bool:
        return (
            self.allowed
            and not self.muted
            and not self.quiet_hours
            and self.has_conversation_evidence
            and (self.topic_valid_until is None or now < self.topic_valid_until)
            and (
                (self.incoming and self.managed_reply)
                or (
                    self.recent_sends < 3
                    and (
                        self.last_sent_at is None
                        or now - self.last_sent_at >= timedelta(minutes=20)
                    )
                )
            )
        )


@dataclass(frozen=True)
class Thought:
    kind: str
    reason: str
    score: float
    target: SocialTarget | None = None


@dataclass(frozen=True)
class DecisionContext:
    affect: Affect
    now: datetime
    sleep_phase: str = "awake"
    activity: str | None = None
    project_available: bool = False
    food_available: bool = False
    targets: tuple[SocialTarget, ...] = ()
    allow_model: bool = False
    social_only: bool = False


@dataclass(frozen=True)
class Decision:
    action: Thought
    candidates: tuple[Thought, ...]
    executor: str = "rules"
    policy_version: str = POLICY_VERSION


class ModelPort(Protocol):
    def choose(self, candidates: tuple[Thought, ...]) -> int | None:
        """Return an index into policy-filtered choices, or defer to the rules."""


class MockModel:
    """Deterministic local test double. It performs no I/O or model inference."""

    def choose(self, candidates: tuple[Thought, ...]) -> int | None:
        return 0 if candidates else None


def choose_action(context: DecisionContext, model: ModelPort | None = None) -> Decision:
    affect = context.affect
    if context.sleep_phase != "awake":
        wait = Thought("wait", "sleeping", 1.0)
        return Decision(wait, (wait,))
    candidates = [
        Thought("wait", "no_urgent_action", 0.12),
        Thought(
            "read", "quiet_activity", 0.18 + 0.40 * affect.boredom * (1 - affect.social_energy)
        ),
        Thought(
            "rest", "fatigue_or_pressure", 0.15 + 0.35 * affect.fatigue + 0.30 * affect.pressure
        ),
    ]
    if context.food_available:
        candidates.append(Thought("eat", "hunger", max(0.10, affect.hunger)))
    if context.project_available:
        project_score = 0.29 + 0.14 * affect.mood - 0.18 * affect.pressure
        if context.activity == "draft":
            project_score += 0.10
        candidates.append(Thought("work_on_project", "project_continuity", project_score))
    if affect.social_energy >= 0.25:
        for target in context.targets:
            if not target.eligible(context.now) or (
                context.activity in {"game", "gaming"} and not target.incoming
            ):
                continue
            score = (
                0.10
                + 0.31 * affect.social_energy
                + 0.23 * affect.boredom
                + 0.12 * _clamp(target.warmth)
                - 0.29 * affect.pressure
            )
            if target.incoming:
                score += 0.12
            if context.activity in {"game", "gaming", "draft"}:
                score -= 0.30
            candidates.append(Thought("chat_candidate", "scoped_conversation", score, target))
    ranked = tuple(
        sorted(
            candidates,
            key=lambda item: (
                -item.score,
                item.kind,
                item.target.channel_id if item.target else "",
                item.target.conversation_id if item.target else "",
            ),
        )
    )
    if (
        model is not None
        and context.allow_model
        and len(ranked) > 1
        and ranked[0].score - ranked[1].score < 0.06
        and ranked[0].kind not in {"eat", "rest"}
    ):
        close = tuple(item for item in ranked if ranked[0].score - item.score < 0.06)
        # 在只决定是否开口的一轮，阅读和休息都会落为等待。等价的结果无需请求模型区分。
        if context.social_only and all(item.kind != "chat_candidate" for item in close):
            return Decision(ranked[0], ranked)
        selected = model.choose(close)
        if type(selected) is int and 0 <= selected < len(close):
            return Decision(
                close[selected], ranked, "mock_model" if isinstance(model, MockModel) else "model"
            )
    return Decision(ranked[0], ranked)
