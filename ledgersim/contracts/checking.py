"""CheckingAccount product contract.

pre_posting_hook enforces an overdraft limit: a batch is rejected when it would
take the committed balance below ``-overdraft_limit``. A balance sitting exactly
at ``-overdraft_limit`` is allowed; one cent further is not.

Once a month, on the last day of the month, a maintenance fee is charged. The
fee is waived when the month's average committed balance is at or above
``fee_waiver_threshold``.

Double-entry:
  fee -> debit customer account, credit fee_income
"""

from __future__ import annotations

import calendar
from datetime import date
from decimal import Decimal

from ..ledger.enums import Direction, Phase, Tside, signed_delta
from ..ledger.model import Posting, PostingInstructionBatch
from .base import BalanceView, Parameter, PostingResponse, ProductContract
from .internal_accounts import FEE_INCOME

APPLY_FEE = "APPLY_FEE"


class CheckingAccount(ProductContract):
    PARAMETERS = {
        "overdraft_limit": Parameter(
            "overdraft_limit",
            Decimal,
            default=Decimal("0"),
            minimum=Decimal("0"),
            description="How far below zero the committed balance may go.",
        ),
        "maintenance_fee": Parameter(
            "maintenance_fee",
            Decimal,
            default=Decimal("0"),
            minimum=Decimal("0"),
            description="Monthly maintenance fee charged on the last day of the month.",
        ),
        "fee_waiver_threshold": Parameter(
            "fee_waiver_threshold",
            Decimal,
            default=Decimal("0"),
            minimum=Decimal("0"),
            description="Average committed balance at or above which the fee is waived.",
        ),
    }
    EVENT_TYPES = [APPLY_FEE]

    def __init__(self, *, account_id: str, asset: str, **params) -> None:
        super().__init__(**params)
        self.account_id = account_id
        self.asset = asset

    # -- hooks ----------------------------------------------------------------

    def pre_posting_hook(
        self, batch: PostingInstructionBatch, balances: BalanceView
    ) -> PostingResponse:
        current = balances.committed(self.account_id, self.asset)
        delta = Decimal("0")
        for posting in batch.postings:
            if posting.account_id == self.account_id and posting.phase == Phase.COMMITTED:
                delta += signed_delta(Tside.LIABILITY, posting.direction, posting.amount)
        projected = current + delta
        limit = -self.params["overdraft_limit"]
        if projected < limit:
            return PostingResponse.reject(
                f"overdraft limit exceeded: projected {projected} below {limit}"
            )
        return PostingResponse.accept()

    def event_schedule(self, event: str, on_date: date) -> bool:
        if event == APPLY_FEE:
            last_day = calendar.monthrange(on_date.year, on_date.month)[1]
            return on_date.day == last_day
        return False

    def scheduled_event_hook(
        self, event: str, on_date: date, balances: BalanceView
    ) -> list[PostingInstructionBatch]:
        if event != APPLY_FEE:
            return []
        fee = self.params["maintenance_fee"]
        if fee <= 0:
            return []
        month_start = date(on_date.year, on_date.month, 1)
        average = balances.average_committed(self.account_id, self.asset, month_start, on_date)
        if average >= self.params["fee_waiver_threshold"]:
            return []  # waived
        batch = PostingInstructionBatch(
            postings=[
                Posting(self.account_id, fee, Direction.DEBIT, self.asset, Phase.COMMITTED),
                Posting(FEE_INCOME, fee, Direction.CREDIT, self.asset, Phase.COMMITTED),
            ],
            metadata={"event": APPLY_FEE},
        )
        return [batch]
