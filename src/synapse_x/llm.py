"""Optional LLM backend for the planner.

Nothing in SYNAPSE-X needs an LLM: every tool has a deterministic implementation.
An LLM is only used when explicitly enabled with ``SYNAPSE_X_LLM_PROVIDER=gemini``.
The API key is read from the environment and sent in the ``x-goog-api-key`` header,
never in the URL, so it does not end up in proxy or access logs.
"""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from typing import Protocol

import httpx

from synapse_x.errors import ConfigError

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"


class LLMError(Exception):
    """The LLM call failed or returned something unusable."""


class LLMClient(Protocol):
    """Minimal text-completion interface the planner depends on."""

    name: str

    def complete(self, prompt: str) -> str:
        """Return the model's text response to ``prompt``."""
        ...


class GeminiClient:
    """Google Gemini ``generateContent`` over HTTPS."""

    name = "gemini"

    def __init__(
        self,
        api_key: str,
        model: str = DEFAULT_GEMINI_MODEL,
        *,
        timeout: float = 30.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not api_key:
            raise ConfigError("Gemini API key is empty")
        self._model = model
        self._client = httpx.Client(
            base_url=GEMINI_BASE_URL,
            headers={"x-goog-api-key": api_key, "content-type": "application/json"},
            timeout=timeout,
            transport=transport,
        )

    def complete(self, prompt: str) -> str:
        payload = {"contents": [{"parts": [{"text": prompt}]}]}
        try:
            response = self._client.post(f"/models/{self._model}:generateContent", json=payload)
            response.raise_for_status()
            data = response.json()
            text = data["candidates"][0]["content"]["parts"][0]["text"]
        except httpx.HTTPStatusError as exc:
            raise LLMError(f"Gemini returned HTTP {exc.response.status_code}") from exc
        except httpx.HTTPError as exc:
            raise LLMError(f"Gemini request failed: {type(exc).__name__}") from exc
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise LLMError("Gemini response did not contain text") from exc
        if not isinstance(text, str):
            raise LLMError("Gemini response did not contain text")
        return text

    def close(self) -> None:
        self._client.close()


class FakeLLM:
    """Deterministic stand-in for tests: returns queued responses in order."""

    name = "fake"

    def __init__(self, responses: Sequence[str]) -> None:
        self._responses = list(responses)
        self.prompts: list[str] = []

    def complete(self, prompt: str) -> str:
        self.prompts.append(prompt)
        if not self._responses:
            raise LLMError("FakeLLM has no responses left")
        return self._responses.pop(0)


def llm_from_env(env: Mapping[str, str] | None = None) -> LLMClient | None:
    """Build the LLM client selected by ``SYNAPSE_X_LLM_PROVIDER`` (default: none)."""
    env = os.environ if env is None else env
    provider = env.get("SYNAPSE_X_LLM_PROVIDER", "none").strip().lower()
    if provider in ("", "none", "off"):
        return None
    if provider == "gemini":
        key = env.get("GEMINI_API_KEY", "").strip()
        if not key:
            raise ConfigError("SYNAPSE_X_LLM_PROVIDER=gemini requires GEMINI_API_KEY to be set")
        return GeminiClient(key, env.get("SYNAPSE_X_GEMINI_MODEL", DEFAULT_GEMINI_MODEL))
    raise ConfigError(f"unknown SYNAPSE_X_LLM_PROVIDER {provider!r}; expected 'gemini' or 'none'")
