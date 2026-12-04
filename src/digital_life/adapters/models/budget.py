import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from digital_life.adapters.models.policy import POLICIES, Lane, Mode
from digital_life.adapters.storage.model_limits import model_limits
from digital_life.adapters.storage.repository import Repository

BudgetStatus = Literal["reserved", "existing", "deferred"]


def _check_counters(*values: int) -> None:
    if any(type(value) is not int or not 0 <= value <= 2**61 - 1 for value in values):
        raise ValueError("Budget counters must be nonnegative bounded integers")


def _utc(at: datetime) -> datetime:
    if at.utcoffset() is None:
        raise ValueError("A budget timestamp must carry a timezone")
    return at.astimezone(UTC)


@dataclass(frozen=True)
class Estimate:
    tokens: int
    cost_microunits: int = 0

    def __post_init__(self):
        _check_counters(self.tokens, self.cost_microunits)

    def fits(self, available_tokens: int, available_cost: int) -> bool:
        return self.tokens <= available_tokens and self.cost_microunits <= available_cost


@dataclass(frozen=True)
class WindowLimit:
    capacity: Estimate
    reserved_for_human: Estimate = Estimate(0)

    def __post_init__(self):
        if not self.reserved_for_human.fits(self.capacity.tokens, self.capacity.cost_microunits):
            raise ValueError("The human reserve must fit within the window capacity")


@dataclass(frozen=True)
class BudgetLimits:
    round: WindowLimit
    hour: WindowLimit
    day: WindowLimit


@dataclass(frozen=True)
class TokenUsage:
    input_tokens: int
    output_tokens: int
    cached_input_tokens: int = 0
    separate_reasoning_tokens: int = 0
    latency_ms: int = 0

    def __post_init__(self):
        _check_counters(
            self.input_tokens,
            self.output_tokens,
            self.cached_input_tokens,
            self.separate_reasoning_tokens,
            self.latency_ms,
            self.total_tokens,
        )
        if self.cached_input_tokens > self.input_tokens:
            raise ValueError("Cached input tokens must be a subset of input tokens")

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens + self.separate_reasoning_tokens


@dataclass(frozen=True)
class RateCard:
    """Rates in the ledger's currency microunits per million tokens."""

    uncached_input: int = 0
    cached_input: int = 0
    output: int = 0
    separate_reasoning: int = 0

    def __post_init__(self):
        _check_counters(
            self.uncached_input, self.cached_input, self.output, self.separate_reasoning
        )

    def charge(self, usage: TokenUsage) -> int:
        cost = (
            (usage.input_tokens - usage.cached_input_tokens) * self.uncached_input
            + usage.cached_input_tokens * self.cached_input
            + usage.output_tokens * self.output
            + usage.separate_reasoning_tokens * self.separate_reasoning
        )
        amount = (cost + 999_999) // 1_000_000
        _check_counters(amount)
        return amount


@dataclass(frozen=True)
class BudgetRequest:
    request_id: str
    round_id: str
    lane: Lane
    mode: Mode
    capability: str
    scene: str
    model_id: str
    rate_version: str
    estimate: Estimate
    rates: RateCard = RateCard()

    def __post_init__(self):
        fields = (
            self.request_id,
            self.round_id,
            self.capability,
            self.scene,
            self.model_id,
            self.rate_version,
        )
        if any(not value or len(value.encode()) > 512 for value in fields):
            raise ValueError("Budget identifiers must be nonempty and at most 512 UTF-8 bytes")
        if self.lane not in ("background", "human") or self.mode not in POLICIES:
            raise ValueError("Invalid budget mode or lane")


@dataclass(frozen=True)
class Reservation:
    status: BudgetStatus
    reason: str


class BudgetConflictError(Exception):
    """A caller reused an idempotency key for different data or an invalid transition."""


def _day_bounds(day: date, timezone: str) -> tuple[datetime, datetime]:
    zone = ZoneInfo(timezone)
    start = datetime.combine(day, time.min, tzinfo=zone).astimezone(UTC)
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=zone).astimezone(UTC)
    return start, end


