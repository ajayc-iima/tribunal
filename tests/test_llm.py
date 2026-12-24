"""Offline tests for the model client interface. Uses only MockClient."""

from __future__ import annotations

import json

import pytest

from tribunal.llm import LLMError, MockClient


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
