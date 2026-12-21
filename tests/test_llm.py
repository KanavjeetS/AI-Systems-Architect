from __future__ import annotations

import json

import httpx
import pytest

from synapse_x.errors import ConfigError
from synapse_x.llm import FakeLLM, GeminiClient, LLMError, llm_from_env

FAKE_KEY = "test-key-not-real"


def _gemini(handler: httpx.MockTransport) -> GeminiClient:
    return GeminiClient(FAKE_KEY, model="gemini-test", transport=handler)


def test_gemini_sends_key_in_header_not_url() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "hello"}]}}]})

    client = _gemini(httpx.MockTransport(handler))
    assert client.complete("ping") == "hello"
    request = seen[0]
    assert request.headers["x-goog-api-key"] == FAKE_KEY
    assert FAKE_KEY not in str(request.url)
    assert "key=" not in str(request.url)
    assert request.url.path.endswith("/models/gemini-test:generateContent")
    assert json.loads(request.content) == {"contents": [{"parts": [{"text": "ping"}]}]}
    client.close()


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(403, json={"error": "denied"}), "HTTP 403"),
        (httpx.Response(200, json={"candidates": []}), "did not contain text"),
        (httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": 3}]}}]}), "did not contain text"),
        (httpx.Response(200, content=b"not json"), "did not contain text"),
    ],
)
def test_gemini_errors_do_not_leak_key(response: httpx.Response, message: str) -> None:
    client = _gemini(httpx.MockTransport(lambda _request: response))
    with pytest.raises(LLMError, match=message) as info:
        client.complete("ping")
    assert FAKE_KEY not in str(info.value)


def test_gemini_network_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom", request=request)

    with pytest.raises(LLMError, match="ConnectError"):
        _gemini(httpx.MockTransport(handler)).complete("ping")


def test_empty_key_rejected() -> None:
    with pytest.raises(ConfigError):
        GeminiClient("")


def test_llm_from_env() -> None:
    assert llm_from_env({}) is None
    assert llm_from_env({"SYNAPSE_X_LLM_PROVIDER": "none", "GEMINI_API_KEY": FAKE_KEY}) is None
    client = llm_from_env({"SYNAPSE_X_LLM_PROVIDER": "Gemini", "GEMINI_API_KEY": FAKE_KEY})
    assert isinstance(client, GeminiClient)
    with pytest.raises(ConfigError, match="requires GEMINI_API_KEY"):
        llm_from_env({"SYNAPSE_X_LLM_PROVIDER": "gemini"})
    with pytest.raises(ConfigError, match="unknown"):
        llm_from_env({"SYNAPSE_X_LLM_PROVIDER": "other"})


def test_fake_llm_records_prompts() -> None:
    fake = FakeLLM(["a"])
    assert fake.complete("q") == "a"
    assert fake.prompts == ["q"]
    with pytest.raises(LLMError):
        fake.complete("again")
