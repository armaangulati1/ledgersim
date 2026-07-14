"""Tests for the SavingsAccount contract and daily accrual."""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

import pytest

from ledgersim.contracts import (
    INTEREST_ACCRUED,
    SavingsAccount,
    run_simulation,
    setup_internal_accounts,
)
from ledgersim.contracts.base import ParamValidationError
from ledgersim.contracts.internal_accounts import EXTERNAL_CASH
from ledgersim.ledger import Account, BalanceSide, Ledger, make_transfer

ASSET = "USD"
FIVE_DP = Decimal("0.00001")
CENTS = Decimal("0.01")


def fresh_ledger() -> Ledger:
    ledger = Ledger()
    ledger.register_account(Account("cust", ASSET, BalanceSide.LIABILITY))
    setup_internal_accounts(ledger, ASSET)
    return ledger


def deposit_on(day: date, amount: Decimal):
    return {
        day: [
            make_transfer(
                debit_account=EXTERNAL_CASH, credit_account="cust", amount=amount, asset=ASSET
            )
        ]
    }


def test_daily_accrual_amount_rounds_to_precision():
    sav = SavingsAccount(account_id="cust", asset=ASSET, apy=Decimal("0.025"))
    # 10000 * 0.025 / 365 = 0.684931506... -> 0.68493 at 5dp
    assert sav.daily_accrual_amount(Decimal("10000")) == Decimal("0.68493")


def test_accrual_reconciles_to_independent_closed_form():
    """30 days of daily accrual on a constant balance equals daily * 30.

    The expected value is computed independently here with Decimal, not by
    calling the accrual code path.
    """

    ledger = fresh_ledger()
    principal = Decimal("10000.00")
    apy = Decimal("0.025")
    # Deposit on Jan 2; run Jan 2..Jan 31 (30 days). payout_day=1 never fires in
    # this window, so accrual is isolated.
    sav = SavingsAccount(account_id="cust", asset=ASSET, apy=apy, payout_day=1)
    result = run_simulation(
        contract=sav,
        ledger=ledger,
        scenario=deposit_on(date(2025, 1, 2), principal),
        start=date(2025, 1, 2),
        end=date(2025, 1, 31),
    )
    assert result.days == 30

    daily = (principal * apy / Decimal(365)).quantize(FIVE_DP, rounding=ROUND_HALF_UP)
    expected_accrued = daily * 30

    assert daily == Decimal("0.68493")
    assert expected_accrued == Decimal("20.54790")
    assert ledger.balance(INTEREST_ACCRUED, ASSET) == expected_accrued


def test_month_boundary_payout_moves_accrued_into_account():
    ledger = fresh_ledger()
    principal = Decimal("10000.00")
    apy = Decimal("0.025")
    sav = SavingsAccount(account_id="cust", asset=ASSET, apy=apy, payout_day=1)
    # Accrue across January.
    run_simulation(
        contract=sav,
        ledger=ledger,
        scenario=deposit_on(date(2025, 1, 2), principal),
        start=date(2025, 1, 2),
        end=date(2025, 1, 31),
    )
    accrued_before = ledger.balance(INTEREST_ACCRUED, ASSET)  # 20.54790 (30 days)

    # Feb 1: one more accrual then payout on the 1st.
    run_simulation(
        contract=sav,
        ledger=ledger,
        scenario={},
        start=date(2025, 2, 1),
        end=date(2025, 2, 1),
    )
    daily = (principal * apy / Decimal(365)).quantize(FIVE_DP, rounding=ROUND_HALF_UP)
    accrued_at_payout = accrued_before + daily  # 31 days total
    expected_payout = accrued_at_payout.quantize(CENTS, rounding=ROUND_HALF_UP)

    assert ledger.balance("cust", ASSET) == principal + expected_payout
    # The sub-cent remainder stays in the accrued account.
    assert ledger.balance(INTEREST_ACCRUED, ASSET) == accrued_at_payout - expected_payout


def test_no_accrual_on_zero_balance():
    ledger = fresh_ledger()
    sav = SavingsAccount(account_id="cust", asset=ASSET, apy=Decimal("0.05"), payout_day=1)
    run_simulation(
        contract=sav,
        ledger=ledger,
        scenario={},
        start=date(2025, 3, 2),
        end=date(2025, 3, 20),
    )
    assert ledger.balance(INTEREST_ACCRUED, ASSET) == Decimal("0")


def test_apy_out_of_range_rejected():
    with pytest.raises(ParamValidationError):
        SavingsAccount(account_id="cust", asset=ASSET, apy=Decimal("1.5"))


def test_apy_required():
    with pytest.raises(ParamValidationError):
        SavingsAccount(account_id="cust", asset=ASSET)


def test_payout_day_out_of_range_rejected():
    with pytest.raises(ParamValidationError):
        SavingsAccount(account_id="cust", asset=ASSET, apy=Decimal("0.02"), payout_day=31)


def test_accrual_precision_parameter_changes_rounding():
    sav2 = SavingsAccount(
        account_id="cust", asset=ASSET, apy=Decimal("0.025"), accrual_precision=2
    )
    # 10000 * 0.025 / 365 = 0.6849... -> 0.68 at 2dp
    assert sav2.daily_accrual_amount(Decimal("10000")) == Decimal("0.68")
