"""Tests for the session engine using only MockClient (offline)."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from tribunal import config, engine
from tribunal.llm import MockClient


class RecordingMockClient(MockClient):
    """MockClient that also keeps the messages sent for each role."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.calls: list[dict[str, Any]] = []

    def chat(self, model, messages, role):
        self.calls.append(
            {
                "role": role,
                "model": model,
                "messages": copy.deepcopy(list(messages)),
            }
        )
        return super().chat(model, messages, role)


def _combined_text(messages: list[dict[str, str]]) -> str:
    return "\n".join(message["content"] for message in messages)


def test_run_session_version_1_writes_protocol_and_budget(tmp_path):
    client = MockClient(prompt_tokens=100, completion_tokens=50, cost=0.001)
    result = engine.run_session(1, client, tmp_path)

    run_dir = tmp_path / result["run_id"]
    protocol_path = run_dir / "protocol.json"
    budget_path = run_dir / "budget.json"
    assert protocol_path.is_file()
    assert budget_path.is_file()

    protocol = json.loads(protocol_path.read_text(encoding="utf-8"))
    budget = json.loads(budget_path.read_text(encoding="utf-8"))
    assert protocol == result["protocol"]
    assert budget == result["budget"]

    assert set(protocol) == {
        "run_id",
        "case_id",
        "case",
        "version",
        "models",
        "speeches",
        "rulings",
        "seconds",
        "created_at",
    }
    assert protocol["run_id"] == result["run_id"]
    assert protocol["case_id"] == "TRB-JS-001"
    assert protocol["case"] == config.CASE_TEXT
    assert protocol["version"] == 1
    assert protocol["models"] == config.models_for(1)
    assert isinstance(protocol["seconds"], (int, float)) and protocol["seconds"] >= 0

    assert len(protocol["speeches"]) == 4
    assert [s["speaker"] for s in protocol["speeches"]] == [a.id for a in config.ADVOCATES]
    for speech, advocate in zip(protocol["speeches"], config.ADVOCATES):
        assert speech["round"] == "argument"
        assert speech["round_title"] == "Argument"
        assert speech["speaker"] == advocate.id
        assert speech["title"] == advocate.title
        assert speech["side"] == advocate.side
        assert speech["model"] == protocol["models"][advocate.id]
        assert speech["parsed"] is True
        assert speech["text"]
        assert len(speech["closing"].split()) <= config.CLOSING_WORD_LIMIT
        for field in ("position", "argument", "strongest_point_against", "doubt", "closing"):
            assert isinstance(speech[field], str) and speech[field].strip()

    assert len(protocol["rulings"]) == 3
    assert [r["judge"] for r in protocol["rulings"]] == [j.id for j in config.JUDGES]
    for ruling, judge in zip(protocol["rulings"], config.JUDGES):
        assert ruling["judge"] == judge.id
        assert ruling["title"] == judge.title
        assert ruling["model"] == protocol["models"][judge.id]
        assert ruling["readable"] is True
        assert ruling["verdict"] in engine.ALLOWED_VERDICTS
        assert ruling["reasons"]
        assert ruling["main_principle"]
        assert ruling["strongest_objection"]
        assert ruling["doubt"]
        assert "raw_text" not in ruling

    # Version 1: one model for all 7 roles.
    assert len(set(protocol["models"].values())) == 1
    assert set(protocol["models"].values()) == {next(iter(config.V2_MODELS.values()))}

    assert set(budget) == {"run_id", "version", "roles", "total_tokens", "total_cost", "records"}
    assert budget["run_id"] == protocol["run_id"]
    assert budget["version"] == 1
    assert list(budget["roles"]) == list(config.ROLE_IDS)
    assert len(budget["records"]) == 7
    assert budget["records"] == client.call_log
    for role_id, role in budget["roles"].items():
        assert role["prompt_tokens"] == 100
        assert role["completion_tokens"] == 50
        assert role["total_tokens"] == 150
        assert role["cost"] == pytest.approx(0.001)
        assert role["model"] == protocol["models"][role_id]
    assert budget["total_tokens"] == 7 * 150
    assert budget["total_cost"] == pytest.approx(0.007)


