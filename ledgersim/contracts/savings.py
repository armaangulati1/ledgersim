"""SavingsAccount product contract.

Interest accrues daily on the settled balance at APY / 365, each daily amount
rounded to ``accrual_precision`` decimal places (default 5). Accrued interest is
paid into the customer account monthly on ``payout_day``, rounded to cents.

Day-count convention: Actual/365 Fixed. Every day accrues APY / 365 and leap
years are not special-cased, so a 366-day year accrues one extra day of interest.

Double-entry:
  accrual  -> debit  interest_expense, credit interest_accrued
  payout   -> debit  interest_accrued, credit customer account
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from ..ledger.enums import Direction, Phase
from ..ledger.model import Posting, PostingBatch
from .base import BalanceView, Parameter, ProductContract
from .internal_accounts import INTEREST_ACCRUED, INTEREST_EXPENSE

DAYS_PER_YEAR = Decimal("365")
CENTS = Decimal("0.01")

ACCRUE_INTEREST = "ACCRUE_INTEREST"
APPLY_INTEREST = "APPLY_INTEREST"


class SavingsAccount(ProductContract):
    PARAMETERS = {
        "apy": Parameter(
            "apy",
            Decimal,
            minimum=Decimal("0"),
            maximum=Decimal("1"),
            description="Annual percentage yield as a fraction (0.025 means 2.5%).",
        ),
        "accrual_precision": Parameter(
            "accrual_precision",
            int,
            default=5,
            minimum=0,
            maximum=10,
            description="Decimal places each daily accrual amount is rounded to.",
        ),
        "payout_day": Parameter(
            "payout_day",
            int,
            default=1,
            minimum=1,
            maximum=28,
            description="Day of month accrued interest is paid into the account.",
        ),
    }
    EVENT_TYPES = [ACCRUE_INTEREST, APPLY_INTEREST]

    def __init__(self, *, account_id: str, asset: str, **params) -> None:
        super().__init__(**params)
        self.account_id = account_id
        self.asset = asset

    # -- helpers --------------------------------------------------------------

    @property
    def _accrual_quantum(self) -> Decimal:
        places = self.params["accrual_precision"]
        return Decimal(1).scaleb(-places)  # 5 -> Decimal("0.00001")

    def daily_accrual_amount(self, balance: Decimal) -> Decimal:
        """Interest accrued for one day on ``balance`` (rounded to accrual precision)."""

        raw = balance * self.params["apy"] / DAYS_PER_YEAR
        return raw.quantize(self._accrual_quantum, rounding=ROUND_HALF_UP)

    # -- schedule -------------------------------------------------------------

    def event_schedule(self, event: str, on_date: date) -> bool:
        if event == ACCRUE_INTEREST:
            return True  # every day
        if event == APPLY_INTEREST:
            return on_date.day == self.params["payout_day"]
        return False

    # -- hooks ----------------------------------------------------------------

    def on_scheduled_event(
        self, event: str, on_date: date, balances: BalanceView
    ) -> list[PostingBatch]:
        if event == ACCRUE_INTEREST:
            return self._accrue(balances)
        if event == APPLY_INTEREST:
            return self._apply(balances)
        return []

    def _accrue(self, balances: BalanceView) -> list[PostingBatch]:
        balance = balances.settled(self.account_id, self.asset)
        amount = self.daily_accrual_amount(balance)
        if amount <= 0:
            return []
        batch = PostingBatch(
            postings=[
                Posting(INTEREST_EXPENSE, amount, Direction.DEBIT, self.asset, Phase.SETTLED),
                Posting(INTEREST_ACCRUED, amount, Direction.CREDIT, self.asset, Phase.SETTLED),
            ],
            metadata={"event": ACCRUE_INTEREST},
        )
        return [batch]

    def _apply(self, balances: BalanceView) -> list[PostingBatch]:
        accrued = balances.settled(INTEREST_ACCRUED, self.asset)
        payout = accrued.quantize(CENTS, rounding=ROUND_HALF_UP)
        if payout <= 0:
            return []
        batch = PostingBatch(
            postings=[
                Posting(INTEREST_ACCRUED, payout, Direction.DEBIT, self.asset, Phase.SETTLED),
                Posting(self.account_id, payout, Direction.CREDIT, self.asset, Phase.SETTLED),
            ],
            metadata={"event": APPLY_INTEREST},
        )
        return [batch]
