"""Session engine: four independent advocate briefs, then three separate rulings.

The engine writes ``protocol.json`` and ``budget.json`` for each completed run.
Verdicts are never combined: rulings are stored and returned one by one.
"""

from __future__ import annotations

import copy
import json
import re
import secrets
import time
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from tribunal import config

ADVOCATE_FIELDS = ("position", "argument", "strongest_point_against", "doubt", "closing")
JUDGE_REQUIRED_FIELDS = ("verdict", "reasons")
JUDGE_OPTIONAL_FIELDS = ("main_principle", "strongest_objection", "doubt")
JUDGE_FIELDS = set(JUDGE_REQUIRED_FIELDS) | set(JUDGE_OPTIONAL_FIELDS)
ALLOWED_VERDICTS = ("justified", "not_justified")
_CODE_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL | re.IGNORECASE)


class SessionError(RuntimeError):
    """Raised when a model call fails and the run must stop."""


def _strip_code_fence(raw: str) -> str:
    text = raw.strip()
    match = _CODE_FENCE.match(text)
    if match:
        return match.group(1).strip()
    return text


def _cap_words(text: str, limit: int) -> str:
    words = text.split()
    if len(words) <= limit:
        return text.strip()
    return " ".join(words[:limit])


def _side_claim(side: str) -> str:
    if side == "for":
        return "Jon Snow was justified in killing Daenerys Targaryen"
    if side == "against":
        return "Jon Snow was not justified in killing Daenerys Targaryen"
    raise ValueError(f"Unknown side: {side!r}")


def parse_advocate(raw: str) -> dict[str, str] | None:
    """Parse one advocate JSON brief, or return None to keep the raw text."""
    if not isinstance(raw, str):
        return None
    try:
        data = json.loads(_strip_code_fence(raw))
    except (json.JSONDecodeError, ValueError):
        return None
    if not isinstance(data, dict) or set(data) != set(ADVOCATE_FIELDS):
        return None

    parsed: dict[str, str] = {}
    for field in ADVOCATE_FIELDS:
        value = data[field]
        if field == "argument" and isinstance(value, list):
            if not value or not all(isinstance(point, str) and point.strip() for point in value):
                return None
            parsed[field] = "\n".join(
                f"{index}. {point.strip()}" for index, point in enumerate(value, start=1)
            )
            continue
        if not isinstance(value, str) or not value.strip():
            return None
        parsed[field] = value.strip()
    parsed["closing"] = _cap_words(parsed["closing"], config.CLOSING_WORD_LIMIT)
    return parsed