def test_run_session_version_2_uses_seven_distinct_models(tmp_path):
    client = MockClient()
    result = engine.run_session(2, client, tmp_path)
    protocol = json.loads((tmp_path / result["run_id"] / "protocol.json").read_text(encoding="utf-8"))
    budget = json.loads((tmp_path / result["run_id"] / "budget.json").read_text(encoding="utf-8"))

    assert protocol["version"] == 2
    assert protocol["models"] == config.models_for(2)
    assert len(set(protocol["models"].values())) == 7
    called_models = {
        speech["model"] for speech in protocol["speeches"]
    } | {ruling["model"] for ruling in protocol["rulings"]}
    assert len(called_models) == 7
    assert [r["role"] for r in budget["records"]] == list(config.ROLE_IDS)
    assert [r["model"] for r in budget["records"]] == [config.models_for(2)[r] for r in config.ROLE_IDS]


def test_both_versions_have_same_speakers_and_order(tmp_path):
    v1 = engine.run_session(1, MockClient(), tmp_path / "runs")["protocol"]
    v2 = engine.run_session(2, MockClient(), tmp_path / "runs")["protocol"]

    def outline(protocol):
        return [
            (speech["round"], speech["speaker"], speech["title"], speech["side"])
            for speech in protocol["speeches"]
        ]

    assert outline(v1) == outline(v2) == [
        ("argument", "jon-snow", "Jon Snow", "for"),
        ("argument", "tyrion-lannister", "Tyrion Lannister", "for"),
        ("argument", "daenerys-targaryen", "Daenerys Targaryen", "against"),
        ("argument", "grey-worm", "Grey Worm", "against"),
    ]
    assert [r["judge"] for r in v1["rulings"]] == [r["judge"] for r in v2["rulings"]] == [
        "judge-a",
        "judge-b",
        "judge-c",
    ]
    assert v1["models"] != v2["models"]
    assert v1["models"] == {role: v2["models"]["jon-snow"] for role in v1["models"]}


def test_prompts_use_profiles_and_keep_judges_independent(tmp_path):
    client = RecordingMockClient()
    result = engine.run_session(2, client, tmp_path)
    speeches = result["protocol"]["speeches"]

    assert [call["role"] for call in client.calls] == list(config.ROLE_IDS)

    # Advocates: same charge sheet each, own profile and side only, no
    # other advocate's argument and no judge material.
    advocate_calls = client.calls[:4]
    assert len({call["messages"][1]["content"].split("CASE MATERIAL")[1].split("Give your")[0] for call in advocate_calls}) == 1
    for call, advocate in zip(advocate_calls, config.ADVOCATES):
        text = _combined_text(call["messages"])
        assert config.CASE_TEXT in text
        assert advocate.profile in text
        assert config.SIDE_LABELS[advocate.side] in text
        assert "ADVOCATE ARGUMENTS" not in text
        for other in config.PARTICIPANTS:
            if other.id != advocate.id:
                assert other.profile not in text
        for speech in speeches:
            assert speech["text"] not in text

    # Judges: own profile, case, all four arguments, no other profile and no
    # other judge's ruling or reasons.
    judge_calls = client.calls[4:]
    for call, judge in zip(judge_calls, config.JUDGES):
        text = _combined_text(call["messages"])
        assert config.CASE_TEXT in text
        assert judge.profile in text
        for other_judge in config.JUDGES:
            if other_judge.id != judge.id:
                assert other_judge.profile not in text
        for speech in speeches:
            assert speech["text"] in text
        assert "Mock reason one from judge-" not in text
        assert "Mock principle from judge-" not in text
        assert "Mock strongest objection, answered by judge-" not in text
        assert "Mock doubt that could flip the ruling of judge-" not in text

    # All judges receive the same case and advocate-argument transcript.
    assert len({call["messages"][1]["content"] for call in judge_calls}) == 1


def test_unparseable_judge_reply_is_kept_raw_and_marked_unreadable(tmp_path):
    unreadable = "The record is hard. I would rather not answer in JSON."
    client = MockClient(responses={"judge-b": unreadable})
    result = engine.run_session(1, client, tmp_path)
    rulings = result["protocol"]["rulings"]

    assert [r["readable"] for r in rulings] == [True, False, True]
    bad = rulings[1]
    assert bad["judge"] == "judge-b"
    assert bad["title"] == "Judge B — Harm and Liberty"
    assert bad["model"] == config.models_for(1)["judge-b"]
    assert bad["verdict"] is None
    assert bad["reasons"] is None
    assert bad["main_principle"] is None
    assert bad["strongest_objection"] is None
    assert bad["doubt"] is None
    assert bad["raw_text"] == unreadable

    run_dir = tmp_path / result["run_id"]
    saved = json.loads((run_dir / "protocol.json").read_text(encoding="utf-8"))
    assert saved["rulings"][1] == bad
    budget = json.loads((run_dir / "budget.json").read_text(encoding="utf-8"))
    assert len(budget["records"]) == 7


