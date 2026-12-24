"""Case data, participants, sides, and the V1/V2 model maps.

Model ids live only in this module. Everything else reads them through
``models_for(version)`` or the exported maps.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
CASE_FILE = BASE_DIR / "case" / "charge_sheet.md"
PROFILES_FILE = BASE_DIR / "case" / "profiles.md"

CASE_ID = "TRB-JS-001"

#: Human-readable meaning of each stored side value.
SIDE_LABELS = {"for": "justified", "against": "not justified"}

#: The asset pack's workflow uses one structured argument per advocate.
ROUNDS = ({"name": "argument", "title": "Argument"},)

#: The asset pack caps each advocate's closing at 120 words.
CLOSING_WORD_LIMIT = 120


class ConfigError(ValueError):
    """Raised when case data, profiles, or model maps are invalid."""


@dataclass(frozen=True)
class Advocate:
    id: str
    title: str
    profile: str
    side: str


@dataclass(frozen=True)
class Judge:
    id: str
    title: str
    profile: str


_SIDE_FROM_FILE = {"justified": "for", "not justified": "against"}
_METADATA_LINE = re.compile(r"^(ID|Side):\s*(.+?)\s*$", re.IGNORECASE)
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
_ID_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def _slugify(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", normalized.lower()).strip("-")
    if not slug:
        raise ConfigError(f"Cannot make an id from heading {text!r}.")
    return slug


def _finish_profile(section: str, title: str, lines: list[str]):
    metadata: dict[str, str] = {}
    body: list[str] = []
    for line in lines:
        match = _METADATA_LINE.match(line.strip())
        if match:
            metadata[match.group(1).lower()] = match.group(2).strip()
        else:
            body.append(line)

    profile = "\n".join(body).strip()
    if not profile:
        raise ConfigError(f"Profile {title!r} has no text.")

    raw_id = metadata.get("id") or _slugify(title)
    profile_id = raw_id if _ID_PATTERN.match(raw_id) else _slugify(raw_id)

    if section == "advocates":
        raw_side = metadata.get("side", "").strip().lower()
        if raw_side not in _SIDE_FROM_FILE:
            raise ConfigError(
                f"Advocate {title!r} needs 'Side: justified' or 'Side: not justified' "
                f"(found {metadata.get('side')!r})."
            )
        return Advocate(id=profile_id, title=title, profile=profile, side=_SIDE_FROM_FILE[raw_side])

    return Judge(id=profile_id, title=title, profile=profile)


def parse_profiles(markdown: str) -> tuple[tuple[Advocate, ...], tuple[Judge, ...]]:
    """Parse the asset-pack profiles markdown into advocates and judges."""
    advocates: list[Advocate] = []
    judges: list[Judge] = []
    section: str | None = None
    current_title: str | None = None
    current_lines: list[str] = []

    def flush() -> None:
        nonlocal current_title, current_lines
        if section not in ("advocates", "judges") or current_title is None:
            current_title, current_lines = None, []
            return
        profile = _finish_profile(section, current_title, current_lines)
        if section == "advocates":
            advocates.append(profile)  # type: ignore[arg-type]
        else:
            judges.append(profile)  # type: ignore[arg-type]
        current_title, current_lines = None, []

    for line in markdown.splitlines():
        heading = _HEADING.match(line)
        if heading:
            level, text = len(heading.group(1)), heading.group(2).strip()
            if level <= 2:
                flush()
                lowered = text.lower()
                section = lowered if lowered in ("advocates", "judges") else None
                continue
            if level == 3:
                flush()
                if section in ("advocates", "judges"):
                    current_title = text
                continue
        if current_title is not None:
            current_lines.append(line)
    flush()

    if len(advocates) != 4:
        raise ConfigError(f"Expected 4 advocates in profiles, found {len(advocates)}.")
    if len(judges) != 3:
        raise ConfigError(f"Expected 3 judges in profiles, found {len(judges)}.")

    for_label = [advocate.id for advocate in advocates if advocate.side == "for"]
    against_label = [advocate.id for advocate in advocates if advocate.side == "against"]
    if len(for_label) != 2 or len(against_label) != 2:
        raise ConfigError(
            "Expected 2 advocates for 'justified' and 2 for 'not justified'; "
            f"found {len(for_label)} and {len(against_label)}."
        )

    ids = [advocate.id for advocate in advocates] + [judge.id for judge in judges]
    if len(ids) != len(set(ids)):
        raise ConfigError("Participant ids must be unique.")

    return tuple(advocates), tuple(judges)


def load_case(path: Path | str = CASE_FILE) -> str:
    """Load the full charge sheet text."""
    case_path = Path(path)
    if not case_path.is_file():
        raise ConfigError(f"Charge sheet not found: {case_path}")
    text = case_path.read_text(encoding="utf-8").strip()
    if not text:
        raise ConfigError(f"Charge sheet is empty: {case_path}")
    return text


def load_profiles(path: Path | str = PROFILES_FILE) -> tuple[tuple[Advocate, ...], tuple[Judge, ...]]:
    """Load and parse the profiles markdown file."""
    profiles_path = Path(path)
    if not profiles_path.is_file():
        raise ConfigError(f"Profiles file not found: {profiles_path}")
    return parse_profiles(profiles_path.read_text(encoding="utf-8"))


CASE_TEXT = load_case()
ADVOCATES, JUDGES = load_profiles()
PARTICIPANTS = ADVOCATES + JUDGES
ROLE_IDS = tuple(participant.id for participant in PARTICIPANTS)

# Seven role -> model maps. These are the only model ids in runtime code.
# Roles are in the asset pack's order: four advocates, then three judges.
V2_MODELS: dict[str, str] = {
    "jon-snow": "openai/gpt-5-nano",
    "tyrion-lannister": "google/gemini-2.5-flash-lite",
    "daenerys-targaryen": "meta-llama/llama-3.3-70b-instruct",
    "grey-worm": "deepseek/deepseek-v4.1-flash-1214",
    "judge-a": "qwen/qwen3.7-flash",
    "judge-b": "mistralai/mistral-small-24b-instruct-2501",
    "judge-c": "amazon/nova-lite-v1",
}

# Version 1 puts the first listed model on all seven roles.
V1_MODELS: dict[str, str] = {
    role_id: next(iter(V2_MODELS.values())) for role_id in ROLE_IDS
}


def _validated(models: Mapping[str, str], version: int) -> dict[str, str]:
    if not isinstance(models, Mapping):
        raise ConfigError(f"Version {version} model map must be a mapping.")

    missing = [role_id for role_id in ROLE_IDS if role_id not in models]
    if missing:
        raise ConfigError(
            f"Version {version} model map is missing role(s): {', '.join(missing)}."
        )
    extra = [role_id for role_id in models if role_id not in ROLE_IDS]
    if extra:
        raise ConfigError(
            f"Version {version} model map has unknown role(s): {', '.join(extra)}."
        )

    resolved: dict[str, str] = {}
    for role_id in ROLE_IDS:
        model = models[role_id]
        if not isinstance(model, str) or not model.strip():
            raise ConfigError(f"Version {version} has no model for role {role_id!r}.")
        resolved[role_id] = model.strip()

    if version == 2:
        distinct = set(resolved.values())
        if len(distinct) < len(ROLE_IDS):
            raise ConfigError(
                f"Version 2 needs {len(ROLE_IDS)} distinct models; got {len(distinct)}."
            )
    elif len(set(resolved.values())) != 1:
        raise ConfigError("Version 1 must use one model for all seven roles.")

    return resolved


def models_for(version: int) -> dict[str, str]:
    """Return a fresh role -> model map for version 1 or 2.

    Raises ConfigError if the version is unknown, role keys are missing or
    extra, or version 2 has fewer than seven distinct models.
    """
    if isinstance(version, bool) or not isinstance(version, int) or version not in (1, 2):
        raise ConfigError(f"Unknown version {version!r}; expected 1 or 2.")
    if version == 1:
        return _validated(V1_MODELS, 1)
    return _validated(V2_MODELS, 2)
