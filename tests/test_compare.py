"""Offline tests for compare.py using saved mock runs in temporary folders."""

from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path

import compare
from tribunal import config, engine
from tribunal.llm import MockClient

ROOT = Path(__file__).resolve().parents[1]
JUDGE_IDS = ("judge-a", "judge-b", "judge-c")


def _rulings(verdicts):
    titles = {judge.id: judge.title for judge in config.JUDGES}
    rulings = []
    for judge_id, verdict in zip(JUDGE_IDS, verdicts):
        if verdict is None:
            rulings.append(
                {
                    "judge": judge_id,
                    "title": titles[judge_id],
                    "model": "mock/model",
                    "verdict": None,
                    "reasons": None,
                    "main_principle": None,
                    "strongest_objection": None,
                    "doubt": None,
                    "readable": False,
                    "raw_text": "not valid json",
                }
            )
        else:
            rulings.append(
                {
                    "judge": judge_id,
                    "title": titles[judge_id],
                    "model": "mock/model",
                    "verdict": verdict,
                    "reasons": "1. One.\n2. Two.",
                    "main_principle": "A principle.",
                    "strongest_objection": "An objection.",
                    "doubt": "A doubt.",
                    "readable": True,
                }
            )
    return rulings


def _write_run(
    root: Path,
    run_id: str,
    *,
    version: int,
    tokens: float,
    cost: float,
    seconds: float,
    verdicts,
) -> None:
    run_dir = root / run_id
    run_dir.mkdir(parents=True)
    protocol = {
        "run_id": run_id,
        "case_id": "TRB-JS-001",
        "case": "charge sheet",
        "version": version,
        "models": config.models_for(version),
        "speeches": [],
        "rulings": _rulings(verdicts),
        "seconds": seconds,
        "created_at": "2026-12-24T00:00:00+00:00",
    }
    budget = {
        "run_id": run_id,
        "version": version,
        "roles": {},
        "total_tokens": tokens,
        "total_cost": cost,
        "records": [],
    }
    (run_dir / "protocol.json").write_text(json.dumps(protocol), encoding="utf-8")
    (run_dir / "budget.json").write_text(json.dumps(budget), encoding="utf-8")


def test_compare_reads_engine_written_mock_runs_and_reports_averages(tmp_path):
    v1 = engine.run_session(
        1, MockClient(prompt_tokens=100, completion_tokens=50, cost=0.001), tmp_path
    )
    v2 = engine.run_session(
        2, MockClient(prompt_tokens=200, completion_tokens=100, cost=0.002), tmp_path
    )
    out, err = io.StringIO(), io.StringIO()

    code = compare.main(["--runs-dir", str(tmp_path)], out=out, err=err)

    assert code == 0
    assert err.getvalue() == ""
    text = out.getvalue()
    assert "Version 1 - 1 run(s)" in text
    assert "Average total tokens: 1050.0" in text
    assert "Average cost: $0.007000" in text
    assert f"Average seconds: {v1['protocol']['seconds']:.3f}" in text
    assert "Version 2 - 1 run(s)" in text
    assert "Average total tokens: 2100.0" in text
    assert "Average cost: $0.014000" in text
    assert f"Average seconds: {v2['protocol']['seconds']:.3f}" in text
    assert v1["run_id"] in text and v2["run_id"] in text
    assert "Majority" not in text
    assert "majority" not in text.lower()
    assert "tally" not in text.lower()
    assert "summary" not in text.lower()

    # Each run lists all three judges separately, with no merged verdict line.
    for run in (v1, v2):
        section = text.split(run["run_id"], 1)[1]
        assert "Judge A — Duty and Right:" in section
        assert "Judge B — Harm and Liberty:" in section
        assert "Judge C — Power and Responsibility:" in section
    assert text.count("Judge A — Duty and Right:") == 2


