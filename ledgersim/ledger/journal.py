"""The Ledger: an append-only journal with phased balance tracking.

The ledger is deterministic and does no I/O. Every accepted batch is appended to
an immutable journal, and per-(account, asset, phase) net balances are updated
in step. Pending postings can later be settled (moved to COMMITTED) or released
(cancelled).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from .enums import Direction, Phase, Tside, signed_delta
from .errors import SettlementError, UnknownAccountError, UnknownPostingError
from .model import Account, PostingInstructionBatch


@dataclass
class JournalEntry:
    """An immutable record of something that happened to the ledger."""

    seq: int
    kind: str  # "BATCH", "SETTLE", or "RELEASE"
    batch: PostingInstructionBatch | None = None
    detail: dict = field(default_factory=dict)


@dataclass
class _PendingRecord:
    posting_id: str
    account_id: str
    asset: str
    amount: Decimal
    direction: Direction
    phase: Phase
    remaining: Decimal


class Ledger:
    """Append-only, phase-aware double-entry ledger."""

    def __init__(self) -> None:
        self._accounts: dict[str, Account] = {}
        self._journal: list[JournalEntry] = []
        self._balances: dict[tuple[str, str, Phase], Decimal] = {}
        self._pending: dict[str, _PendingRecord] = {}
        self._seq = 0

    # -- account registration -------------------------------------------------

    def register_account(self, account: Account) -> Account:
        self._accounts[account.id] = account
        return account

    def account(self, account_id: str) -> Account:
        try:
            return self._accounts[account_id]
        except KeyError as exc:
            raise UnknownAccountError(f"account not registered: {account_id!r}") from exc

    # -- posting --------------------------------------------------------------

    def post_batch(self, batch: PostingInstructionBatch) -> JournalEntry:
        """Validate and apply a batch. Raises UnbalancedBatchError if it does not net to zero."""

        batch.validate_balanced()
        # Fail before mutating if any account is unknown (keeps the ledger consistent).
        for posting in batch.postings:
            self.account(posting.account_id)

        self._seq += 1
        entry = JournalEntry(seq=self._seq, kind="BATCH", batch=batch)
        self._journal.append(entry)

        for index, posting in enumerate(batch.postings):
            account = self.account(posting.account_id)
            delta = signed_delta(account.tside, posting.direction, posting.amount)
            self._add(posting.account_id, posting.asset, posting.phase, delta)

            if posting.phase in (Phase.PENDING_OUT, Phase.PENDING_IN):
                pid = posting.posting_id or f"e{entry.seq}:{index}"
                if pid in self._pending:
                    raise SettlementError(f"duplicate pending posting id: {pid!r}")
                self._pending[pid] = _PendingRecord(
                    posting_id=pid,
                    account_id=posting.account_id,
                    asset=posting.asset,
                    amount=posting.amount,
                    direction=posting.direction,
                    phase=posting.phase,
                    remaining=posting.amount,
                )
        return entry

    # -- settlement / release -------------------------------------------------

    def settle(self, posting_id: str, amount: Decimal | None = None) -> JournalEntry:
        """Move ``amount`` of a pending posting from its pending phase to COMMITTED.

        ``amount`` defaults to the full remaining pending amount.
        """

        record, amt = self._take_pending(posting_id, amount)
        account = self.account(record.account_id)
        delta = signed_delta(account.tside, record.direction, amt)
        self._add(record.account_id, record.asset, record.phase, -delta)
        self._add(record.account_id, record.asset, Phase.COMMITTED, delta)
        return self._log_pending_change("SETTLE", record, amt)

    def release(self, posting_id: str, amount: Decimal | None = None) -> JournalEntry:
        """Cancel ``amount`` of a pending posting. Nothing moves to COMMITTED."""

        record, amt = self._take_pending(posting_id, amount)
        account = self.account(record.account_id)
        delta = signed_delta(account.tside, record.direction, amt)
        self._add(record.account_id, record.asset, record.phase, -delta)
        return self._log_pending_change("RELEASE", record, amt)

    def _take_pending(
        self, posting_id: str, amount: Decimal | None
    ) -> tuple[_PendingRecord, Decimal]:
        record = self._pending.get(posting_id)
        if record is None:
            raise UnknownPostingError(f"no live pending posting with id {posting_id!r}")
        amt = record.remaining if amount is None else amount
        if not isinstance(amt, Decimal):
            raise TypeError("settle/release amount must be a Decimal")
        if amt <= 0 or amt > record.remaining:
            raise SettlementError(
                f"amount {amt} out of range for pending {posting_id!r} "
                f"(remaining {record.remaining})"
            )
        record.remaining -= amt
        if record.remaining == 0:
            del self._pending[posting_id]
        return record, amt

    # -- queries --------------------------------------------------------------

    def balance(
        self, account_id: str, asset: str, phase: Phase = Phase.COMMITTED
    ) -> Decimal:
        return self._balances.get((account_id, asset, phase), Decimal("0"))

    def available_balance(self, account_id: str, asset: str) -> Decimal:
        """Committed balance reduced by any outgoing pending holds.

        For a LIABILITY customer account, an outgoing hold (PENDING_OUT credited
        away) already lowers the pending phase balance, so available spendable
        money is committed plus the (negative) pending-out contribution.
        """

        committed = self.balance(account_id, asset, Phase.COMMITTED)
        pending_out = self.balance(account_id, asset, Phase.PENDING_OUT)
        return committed + pending_out

    @property
    def journal(self) -> list[JournalEntry]:
        return list(self._journal)

    @property
    def accounts(self) -> list[Account]:
        return list(self._accounts.values())

    def pending_ids(self) -> list[str]:
        return list(self._pending)

    # -- internals ------------------------------------------------------------

    def _add(self, account_id: str, asset: str, phase: Phase, delta: Decimal) -> None:
        key = (account_id, asset, phase)
        self._balances[key] = self._balances.get(key, Decimal("0")) + delta

    def _log_pending_change(
        self, kind: str, record: _PendingRecord, amount: Decimal
    ) -> JournalEntry:
        self._seq += 1
        entry = JournalEntry(
            seq=self._seq,
            kind=kind,
            detail={
                "posting_id": record.posting_id,
                "account_id": record.account_id,
                "asset": record.asset,
                "amount": str(amount),
            },
        )
        self._journal.append(entry)
        return entry


def new_liability_account(ledger: Ledger, account_id: str, currency: str) -> Account:
    return ledger.register_account(Account(account_id, currency, Tside.LIABILITY))


def new_asset_account(ledger: Ledger, account_id: str, currency: str) -> Account:
    return ledger.register_account(Account(account_id, currency, Tside.ASSET))