class BudgetLedger:
    """A PostgreSQL ledger serializing reservations with the existing character lock."""

    def __init__(self, engine: Engine, limits: BudgetLimits, *, hold_seconds: int = 30) -> None:
        if not 1 <= hold_seconds <= 600:
            raise ValueError("Unstarted authorization must expire within ten minutes")
        self.engine = engine
        self.limits = limits
        self.hold = timedelta(seconds=hold_seconds)

    @contextmanager
    def _locked(self, character_id: str, connection: Connection | None) -> Iterator[Connection]:
        if connection is not None:
            if not connection.in_transaction():
                raise ValueError("An existing budget connection must hold a transaction")
            Repository.lock_stream(connection, character_id)
            yield connection
            return
        with self.engine.begin() as opened:
            Repository.lock_stream(opened, character_id)
            yield opened

    @staticmethod
    def _row(connection: Connection, character_id: str, request_id: str):
        return (
            connection.execute(
                text("""
            SELECT * FROM model_budget_requests
            WHERE character_id = :character_id AND request_id = :request_id
        """),
                {"character_id": character_id, "request_id": request_id},
            )
            .mappings()
            .one_or_none()
        )

    @staticmethod
    def _release_expired(connection: Connection, character_id: str, now: datetime) -> None:
        connection.execute(
            text("""
            UPDATE model_budget_requests SET status = 'cancelled'
            WHERE character_id = :character_id AND status = 'reserved' AND dispatch_by <= :now
        """),
            {"character_id": character_id, "now": now},
        )

    @staticmethod
    def _remaining(
        connection: Connection,
        character_id: str,
        lane: str,
        limit: WindowLimit,
        clause: str,
        params: dict,
    ) -> tuple[int, int]:
        totals = (
            connection.execute(
                text(
                    """
                SELECT
                    COALESCE(SUM(CASE WHEN status = 'settled' THEN actual_tokens
                        ELSE estimated_tokens END), 0) AS total_tokens,
                    COALESCE(SUM(CASE WHEN status = 'settled' THEN actual_cost
                        ELSE estimated_cost END), 0) AS total_cost,
                    COALESCE(SUM(CASE WHEN status = 'settled' THEN actual_tokens
                        ELSE estimated_tokens END) FILTER (WHERE lane = 'background'), 0)
                        AS background_tokens,
                    COALESCE(SUM(CASE WHEN status = 'settled' THEN actual_cost
                        ELSE estimated_cost END) FILTER (WHERE lane = 'background'), 0)
                        AS background_cost
                FROM model_budget_requests
                WHERE character_id = :character_id AND status <> 'cancelled' AND
            """
                    + clause
                ),
                {"character_id": character_id, **params},
            )
            .mappings()
            .one()
        )
        tokens = limit.capacity.tokens - int(totals["total_tokens"])
        cost = limit.capacity.cost_microunits - int(totals["total_cost"])
        if lane == "background":
            tokens = min(
                tokens,
                limit.capacity.tokens
                - limit.reserved_for_human.tokens
                - int(totals["background_tokens"]),
            )
            cost = min(
                cost,
                limit.capacity.cost_microunits
                - limit.reserved_for_human.cost_microunits
                - int(totals["background_cost"]),
            )
        return tokens, cost

    def reserve(
        self,
        character_id: str,
        request: BudgetRequest,
        now: datetime,
        *,
        connection: Connection | None = None,
    ) -> Reservation:
        now = _utc(now)
        with self._locked(character_id, connection) as connection:
            self._release_expired(connection, character_id, now)
            fields = {
                "character_id": character_id,
                "request_id": request.request_id,
                "round_id": request.round_id,
                "lane": request.lane,
                "mode": request.mode,
                "capability": request.capability,
                "scene": request.scene,
                "model_id": request.model_id,
                "rate_version": request.rate_version,
                "rates": asdict(request.rates),
                "estimated_tokens": request.estimate.tokens,
                "estimated_cost": request.estimate.cost_microunits,
            }
            existing = self._row(connection, character_id, request.request_id)
            if existing is not None:
                if any(existing[key] != value for key, value in fields.items()):
                    raise BudgetConflictError(
                        "A model request ID was reused with different parameters"
                    )
                return Reservation("existing", existing["status"])
            # 与 Token / 计费预留共用角色事务，重试和并发调用不会绕过步数上限。
            max_calls = model_limits(connection, character_id)["max_calls_per_round"]
            if request.lane == "background":
                max_calls = min(max_calls, POLICIES[request.mode].background_steps)
            used = connection.execute(
                text("""
                    SELECT count(*) FROM model_budget_requests
                    WHERE character_id=:character AND round_id=:round AND status<>'cancelled'
                """),
                {"character": character_id, "round": request.round_id},
            ).scalar_one()
            if used >= max_calls:
                return Reservation("deferred", "round_calls")
            timezone = Repository.get_state(connection, character_id)["world_timezone"]
            day, tomorrow = _day_bounds(now.astimezone(ZoneInfo(timezone)).date(), timezone)
            hour = now.replace(minute=0, second=0, microsecond=0)
            next_hour = hour + timedelta(hours=1)
            for axis, limit, clause, params in (
                (
                    "round",
                    self.limits.round,
                    "round_id = :round_id",
                    {"round_id": request.round_id},
                ),
                (
                    "hour",
                    self.limits.hour,
                    "reserved_at >= :start AND reserved_at < :end",
                    {"start": hour, "end": next_hour},
                ),
                (
                    "day",
                    self.limits.day,
                    "reserved_at >= :start AND reserved_at < :end",
                    {"start": day, "end": tomorrow},
                ),
            ):
                remaining = self._remaining(
                    connection, character_id, request.lane, limit, clause, params
                )
                if not request.estimate.fits(*remaining):
                    return Reservation("deferred", f"{axis}_capacity")
            connection.execute(
                text("""
                INSERT INTO model_budget_requests (
                    character_id, request_id, round_id, lane, mode, capability, scene, model_id,
                    rate_version, rates, reserved_at, dispatch_by, estimated_tokens,
                    estimated_cost, status
                ) VALUES (
                    :character_id, :request_id, :round_id, :lane, :mode, :capability, :scene, :model_id,
                    :rate_version, CAST(:rates AS jsonb), :now, :deadline, :estimated_tokens,
                    :estimated_cost, 'reserved'
                )
            """),
                {
                    **fields,
                    "rates": json.dumps(fields["rates"]),
                    "now": now,
                    "deadline": min(now + self.hold, next_hour, tomorrow),
                },
            )
            return Reservation("reserved", "authorized")

    def start_request(
        self,
        character_id: str,
        request_id: str,
        now: datetime,
        *,
        connection: Connection | None = None,
    ) -> bool:
        now = _utc(now)
        with self._locked(character_id, connection) as connection:
            self._release_expired(connection, character_id, now)
            result = connection.execute(
                text("""
                UPDATE model_budget_requests SET status = 'started', started_at = :now
                WHERE character_id = :character_id AND request_id = :request_id
                    AND status = 'reserved' AND reserved_at <= :now
            """),
                {"character_id": character_id, "request_id": request_id, "now": now},
            )
            return result.rowcount == 1

    def mark_usage_unknown(
        self,
        character_id: str,
        request_id: str,
        *,
        connection: Connection | None = None,
    ) -> None:
        with self._locked(character_id, connection) as connection:
            connection.execute(
                text("""
                UPDATE model_budget_requests SET status = 'unknown'
                WHERE character_id = :character_id AND request_id = :request_id AND status = 'started'
            """),
                {"character_id": character_id, "request_id": request_id},
            )

    def settle(
        self,
        character_id: str,
        request_id: str,
        receipt_id: str,
        usage: TokenUsage,
        *,
        connection: Connection | None = None,
    ) -> int:
        if not receipt_id or len(receipt_id.encode()) > 512:
            raise ValueError("Usage receipt ID must be nonempty and at most 512 UTF-8 bytes")
        with self._locked(character_id, connection) as connection:
            record = self._row(connection, character_id, request_id)
            if record is None or record["status"] not in ("started", "unknown", "settled"):
                raise BudgetConflictError("Usage can only settle a started model request")
            fields = asdict(usage)
            if record["status"] == "settled":
                if record["receipt_id"] != receipt_id or any(
                    record[key] != value for key, value in fields.items()
                ):
                    raise BudgetConflictError("A model request received conflicting usage evidence")
                return record["actual_cost"]
            if connection.execute(
                text("""
                SELECT request_id FROM model_budget_requests
                WHERE character_id = :character_id AND receipt_id = :receipt_id
            """),
                {"character_id": character_id, "receipt_id": receipt_id},
            ).first():
                raise BudgetConflictError("A usage receipt was reused by a different model request")
            amount = RateCard(**record["rates"]).charge(usage)
            connection.execute(
                text("""
                UPDATE model_budget_requests SET status = 'settled', receipt_id = :receipt_id,
                    input_tokens = :input_tokens, output_tokens = :output_tokens,
                    cached_input_tokens = :cached_input_tokens, latency_ms = :latency_ms,
                    separate_reasoning_tokens = :separate_reasoning_tokens,
                    actual_tokens = :total_tokens, actual_cost = :amount
                WHERE character_id = :character_id AND request_id = :request_id
            """),
                {
                    **fields,
                    "receipt_id": receipt_id,
                    "total_tokens": usage.total_tokens,
                    "amount": amount,
                    "character_id": character_id,
                    "request_id": request_id,
                },
            )
            return amount


def read_daily_usage(
    connection: Connection, character_id: str, day: date, timezone: str
) -> dict[str, str | int]:
    start, end = _day_bounds(day, timezone)
    summary = (
        connection.execute(
            text("""
        SELECT COUNT(*) AS call_count,
            COUNT(*) FILTER (WHERE status <> 'settled') AS unreported_call_count,
            COALESCE(SUM(input_tokens), 0) AS input_tokens,
            COALESCE(SUM(output_tokens), 0) AS output_tokens,
            COALESCE(SUM(cached_input_tokens), 0) AS cached_input_tokens,
            COALESCE(SUM(actual_cost), 0) AS cost_microunits
        FROM model_budget_requests
        WHERE character_id = :character_id AND started_at >= :start AND started_at < :end
    """),
            {"character_id": character_id, "start": start, "end": end},
        )
        .mappings()
        .one()
    )
    return {
        "day": day.isoformat(),
        "timezone": timezone,
        **{key: int(value) for key, value in summary.items()},
    }
