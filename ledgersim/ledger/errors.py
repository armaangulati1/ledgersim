"""Typed errors for the ledger core.

Every failure mode the ledger can hit has its own exception type so callers can
catch precisely rather than parsing message strings.
"""

from __future__ import annotations


class LedgerError(Exception):
    """Base class for all ledger errors."""


class UnbalancedBatchError(LedgerError):
    """A PostingInstructionBatch does not net to zero per asset."""


class UnknownAccountError(LedgerError):
    """A posting references an account that was never registered."""


class UnknownPostingError(LedgerError):
    """A settle or release referenced a pending posting id that does not exist."""


class SettlementError(LedgerError):
    """A settle or release amount was invalid (non-positive or above remaining)."""
