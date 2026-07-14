"""Run the extraction eval against the golden set.

Usage (the API key is sourced only at runtime, never committed):

    set -a; source /path/to/.env; set +a
    python evals/run_eval.py

If ANTHROPIC_API_KEY is not set the script prints a clear message and exits
without inventing any numbers.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from ledgersim.agent import AnthropicClient, format_report, score, spec_to_params
from ledgersim.agent.spec_to_params import ExtractionError
from ledgersim.contracts.base import ParamValidationError

GOLDEN_PATH = Path(__file__).parent / "golden_specs.jsonl"


def load_golden(path: Path = GOLDEN_PATH) -> list[dict]:
    specs = []
    with path.open() as handle:
        for line in handle:
            line = line.strip()
            if line:
                specs.append(json.loads(line))
    return specs


def main() -> int:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print(
            "ANTHROPIC_API_KEY is not set. The live eval cannot run.\n"
            "Source a key into the environment first, for example:\n"
            "  set -a; source /path/to/.env; set +a\n"
            "  python evals/run_eval.py",
            file=sys.stderr,
        )
        return 2

    golden = load_golden()
    client = AnthropicClient()
    predictions: dict[str, dict] = {}
    for spec in golden:
        # A failed extraction is a result, not a crash: the spec keeps no
        # prediction and score() counts every one of its fields as a miss.
        try:
            predictions[spec["id"]] = spec_to_params(spec["text"], client)
            print(f"scored {spec['id']}", file=sys.stderr)
        except (ValueError, ExtractionError, ParamValidationError) as exc:
            print(f"FAILED {spec['id']}: {exc}", file=sys.stderr)

    report = score(golden, predictions)
    print(format_report(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
