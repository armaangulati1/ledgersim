"""Tests for the simulation runner: scheduling, month lengths, leap days, rejections."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from ledgersim.contracts import (
    APPLY_FEE,
    CheckingAccount,
    SavingsAccount,
    run_simulation,
    setup_internal_accounts,
)
from ledgersim.contracts.internal_accounts import EXTERNAL_CASH
from ledgersim.contracts.savings import ACCRUE_INTEREST, APPLY_INTEREST
from ledgersim.ledger import Account, BalanceSide, Ledger, make_transfer

ASSET = "USD"


def checking_ledger() -> Ledger:
    ledger = Ledger()
    ledger.register_account(Account("chk", ASSET, BalanceSide.LIABILITY))
    setup_internal_accounts(ledger, ASSET)
    return ledger


def test_end_before_start_rejected():
    ledger = checking_ledger()
    chk = CheckingAccount(account_id="chk", asset=ASSET)
    with pytest.raises(ValueError):
        run_simulation(
            contract=chk,
            ledger=ledger,
            scenario={},
            start=date(2025, 2, 10),
            end=date(2025, 2, 1),
        )


def test_fee_event_fires_on_leap_day_in_leap_year():
    ledger = checking_ledger()
    chk = CheckingAccount(account_id="chk", asset=ASSET, maintenance_fee=Decimal("5.00"))
    result = run_simulation(
        contract=chk,
        ledger=ledger,
        scenario={},
        start=date(2024, 2, 1),
        end=date(2024, 2, 29),
    )
    fee_days = [d for (d, e) in result.events_fired if e == APPLY_FEE]
    assert fee_days == [date(2024, 2, 29)]


def test_fee_event_fires_on_28th_in_non_leap_year():
    ledger = checking_ledger()
    chk = CheckingAccount(account_id="chk", asset=ASSET, maintenance_fee=Decimal("5.00"))
    result = run_simulation(
        contract=chk,
        ledger=ledger,
        scenario={},
        start=date(2025, 2, 1),
        end=date(2025, 2, 28),
    )
    fee_days = [d for (d, e) in result.events_fired if e == APPLY_FEE]
    assert fee_days == [date(2025, 2, 28)]


def test_fee_fires_once_per_month_over_multiple_months():
    ledger = checking_ledger()
    chk = CheckingAccount(account_id="chk", asset=ASSET, maintenance_fee=Decimal("5.00"))
    result = run_simulation(
        contract=chk,
        ledger=ledger,
        scenario={},
        start=date(2025, 1, 1),
        end=date(2025, 3, 31),
    )
    fee_days = [d for (d, e) in result.events_fired if e == APPLY_FEE]
    assert fee_days == [date(2025, 1, 31), date(2025, 2, 28), date(2025, 3, 31)]


def test_accrual_fires_every_day_payout_once():
    ledger = Ledger()
    ledger.register_account(Account("cust", ASSET, BalanceSide.LIABILITY))
    setup_internal_accounts(ledger, ASSET)
    sav = SavingsAccount(account_id="cust", asset=ASSET, apy=Decimal("0.02"), payout_day=15)
    result = run_simulation(
        contract=sav,
        ledger=ledger,
        scenario={},
        start=date(2025, 6, 1),
        end=date(2025, 6, 30),
    )
    accrue_days = [d for (d, e) in result.events_fired if e == ACCRUE_INTEREST]
    payout_days = [d for (d, e) in result.events_fired if e == APPLY_INTEREST]
    assert len(accrue_days) == 30
    assert payout_days == [date(2025, 6, 15)]


def test_rejected_external_posting_is_recorded_and_not_applied():
    ledger = checking_ledger()
    chk = CheckingAccount(account_id="chk", asset=ASSET, overdraft_limit=Decimal("0"))
    over_withdrawal = make_transfer(
        debit_account="chk", credit_account=EXTERNAL_CASH, amount=Decimal("50.00"), asset=ASSET
    )
    result = run_simulation(
        contract=chk,
        ledger=ledger,
        scenario={date(2025, 5, 3): [over_withdrawal]},
        start=date(2025, 5, 1),
        end=date(2025, 5, 5),
    )
    assert len(result.rejections) == 1
    assert result.rejections[0].on_date == date(2025, 5, 3)
    assert ledger.balance("chk", ASSET) == Decimal("0")
