"""Standard internal accounts so every product posting stays double-entry balanced.

A product never posts a one-legged entry. Interest and fees move between the
customer account and a matching internal account, so the whole ledger always
nets to zero per asset.
"""

from __future__ import annotations

from ..ledger.enums import BalanceSide
from ..ledger.journal import Ledger
from ..ledger.model import Account

# Bank-side accounts used by the shipped products. The BalanceSide chosen for
# each is its normal balance side, which is an accounting convention rather than
# a claim about what the account represents. Expense and cash accounts are
# debit-normal (the ASSET side); accrued-interest and fee accounts are
# credit-normal (the LIABILITY side).
INTEREST_EXPENSE = "internal:interest_expense"  # debit-normal balancer, not a customer asset
INTEREST_ACCRUED = "internal:interest_accrued"  # credit-normal: interest owed but not yet paid
FEE_INCOME = "internal:fee_income"  # credit-normal: fees collected from customers
EXTERNAL_CASH = "internal:external_cash"  # debit-normal: counter-leg for external deposits


def setup_internal_accounts(ledger: Ledger, currency: str) -> None:
    """Register the standard internal accounts if they are not already present."""

    definitions = [
        (INTEREST_EXPENSE, BalanceSide.ASSET),
        (INTEREST_ACCRUED, BalanceSide.LIABILITY),
        (FEE_INCOME, BalanceSide.LIABILITY),
        (EXTERNAL_CASH, BalanceSide.ASSET),
    ]
    for account_id, side in definitions:
        try:
            ledger.account(account_id)
        except Exception:  # noqa: BLE001 - "not registered" is the expected path
            ledger.register_account(Account(account_id, currency, side))
