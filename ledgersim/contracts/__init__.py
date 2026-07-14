"""Layer 2: product contracts and the simulation runner."""

from __future__ import annotations

from .base import (
    MISSING,
    BalanceView,
    Parameter,
    ParamValidationError,
    PostingResponse,
    ProductContract,
    validate_params,
)
from .checking import APPLY_FEE, CheckingAccount
from .internal_accounts import (
    EXTERNAL_CASH,
    FEE_INCOME,
    INTEREST_ACCRUED,
    INTEREST_EXPENSE,
    setup_internal_accounts,
)
from .runner import Rejection, SimulationResult, run_simulation
from .savings import ACCRUE_INTEREST, APPLY_INTEREST, SavingsAccount

__all__ = [
    "MISSING",
    "BalanceView",
    "Parameter",
    "ParamValidationError",
    "PostingResponse",
    "ProductContract",
    "validate_params",
    "SavingsAccount",
    "ACCRUE_INTEREST",
    "APPLY_INTEREST",
    "CheckingAccount",
    "APPLY_FEE",
    "run_simulation",
    "SimulationResult",
    "Rejection",
    "setup_internal_accounts",
    "INTEREST_EXPENSE",
    "INTEREST_ACCRUED",
    "FEE_INCOME",
    "EXTERNAL_CASH",
]
