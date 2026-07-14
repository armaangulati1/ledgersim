"""Field-level exact-match scoring for the extraction eval.

Both the golden expected values and the model predictions are canonicalised the
same way before comparison: Decimals compare by numeric value (so "0.025" equals
"0.0250"), integers by value, and the MISSING sentinel or the literal "MISSING"
compare equal to each other.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from ..contracts.base import MISSING, validate_params
from .schema import SPEC_PARAMETERS


def _canon(field_name: str, value):
    if value is MISSING or value == "MISSING":
        return ("MISSING",)
    param = SPEC_PARAMETERS[field_name]
    if param.kind is Decimal:
        return ("D", Decimal(str(value)))
    if param.kind is int:
        return ("I", int(value))
    return ("S", str(value))


@dataclass
class FieldResult:
    spec_id: str
    field_name: str
    expected: object
    got: object
    correct: bool


@dataclass
class EvalReport:
    total_fields: int = 0
    correct_fields: int = 0
    per_field: dict[str, list[int]] = field(default_factory=dict)  # field -> [correct, total]
    per_spec: dict[str, list[int]] = field(default_factory=dict)  # spec_id -> [correct, total]
    misses: list[FieldResult] = field(default_factory=list)

    @property
    def accuracy(self) -> float:
        return self.correct_fields / self.total_fields if self.total_fields else 0.0

    def field_accuracy(self, field_name: str) -> float:
        correct, total = self.per_field.get(field_name, [0, 0])
        return correct / total if total else 0.0


def score(golden: list[dict], predictions: dict[str, dict]) -> EvalReport:
    """Score ``predictions`` against ``golden``.

    ``golden`` is a list of ``{"id", "expected", ...}`` records where ``expected``
    is a raw parameter dict. ``predictions`` maps spec id to an already-validated
    parameter dict (as returned by spec_to_params). A spec with no prediction is
    scored as all-missing (every field wrong unless its expected value is MISSING).
    """

    report = EvalReport()
    for spec in golden:
        spec_id = spec["id"]
        expected_resolved = validate_params(
            SPEC_PARAMETERS, spec["expected"], allow_missing=True
        )
        got = predictions.get(spec_id, {})
        report.per_spec.setdefault(spec_id, [0, 0])
        for field_name in SPEC_PARAMETERS:
            exp_value = expected_resolved[field_name]
            got_value = got.get(field_name, MISSING)
            correct = _canon(field_name, exp_value) == _canon(field_name, got_value)

            report.total_fields += 1
            report.per_field.setdefault(field_name, [0, 0])
            report.per_field[field_name][1] += 1
            report.per_spec[spec_id][1] += 1
            if correct:
                report.correct_fields += 1
                report.per_field[field_name][0] += 1
                report.per_spec[spec_id][0] += 1
            else:
                report.misses.append(
                    FieldResult(spec_id, field_name, exp_value, got_value, correct=False)
                )
    return report


def format_report(report: EvalReport) -> str:
    """Render a human-readable results table."""

    lines = []
    lines.append("Extraction eval results")
    lines.append("=" * 40)
    lines.append(
        f"Overall field accuracy: {report.correct_fields}/{report.total_fields} "
        f"= {report.accuracy:.1%}"
    )
    lines.append("")
    lines.append("Per-field accuracy:")
    for field_name in SPEC_PARAMETERS:
        correct, total = report.per_field.get(field_name, [0, 0])
        pct = (correct / total) if total else 0.0
        lines.append(f"  {field_name:22s} {correct:3d}/{total:<3d} {pct:6.1%}")
    lines.append("")
    if report.misses:
        lines.append(f"Misses ({len(report.misses)}):")
        for miss in report.misses:
            lines.append(
                f"  [{miss.spec_id}] {miss.field_name}: "
                f"expected {miss.expected!r}, got {miss.got!r}"
            )
    else:
        lines.append("Misses: none")
    return "\n".join(lines)
