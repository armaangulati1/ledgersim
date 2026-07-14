"""The parameter schema the agent extracts, and the prompt that drives it.

The extraction target is exactly the union of the two shipped contracts' declared
parameters, so the same validation that builds a real contract also guards what
the model proposes. ``apy`` has no default: a description that never mentions
interest yields the MISSING sentinel rather than a guessed value.
"""

from __future__ import annotations

from ..contracts.checking import CheckingAccount
from ..contracts.savings import SavingsAccount

# Union of the contracts' declared parameters. This is the agent's output schema.
SPEC_PARAMETERS = {**SavingsAccount.PARAMETERS, **CheckingAccount.PARAMETERS}


def _field_lines() -> str:
    lines = []
    for name, param in SPEC_PARAMETERS.items():
        kind = "integer" if param.kind is int else "number"
        default = (
            'MISSING (no default; emit "MISSING" if absent)'
            if param.required
            else f"default {param.default}"
        )
        bounds = []
        if param.minimum is not None:
            bounds.append(f"min {param.minimum}")
        if param.maximum is not None:
            bounds.append(f"max {param.maximum}")
        bound_str = f" [{', '.join(bounds)}]" if bounds else ""
        lines.append(f'  "{name}" ({kind}{bound_str}, {default}): {param.description}')
    return "\n".join(lines)


PROMPT_TEMPLATE = """You convert a plain-English banking product description into a strict JSON
object of contract parameters. Return ONLY the JSON object, no prose, no code fence.

Fields:
{fields}

Rules:
- apy is an annual yield expressed as a decimal fraction. 2.5% is 0.025. A rate
  quoted in basis points (bps) is divided by 10000, so 250 bps is 0.025.
- If the description does not mention interest at all, set apy to the string "MISSING".
- For any optional field the text does not specify, omit it so its default applies.
- Ignore distractor numbers (founding years, customer counts, star ratings,
  transaction volumes, minimum deposits). Only extract the parameters listed above.
- All monetary and rate values are plain numbers with no currency symbols or commas.

Product description:
{spec}

JSON:"""


def build_prompt(spec_text: str) -> str:
    return PROMPT_TEMPLATE.format(fields=_field_lines(), spec=spec_text)
