"""Tests for Layer 1: the postings ledger core."""

from __future__ import annotations

from decimal import Decimal

import pytest

from ledgersim.ledger import (
    Account,
    BalanceSide,
    Direction,
    Ledger,
    Phase,
    Posting,
    PostingBatch,
    SettlementError,
    UnbalancedBatchError,
    UnknownAccountError,
    UnknownPostingError,
    make_transfer,
    signed_delta,
)


def build_ledger() -> Ledger:
    ledger = Ledger()
    ledger.register_account(Account("cust", "USD", BalanceSide.LIABILITY))
    ledger.register_account(Account("cash", "USD", BalanceSide.ASSET))
    return ledger


def deposit(ledger: Ledger, amount: str) -> None:
    ledger.post_batch(
        make_transfer(
            debit_account="cash",
            credit_account="cust",
            amount=Decimal(amount),
            asset="USD",
        )
    )


# -- sign convention ----------------------------------------------------------


def test_signed_delta_asset_debit_increases():
    assert signed_delta(BalanceSide.ASSET, Direction.DEBIT, Decimal("10")) == Decimal("10")
    assert signed_delta(BalanceSide.ASSET, Direction.CREDIT, Decimal("10")) == Decimal("-10")


def test_signed_delta_liability_credit_increases():
    assert signed_delta(BalanceSide.LIABILITY, Direction.CREDIT, Decimal("10")) == Decimal("10")
    assert signed_delta(BalanceSide.LIABILITY, Direction.DEBIT, Decimal("10")) == Decimal("-10")


# -- posting basics -----------------------------------------------------------


def test_deposit_updates_both_sides():
    ledger = build_ledger()
    deposit(ledger, "1000")
    assert ledger.balance("cust", "USD") == Decimal("1000")
    assert ledger.balance("cash", "USD") == Decimal("1000")


def test_posting_amount_must_be_decimal():
    with pytest.raises(TypeError):
        Posting("cust", 10.0, Direction.CREDIT, "USD")


def test_posting_amount_must_be_positive():
    with pytest.raises(ValueError):
        Posting("cust", Decimal("0"), Direction.CREDIT, "USD")
    with pytest.raises(ValueError):
        Posting("cust", Decimal("-5"), Direction.CREDIT, "USD")


def test_unbalanced_batch_rejected():
    ledger = build_ledger()
    batch = PostingBatch(
        postings=[Posting("cust", Decimal("10"), Direction.CREDIT, "USD")]
    )
    with pytest.raises(UnbalancedBatchError):
        ledger.post_batch(batch)


def test_unbalanced_batch_leaves_ledger_untouched():
    ledger = build_ledger()
    deposit(ledger, "100")
    batch = PostingBatch(
        postings=[Posting("cust", Decimal("10"), Direction.CREDIT, "USD")]
    )
    with pytest.raises(UnbalancedBatchError):
        ledger.post_batch(batch)
    assert ledger.balance("cust", "USD") == Decimal("100")
    assert len(ledger.journal) == 1


def test_balanced_batch_across_two_assets():
    ledger = Ledger()
    ledger.register_account(Account("a", "USD", BalanceSide.ASSET))
    ledger.register_account(Account("b", "USD", BalanceSide.LIABILITY))
    ledger.register_account(Account("c", "EUR", BalanceSide.ASSET))
    ledger.register_account(Account("d", "EUR", BalanceSide.LIABILITY))
    batch = PostingBatch(
        postings=[
            Posting("a", Decimal("10"), Direction.DEBIT, "USD"),
            Posting("b", Decimal("10"), Direction.CREDIT, "USD"),
            Posting("c", Decimal("7"), Direction.DEBIT, "EUR"),
            Posting("d", Decimal("7"), Direction.CREDIT, "EUR"),
        ]
    )
    ledger.post_batch(batch)
    assert ledger.balance("a", "USD") == Decimal("10")
    assert ledger.balance("c", "EUR") == Decimal("7")


def test_batch_balanced_in_one_asset_but_not_another_rejected():
    ledger = Ledger()
    ledger.register_account(Account("a", "USD", BalanceSide.ASSET))
    ledger.register_account(Account("b", "USD", BalanceSide.LIABILITY))
    ledger.register_account(Account("c", "EUR", BalanceSide.ASSET))
    batch = PostingBatch(
        postings=[
            Posting("a", Decimal("10"), Direction.DEBIT, "USD"),
            Posting("b", Decimal("10"), Direction.CREDIT, "USD"),
            Posting("c", Decimal("7"), Direction.DEBIT, "EUR"),
        ]
    )
    with pytest.raises(UnbalancedBatchError):
        ledger.post_batch(batch)


