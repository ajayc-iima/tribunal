"""Offline regression checks from the Turn 5 security review."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KEY_PREFIX = "sk" + "-or-"


def test_env_example_leaves_the_key_empty():
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    assert "MAX_RUNS_PER_DAY=20" in lines
    key_lines = [line for line in lines if line.startswith("OPENROUTER_API_KEY=")]
    assert key_lines == ["OPENROUTER_API_KEY="]
    assert not any(KEY_PREFIX in line for line in lines)


def _repo_files() -> list[Path]:
    git = shutil.which("git")
    if git:
        result = subprocess.run(
            [git, "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
            cwd=ROOT,
            capture_output=True,
            check=True,
        )
        return [ROOT / name for name in result.stdout.decode("utf-8").split("\0") if name]
    return [
        path
        for path in ROOT.rglob("*")
        if path.is_file() and ".git" not in path.parts and "runs" not in path.parts
    ]


def test_no_repo_file_contains_the_openrouter_key_prefix():
    offenders = []
    for path in _repo_files():
        try:
            if path.stat().st_size > 2_000_000:
                continue
            data = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if KEY_PREFIX in data:
            offenders.append(str(path.relative_to(ROOT)))
    assert offenders == []
