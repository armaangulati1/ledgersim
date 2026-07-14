"""LLM client for the agent layer.

The rest of the layer depends only on the small ``LLMClient`` protocol
(a single ``complete(prompt) -> str`` method), so tests inject a mock and never
touch the network. ``AnthropicClient`` is the real implementation and is only
constructed when an API key is present.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

MODEL = "claude-sonnet-5"


@runtime_checkable
class LLMClient(Protocol):
    def complete(self, prompt: str) -> str:
        """Return the model's text completion for ``prompt``."""
        ...


class AnthropicClient:
    """Thin wrapper over the Anthropic SDK."""

    def __init__(self, api_key: str | None = None, model: str = MODEL) -> None:
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover - exercised only without the extra
            raise ImportError(
                "The Anthropic SDK is required for live extraction. "
                'Install the agent extra: pip install -e ".[agent]"'
            ) from exc
        # With api_key=None the SDK reads ANTHROPIC_API_KEY from the environment.
        self._client = anthropic.Anthropic(api_key=api_key)
        self._model = model

    def complete(self, prompt: str) -> str:
        message = self._client.messages.create(
            model=self._model,
            max_tokens=1024,
            messages=[{"role": "user", "content": prompt}],
        )
        return _text_from_content(message.content)


def _text_from_content(content) -> str:
    """Join the text blocks of a response, skipping thinking or tool blocks.

    Reasoning models may prepend a thinking block, so the first content block
    is not necessarily the answer.
    """

    text = "".join(
        block.text for block in content if getattr(block, "type", None) == "text"
    )
    if not text:
        raise ValueError(f"model response contained no text blocks: {content!r}")
    return text
