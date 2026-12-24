"""Offline HTTP tests for the web app (mock client only, no paid calls)."""

from __future__ import annotations

import json
import os
import threading
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path

import pytest

import app as app_module
from tribunal import config
from tribunal.llm import LLMError, MockClient, OpenRouterClient

FAKE_KEY = "unit-test-secret-value-123"


@contextmanager
def running_server(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    client_factory=None,
    mock: bool = True,
):
    monkeypatch.setenv("OPENROUTER_API_KEY", FAKE_KEY)
    monkeypatch.delenv("MAX_RUNS_PER_DAY", raising=False)
    if mock:
        monkeypatch.setenv("TRIBUNAL_MOCK", "1")
    else:
        monkeypatch.delenv("TRIBUNAL_MOCK", raising=False)
    server = app_module.make_server(
        host="127.0.0.1",
        port=0,
        runs_dir=tmp_path / "runs",
        client_factory=client_factory,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        yield server, base_url
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def http_request(
    base_url: str,
    path: str,
    *,
    method: str = "GET",
    payload=None,
    raw_body: bytes | str | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], str]:
    data = None
    request_headers = dict(headers or {})
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        request_headers.setdefault("Content-Type", "application/json")
    elif raw_body is not None:
        data = raw_body.encode("utf-8") if isinstance(raw_body, str) else raw_body
        request_headers.setdefault("Content-Type", "application/json")
    request = urllib.request.Request(
        base_url + path, data=data, headers=request_headers, method=method
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, dict(response.headers), response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers), error.read().decode("utf-8")


def test_index_serves_page_with_required_elements_and_no_secret(tmp_path, monkeypatch):
    with running_server(tmp_path, monkeypatch) as (_server, base_url):
        status, headers, body = http_request(base_url, "/")

    assert status == 200
    assert headers["Content-Type"].startswith("text/html")
    assert "Content-Security-Policy" in headers
    assert "The Tribunal" in body
    assert "Run Tribunal" in body
    assert "minute or two" in body
    assert "Version 1" in body and "Version 2" in body
    assert "one model plays all 7 roles" in body.lower()
    assert "7 different models" in body
    assert "Argues justified" in body and "Argues not justified" in body
    assert "textContent" in body
    assert "innerHTML" not in body
    assert FAKE_KEY not in body
    lowered = body.lower()
    assert "majority" not in lowered
    assert "tally" not in lowered
    assert "summary" not in lowered


def test_api_config_returns_case_participants_models_and_no_key(tmp_path, monkeypatch):
    with running_server(tmp_path, monkeypatch) as (_server, base_url):
        status, headers, body = http_request(base_url, "/api/config")

    assert status == 200
    assert headers["Content-Type"].startswith("application/json")
    assert headers["Cache-Control"] == "no-store"
    assert FAKE_KEY not in body

    data = json.loads(body)
    assert data["case"] == config.CASE_TEXT
    assert data["case_id"] == "TRB-JS-001"
    assert data["mock"] is True
    assert data["models"]["1"] == config.models_for(1)
    assert data["models"]["2"] == config.models_for(2)
    assert len(set(data["models"]["1"].values())) == 1
    assert len(set(data["models"]["2"].values())) == 7
    assert data["workflow"]["closing_word_limit"] == 120

    advocates = data["participants"]["advocates"]
    judges = data["participants"]["judges"]
    assert [(a["id"], a["side"]) for a in advocates] == [
        ("jon-snow", "for"),
        ("tyrion-lannister", "for"),
        ("daenerys-targaryen", "against"),
        ("grey-worm", "against"),
    ]
    assert [j["id"] for j in judges] == ["judge-a", "judge-b", "judge-c"]
    assert all(a["profile"] for a in advocates) and all(j["profile"] for j in judges)


def test_api_config_shows_mock_false_outside_mock_mode(tmp_path, monkeypatch):
    with running_server(tmp_path, monkeypatch, mock=False) as (_server, base_url):
        status, _headers, body = http_request(base_url, "/api/config")
    assert status == 200
    assert json.loads(body)["mock"] is False
    assert FAKE_KEY not in body


def test_default_client_factory_selects_mock_only_when_enabled(monkeypatch):
    monkeypatch.setenv("TRIBUNAL_MOCK", "1")
    assert isinstance(app_module.default_client_factory(), MockClient)
    monkeypatch.setenv("TRIBUNAL_MOCK", "0")
    assert isinstance(app_module.default_client_factory(), OpenRouterClient)
    monkeypatch.delenv("TRIBUNAL_MOCK", raising=False)
    assert isinstance(app_module.default_client_factory(), OpenRouterClient)


