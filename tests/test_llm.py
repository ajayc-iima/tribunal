"""Offline tests for the model client interface. Uses only MockClient."""

from __future__ import annotations

import io
import json
import urllib.error
from email.message import Message

import pytest

from tribunal import llm
from tribunal.llm import LLMError, MockClient, OpenRouterClient


def test_mock_advocate_returns_structured_json_and_logs_call():
    client = MockClient(prompt_tokens=111, completion_tokens=77, cost=0.0005, latency_seconds=0.02)
    messages = [{"role": "system", "content": "profile"}, {"role": "user", "content": "case"}]

    reply = client.chat("mock/model-a", messages, "jon-snow")

    parsed = json.loads(reply)
    assert set(parsed) == {
        "position",
        "argument",
        "strongest_point_against",
        "doubt",
        "closing",
    }
    assert all(isinstance(value, str) and value.strip() for value in parsed.values())
    assert client.call_log == [
        {
            "role": "jon-snow",
            "model": "mock/model-a",
            "prompt_tokens": 111,
            "completion_tokens": 77,
            "cost": 0.0005,
            "latency_seconds": 0.02,
            "outcome": "ok",
        }
    ]


def test_mock_judge_returns_allowed_json_and_does_not_need_network():
    client = MockClient()
    verdicts = []
    for role in ("judge-a", "judge-b", "judge-c"):
        parsed = json.loads(client.chat("mock/model-b", [{"role": "user", "content": "record"}], role))
        assert set(parsed) == {
            "verdict",
            "main_principle",
            "reasons",
            "strongest_objection",
            "doubt",
        }
        assert parsed["verdict"] in {"justified", "not_justified"}
        assert parsed["reasons"].count("\n") >= 1
        verdicts.append(parsed["verdict"])
    assert verdicts == ["justified", "not_justified", "justified"]
    assert [record["role"] for record in client.call_log] == ["judge-a", "judge-b", "judge-c"]
    assert all(record["outcome"] == "ok" for record in client.call_log)


def test_mock_custom_responses_can_be_text_or_callable():
    seen = []

    def responder(messages):
        seen.append(messages)
        return "fixed reply"

    client = MockClient(responses={"jon-snow": "plain text", "judge-a": responder})
    assert client.chat("m1", [{"role": "user", "content": "a"}], "jon-snow") == "plain text"
    messages = [{"role": "user", "content": "b"}]
    assert client.chat("m2", messages, "judge-a") == "fixed reply"
    assert seen == [messages]
    assert len(client.call_log) == 2


def test_mock_failed_call_is_logged_then_raised():
    client = MockClient(fail_roles={"tyrion-lannister"})

    with pytest.raises(LLMError, match="Mock failure"):
        client.chat("mock/model", [{"role": "user", "content": "x"}], "tyrion-lannister")

    assert len(client.call_log) == 1
    failure = client.call_log[0]
    assert failure["role"] == "tyrion-lannister"
    assert failure["outcome"] == "LLMError"
    assert failure["prompt_tokens"] == 0
    assert failure["completion_tokens"] == 0
    assert failure["cost"] == 0.0

    # A later successful call still logs after the failure.
    client.chat("mock/model", [{"role": "user", "content": "y"}], "jon-snow")
    assert [record["outcome"] for record in client.call_log] == ["LLMError", "ok"]


def test_mock_keeps_records_in_call_order_with_model_and_role():
    client = MockClient()
    client.chat("model/one", [], "jon-snow")
    client.chat("model/two", [], "judge-b")
    assert [(r["role"], r["model"]) for r in client.call_log] == [
        ("jon-snow", "model/one"),
        ("judge-b", "model/two"),
    ]
    assert all(
        set(record)
        == {
            "role",
            "model",
            "prompt_tokens",
            "completion_tokens",
            "cost",
            "latency_seconds",
            "outcome",
        }
        for record in client.call_log
    )


class _FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._raw = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self) -> bytes:
        return self._raw


def _chat_reply(content, *, prompt_tokens=10, completion_tokens=20, cost=0.001, finish_reason="stop"):
    return {
        "choices": [
            {
                "finish_reason": finish_reason,
                "message": {"role": "assistant", "content": content},
            }
        ],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "cost": cost,
        },
    }


