"""Layer 2 base abstractions: parameters, hooks, balance views, responses.

A ProductContract declares typed parameters and implements two hooks, mirroring
the smart-contract-on-a-ledger pattern that cloud-native core banking platforms
use:

  validate_posting       decides whether an incoming batch is allowed.
  on_scheduled_event   emits its own balanced batches on a schedule
                         (for example daily interest accrual or a monthly fee).

Nothing here talks to a network or a disk. Parameter validation is shared with
the agent layer so the same rules that build a contract also guard the values an
LLM proposes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from ..ledger.enums import Phase
from ..ledger.journal import Ledger
from ..ledger.model import PostingBatch


class ParamValidationError(ValueError):
    """A parameter value was the wrong type, out of range, or unexpected."""


class _Missing:
    """Sentinel for a parameter the extractor could not fill and that has no default."""

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __repr__(self) -> str:
        return "MISSING"

    def __bool__(self) -> bool:
        return False


MISSING = _Missing()

# Value the extractor emits to say "this field is absent from the text".
MISSING_TOKEN = "MISSING"


@dataclass(frozen=True)
class Parameter:
    """A declared, typed contract parameter with an optional default and range."""

    name: str
    kind: type  # Decimal, int, or str
    default: object = MISSING
    minimum: object = None
    maximum: object = None
    description: str = ""

    @property
    def required(self) -> bool:
        return self.default is MISSING


def _coerce(param: Parameter, value):
    """Convert ``value`` to the parameter's type, rejecting floats for money/ints."""

    if param.kind is Decimal:
        if isinstance(value, bool):
            raise ParamValidationError(f"{param.name}: bool is not a valid Decimal")
        if isinstance(value, float):
            raise ParamValidationError(
                f"{param.name}: float is not allowed for money; pass a str or Decimal"
            )
        try:
            return Decimal(value) if not isinstance(value, Decimal) else value
        except Exception as exc:  # noqa: BLE001 - normalise to a typed error
            raise ParamValidationError(
                f"{param.name}: cannot parse Decimal from {value!r}"
            ) from exc
    if param.kind is int:
        if isinstance(value, bool):
            raise ParamValidationError(f"{param.name}: bool is not a valid int")
        if isinstance(value, int):
            return value
        if isinstance(value, str) and value.strip().lstrip("-").isdigit():
            return int(value.strip())
        raise ParamValidationError(f"{param.name}: expected an integer, got {value!r}")
    if param.kind is str:
        if not isinstance(value, str):
            raise ParamValidationError(f"{param.name}: expected a string, got {value!r}")
        return value
    raise ParamValidationError(f"{param.name}: unsupported parameter kind {param.kind!r}")


def _check_range(param: Parameter, value) -> None:
    if param.minimum is not None and value < param.minimum:
        raise ParamValidationError(
            f"{param.name}: {value} below minimum {param.minimum}"
        )
    if param.maximum is not None and value > param.maximum:
        raise ParamValidationError(
            f"{param.name}: {value} above maximum {param.maximum}"
        )


def validate_params(
    declared: dict[str, Parameter],
    raw: dict,
    *,
    allow_missing: bool = False,
) -> dict:
    """Validate ``raw`` against ``declared`` parameters.

    Unknown keys are rejected. A value equal to MISSING_TOKEN (or absent) uses
    the parameter's default when it has one. When it has no default, the result
    is the MISSING sentinel if ``allow_missing`` is set, otherwise a
    ParamValidationError is raised.
    """

    unknown = set(raw) - set(declared)
    if unknown:
        raise ParamValidationError(f"unexpected parameter(s): {sorted(unknown)}")

    result: dict[str, object] = {}
    for name, param in declared.items():
        present = name in raw and raw[name] is not None and raw[name] != MISSING_TOKEN
        if not present:
            if not param.required:
                result[name] = param.default
            elif allow_missing:
                result[name] = MISSING
            else:
                raise ParamValidationError(f"{name}: required parameter is missing")
            continue
        value = _coerce(param, raw[name])
        _check_range(param, value)
        result[name] = value
    return result


@dataclass
class PostingResponse:
    """The result of a validate_posting: accept, or reject with a reason."""

    accepted: bool
    reason: str | None = None

    @classmethod
    def accept(cls) -> PostingResponse:
        return cls(accepted=True)

    @classmethod
    def reject(cls, reason: str) -> PostingResponse:
        return cls(accepted=False, reason=reason)


@dataclass
class BalanceView:
    """Read-only view of balances passed to hooks.

    ``history`` maps (account_id, asset) to an ordered mapping of end-of-day
    settled balances, which lets a hook compute a month's average balance.
    """

    ledger: Ledger
    history: dict[tuple[str, str], dict[date, Decimal]] = field(default_factory=dict)

    def net(self, account_id: str, asset: str, phase: Phase = Phase.SETTLED) -> Decimal:
        return self.ledger.balance(account_id, asset, phase)

    def settled(self, account_id: str, asset: str) -> Decimal:
        return self.ledger.balance(account_id, asset, Phase.SETTLED)

    def available(self, account_id: str, asset: str) -> Decimal:
        """Settled balance net of outgoing authorization holds."""

        return self.ledger.available_balance(account_id, asset)

    def average_settled(
        self, account_id: str, asset: str, start: date, end: date
    ) -> Decimal:
        """Average of recorded end-of-day settled balances in [start, end]."""

        series = self.history.get((account_id, asset), {})
        values = [amount for day, amount in series.items() if start <= day <= end]
        if not values:
            return Decimal("0")
        total = sum(values, Decimal("0"))
        return total / Decimal(len(values))


class ProductContract:
    """Base class for a product contract.

    Subclasses set ``PARAMETERS`` and ``EVENT_TYPES`` and override the hooks.
    """

    PARAMETERS: dict[str, Parameter] = {}
    EVENT_TYPES: list[str] = []

    def __init__(self, **params) -> None:
        self.params = validate_params(self.PARAMETERS, params, allow_missing=False)

    def parameter(self, name: str):
        return self.params[name]

    def validate_posting(
        self, batch: PostingBatch, balances: BalanceView
    ) -> PostingResponse:
        return PostingResponse.accept()

    def on_scheduled_event(
        self, event: str, on_date: date, balances: BalanceView
    ) -> list[PostingBatch]:
        return []

    def event_schedule(self, event: str, on_date: date) -> bool:
        """Return True when ``event`` is due on ``on_date``. Default: never."""

        return False
