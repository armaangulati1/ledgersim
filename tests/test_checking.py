"""Tests for the CheckingAccount contract: overdraft and monthly fee waiver."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from ledgersim.contracts import (
    FEE_INCOME,
    CheckingAccount,
    run_simulation,
    setup_internal_accounts,
)
from ledgersim.contracts.base import BalanceView
from ledgersim.contracts.internal_accounts import EXTERNAL_CASH
from ledgersim.ledger import (
    Account,
    BalanceSide,
    Direction,
    Ledger,
    Phase,
    Posting,
    PostingBatch,
    make_transfer,
)

ASSET = "USD"


def fresh_ledger() -> Ledger:
    ledger = Ledger()
    ledger.register_account(Account("chk", ASSET, BalanceSide.LIABILITY))
    setup_internal_accounts(ledger, ASSET)
    return ledger


def withdrawal(amount: Decimal):
    return make_transfer(
        debit_account="chk", credit_account=EXTERNAL_CASH, amount=amount, asset=ASSET
    )


def deposit(amount: Decimal):
    return make_transfer(
        debit_account=EXTERNAL_CASH, credit_account="chk", amount=amount, asset=ASSET
    )


# -- overdraft ---------------------------------------------------------------


def test_overdraft_exactly_at_limit_accepted():
    ledger = fresh_ledger()
    chk = CheckingAccount(account_id="chk", asset=ASSET, overdraft_limit=Decimal("100.00"))
    view = BalanceView(ledger)
    response = chk.validate_posting(withdrawal(Decimal("100.00")), view)
    assert response.accepted


def test_overdraft_one_cent_over_rejected():
    ledger = fresh_ledger()
    chk = CheckingAccount(account_id="chk", asset=ASSET, overdraft_limit=Decimal("100.00"))
    view = BalanceView(ledger)
    response = chk.validate_posting(withdrawal(Decimal("100.01")), view)
    assert not response.accepted
    assert "overdraft" in response.reason


def test_overdraft_with_existing_balance():
    ledger = fresh_ledger()
    chk = CheckingAccount(account_id="chk", asset=ASSET, overdraft_limit=Decimal("50.00"))
    ledger.post_batch(deposit(Decimal("200.00")))
    view = BalanceView(ledger)
    # 200 balance, 50 overdraft -> can withdraw up to 250.
    assert chk.validate_posting(withdrawal(Decimal("250.00")), view).accepted
    assert not chk.validate_posting(withdrawal(Decimal("250.01")), view).accepted


def test_outgoing_hold_reduces_overdraft_headroom():
    """An authorized-but-unsettled outgoing hold must count against the limit.

    With an $80 outbound hold in place and a $100 overdraft limit, a further $30
    settled withdrawal breaches the limit only because the hold is counted. The
    same $30 withdrawal without the hold is accepted, which proves the hold is
    the cause of the rejection.
    """

    ledger = fresh_ledger()
    chk = CheckingAccount(account_id="chk", asset=ASSET, overdraft_limit=Decimal("100.00"))

    # Without any hold, a $30 withdrawal from a zero balance is within the limit.
    assert chk.validate_posting(withdrawal(Decimal("30.00")), BalanceView(ledger)).accepted

    # Place an $80 outgoing authorization hold directly on the ledger.
    hold = PostingBatch(
        postings=[
            Posting("chk", Decimal("80.00"), Direction.DEBIT, ASSET, Phase.AUTH_OUTGOING, "h"),
            Posting(
                EXTERNAL_CASH, Decimal("80.00"), Direction.CREDIT, ASSET, Phase.AUTH_OUTGOING, "hb"
            ),
        ]
    )
    ledger.post_batch(hold)
    assert ledger.available_balance("chk", ASSET) == Decimal("-80.00")

    # Now the same $30 withdrawal would take available to -110, past the -100 limit.
    response = chk.validate_posting(withdrawal(Decimal("30.00")), BalanceView(ledger))
    assert not response.accepted
    assert "overdraft" in response.reason

    # A $20 withdrawal lands exactly at -100 and is still accepted.
    assert chk.validate_posting(withdrawal(Decimal("20.00")), BalanceView(ledger)).accepted


def test_within_balance_always_accepted():
    ledger = fresh_ledger()
    chk = CheckingAccount(account_id="chk", asset=ASSET)  # zero overdraft
    ledger.post_batch(deposit(Decimal("500.00")))
    view = BalanceView(ledger)
    assert chk.validate_posting(withdrawal(Decimal("500.00")), view).accepted
    assert not chk.validate_posting(withdrawal(Decimal("500.01")), view).accepted


# -- fee waiver --------------------------------------------------------------


def test_fee_waived_at_exactly_threshold():
    ledger = fresh_ledger()
    chk = CheckingAccount(
        account_id="chk",
        asset=ASSET,
        maintenance_fee=Decimal("5.00"),
        fee_waiver_threshold=Decimal("1500.00"),
    )
    # Constant balance exactly at the threshold across the month.
    run_simulation(
        contract=chk,
        ledger=ledger,
        scenario={date(2025, 4, 1): [deposit(Decimal("1500.00"))]},
        start=date(2025, 4, 1),
        end=date(2025, 4, 30),
    )
    # Fee waived -> no fee income booked.
    assert ledger.balance(FEE_INCOME, ASSET) == Decimal("0")
    assert ledger.balance("chk", ASSET) == Decimal("1500.00")


def test_fee_charged_one_cent_below_threshold():
    ledger = fresh_ledger()
    chk = CheckingAccount(
        account_id="chk",
        asset=ASSET,
        maintenance_fee=Decimal("5.00"),
        fee_waiver_threshold=Decimal("1500.00"),
    )
    run_simulation(
        contract=chk,
        ledger=ledger,
        scenario={date(2025, 4, 1): [deposit(Decimal("1499.99"))]},
        start=date(2025, 4, 1),
        end=date(2025, 4, 30),
    )
    assert ledger.balance(FEE_INCOME, ASSET) == Decimal("5.00")
    assert ledger.balance("chk", ASSET) == Decimal("1499.99") - Decimal("5.00")


def test_average_balance_with_mid_month_swings_waives():
    """Average must clear the threshold even though no single day sits at it.

    Half the month at 1000, half at 2000; the 30-day average is 1500, which is
    exactly the waiver threshold, so the fee is waived.
    """

    ledger = fresh_ledger()
    chk = CheckingAccount(
        account_id="chk",
        asset=ASSET,
        maintenance_fee=Decimal("9.00"),
        fee_waiver_threshold=Decimal("1500.00"),
    )
    scenario = {
        date(2025, 4, 1): [deposit(Decimal("1000.00"))],  # days 1..15 at 1000
        date(2025, 4, 16): [deposit(Decimal("1000.00"))],  # days 16..30 at 2000
    }
    run_simulation(
        contract=chk,
        ledger=ledger,
        scenario=scenario,
        start=date(2025, 4, 1),
        end=date(2025, 4, 30),
    )
    # April: 15 days at 1000 + 15 days at 2000 -> average 1500 -> waived.
    assert ledger.balance(FEE_INCOME, ASSET) == Decimal("0")


def test_average_balance_swings_below_threshold_charges():
    ledger = fresh_ledger()
    chk = CheckingAccount(
        account_id="chk",
        asset=ASSET,
        maintenance_fee=Decimal("9.00"),
        fee_waiver_threshold=Decimal("1500.00"),
    )
    scenario = {
        date(2025, 4, 1): [deposit(Decimal("1000.00"))],  # days 1..15 at 1000
        date(2025, 4, 16): [deposit(Decimal("900.00"))],  # days 16..30 at 1900
    }
    run_simulation(
        contract=chk,
        ledger=ledger,
        scenario=scenario,
        start=date(2025, 4, 1),
        end=date(2025, 4, 30),
    )
    # Average = (15*1000 + 15*1900)/30 = 1450 < 1500 -> fee charged.
    assert ledger.balance(FEE_INCOME, ASSET) == Decimal("9.00")


def test_zero_fee_never_charges():
    ledger = fresh_ledger()
    chk = CheckingAccount(account_id="chk", asset=ASSET)  # default maintenance_fee 0
    run_simulation(
        contract=chk,
        ledger=ledger,
        scenario={date(2025, 4, 1): [deposit(Decimal("10.00"))]},
        start=date(2025, 4, 1),
        end=date(2025, 4, 30),
    )
    assert ledger.balance(FEE_INCOME, ASSET) == Decimal("0")