def test_compare_averages_two_runs_per_version_and_keeps_rulings_separate(tmp_path):
    _write_run(
        tmp_path,
        "20261224T100000Z-v1-aaa",
        version=1,
        tokens=1000,
        cost=0.001,
        seconds=10.0,
        verdicts=("justified", "justified", "not_justified"),
    )
    _write_run(
        tmp_path,
        "20261224T100100Z-v1-bbb",
        version=1,
        tokens=1400,
        cost=0.003,
        seconds=20.0,
        verdicts=("not_justified", None, "justified"),
    )
    _write_run(
        tmp_path,
        "20261224T100200Z-v2-ccc",
        version=2,
        tokens=2000,
        cost=0.01,
        seconds=5.0,
        verdicts=("justified", "not_justified", "not_justified"),
    )
    _write_run(
        tmp_path,
        "20261224T100300Z-v2-ddd",
        version=2,
        tokens=2400,
        cost=0.02,
        seconds=7.0,
        verdicts=("not_justified", "justified", "justified"),
    )
    out, err = io.StringIO(), io.StringIO()

    code = compare.main(["--runs-dir", str(tmp_path)], out=out, err=err)

    assert code == 0
    assert err.getvalue() == ""
    text = out.getvalue()

    assert "Version 1 - 2 run(s)" in text
    assert "Average total tokens: 1200.0" in text
    assert "Average cost: $0.002000" in text
    assert "Average seconds: 15.000" in text
    assert "Version 2 - 2 run(s)" in text
    assert "Average total tokens: 2200.0" in text
    assert "Average cost: $0.015000" in text
    assert "Average seconds: 6.000" in text

    lines = text.splitlines()
    judge_lines = [line.strip() for line in lines if line.strip().startswith("Judge ")]
    assert len(judge_lines) == 12
    for judge in config.JUDGES:
        matching = [line for line in judge_lines if line.startswith(judge.title + ":")]
        assert len(matching) == 4

    v1_lines = lines[lines.index("Version 1 - 2 run(s)") : lines.index("Version 2 - 2 run(s)")]
    v1_text = "\n".join(v1_lines)
    v2_text = "\n".join(lines[lines.index("Version 2 - 2 run(s)") :])
    assert "Judge B — Harm and Liberty: unreadable" in v1_text
    assert "20261224T100000Z-v1-aaa" in v1_text
    assert "20261224T100100Z-v1-bbb" in v1_text
    assert "20261224T100200Z-v2-ccc" in v2_text
    assert "20261224T100300Z-v2-ddd" in v2_text

    # Run ids are separated; no line merges verdicts across judges.
    for line in lines:
        lowered = line.lower()
        assert "majority" not in lowered
        assert "tally" not in lowered
        assert "summary" not in lowered
        assert "both" not in lowered
        assert "combined" not in lowered


def test_compare_is_friendly_when_no_runs_exist(tmp_path):
    missing = tmp_path / "missing"
    out, err = io.StringIO(), io.StringIO()

    code = compare.main(["--runs-dir", str(missing)], out=out, err=err)

    assert code == 0
    assert err.getvalue() == ""
    text = out.getvalue()
    assert "No completed runs found yet" in text
    assert "Version 1 - 0 run(s)" in text
    assert "Version 2 - 0 run(s)" in text
    assert "python -m tribunal.cli --version 1" in text


def test_compare_skips_incomplete_and_bad_runs_with_warnings(tmp_path):
    _write_run(
        tmp_path,
        "good-v1",
        version=1,
        tokens=700,
        cost=0.0005,
        seconds=2.0,
        verdicts=("justified", "justified", "justified"),
    )

    incomplete = tmp_path / "bad-missing-budget"
    incomplete.mkdir()
    (incomplete / "protocol.json").write_text("{}", encoding="utf-8")

    corrupt = tmp_path / "bad-corrupt-json"
    corrupt.mkdir()
    (corrupt / "protocol.json").write_text("{not json", encoding="utf-8")
    (corrupt / "budget.json").write_text("{not json", encoding="utf-8")

    unknown = tmp_path / "bad-unknown-version"
    unknown.mkdir()
    (unknown / "protocol.json").write_text(
        json.dumps({"run_id": "x", "version": 3, "seconds": 1, "rulings": []}),
        encoding="utf-8",
    )
    (unknown / "budget.json").write_text(
        json.dumps({"run_id": "x", "version": 3, "total_tokens": 1, "total_cost": 0}),
        encoding="utf-8",
    )

    out, err = io.StringIO(), io.StringIO()
    code = compare.main(["--runs-dir", str(tmp_path)], out=out, err=err)

    assert code == 0
    text = out.getvalue()
    warnings = err.getvalue()
    assert "good-v1" in text
    assert "bad-missing-budget" not in text
    assert "bad-corrupt-json" not in text
    assert "bad-unknown-version" not in text
    assert "Version 1 - 1 run(s)" in text
    assert "Average total tokens: 700.0" in text
    assert "bad-missing-budget: missing budget.json" in warnings
    assert "bad-corrupt-json: unreadable files" in warnings
    assert "bad-unknown-version: unknown version" in warnings


def test_compare_default_runs_dir_and_script_invocation(tmp_path):
    assert compare.DEFAULT_RUNS_DIR == ROOT / "runs"
    completed = subprocess.run(
        [sys.executable, "compare.py", "--runs-dir", str(tmp_path)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stderr == ""
    assert "No completed runs found yet" in completed.stdout