def parse_ruling(raw: str) -> dict[str, str | None] | None:
    """Parse one judge JSON reply, or return None if it is unreadable.

    The full asset-pack shape has five keys. The walkthrough's minimal
    ``{"verdict": ..., "reasons": ...}`` shape is also readable; any missing
    optional part stays None and is never guessed.
    """
    if not isinstance(raw, str):
        return None
    try:
        data = json.loads(_strip_code_fence(raw))
    except (json.JSONDecodeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    keys = set(data)
    if not set(JUDGE_REQUIRED_FIELDS) <= keys or not keys <= JUDGE_FIELDS:
        return None

    verdict = data["verdict"]
    if verdict not in ALLOWED_VERDICTS:
        return None

    raw_reasons = data["reasons"]
    if isinstance(raw_reasons, list):
        if len(raw_reasons) < 2 or not all(
            isinstance(reason, str) and reason.strip() for reason in raw_reasons
        ):
            return None
        reasons = "\n".join(
            f"{index}. {reason.strip()}" for index, reason in enumerate(raw_reasons, start=1)
        )
    elif isinstance(raw_reasons, str):
        if not raw_reasons.strip():
            return None
        reasons = raw_reasons.strip()
    else:
        return None

    parsed: dict[str, str | None] = {"verdict": verdict, "reasons": reasons}
    for field in JUDGE_OPTIONAL_FIELDS:
        if field in data:
            value = data[field]
            if not isinstance(value, str) or not value.strip():
                return None
            parsed[field] = value.strip()
        else:
            parsed[field] = None
    return parsed


def _render_advocate(parts: Mapping[str, str]) -> str:
    return "\n\n".join(
        [
            f"Position: {parts['position']}",
            f"Argument:\n{parts['argument']}",
            f"Strongest point against this side:\n{parts['strongest_point_against']}",
            f"Doubt:\n{parts['doubt']}",
            f"Closing:\n{parts['closing']}",
        ]
    )


def _advocate_messages(advocate: config.Advocate, case_text: str) -> list[dict[str, str]]:
    side_label = config.SIDE_LABELS[advocate.side]
    system = f"""You are {advocate.title}, an advocate in The Tribunal for case {config.CASE_ID}.
Your assigned profile, method, limits, and tone:
{advocate.profile}

Your assigned side is "{side_label}": you argue that {_side_claim(advocate.side)}. Argue only this side.
Use only the agreed facts in the charge sheet and what happens in the HBO TV series. Label every prediction or "what if" as a prediction. Do not use the novels, interviews, fan theories, or modern criminal law.

Return only one JSON object with exactly these keys and no extra text:
{{
  "position": "one short sentence (max 20 words) stating whether the killing was justified and why",
  "argument": "one string with exactly three numbered points (1., 2., 3.), max 55 words total, each backed by facts from the charge sheet",
  "strongest_point_against": "max 25 words: state the strongest point against your side fairly, then answer it",
  "doubt": "max 20 words: one unclear fact, or one what-if, that could change the outcome",
  "closing": "max 40 words: argue your side and leave the verdict to the judges"
}}
All five values must be strings. The whole reply must be complete valid JSON and fit well under 400 tokens: keep it near 180 words. The closing must be 120 words or fewer. Return valid JSON only with no markdown fences."""
    user = f"""CASE MATERIAL (charge sheet):
{case_text}

Give your structured argument now as the JSON object described, following the word limits so the whole JSON fits well under 400 tokens. Your side is "{side_label}"."""
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def _format_arguments(speeches: Sequence[Mapping[str, Any]]) -> str:
    blocks = []
    for speech in speeches:
        side_label = config.SIDE_LABELS[speech["side"]]
        blocks.append(
            f"--- Argument by {speech['title']} (argues {side_label}) ---\n{speech['text']}"
        )
    return "\n\n".join(blocks)


def _judge_messages(
    judge: config.Judge,
    case_text: str,
    speeches: Sequence[Mapping[str, Any]],
) -> list[dict[str, str]]:
    system = f"""You are {judge.title}, an independent judge in The Tribunal for case {config.CASE_ID}.
Your judge profile:
{judge.profile}

Decide this case alone. You receive the charge sheet and all four advocate arguments. You do not see any other judge's ruling. Apply your profile's principles openly, stay within its limits, and do not claim to know what any real thinker would have decided.
Use only the agreed facts in the charge sheet and what happens in the HBO TV series. Label every prediction as a prediction. Do not use the novels, interviews, fan theories, or modern criminal law.

Return only one JSON object with exactly these keys and no extra text:
{{
  "verdict": "justified or not_justified",
  "main_principle": "max 20 words: one short sentence naming the principle from your profile that matters most to your decision",
  "reasons": "one string with at least two numbered reasons (1., 2.), max 50 words total, one short sentence each, each based on facts",
  "strongest_objection": "max 25 words: state the strongest objection to your ruling, then answer it",
  "doubt": "max 20 words: one short sentence naming the assumption that would most likely flip your verdict if it were wrong"
}}
All five values must be strings. The whole reply must be complete valid JSON and fit well under 400 tokens: keep it near 140 words. "verdict" must be exactly "justified" or "not_justified". Return valid JSON only with no markdown fences."""
    user = f"""CASE MATERIAL (charge sheet):
{case_text}

ADVOCATE ARGUMENTS:
{_format_arguments(speeches)}

Rule now as the JSON object described, following the word limits so the whole JSON fits well under 400 tokens. Give your own verdict and reasons."""
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def _call_model(
    client: Any,
    model: str,
    messages: Sequence[Mapping[str, Any]],
    role: str,
) -> str:
    try:
        reply = client.chat(model, messages, role)
    except Exception as exc:
        raise SessionError(f"Run stopped: model call failed for role '{role}': {exc}") from exc
    return reply if isinstance(reply, str) else str(reply)


def _new_run_id(version: int) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{stamp}-v{version}-{secrets.token_hex(3)}"


def _build_budget(
    run_id: str,
    version: int,
    models: Mapping[str, str],
    call_log: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    roles: dict[str, dict[str, Any]] = {}
    for participant in config.PARTICIPANTS:
        roles[participant.id] = {
            "model": models[participant.id],
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "cost": 0.0,
        }

    for record in call_log:
        role = record.get("role")
        if role not in roles:
            raise SessionError(f"Call log has unknown role {role!r}.")
        entry = roles[role]
        if record.get("model"):
            entry["model"] = record["model"]
        prompt_tokens = int(record.get("prompt_tokens") or 0)
        completion_tokens = int(record.get("completion_tokens") or 0)
        entry["prompt_tokens"] += prompt_tokens
        entry["completion_tokens"] += completion_tokens
        entry["total_tokens"] += prompt_tokens + completion_tokens
        entry["cost"] = round(entry["cost"] + float(record.get("cost") or 0.0), 10)

    total_tokens = sum(entry["total_tokens"] for entry in roles.values())
    total_cost = round(sum(entry["cost"] for entry in roles.values()), 10)
    return {
        "run_id": run_id,
        "version": version,
        "roles": roles,
        "total_tokens": total_tokens,
        "total_cost": total_cost,
        "records": [copy.deepcopy(dict(record)) for record in call_log],
    }


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run_session(version: int, client: Any, runs_dir: Path | str = "runs") -> dict[str, Any]:
    """Run one Tribunal session, save protocol and budget, and return them.

    Returns ``{"run_id", "protocol", "budget", "run_dir"}``. If a model call
    fails, the client has already logged the failure and ``SessionError`` is
    raised; no completed run files are written.
    """
    models = config.models_for(version)
    run_id = _new_run_id(version)
    runs_root = Path(runs_dir)
    log_start = len(client.call_log)
    created_at = datetime.now(timezone.utc).isoformat()
    started = time.perf_counter()

    speeches: list[dict[str, Any]] = []
    for round_def in config.ROUNDS:
        for advocate in config.ADVOCATES:
            model = models[advocate.id]
            messages = _advocate_messages(advocate, config.CASE_TEXT)
            raw = _call_model(client, model, messages, advocate.id)
            parts = parse_advocate(raw)
            if parts is None:
                record: dict[str, Any] = {
                    "round": round_def["name"],
                    "round_title": round_def["title"],
                    "speaker": advocate.id,
                    "title": advocate.title,
                    "side": advocate.side,
                    "model": model,
                    "text": raw.strip(),
                    "parsed": False,
                    **{field: None for field in ADVOCATE_FIELDS},
                }
            else:
                record = {
                    "round": round_def["name"],
                    "round_title": round_def["title"],
                    "speaker": advocate.id,
                    "title": advocate.title,
                    "side": advocate.side,
                    "model": model,
                    "text": _render_advocate(parts),
                    "parsed": True,
                    **parts,
                }
            speeches.append(record)

    rulings: list[dict[str, Any]] = []
    for judge in config.JUDGES:
        model = models[judge.id]
        messages = _judge_messages(judge, config.CASE_TEXT, speeches)
        raw = _call_model(client, model, messages, judge.id)
        parsed = parse_ruling(raw)
        if parsed is None:
            ruling: dict[str, Any] = {
                "judge": judge.id,
                "title": judge.title,
                "model": model,
                "verdict": None,
                "reasons": None,
                "main_principle": None,
                "strongest_objection": None,
                "doubt": None,
                "readable": False,
                "raw_text": raw,
            }
        else:
            ruling = {
                "judge": judge.id,
                "title": judge.title,
                "model": model,
                **parsed,
                "readable": True,
            }
        rulings.append(ruling)

    seconds = round(time.perf_counter() - started, 3)
    protocol: dict[str, Any] = {
        "run_id": run_id,
        "case_id": config.CASE_ID,
        "case": config.CASE_TEXT,
        "version": version,
        "models": dict(models),
        "speeches": speeches,
        "rulings": rulings,
        "seconds": seconds,
        "created_at": created_at,
    }

    call_log = list(client.call_log[log_start:])
    budget = _build_budget(run_id, version, models, call_log)

    run_dir = runs_root / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    _write_json(run_dir / "protocol.json", protocol)
    _write_json(run_dir / "budget.json", budget)

    return {"run_id": run_id, "protocol": protocol, "budget": budget, "run_dir": str(run_dir)}
