"""Tests for the eval scorer using synthetic known-answer runs."""

from __future__ import annotations

from decimal import Decimal

from ledgersim.agent import format_report, score
from ledgersim.contracts.base import MISSING

GOLDEN = [
    {"id": "s1", "expected": {"apy": "0.025", "payout_day": 1, "maintenance_fee": "5"}},
    {"id": "s2", "expected": {"apy": "MISSING", "overdraft_limit": "250"}},
]


def resolved(**overrides):
    """A fully-specified prediction dict with sensible defaults, then overrides."""

    base = {
        "apy": MISSING,
        "accrual_precision": 5,
        "payout_day": 1,
        "overdraft_limit": Decimal("0"),
        "maintenance_fee": Decimal("0"),
        "fee_waiver_threshold": Decimal("0"),
    }
    base.update(overrides)
    return base


def test_perfect_run_scores_full():
    predictions = {
        "s1": resolved(apy=Decimal("0.025"), payout_day=1, maintenance_fee=Decimal("5")),
        "s2": resolved(apy=MISSING, overdraft_limit=Decimal("250")),
    }
    report = score(GOLDEN, predictions)
    assert report.correct_fields == report.total_fields
    assert report.total_fields == 12  # 2 specs * 6 fields
    assert report.accuracy == 1.0
    assert report.misses == []


def test_decimal_equality_ignores_trailing_zeros():
    predictions = {
        "s1": resolved(apy=Decimal("0.0250"), payout_day=1, maintenance_fee=Decimal("5.00")),
        "s2": resolved(apy=MISSING, overdraft_limit=Decimal("250.0")),
    }
    report = score(GOLDEN, predictions)
    assert report.accuracy == 1.0


def test_single_field_miss_is_counted_and_listed():
    predictions = {
        "s1": resolved(apy=Decimal("0.99"), payout_day=1, maintenance_fee=Decimal("5")),
        "s2": resolved(apy=MISSING, overdraft_limit=Decimal("250")),
    }
    report = score(GOLDEN, predictions)
    assert report.correct_fields == 11
    assert len(report.misses) == 1
    miss = report.misses[0]
    assert miss.spec_id == "s1"
    assert miss.field_name == "apy"
    assert miss.expected == Decimal("0.025")
    assert miss.got == Decimal("0.99")


def test_missing_flag_scored_correctly():
    # s2 expects apy MISSING; predicting a number is a miss.
    predictions = {
        "s1": resolved(apy=Decimal("0.025"), payout_day=1, maintenance_fee=Decimal("5")),
        "s2": resolved(apy=Decimal("0.0"), overdraft_limit=Decimal("250")),
    }
    report = score(GOLDEN, predictions)
    assert report.field_accuracy("apy") == 0.5  # s1 right, s2 wrong
    assert any(m.spec_id == "s2" and m.field_name == "apy" for m in report.misses)


def test_absent_prediction_scored_as_all_missing():
    predictions = {
        "s1": resolved(apy=Decimal("0.025"), payout_day=1, maintenance_fee=Decimal("5")),
        # s2 absent entirely
    }
    report = score(GOLDEN, predictions)
    # An absent prediction reads as MISSING for every field. s2 only expects apy
    # to be MISSING; its other fields expect real defaults (payout_day 1,
    # accrual_precision 5, overdraft 250, etc.), so only apy matches.
    s2_correct, s2_total = report.per_spec["s2"]
    assert s2_total == 6
    assert s2_correct == 1  # only apy (MISSING) matches


def test_format_report_is_readable_text():
    predictions = {
        "s1": resolved(apy=Decimal("0.99")),
        "s2": resolved(apy=MISSING, overdraft_limit=Decimal("250")),
    }
    report = score(GOLDEN, predictions)
    text = format_report(report)
    assert "Overall field accuracy" in text
    assert "Per-field accuracy" in text
    assert "apy" in text
