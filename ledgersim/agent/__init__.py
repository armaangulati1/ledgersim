"""Layer 3: the agentic configuration layer.

Converts plain-English product descriptions into validated contract parameters
via the Claude API, and scores that extraction against a golden set.
"""

from __future__ import annotations

from .client import MODEL, AnthropicClient, LLMClient
from .schema import SPEC_PARAMETERS, build_prompt
from .scoring import EvalReport, FieldResult, format_report, score
from .spec_to_params import ExtractionError, spec_to_params

__all__ = [
    "MODEL",
    "AnthropicClient",
    "LLMClient",
    "SPEC_PARAMETERS",
    "build_prompt",
    "spec_to_params",
    "ExtractionError",
    "score",
    "format_report",
    "EvalReport",
    "FieldResult",
]
