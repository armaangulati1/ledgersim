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
    """Thin wrapper over the Anthropic SDK. Temperature is fixed at 0."""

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
            temperature=0,
            messages=[{"role": "user", "content": prompt}],
        )
        return message.content[0].text