def test_openrouter_payload_caps_tokens_requests_usage_and_uses_minimal_reasoning_for_gpt5(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "unit-test-secret-value-123")
    captured = []

    def fake_urlopen(request, timeout=None):
        captured.append((request, timeout))
        return _FakeResponse(_chat_reply("hello"))

    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen)
    client = OpenRouterClient(api_url="https://example.invalid/chat", timeout=7)
    messages = [{"role": "user", "content": "hi"}]

    reply = client.chat("openai/gpt-5-nano", messages, "jon-snow")

    assert reply == "hello"
    request, timeout = captured[0]
    assert timeout == 7
    assert request.full_url == "https://example.invalid/chat"
    payload = json.loads(request.data.decode("utf-8"))
    assert payload["model"] == "openai/gpt-5-nano"
    assert payload["messages"] == messages
    assert payload["max_tokens"] == 400
    assert payload["usage"] == {"include": True}
    assert payload["reasoning"] == {"effort": "minimal"}
    assert client.call_log[0]["outcome"] == "ok"
    assert client.call_log[0]["prompt_tokens"] == 10
    assert client.call_log[0]["completion_tokens"] == 20
    assert client.call_log[0]["cost"] == pytest.approx(0.001)
    assert "unit-test-secret-value-123" not in json.dumps(client.call_log)

    # Non-GPT-5 models keep the same capped payload without the reasoning field.
    client.chat("google/gemini-2.5-flash-lite", messages, "tyrion-lannister")
    payload2 = json.loads(captured[1][0].data.decode("utf-8"))
    assert payload2["max_tokens"] == 400
    assert payload2["usage"] == {"include": True}
    assert "reasoning" not in payload2

    # DeepSeek and Qwen reasoning models get reasoning disabled so the reply fits.
    client.chat("deepseek/deepseek-v4.1-flash-1214", messages, "grey-worm")
    payload3 = json.loads(captured[2][0].data.decode("utf-8"))
    assert payload3["reasoning"] == {"enabled": False}
    client.chat("qwen/qwen3.7-flash", messages, "judge-a")
    payload4 = json.loads(captured[3][0].data.decode("utf-8"))
    assert payload4["reasoning"] == {"enabled": False}


def test_openrouter_no_content_raises_llm_error_and_logs_usage(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "unit-test-secret-value-123")

    def fake_urlopen(request, timeout=None):
        return _FakeResponse(
            _chat_reply(None, prompt_tokens=1743, completion_tokens=400, cost=0.000174, finish_reason="length")
        )

    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen)
    client = OpenRouterClient(api_url="https://example.invalid/chat")

    with pytest.raises(LLMError, match="no text content.*length") as excinfo:
        client.chat("openai/gpt-5-nano", [{"role": "user", "content": "x"}], "jon-snow")

    assert "unit-test-secret-value-123" not in str(excinfo.value)
    record = client.call_log[-1]
    assert record["outcome"] == "LLMError"
    assert record["prompt_tokens"] == 1743
    assert record["completion_tokens"] == 400
    assert record["cost"] == pytest.approx(0.000174)


def _http_error(status: int, *, retry_after: str | None = None, reason: str = "error"):
    headers = Message()
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return urllib.error.HTTPError(
        "https://example.invalid/chat",
        status,
        reason,
        headers,
        io.BytesIO(b""),
    )


def _install_fake_urlopen(monkeypatch, outcomes):
    calls = []

    def fake_urlopen(request, timeout=None):
        calls.append((request, timeout))
        outcome = outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen)
    return calls


def _capture_sleeps(monkeypatch):
    sleeps = []

    def fake_sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(llm.time, "sleep", fake_sleep)
    return sleeps


def test_openrouter_retries_429_once_then_returns_reply_and_logs_two_records(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "unit-test-secret-value-123")
    sleeps = _capture_sleeps(monkeypatch)
    calls = _install_fake_urlopen(
        monkeypatch,
        [
            _http_error(429),
            _FakeResponse(_chat_reply("recovered", prompt_tokens=12, completion_tokens=8, cost=0.0007)),
        ],
    )
    client = OpenRouterClient(api_url="https://example.invalid/chat", timeout=7)

    reply = client.chat(
        "openai/gpt-5-nano", [{"role": "user", "content": "hi"}], "jon-snow"
    )

    assert reply == "recovered"
    assert len(calls) == 2
    assert [timeout for _request, timeout in calls] == [7, 7]
    assert sleeps == [3.0]
    assert len(client.call_log) == 2
    failed, succeeded = client.call_log
    assert failed["role"] == "jon-snow"
    assert failed["model"] == "openai/gpt-5-nano"
    assert failed["outcome"] == "HTTPError"
    assert failed["prompt_tokens"] == 0
    assert failed["completion_tokens"] == 0
    assert failed["cost"] == 0.0
    assert succeeded["outcome"] == "ok"
    assert succeeded["prompt_tokens"] == 12
    assert succeeded["completion_tokens"] == 8
    assert succeeded["cost"] == pytest.approx(0.0007)
    assert "unit-test-secret-value-123" not in json.dumps(client.call_log)


