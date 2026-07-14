"""Deterministic day-by-day simulation runner.

Given a contract, a ledger, a scenario of external postings keyed by date, and a
date range, the runner walks each day in order and, for that day:

  1. applies the day's external postings, each gated by validate_posting;
  2. records the end-of-day settled balance of every account (this feeds the
     month-average calculation used by fee waivers);
  3. fires every scheduled event that is due that day, posting the batches the
     contract emits.

There is no randomness and no I/O, so a scenario always produces the same result.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from ..ledger.enums import Phase
from ..ledger.journal import Ledger
from ..ledger.model import PostingBatch
from .base import BalanceView, ProductContract


@dataclass
class Rejection:
    on_date: date
    reason: str
    batch: PostingBatch


@dataclass
class SimulationResult:
    days: int
    rejections: list[Rejection] = field(default_factory=list)
    events_fired: list[tuple[date, str]] = field(default_factory=list)


def _daterange(start: date, end: date):
    day = start
    while day <= end:
        yield day
        day += timedelta(days=1)


def run_simulation(
    *,
    contract: ProductContract,
    ledger: Ledger,
    scenario: dict[date, list[PostingBatch]] | None,
    start: date,
    end: date,
) -> SimulationResult:
    """Run ``contract`` against ``ledger`` from ``start`` to ``end`` inclusive."""

    if end < start:
        raise ValueError("end date must not be before start date")

    scenario = scenario or {}
    history: dict[tuple[str, str], dict[date, Decimal]] = {}
    view = BalanceView(ledger, history)
    result = SimulationResult(days=0)

    for day in _daterange(start, end):
        result.days += 1

        # 1. external postings, gated by the contract's validate_posting.
        for batch in scenario.get(day, []):
            response = contract.validate_posting(batch, view)
            if response.accepted:
                ledger.post_batch(batch)
            else:
                result.rejections.append(Rejection(day, response.reason or "rejected", batch))

        # 2. record end-of-day settled balances for every account.
        for account in ledger.accounts:
            key = (account.id, account.currency)
            history.setdefault(key, {})[day] = ledger.balance(
                account.id, account.currency, Phase.SETTLED
            )

        # 3. scheduled events due today, in the contract's declared order.
        for event in contract.EVENT_TYPES:
            if contract.event_schedule(event, day):
                result.events_fired.append((day, event))
                for batch in contract.on_scheduled_event(event, day, view):
                    ledger.post_batch(batch)

    return result
