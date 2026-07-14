"""CheckingAccount product contract.

validate_posting enforces an overdraft limit: a batch is rejected when it would
take the available balance below ``-overdraft_limit``. Available balance is the
settled balance net of outgoing authorization holds, so an unsettled hold
reduces the spending headroom. A balance sitting exactly at ``-overdraft_limit``
is allowed; one cent further is not.

Once a month, on the last day of the month, a maintenance fee is charged. The
fee is waived when the month's average settled balance is at or above
``fee_waiver_threshold``.

Double-entry:
  fee -> debit customer account, credit fee_income
"""

from __future__ import annotations

import calendar
from datetime import date
from decimal import Decimal

from ..ledger.enums import BalanceSide, Direction, Phase, signed_delta
from ..ledger.model import Posting, PostingBatch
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
            description="How far below zero the available balance may go.",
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
            description="Average settled balance at or above which the fee is waived.",
        ),
    }
    EVENT_TYPES = [APPLY_FEE]

    def __init__(self, *, account_id: str, asset: str, **params) -> None:
        super().__init__(**params)
        self.account_id = account_id
        self.asset = asset

    # -- hooks ----------------------------------------------------------------

    def validate_posting(
        self, batch: PostingBatch, balances: BalanceView
    ) -> PostingResponse:
        # Use available balance (settled net of outgoing holds), so an
        # authorized-but-unsettled hold already reduces the headroom this new
        # batch is measured against.
        current = balances.available(self.account_id, self.asset)
        delta = Decimal("0")
        for posting in batch.postings:
            if posting.account_id == self.account_id and posting.phase in (
                Phase.SETTLED,
                Phase.AUTH_OUTGOING,
            ):
                delta += signed_delta(BalanceSide.LIABILITY, posting.direction, posting.amount)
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

    def on_scheduled_event(
        self, event: str, on_date: date, balances: BalanceView
    ) -> list[PostingBatch]:
        if event != APPLY_FEE:
            return []
        fee = self.params["maintenance_fee"]
        if fee <= 0:
            return []
        month_start = date(on_date.year, on_date.month, 1)
        average = balances.average_settled(self.account_id, self.asset, month_start, on_date)
        if average >= self.params["fee_waiver_threshold"]:
            return []  # waived
        batch = PostingBatch(
            postings=[
                Posting(self.account_id, fee, Direction.DEBIT, self.asset, Phase.SETTLED),
                Posting(FEE_INCOME, fee, Direction.CREDIT, self.asset, Phase.SETTLED),
            ],
            metadata={"event": APPLY_FEE},
        )
        return [batch]