def test_openrouter_429_twice_raises_llm_error_with_two_records_and_redacts_key(monkeypatch):
    secret = "unit-test-secret-value-123"
    monkeypatch.setenv("OPENROUTER_API_KEY", secret)
    sleeps = _capture_sleeps(monkeypatch)
    reason = f"rate limited for key {secret}"
    calls = _install_fake_urlopen(
        monkeypatch,
        [_http_error(429, reason=reason), _http_error(429, reason=reason)],
    )
    client = OpenRouterClient(api_url="https://example.invalid/chat")

    with pytest.raises(LLMError) as excinfo:
        client.chat(
            "openai/gpt-5-nano", [{"role": "user", "content": "hi"}], "jon-snow"
        )

    assert len(calls) == 2
    assert sleeps == [3.0]
    assert len(client.call_log) == 2
    assert [record["outcome"] for record in client.call_log] == ["HTTPError", "HTTPError"]
    assert all(record["role"] == "jon-snow" for record in client.call_log)
    assert secret not in str(excinfo.value)
    assert "[redacted]" in str(excinfo.value)
    assert secret not in json.dumps(client.call_log)


def test_openrouter_does_not_retry_400(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "unit-test-secret-value-123")
    sleeps = _capture_sleeps(monkeypatch)
    calls = _install_fake_urlopen(
        monkeypatch,
        [_http_error(400), _FakeResponse(_chat_reply("must not be used"))],
    )
    client = OpenRouterClient(api_url="https://example.invalid/chat")

    with pytest.raises(LLMError, match="400"):
        client.chat(
            "google/gemini-2.5-flash-lite",
            [{"role": "user", "content": "hi"}],
            "tyrion-lannister",
        )

    assert len(calls) == 1
    assert sleeps == []
    assert len(client.call_log) == 1
    assert client.call_log[0]["outcome"] == "HTTPError"


@pytest.mark.parametrize(
    ("retry_after", "expected_delay"),
    [(None, 3.0), ("4", 4.0), ("10", 10.0), ("30", 10.0), ("0", 0.0)],
)
def test_openrouter_retry_after_is_honoured_and_capped(
    monkeypatch, retry_after, expected_delay
):
    monkeypatch.setenv("OPENROUTER_API_KEY", "unit-test-secret-value-123")
    sleeps = _capture_sleeps(monkeypatch)
    calls = _install_fake_urlopen(
        monkeypatch,
        [
            _http_error(429, retry_after=retry_after),
            _FakeResponse(_chat_reply("ok")),
        ],
    )
    client = OpenRouterClient(api_url="https://example.invalid/chat")

    reply = client.chat(
        "openai/gpt-5-nano", [{"role": "user", "content": "hi"}], "jon-snow"
    )

    assert reply == "ok"
    assert len(calls) == 2
    assert sleeps == [expected_delay]


@pytest.mark.parametrize("status", [500, 502, 503])
def test_openrouter_retries_5xx_once_then_succeeds(monkeypatch, status):
    monkeypatch.setenv("OPENROUTER_API_KEY", "unit-test-secret-value-123")
    sleeps = _capture_sleeps(monkeypatch)
    calls = _install_fake_urlopen(
        monkeypatch,
        [
            _http_error(status),
            _FakeResponse(_chat_reply("recovered")),
        ],
    )
    client = OpenRouterClient(api_url="https://example.invalid/chat")

    reply = client.chat(
        "openai/gpt-5-nano", [{"role": "user", "content": "hi"}], "jon-snow"
    )

    assert reply == "recovered"
    assert len(calls) == 2
    assert sleeps == [3.0]
    assert [record["outcome"] for record in client.call_log] == ["HTTPError", "ok"]
