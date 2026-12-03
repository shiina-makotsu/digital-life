from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from digital_life.adapters.models.budget import (
    BudgetConflictError,
    BudgetLedger,
    BudgetLimits,
    BudgetRequest,
    Estimate,
    RateCard,
    TokenUsage,
    WindowLimit,
    read_daily_usage,
)
from digital_life.adapters.models.mock import BudgetedMockModel
from digital_life.cognition.policy import Thought
from digital_life.config import FIXTURE_CHARACTER
from digital_life.runtime.store import RuntimeTransaction

NOW = datetime(2026, 12, 3, 0, 30, tzinfo=UTC)
LIMIT = WindowLimit(Estimate(100), Estimate(40))


def request(identifier, *, lane="background", amount=20, round_id="first"):
    return BudgetRequest(
        request_id=identifier,
        round_id=round_id,
        lane=lane,
        mode="normal",
        capability="brain.decide",
        scene="work",
        model_id="mock",
        rate_version="mock-v1",
        estimate=Estimate(amount),
    )


def test_atomic_reservations_preserve_human_capacity(database):
    _, engine, _, _ = database
    ledger = BudgetLedger(engine, BudgetLimits(WindowLimit(Estimate(200)), LIMIT, LIMIT))

    def reserve(index):
        item = request(f"parallel-{index}")
        return item, ledger.reserve(FIXTURE_CHARACTER, item, NOW)

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(reserve, range(12)))
    authorized = [item for item, result in results if result.status == "reserved"]
    assert len(authorized) == 3
    assert all(
        result.reason == "hour_capacity" for _, result in results if result.status == "deferred"
    )
    assert (
        ledger.reserve(FIXTURE_CHARACTER, request("incoming", lane="human", amount=40), NOW).status
        == "reserved"
    )
    assert (
        ledger.reserve(FIXTURE_CHARACTER, request("overflow", lane="human", amount=1), NOW).status
        == "deferred"
    )

    fresh = BudgetLedger(engine, ledger.limits)
    choice = authorized[0]
    assert fresh.reserve(FIXTURE_CHARACTER, choice, NOW).status == "existing"
    assert fresh.start_request(FIXTURE_CHARACTER, choice.request_id, NOW)
    assert not ledger.start_request(FIXTURE_CHARACTER, choice.request_id, NOW)


def test_unknown_debt_survives_restart_and_late_receipt_is_idempotent(database):
    _, engine, _, _ = database
    limits = BudgetLimits(*(WindowLimit(Estimate(40, 20)) for _ in range(3)))
    ledger = BudgetLedger(engine, limits)
    item = replace(
        request("first", amount=38), estimate=Estimate(38, 18), rates=RateCard(output=1_000_000)
    )
    assert ledger.reserve(FIXTURE_CHARACTER, item, NOW).status == "reserved"
    assert ledger.start_request(FIXTURE_CHARACTER, "first", NOW)
    ledger.mark_usage_unknown(FIXTURE_CHARACTER, "first")
    fresh = BudgetLedger(engine, limits)

    assert (
        fresh.reserve(
            FIXTURE_CHARACTER, request("blocked", amount=3), NOW + timedelta(minutes=1)
        ).status
        == "deferred"
    )
    with engine.connect() as connection:
        unknown = read_daily_usage(connection, FIXTURE_CHARACTER, NOW.date(), "Asia/Shanghai")
    assert unknown["call_count"] == unknown["unreported_call_count"] == 1
    assert unknown["input_tokens"] == unknown["cost_microunits"] == 0

    usage = TokenUsage(8, 10, cached_input_tokens=1, latency_ms=25)
    assert fresh.settle(FIXTURE_CHARACTER, "first", "receipt-1", usage) == 10
    assert ledger.settle(FIXTURE_CHARACTER, "first", "receipt-1", usage) == 10
    with pytest.raises(BudgetConflictError):
        ledger.settle(FIXTURE_CHARACTER, "first", "receipt-1", replace(usage, output_tokens=9))
    with pytest.raises(BudgetConflictError):
        ledger.reserve(FIXTURE_CHARACTER, replace(item, scene="different"), NOW)
    assert (
        fresh.reserve(FIXTURE_CHARACTER, request("block-lifted", amount=20), NOW).status
        == "reserved"
    )
    with engine.connect() as connection:
        settled = read_daily_usage(connection, FIXTURE_CHARACTER, NOW.date(), "Asia/Shanghai")
    assert settled["call_count"] == 1 and settled["unreported_call_count"] == 0
    assert settled["input_tokens"] == 8 and settled["output_tokens"] == 10
    assert settled["cached_input_tokens"] == 1 and settled["cost_microunits"] == 10


def test_expired_reservation_cannot_dispatch_into_next_window(database):
    _, engine, _, _ = database
    limits = BudgetLimits(WindowLimit(Estimate(20)), LIMIT, LIMIT)
    ledger = BudgetLedger(engine, limits)
    boundary = datetime(2026, 12, 3, 16, tzinfo=UTC)
    before = boundary - timedelta(seconds=1)

    assert ledger.reserve(FIXTURE_CHARACTER, request("prev-day"), before).status == "reserved"
    assert (
        ledger.reserve(FIXTURE_CHARACTER, request("round-overflow", amount=1), before).reason
        == "round_capacity"
    )
    assert not ledger.start_request(FIXTURE_CHARACTER, "prev-day", boundary)
    assert ledger.reserve(FIXTURE_CHARACTER, request("next-day"), boundary).status == "reserved"
    assert ledger.start_request(FIXTURE_CHARACTER, "next-day", boundary)
    with engine.connect() as connection:
        yesterday = read_daily_usage(connection, FIXTURE_CHARACTER, NOW.date(), "Asia/Shanghai")
        today = read_daily_usage(
            connection, FIXTURE_CHARACTER, NOW.date() + timedelta(days=1), "Asia/Shanghai"
        )
    assert yesterday["call_count"] == 0
    assert today["call_count"] == 1


def test_local_mock_records_usage_in_the_existing_worker_transaction(database):
    _, engine, _, _ = database
    candidates = (Thought("read", "quiet", 0.3), Thought("wait", "quiet", 0.29))
    with engine.begin() as connection:
        transaction = RuntimeTransaction(connection, FIXTURE_CHARACTER, NOW)
        eco = BudgetedMockModel(connection, transaction.character, "eco", NOW)
        normal = BudgetedMockModel(connection, transaction.character, "normal", NOW)

        assert eco.choose(candidates) is None
        assert normal.choose(candidates) == 0
        assert normal.choose(candidates) is None
        usage = read_daily_usage(connection, FIXTURE_CHARACTER, NOW.date(), "Asia/Shanghai")

    assert usage["call_count"] == 1 and usage["unreported_call_count"] == 0
    assert usage["cost_microunits"] == 0 and usage["input_tokens"] > 0