def test_invalid_verdict_value_is_unreadable_not_guessed(tmp_path):
    bad_json = json.dumps({"verdict": "guilty", "reasons": "1. A\n2. B"})
    result = engine.run_session(2, MockClient(responses={"judge-a": bad_json}), tmp_path)
    first = result["protocol"]["rulings"][0]
    assert first["readable"] is False
    assert first["verdict"] is None
    assert first["reasons"] is None
    assert first["raw_text"] == bad_json


def test_advocate_raw_reply_is_kept_when_not_json(tmp_path):
    client = RecordingMockClient(responses={"jon-snow": "A free-form argument that is not JSON."})
    result = engine.run_session(1, client, tmp_path)
    speech = result["protocol"]["speeches"][0]

    assert speech["speaker"] == "jon-snow"
    assert speech["side"] == "for"
    assert speech["parsed"] is False
    assert speech["text"] == "A free-form argument that is not JSON."
    assert speech["position"] is None
    assert speech["closing"] is None
    assert speech["model"] == config.models_for(1)["jon-snow"]

    # The raw argument is still passed to every judge.
    for call in client.calls[4:]:
        assert "A free-form argument that is not JSON." in call["messages"][1]["content"]


def test_advocate_closing_is_capped_at_120_words(tmp_path):
    long_closing = " ".join(f"word{i}" for i in range(150))
    reply = json.dumps(
        {
            "position": "The killing was justified because the threat was real.",
            "argument": "1. One.\n2. Two.\n3. Three.",
            "strongest_point_against": "He had no trial; still, no process was available.",
            "doubt": "If she could have been restrained, the outcome changes.",
            "closing": long_closing,
        }
    )
    result = engine.run_session(1, MockClient(responses={"jon-snow": reply}), tmp_path)
    speech = result["protocol"]["speeches"][0]
    assert speech["parsed"] is True
    assert len(speech["closing"].split()) == 120
    assert speech["closing"].split()[0] == "word0"
    assert speech["closing"].split()[-1] == "word119"
    assert "word120" not in speech["text"]


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "not json",
        "[]",
        "{}",
        '{"verdict": "justified"}',
        '{"reasons": "No verdict"}',
        '{"verdict": "JUSTIFIED", "reasons": "Wrong case"}',
        '{"verdict": "justified", "reasons": "   "}',
        '{"verdict": "justified", "reasons": ["only one"]}',
        '{"verdict": "not_justified", "reasons": "ok", "extra": "x"}',
        '{"verdict": "justified", "reasons": "ok", "main_principle": ""}',
        '{"verdict": "justified", "reasons": "ok", "doubt": 3}',
    ],
)
def test_parse_ruling_rejects_malformed_replies(raw):
    assert engine.parse_ruling(raw) is None


def test_parse_ruling_accepts_full_minimal_fenced_and_reason_list():
    full = {
        "verdict": "not_justified",
        "main_principle": "Duty and right.",
        "reasons": "1. One.\n2. Two.",
        "strongest_objection": "The threat was real.",
        "doubt": "If no process existed.",
    }
    assert engine.parse_ruling(json.dumps(full)) == full
    assert engine.parse_ruling("```json\n" + json.dumps(full) + "\n```") == full

    minimal = engine.parse_ruling('{"verdict": "justified", "reasons": "Saved lives."}')
    assert minimal == {
        "verdict": "justified",
        "reasons": "Saved lives.",
        "main_principle": None,
        "strongest_objection": None,
        "doubt": None,
    }

    reasons_list = engine.parse_ruling(
        '{"verdict": "justified", "reasons": ["First fact.", "Second fact."]}'
    )
    assert reasons_list["reasons"] == "1. First fact.\n2. Second fact."


