"""Report on saved Tribunal runs: ``python compare.py``.

Reads ``runs/*/protocol.json`` and ``runs/*/budget.json`` and shows, for each
version, the number of runs, average total tokens, average cost, average
seconds, and every judge's verdict in each run. It never calls a model and
never merges rulings: each ruling is listed separately.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence, TextIO

ROOT = Path(__file__).resolve().parent
DEFAULT_RUNS_DIR = ROOT / "runs"
VERSIONS = (1, 2)


@dataclass(frozen=True)
class SavedRun:
    run_id: str
    version: int
    total_tokens: float
    total_cost: float
    seconds: float
    rulings: tuple[dict[str, Any], ...]


def load_runs(runs_dir: Path | str) -> tuple[list[SavedRun], list[str]]:
    """Load saved runs; return the readable runs plus friendly skip warnings."""
    root = Path(runs_dir)
    saved: list[SavedRun] = []
    warnings: list[str] = []
    if not root.is_dir():
        return saved, warnings

    for run_dir in sorted((path for path in root.iterdir() if path.is_dir()), key=lambda p: p.name):
        protocol_path = run_dir / "protocol.json"
        budget_path = run_dir / "budget.json"
        missing = [
            name
            for name, path in (("protocol.json", protocol_path), ("budget.json", budget_path))
            if not path.is_file()
        ]
        if missing:
            warnings.append(f"{run_dir.name}: missing {', '.join(missing)}; skipped")
            continue
        try:
            protocol = json.loads(protocol_path.read_text(encoding="utf-8"))
            budget = json.loads(budget_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            warnings.append(f"{run_dir.name}: unreadable files ({type(exc).__name__}); skipped")
            continue
        if not isinstance(protocol, dict) or not isinstance(budget, dict):
            warnings.append(f"{run_dir.name}: unexpected JSON shape; skipped")
            continue

        version = protocol.get("version", budget.get("version"))
        if isinstance(version, bool) or version not in VERSIONS:
            warnings.append(f"{run_dir.name}: unknown version; skipped")
            continue
        try:
            total_tokens = float(budget["total_tokens"])
            total_cost = float(budget["total_cost"])
            seconds = float(protocol["seconds"])
        except (KeyError, TypeError, ValueError):
            warnings.append(f"{run_dir.name}: missing totals; skipped")
            continue

        raw_rulings = protocol.get("rulings")
        rulings = (
            tuple(ruling for ruling in raw_rulings if isinstance(ruling, dict))
            if isinstance(raw_rulings, list)
            else ()
        )
        run_id = str(protocol.get("run_id") or run_dir.name)
        saved.append(
            SavedRun(
                run_id=run_id,
                version=int(version),
                total_tokens=total_tokens,
                total_cost=total_cost,
                seconds=seconds,
                rulings=rulings,
            )
        )

    saved.sort(key=lambda run: (run.version, run.run_id))
    return saved, warnings


def _verdict_text(ruling: Mapping[str, Any]) -> str:
    if ruling.get("readable") is False:
        return "unreadable"
    verdict = ruling.get("verdict")
    if verdict == "justified":
        return "justified"
    if verdict == "not_justified":
        return "not justified"
    return "unreadable"


def _judge_text(ruling: Mapping[str, Any]) -> str:
    return str(ruling.get("title") or ruling.get("judge") or "Judge")


def render_report(runs: Sequence[SavedRun], runs_dir: Path | str) -> list[str]:
    """Build report lines. Rulings are always listed per run, never combined."""
    lines: list[str] = [
        "The Tribunal - saved runs",
        f"Read from: {runs_dir}",
        "Each ruling is listed separately for each run.",
    ]
    if not runs:
        lines.append("")
        lines.append(
            "No completed runs found yet. Run `python -m tribunal.cli --version 1` "
            "(or 2) and then `python compare.py` again."
        )

    for version in VERSIONS:
        group = [run for run in runs if run.version == version]
        lines.append("")
        lines.append(f"Version {version} - {len(group)} run(s)")
        if not group:
            lines.append("  No completed runs saved for this version yet.")
            continue

        average_tokens = sum(run.total_tokens for run in group) / len(group)
        average_cost = sum(run.total_cost for run in group) / len(group)
        average_seconds = sum(run.seconds for run in group) / len(group)
        lines.append(f"  Average total tokens: {average_tokens:.1f}")
        lines.append(f"  Average cost: ${average_cost:.6f}")
        lines.append(f"  Average seconds: {average_seconds:.3f}")
        lines.append("  Rulings by run:")
        for run in group:
            lines.append(f"    {run.run_id}")
            if not run.rulings:
                lines.append("      (no rulings recorded)")
                continue
            for ruling in run.rulings:
                lines.append(f"      {_judge_text(ruling)}: {_verdict_text(ruling)}")
    return lines


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python compare.py",
        description=(
            "Read saved runs and show per-version averages and each judge's verdict per run."
        ),
    )
    parser.add_argument(
        "--runs-dir",
        type=Path,
        default=DEFAULT_RUNS_DIR,
        help="Directory holding saved runs (default: runs/ in the repo).",
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    runs_dir: Path | str | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    args = build_parser().parse_args(argv)
    stdout = out if out is not None else sys.stdout
    stderr = err if err is not None else sys.stderr
    root = Path(runs_dir) if runs_dir is not None else args.runs_dir

    runs, warnings = load_runs(root)
    for warning in warnings:
        print(f"Warning: {warning}", file=stderr)
    print("\n".join(render_report(runs, root)), file=stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
