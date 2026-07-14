"""Tests for Layer 3: extraction, validation, and the client boundary.

All tests here mock the LLM client. The single live test is marked ``network``
and is excluded from the default suite.
"""

from __future__ import annotations

import json
import os
from decimal import Decimal

import pytest

from ledgersim.agent import build_prompt, spec_to_params
from ledgersim.agent.spec_to_params import ExtractionError
from ledgersim.contracts.base import MISSING, ParamValidationError


class Mock:
    """A client that returns a fixed response regardless of prompt."""

    def __init__(self, response: str) -> None:
        self.response = response
        self.last_prompt: str | None = None

    def complete(self, prompt: str) -> str:
        self.last_prompt = prompt
        return self.response


def test_spec_to_params_parses_and_validates():
    mock = Mock(json.dumps({"apy": "0.025", "payout_day": 1, "maintenance_fee": "5"}))
    params = spec_to_params("2.5% APY", mock)
    assert params["apy"] == Decimal("0.025")
    assert params["payout_day"] == 1
    assert params["maintenance_fee"] == Decimal("5")
    # Unspecified optional fields resolve to their defaults.
    assert params["overdraft_limit"] == Decimal("0")
    assert params["accrual_precision"] == 5


def test_text_extraction_skips_thinking_blocks():
    # Reasoning models prepend a thinking block, so content[0] is not the
    # answer. Regression for the second live run.
    from ledgersim.agent.client import _text_from_content

    class Block:
        def __init__(self, type, text=None):
            self.type = type
            if text is not None:
                self.text = text

    content = [Block("thinking"), Block("text", '{"apy": "0.02"}'), Block("text", " done")]
    assert _text_from_content(content) == '{"apy": "0.02"} done'

    with pytest.raises(ValueError):
        _text_from_content([Block("thinking")])


def test_json_number_money_arrives_as_decimal_not_float():
    # A model answering with bare JSON numbers is valid JSON; the boundary must
    # turn reals into Decimal (preserving the literal digits) instead of
    # tripping the ledger's no-float rule. Regression for the first live run.
    mock = Mock('{"apy": 0.025, "maintenance_fee": 5.00, "payout_day": 1}')
    params = spec_to_params("2.5% APY, $5 fee", mock)
    assert params["apy"] == Decimal("0.025")
    assert params["maintenance_fee"] == Decimal("5.00")
    assert params["payout_day"] == 1


def test_spec_to_params_flags_missing_apy():
    mock = Mock(json.dumps({"maintenance_fee": "5", "fee_waiver_threshold": "1500"}))
    params = spec_to_params("checking only", mock)
    assert params["apy"] is MISSING


def test_spec_to_params_accepts_explicit_missing_token():
    mock = Mock(json.dumps({"apy": "MISSING", "overdraft_limit": "200"}))
    params = spec_to_params("no interest", mock)
    assert params["apy"] is MISSING
    assert params["overdraft_limit"] == Decimal("200")


def test_bps_converted_value_validates():
    # The model is instructed to convert bps; a converted 250 bps -> 0.025 validates.
    mock = Mock(json.dumps({"apy": "0.025"}))
    params = spec_to_params("250 bps", mock)
    assert params["apy"] == Decimal("0.025")


def test_out_of_range_value_rejected():
    mock = Mock(json.dumps({"apy": 5}))
    with pytest.raises(ParamValidationError):
        spec_to_params("garbage", mock)


def test_unknown_field_rejected():
    mock = Mock(json.dumps({"apy": "0.02", "interest_rate_bonus": "0.01"}))
    with pytest.raises(ParamValidationError):
        spec_to_params("has a stray field", mock)


def test_negative_fee_rejected():
    mock = Mock(json.dumps({"apy": "0.02", "maintenance_fee": "-5"}))
    with pytest.raises(ParamValidationError):
        spec_to_params("negative fee", mock)


def test_non_json_output_raises_extraction_error():
    mock = Mock("I could not find any parameters, sorry.")
    with pytest.raises(ExtractionError):
        spec_to_params("whatever", mock)


def test_json_inside_code_fence_is_extracted():
    mock = Mock('```json\n{"apy": "0.03", "payout_day": 10}\n```')
    params = spec_to_params("fenced", mock)
    assert params["apy"] == Decimal("0.03")
    assert params["payout_day"] == 10


def test_prompt_includes_all_field_names():
    prompt = build_prompt("some product")
    for field_name in ("apy", "payout_day", "overdraft_limit", "maintenance_fee"):
        assert field_name in prompt
    assert "some product" in prompt


@pytest.mark.network
def test_live_extraction_smoke():  # pragma: no cover - requires a real API key
    if not os.environ.get("ANTHROPIC_API_KEY"):
        pytest.skip("ANTHROPIC_API_KEY not set")
    from ledgersim.agent import AnthropicClient

    client = AnthropicClient()
    params = spec_to_params(
        "2.5% APY accrued daily, paid monthly on the 1st. $5 fee waived above $1,500 average.",
        client,
    )
    assert params["apy"] == Decimal("0.025")