def test_run_endpoint_runs_both_versions_and_writes_files(tmp_path, monkeypatch):
    with running_server(tmp_path, monkeypatch) as (_server, base_url):
        status1, headers1, body1 = http_request(
            base_url, "/api/run", method="POST", payload={"version": 1}
        )
        status2, headers2, body2 = http_request(
            base_url, "/api/run", method="POST", payload={"version": 2}
        )

    assert status1 == status2 == 200
    assert headers1["Content-Type"].startswith("application/json")
    assert headers2["Cache-Control"] == "no-store"
    assert FAKE_KEY not in body1 and FAKE_KEY not in body2

    first = json.loads(body1)
    second = json.loads(body2)
    assert set(first) == {"run_id", "protocol", "budget"}
    assert set(second) == {"run_id", "protocol", "budget"}
    assert first["run_id"] != second["run_id"]

    runs_dir = tmp_path / "runs"
    assert {p.name for p in runs_dir.iterdir()} == {first["run_id"], second["run_id"]}
    for payload in (first, second):
        run_dir = runs_dir / payload["run_id"]
        saved_protocol = json.loads((run_dir / "protocol.json").read_text(encoding="utf-8"))
        saved_budget = json.loads((run_dir / "budget.json").read_text(encoding="utf-8"))
        assert saved_protocol == payload["protocol"]
        assert saved_budget == payload["budget"]
        assert len(payload["protocol"]["speeches"]) == 4
        assert len(payload["protocol"]["rulings"]) == 3
        assert [s["speaker"] for s in payload["protocol"]["speeches"]] == list(
            [a.id for a in config.ADVOCATES]
        )
        assert [s["side"] for s in payload["protocol"]["speeches"]] == [
            "for",
            "for",
            "against",
            "against",
        ]
        assert [r["judge"] for r in payload["protocol"]["rulings"]] == [
            "judge-a",
            "judge-b",
            "judge-c",
        ]
        assert len(payload["budget"]["roles"]) == 7
        assert len(payload["budget"]["records"]) == 7
        assert payload["budget"]["total_tokens"] == 1400
        assert "tally" not in json.dumps(payload).lower()
        assert "majority" not in json.dumps(payload).lower()

    assert len(set(first["protocol"]["models"].values())) == 1
    assert first["protocol"]["version"] == 1
    assert len(set(second["protocol"]["models"].values())) == 7
    assert second["protocol"]["version"] == 2
    # The same speakers appear in the same order in both versions.
    assert [s["speaker"] for s in first["protocol"]["speeches"]] == [
        s["speaker"] for s in second["protocol"]["speeches"]
    ]


@pytest.mark.parametrize(
    "payload",
    [
        {"version": 0},
        {"version": 3},
        {"version": -1},
        {"version": "1"},
        {"version": True},
        {"version": 1.0},
        {"version": None},
        {},
        [1],
        "1",
    ],
)
def test_run_endpoint_rejects_invalid_versions(tmp_path, monkeypatch, payload):
    with running_server(tmp_path, monkeypatch) as (_server, base_url):
        status, _headers, body = http_request(
            base_url, "/api/run", method="POST", payload=payload
        )
    assert status == 400
    error = json.loads(body)
    assert "error" in error and error["error"]
    assert FAKE_KEY not in body
    assert not (tmp_path / "runs").exists()


@pytest.mark.parametrize("raw_body", ["", "{", "not json", b"\xff\xfe"])
def test_run_endpoint_rejects_malformed_or_empty_bodies(tmp_path, monkeypatch, raw_body):
    with running_server(tmp_path, monkeypatch) as (_server, base_url):
        status, _headers, body = http_request(
            base_url, "/api/run", method="POST", raw_body=raw_body
        )
    assert status == 400
    assert "error" in json.loads(body)
    assert not (tmp_path / "runs").exists()


def test_unknown_routes_return_404(tmp_path, monkeypatch):
    with running_server(tmp_path, monkeypatch) as (_server, base_url):
        get_status, _h1, get_body = http_request(base_url, "/nope")
        post_status, _h2, post_body = http_request(
            base_url, "/api/nope", method="POST", payload={"version": 1}
        )
    assert get_status == post_status == 404
    assert "error" in json.loads(get_body)
    assert "error" in json.loads(post_body)
    assert not (tmp_path / "runs").exists()


def test_failed_model_run_returns_502_without_writing_a_run(tmp_path, monkeypatch):
    factory = lambda: MockClient(fail_roles={"jon-snow"})  # noqa: E731
    with running_server(tmp_path, monkeypatch, client_factory=factory, mock=False) as (
        _server,
        base_url,
    ):
        status, _headers, body = http_request(
            base_url, "/api/run", method="POST", payload={"version": 1}
        )
    assert status == 502
    data = json.loads(body)
    assert "Run failed" in data["error"]
    assert "jon-snow" in data["error"]
    assert FAKE_KEY not in body
    assert not (tmp_path / "runs").exists()


def test_error_message_redacts_the_api_key(tmp_path, monkeypatch):
    class LeakyClient(MockClient):
        def chat(self, model, messages, role):
            raise LLMError("upstream echoed " + os.environ["OPENROUTER_API_KEY"])

    with running_server(
        tmp_path, monkeypatch, client_factory=lambda: LeakyClient(), mock=False
    ) as (_server, base_url):
        status, _headers, body = http_request(
            base_url, "/api/run", method="POST", payload={"version": 1}
        )

    assert status == 502
    data = json.loads(body)
    assert "[redacted]" in data["error"]
    assert FAKE_KEY not in body
    assert FAKE_KEY not in data["error"]


def test_port_defaults_and_server_binds_all_interfaces(tmp_path, monkeypatch):
    monkeypatch.delenv("PORT", raising=False)
    assert app_module._port_from_env() == 8000
    monkeypatch.setenv("PORT", "9123")
    assert app_module._port_from_env() == 9123
    for bad in ("abc", "-1", "70000", ""):
        monkeypatch.setenv("PORT", bad)
        assert app_module._port_from_env() == 8000

    monkeypatch.delenv("PORT", raising=False)
    server = app_module.make_server(port=0, runs_dir=tmp_path / "runs")
    try:
        assert server.server_address[0] == "0.0.0.0"
        assert server.runs_dir == tmp_path / "runs"
    finally:
        server.server_close()