def test_parse_advocate_rejects_missing_or_extra_fields():
    good = {
        "position": "p",
        "argument": "a",
        "strongest_point_against": "s",
        "doubt": "d",
        "closing": "c",
    }
    assert engine.parse_advocate(json.dumps(good)) == good
    assert engine.parse_advocate("```json\n" + json.dumps(good) + "\n```") == good
    missing = dict(good)
    del missing["doubt"]
    assert engine.parse_advocate(json.dumps(missing)) is None
    extra = dict(good, extra="x")
    assert engine.parse_advocate(json.dumps(extra)) is None
    blank = dict(good, closing=" ")
    assert engine.parse_advocate(json.dumps(blank)) is None


def test_parse_advocate_accepts_argument_as_list_of_points():
    reply = json.dumps(
        {
            "position": "p",
            "argument": ["first point", "second point", "third point"],
            "strongest_point_against": "s",
            "doubt": "d",
            "closing": "c",
        }
    )
    parsed = engine.parse_advocate(reply)
    assert parsed is not None
    assert parsed["argument"] == "1. first point\n2. second point\n3. third point"
    empty = json.loads(reply)
    empty["argument"] = []
    assert engine.parse_advocate(json.dumps(empty)) is None
    bad = json.loads(reply)
    bad["argument"] = ["first", " "]
    assert engine.parse_advocate(json.dumps(bad)) is None


def test_failed_call_is_logged_and_stops_run_without_files(tmp_path):
    client = MockClient(fail_roles={"daenerys-targaryen"})
    with pytest.raises(engine.SessionError, match="daenerys-targaryen"):
        engine.run_session(1, client, tmp_path)

    assert [record["role"] for record in client.call_log] == [
        "jon-snow",
        "tyrion-lannister",
        "daenerys-targaryen",
    ]
    assert [record["outcome"] for record in client.call_log] == ["ok", "ok", "LLMError"]
    assert list(tmp_path.iterdir()) == []


def test_failed_judge_call_keeps_earlier_failure_in_log_only(tmp_path):
    client = MockClient(fail_roles={"judge-b"})
    with pytest.raises(engine.SessionError, match="judge-b"):
        engine.run_session(2, client, tmp_path)
    assert [record["role"] for record in client.call_log] == [
        "jon-snow",
        "tyrion-lannister",
        "daenerys-targaryen",
        "grey-worm",
        "judge-a",
        "judge-b",
    ]
    assert client.call_log[-1]["outcome"] == "LLMError"
    assert list(tmp_path.iterdir()) == []


def test_budget_is_derived_only_from_this_runs_call_log(tmp_path):
    class VaryingCostClient(MockClient):
        def chat(self, model, messages, role):
            reply = super().chat(model, messages, role)
            cost = 0.01 if role == "jon-snow" else 0.02
            self.call_log[-1]["cost"] = cost
            self.call_log[-1]["prompt_tokens"] = 10 if role == "jon-snow" else 20
            self.call_log[-1]["completion_tokens"] = 5 if role == "jon-snow" else 7
            return reply

    client = VaryingCostClient()
    # Earlier unrelated records already on the client must not enter this run.
    client.call_log.append(
        {
            "role": "smoke",
            "model": "x",
            "prompt_tokens": 999,
            "completion_tokens": 999,
            "cost": 99.0,
            "latency_seconds": 0.1,
            "outcome": "ok",
        }
    )
    result = engine.run_session(1, client, tmp_path)
    budget = result["budget"]
    assert len(budget["records"]) == 7
    assert budget["roles"]["jon-snow"]["cost"] == pytest.approx(0.01)
    assert budget["roles"]["jon-snow"]["total_tokens"] == 15
    assert budget["roles"]["judge-c"]["cost"] == pytest.approx(0.02)
    assert budget["roles"]["judge-c"]["total_tokens"] == 27
    assert budget["total_cost"] == pytest.approx(0.01 + 6 * 0.02)
    assert budget["total_tokens"] == 15 + 6 * 27


def test_run_session_rejects_invalid_version_before_calling(tmp_path):
    client = MockClient()
    with pytest.raises(config.ConfigError):
        engine.run_session(3, client, tmp_path)
    assert client.call_log == []
    assert list(tmp_path.iterdir()) == []


def test_two_runs_create_distinct_directories(tmp_path):
    first = engine.run_session(1, MockClient(), tmp_path)
    second = engine.run_session(1, MockClient(), tmp_path)
    assert first["run_id"] != second["run_id"]
    assert Path(first["run_dir"]).is_dir()
    assert Path(second["run_dir"]).is_dir()
