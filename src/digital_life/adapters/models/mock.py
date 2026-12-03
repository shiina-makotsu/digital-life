from datetime import datetime
from time import perf_counter_ns
from uuid import uuid4

from sqlalchemy.engine import Connection

from digital_life.adapters.models.budget import (
    BudgetLedger,
    BudgetLimits,
    BudgetRequest,
    Estimate,
    TokenUsage,
    WindowLimit,
)
from digital_life.adapters.models.policy import Mode, Task, plan_call
from digital_life.cognition.policy import MockModel, Thought

MOCK_LIMITS = BudgetLimits(
    round=WindowLimit(Estimate(180), Estimate(60)),
    hour=WindowLimit(Estimate(800), Estimate(300)),
    day=WindowLimit(Estimate(5_000), Estimate(2_000)),
)
SIMULATED_TOKENS_PER_CANDIDATE = 12


class BudgetedMockModel(MockModel):
    """Attach simulated usage to a local, policy-filtered ambiguous decision."""

    def __init__(
        self,
        connection: Connection,
        character_id: str,
        mode: Mode,
        now: datetime,
        *,
        limits: BudgetLimits = MOCK_LIMITS,
    ) -> None:
        self.connection = connection
        self.character_id = character_id
        self.mode = mode
        self.now = now
        self.ledger = BudgetLedger(connection.engine, limits)
        self.request_id = uuid4().hex

    def choose(self, candidates: tuple[Thought, ...]) -> int | None:
        if not candidates:
            return None
        human = any(
            thought.target is not None and thought.target.incoming for thought in candidates
        )
        task = Task(
            capability="brain.decide",
            scene="incoming_chat" if human else "autonomous_choice",
            lane="human" if human else "background",
            needs_model=True,
        )
        plan = plan_call(
            self.mode, task, available=("brain.decide",), required_by_activity=("brain.decide",)
        )
        if plan.execution != "mock_model":
            return None

        input_tokens = len(candidates) * SIMULATED_TOKENS_PER_CANDIDATE
        request = BudgetRequest(
            request_id=self.request_id,
            round_id=self.request_id,
            lane=task.lane,
            mode=self.mode,
            capability=task.capability,
            scene=task.scene,
            model_id="fixture-choice-v1",
            rate_version="mock-zero-v1",
            estimate=Estimate(input_tokens + 1),
        )
        reserve = self.ledger.reserve(
            self.character_id, request, self.now, connection=self.connection
        )
        if reserve.status != "reserved" or not self.ledger.start_request(
            self.character_id, self.request_id, self.now, connection=self.connection
        ):
            return None
        started_ns = perf_counter_ns()
        selected = super().choose(candidates)
        usage = TokenUsage(
            input_tokens,
            int(selected is not None),
            latency_ms=(perf_counter_ns() - started_ns) // 1_000_000,
        )
        self.ledger.settle(
            self.character_id,
            self.request_id,
            f"mock:{self.request_id}",
            usage,
            connection=self.connection,
        )
        return selected