def test_unknown_account_rejected():
    ledger = build_ledger()
    batch = make_transfer(
        debit_account="cash", credit_account="ghost", amount=Decimal("5"), asset="USD"
    )
    with pytest.raises(UnknownAccountError):
        ledger.post_batch(batch)


def test_net_by_asset_reports_imbalance():
    batch = PostingBatch(
        postings=[
            Posting("a", Decimal("10"), Direction.DEBIT, "USD"),
            Posting("b", Decimal("4"), Direction.CREDIT, "USD"),
        ]
    )
    assert batch.net_by_asset() == {"USD": Decimal("6")}
    assert not batch.is_balanced()


# -- pending / settlement / release ------------------------------------------


def pending_hold(ledger: Ledger, amount: str, pid: str) -> None:
    ledger.post_batch(
        PostingBatch(
            postings=[
                Posting("cust", Decimal(amount), Direction.DEBIT, "USD", Phase.AUTH_OUTGOING, pid),
                Posting(
                    "cash", Decimal(amount), Direction.CREDIT, "USD", Phase.AUTH_OUTGOING, pid + "b"
                ),
            ]
        )
    )


def test_pending_hold_moves_available_but_not_committed():
    ledger = build_ledger()
    deposit(ledger, "1000")
    pending_hold(ledger, "200", "h1")
    assert ledger.balance("cust", "USD", Phase.SETTLED) == Decimal("1000")
    assert ledger.balance("cust", "USD", Phase.AUTH_OUTGOING) == Decimal("-200")
    assert ledger.available_balance("cust", "USD") == Decimal("800")


def test_pending_settlement_moves_to_committed():
    ledger = build_ledger()
    deposit(ledger, "1000")
    pending_hold(ledger, "200", "h1")
    ledger.settle("h1")
    ledger.settle("h1b")
    assert ledger.balance("cust", "USD", Phase.SETTLED) == Decimal("800")
    assert ledger.balance("cust", "USD", Phase.AUTH_OUTGOING) == Decimal("0")


def test_partial_settlement():
    ledger = build_ledger()
    deposit(ledger, "1000")
    pending_hold(ledger, "200", "h1")
    ledger.settle("h1", Decimal("50"))
    assert ledger.balance("cust", "USD", Phase.SETTLED) == Decimal("950")
    assert ledger.balance("cust", "USD", Phase.AUTH_OUTGOING) == Decimal("-150")
    ledger.settle("h1")  # remaining 150
    assert ledger.balance("cust", "USD", Phase.AUTH_OUTGOING) == Decimal("0")


def test_pending_release_cancels_without_committing():
    ledger = build_ledger()
    deposit(ledger, "1000")
    pending_hold(ledger, "200", "h1")
    ledger.release("h1")
    ledger.release("h1b")
    assert ledger.balance("cust", "USD", Phase.SETTLED) == Decimal("1000")
    assert ledger.balance("cust", "USD", Phase.AUTH_OUTGOING) == Decimal("0")
    assert ledger.pending_ids() == []


def test_settle_unknown_posting_rejected():
    ledger = build_ledger()
    with pytest.raises(UnknownPostingError):
        ledger.settle("nope")


def test_settle_over_remaining_rejected():
    ledger = build_ledger()
    deposit(ledger, "1000")
    pending_hold(ledger, "200", "h1")
    with pytest.raises(SettlementError):
        ledger.settle("h1", Decimal("500"))


def test_settle_nonpositive_rejected():
    ledger = build_ledger()
    deposit(ledger, "1000")
    pending_hold(ledger, "200", "h1")
    with pytest.raises(SettlementError):
        ledger.settle("h1", Decimal("0"))


def test_duplicate_pending_id_rejected():
    ledger = build_ledger()
    deposit(ledger, "1000")
    pending_hold(ledger, "100", "dup")
    with pytest.raises(SettlementError):
        pending_hold(ledger, "100", "dup")


def test_journal_is_append_only_and_grows():
    ledger = build_ledger()
    assert len(ledger.journal) == 0
    deposit(ledger, "100")
    deposit(ledger, "50")
    assert len(ledger.journal) == 2
    # the returned journal is a copy; mutating it does not affect the ledger
    snapshot = ledger.journal
    snapshot.clear()
    assert len(ledger.journal) == 2
