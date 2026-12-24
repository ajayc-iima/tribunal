"""Offline checks for the Render blueprint and empty requirements file."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _render_text() -> str:
    return (ROOT / "render.yaml").read_text(encoding="utf-8")


def test_requirements_txt_is_empty_and_pip_install_is_a_no_op():
    text = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    assert text.strip() == ""


def test_render_yaml_defines_one_free_python_web_service():
    text = _render_text()
    lines = [line.rstrip() for line in text.splitlines()]
    assert lines[0] == "services:"
    assert any(re.match(r"^\s+-\s+type:\s*web\s*$", line) for line in lines)
    assert any(re.match(r"^\s+name:\s*tribunal\s*$", line) for line in lines)
    assert any(re.match(r"^\s+runtime:\s*python\s*$", line) for line in lines)
    assert any(re.match(r"^\s+plan:\s*free\s*$", line) for line in lines)
    assert any(
        re.match(r"^\s+buildCommand:\s*pip install -r requirements\.txt\s*$", line)
        for line in lines
    )
    assert any(re.match(r"^\s+startCommand:\s*python app\.py\s*$", line) for line in lines)
    assert text.count("type: web") == 1


def test_render_yaml_keeps_openrouter_key_out_and_sets_daily_cap():
    text = _render_text()
    lines = text.splitlines()

    key_index = next(
        i for i, line in enumerate(lines) if "key: OPENROUTER_API_KEY" in line
    )
    key_block = lines[key_index : key_index + 2]
    assert any("sync: false" in line for line in key_block[1:])
    assert not any("value:" in line for line in key_block)

    cap_index = next(
        i for i, line in enumerate(lines) if "key: MAX_RUNS_PER_DAY" in line
    )
    cap_line = next(line for line in lines[cap_index : cap_index + 2] if "value:" in line)
    assert cap_line.split("value:", 1)[1].strip().strip('"') == "20"
