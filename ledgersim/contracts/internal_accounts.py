"""Standard internal accounts so every product posting stays double-entry balanced.

A product never posts a one-legged entry. Interest and fees move between the
customer account and a matching internal account, so the whole ledger always
nets to zero per asset.
"""

from __future__ import annotations

from ..ledger.enums import Tside
from ..ledger.journal import Ledger
from ..ledger.model import Account

# Bank-side accounts used by the shipped products.
INTEREST_EXPENSE = "internal:interest_expense"  # ASSET side: interest the bank incurs
INTEREST_ACCRUED = "internal:interest_accrued"  # LIABILITY: interest owed but not yet paid
FEE_INCOME = "internal:fee_income"  # LIABILITY: fees collected from customers
EXTERNAL_CASH = "internal:external_cash"  # ASSET: counter-leg for external deposits


def setup_internal_accounts(ledger: Ledger, currency: str) -> None:
    """Register the standard internal accounts if they are not already present."""

    definitions = [
        (INTEREST_EXPENSE, Tside.ASSET),
        (INTEREST_ACCRUED, Tside.LIABILITY),
        (FEE_INCOME, Tside.LIABILITY),
        (EXTERNAL_CASH, Tside.ASSET),
    ]
    for account_id, tside in definitions:
        try:
            ledger.account(account_id)
        except Exception:  # noqa: BLE001 - "not registered" is the expected path
            ledger.register_account(Account(account_id, currency, tside))
