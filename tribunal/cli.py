"""Command line entry point: ``python -m tribunal.cli --version 1|2``.

Runs one session, saves it under ``runs/<run_id>/`` and prints the run id,
total tokens and total cost. By default it uses the live OpenRouter client;
with ``TRIBUNAL_MOCK=1`` it uses the offline mock client.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Any, Sequence, TextIO

from tribunal import engine
from tribunal.llm import MockClient, OpenRouterClient

DEFAULT_RUNS_DIR = Path(__file__).resolve().parents[1] / "runs"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m tribunal.cli",
        description=(
            "Run one Tribunal session and save protocol.json and budget.json under runs/."
        ),
    )
    parser.add_argument(
        "--version",
        type=int,
        choices=(1, 2),
        required=True,
        help="Version 1 uses one model for all 7 roles; version 2 uses 7 different models.",
    )
    parser.add_argument(
        "--runs-dir",
        type=Path,
        default=DEFAULT_RUNS_DIR,
        help="Directory for saved runs (default: runs/ in the repo).",
    )
    return parser


def _default_client() -> Any:
    if os.environ.get("TRIBUNAL_MOCK", "").strip() == "1":
        return MockClient()
    return OpenRouterClient()


def _safe_error(exc: BaseException) -> str:
    message = str(exc) or type(exc).__name__
    secret = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if secret:
        message = message.replace(secret, "[redacted]")
    return message[:1000]


def main(
    argv: Sequence[str] | None = None,
    *,
    client: Any | None = None,
    runs_dir: Path | str | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    """Run the CLI and return 0 on a saved run, or 1 with a safe error message."""
    args = build_parser().parse_args(argv)
    stdout = out if out is not None else sys.stdout
    stderr = err if err is not None else sys.stderr
    active_client = client if client is not None else _default_client()
    target_dir = Path(runs_dir) if runs_dir is not None else args.runs_dir

    try:
        result = engine.run_session(args.version, active_client, target_dir)
    except Exception as exc:
        print(f"Error: {_safe_error(exc)}", file=stderr)
        return 1

    budget = result["budget"]
    print(f"Run ID: {result['run_id']}", file=stdout)
    print(f"Total tokens: {int(budget['total_tokens'])}", file=stdout)
    print(f"Total cost: ${float(budget['total_cost']):.6f}", file=stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
