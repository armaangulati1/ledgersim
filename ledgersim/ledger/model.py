"""Value types for the ledger: Account, Posting, PostingInstructionBatch.

All money amounts are ``decimal.Decimal``. Floats are never used for money.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from .enums import Direction, Phase, Tside
from .errors import UnbalancedBatchError


@dataclass(frozen=True)
class Account:
    """A ledger account.

    ``currency`` is the account's primary denomination (its default asset).
    ``tside`` fixes the sign convention (see enums.signed_delta).
    """

    id: str
    currency: str
    tside: Tside


@dataclass(frozen=True)
class Posting:
    """A single debit or credit of a positive amount in one asset and phase.

    ``posting_id`` is only needed for pending postings that will later be
    settled or released. When omitted, the ledger assigns a stable id at post
    time.
    """

    account_id: str
    amount: Decimal
    direction: Direction
    asset: str
    phase: Phase = Phase.COMMITTED
    posting_id: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.amount, Decimal):
            raise TypeError("Posting.amount must be a Decimal, never a float")
        if self.amount <= 0:
            raise ValueError("Posting.amount must be a positive Decimal")


@dataclass
class PostingInstructionBatch:
    """A set of postings applied atomically.

    A batch is valid only if, for every asset, total debits equal total credits.
    """

    postings: list[Posting] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)

    def net_by_asset(self) -> dict[str, Decimal]:
        """Return debit-minus-credit totals per asset. Zero everywhere means balanced."""

        net: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        for posting in self.postings:
            if posting.direction == Direction.DEBIT:
                net[posting.asset] += posting.amount
            else:
                net[posting.asset] -= posting.amount
        return dict(net)

    def is_balanced(self) -> bool:
        return all(value == 0 for value in self.net_by_asset().values())

    def validate_balanced(self) -> None:
        if not self.is_balanced():
            imbalances = {
                asset: str(value)
                for asset, value in self.net_by_asset().items()
                if value != 0
            }
            raise UnbalancedBatchError(
                f"batch does not net to zero per asset; imbalance (debit-credit): {imbalances}"
            )


def make_transfer(
    *,
    debit_account: str,
    credit_account: str,
    amount: Decimal,
    asset: str,
    phase: Phase = Phase.COMMITTED,
    posting_id_prefix: str | None = None,
) -> PostingInstructionBatch:
    """Convenience builder for a balanced two-leg transfer.

    Debits one account and credits another for the same amount and asset, which
    is balanced by construction.
    """

    debit_id = f"{posting_id_prefix}:debit" if posting_id_prefix else None
    credit_id = f"{posting_id_prefix}:credit" if posting_id_prefix else None
    return PostingInstructionBatch(
        postings=[
            Posting(debit_account, amount, Direction.DEBIT, asset, phase, debit_id),
            Posting(credit_account, amount, Direction.CREDIT, asset, phase, credit_id),
        ]
    )
