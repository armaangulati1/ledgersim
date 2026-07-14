"""Convert a plain-English product description into validated contract parameters."""

from __future__ import annotations

import json
from decimal import Decimal

from ..contracts.base import validate_params
from .client import LLMClient
from .schema import SPEC_PARAMETERS, build_prompt


class ExtractionError(ValueError):
    """The model returned something that was not parseable JSON."""


def _extract_json(text: str) -> dict:
    """Pull the first JSON object out of a model response, tolerating code fences."""

    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise ExtractionError(f"no JSON object found in model output: {text!r}")
    snippet = text[start : end + 1]
    try:
        # JSON has no Decimal type, so a model answering 0.025 for an APY is
        # correct JSON that must not arrive as a float. Parsing reals straight
        # into Decimal preserves the literal digits and satisfies the ledger's
        # no-float rule for money.
        data = json.loads(snippet, parse_float=Decimal)
    except json.JSONDecodeError as exc:
        raise ExtractionError(f"model output was not valid JSON: {snippet!r}") from exc
    if not isinstance(data, dict):
        raise ExtractionError(f"model output was not a JSON object: {data!r}")
    return data


def spec_to_params(text: str, client: LLMClient, *, allow_missing: bool = True) -> dict:
    """Extract and validate contract parameters from ``text`` using ``client``.

    The returned dict is validated against SPEC_PARAMETERS: out-of-range or
    wrong-typed values raise ParamValidationError, and absent fields resolve to
    their default (or the MISSING sentinel for a required field).
    """

    prompt = build_prompt(text)
    raw_response = client.complete(prompt)
    data = _extract_json(raw_response)
    return validate_params(SPEC_PARAMETERS, data, allow_missing=allow_missing)
