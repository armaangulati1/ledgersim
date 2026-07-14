"""Core enumerations for the postings ledger.

Sign convention (double-entry, documented once here and relied on everywhere):

Every posting is either a DEBIT or a CREDIT of a positive amount. A journal
entry (a PostingInstructionBatch) balances when, per asset, the sum of debit
amounts equals the sum of credit amounts. That balancing rule is independent of
the account types involved.

How a posting changes an account's "net balance" depends on the account's
T-side (``Tside``):

  ASSET  accounts increase on a DEBIT and decrease on a CREDIT.
  LIABILITY accounts increase on a CREDIT and decrease on a DEBIT.

So a customer deposit account modelled as a LIABILITY (the bank owes the
customer their money) goes up when it is credited, which matches intuition: a
deposit credits the customer.
"""

from __future__ import annotations

from enum import Enum


class Tside(str, Enum):
    """Which side of the ledger an account naturally increases on."""

    ASSET = "ASSET"
    LIABILITY = "LIABILITY"


class Direction(str, Enum):
    """A single posting is either a debit or a credit."""

    DEBIT = "DEBIT"
    CREDIT = "CREDIT"


class Phase(str, Enum):
    """Balance phase for a posting.

    PENDING_OUT and PENDING_IN model authorised-but-not-settled movements (an
    outgoing or incoming hold). COMMITTED is settled money.
    """

    PENDING_OUT = "PENDING_OUT"
    PENDING_IN = "PENDING_IN"
    COMMITTED = "COMMITTED"


def signed_delta(tside: Tside, direction: Direction, amount):
    """Return the change to an account's net balance for a posting.

    The result uses the account's natural direction: a positive number means the
    account's net balance increases.
    """

    increases = (tside == Tside.ASSET and direction == Direction.DEBIT) or (
        tside == Tside.LIABILITY and direction == Direction.CREDIT
    )
    return amount if increases else -amount
