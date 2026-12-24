"""Offline tests for tribunal.cli (MockClient only, no paid calls)."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tribunal import cli, config
from tribunal.llm import LLMError, MockClient, OpenRouterClient

ROOT = Path(__file__).resolve().parents[1]
FAKE_KEY = "unit-test-secret-value-123"


def test_cli_runs_version_1_with_mock_client_and_prints_totals(tmp_path):
    client = MockClient(prompt_tokens=100, completion_tokens=50, cost=0.001)
    out, err = io.StringIO(), io.StringIO()

    code = cli.main(["--version", "1"], client=client, runs_dir=tmp_path, out=out, err=err)

    assert code == 0
    assert err.getvalue() == ""
    run_dirs = list(tmp_path.iterdir())
    assert len(run_dirs) == 1
    protocol = json.loads((run_dirs[0] / "protocol.json").read_text(encoding="utf-8"))
    budget = json.loads((run_dirs[0] / "budget.json").read_text(encoding="utf-8"))

    assert protocol["version"] == 1
    assert len(set(protocol["models"].values())) == 1
    assert len(protocol["speeches"]) == 4
    assert len(protocol["rulings"]) == 3
    assert budget["total_tokens"] == 1050
    assert budget["total_cost"] == pytest.approx(0.007)

    text = out.getvalue()
    assert f"Run ID: {protocol['run_id']}" in text
    assert "Total tokens: 1050" in text
    assert "Total cost: $0.007000" in text
    assert "majority" not in text.lower()
    assert "tally" not in text.lower()
    assert "summary" not in text.lower()


def test_cli_runs_version_2_with_seven_models(tmp_path):
    client = MockClient()
    out, err = io.StringIO(), io.StringIO()

    code = cli.main(["--version", "2"], client=client, runs_dir=tmp_path, out=out, err=err)

    assert code == 0
    assert err.getvalue() == ""
    run_dir = next(tmp_path.iterdir())
    protocol = json.loads((run_dir / "protocol.json").read_text(encoding="utf-8"))
    assert protocol["models"] == config.models_for(2)
    assert len(set(protocol["models"].values())) == 7
    text = out.getvalue()
    assert f"Run ID: {protocol['run_id']}" in text
    assert "Total tokens: 1400" in text
    assert "Total cost: $0.000840" in text


def test_cli_default_runs_dir_and_client_selection(monkeypatch):
    assert cli.DEFAULT_RUNS_DIR == ROOT / "runs"
    monkeypatch.delenv("TRIBUNAL_MOCK", raising=False)
    assert isinstance(cli._default_client(), OpenRouterClient)
    monkeypatch.setenv("TRIBUNAL_MOCK", "1")
    assert isinstance(cli._default_client(), MockClient)


def test_cli_uses_mock_client_when_mock_env_is_set(tmp_path, monkeypatch):
    monkeypatch.setenv("TRIBUNAL_MOCK", "1")
    out, err = io.StringIO(), io.StringIO()

    code = cli.main(["--version", "1"], runs_dir=tmp_path, out=out, err=err)

    assert code == 0
    assert err.getvalue() == ""
    assert len(list(tmp_path.iterdir())) == 1
    assert "Run ID:" in out.getvalue()


@pytest.mark.parametrize(
    "argv",
    [[], ["--version", "3"], ["--version", "0"], ["--version", "abc"], ["--version", "1.0"]],
)
def test_cli_rejects_invalid_or_missing_version(tmp_path, argv):
    with pytest.raises(SystemExit) as excinfo:
        cli.main(argv, client=MockClient(), runs_dir=tmp_path)
    assert excinfo.value.code == 2
    assert list(tmp_path.iterdir()) == []


def test_cli_failed_run_returns_1_with_safe_error_and_no_files(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", FAKE_KEY)
    out, err = io.StringIO(), io.StringIO()

    code = cli.main(
        ["--version", "1"],
        client=MockClient(fail_roles={"jon-snow"}),
        runs_dir=tmp_path,
        out=out,
        err=err,
    )

    assert code == 1
    assert out.getvalue() == ""
    message = err.getvalue()
    assert "Error:" in message
    assert "jon-snow" in message
    assert FAKE_KEY not in message
    assert list(tmp_path.iterdir()) == []


def test_cli_redacts_key_from_error_text(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", FAKE_KEY)

    class LeakyClient(MockClient):
        def chat(self, model, messages, role):
            raise LLMError("upstream echoed " + os.environ["OPENROUTER_API_KEY"])

    out, err = io.StringIO(), io.StringIO()
    code = cli.main(
        ["--version", "1"], client=LeakyClient(), runs_dir=tmp_path, out=out, err=err
    )

    assert code == 1
    message = err.getvalue()
    assert "[redacted]" in message
    assert FAKE_KEY not in message
    assert out.getvalue() == ""
    assert list(tmp_path.iterdir()) == []


def test_cli_module_invocation_in_mock_mode(tmp_path):
    env = os.environ.copy()
    env["TRIBUNAL_MOCK"] = "1"
    env.pop("OPENROUTER_API_KEY", None)
    completed = subprocess.run(
        [sys.executable, "-m", "tribunal.cli", "--version", "2", "--runs-dir", str(tmp_path)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert completed.returncode == 0, completed.stderr
    assert completed.stderr == ""
    assert "Run ID:" in completed.stdout
    assert "Total tokens: 1400" in completed.stdout
    assert "Total cost: $0.000840" in completed.stdout
    assert len(list(tmp_path.iterdir())) == 1
