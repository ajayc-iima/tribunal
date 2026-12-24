"""Tests for case data, sides and the V1/V2 model maps. No API calls."""

from __future__ import annotations

import pytest

from tribunal import config


def test_case_text_loads_from_charge_sheet():
    text = config.CASE_TEXT
    assert text == config.CASE_FILE.read_text(encoding="utf-8").strip()
    assert "TRB-JS-001" in text
    assert "Was Jon Snow justified in killing Daenerys Targaryen on purpose?" in text
    assert "Agreed factual record" in text


def test_participants_match_the_asset_pack():
    assert [a.id for a in config.ADVOCATES] == [
        "jon-snow",
        "tyrion-lannister",
        "daenerys-targaryen",
        "grey-worm",
    ]
    assert [j.id for j in config.JUDGES] == ["judge-a", "judge-b", "judge-c"]
    assert len(config.ROLE_IDS) == 7
    assert len(set(config.ROLE_IDS)) == 7
    assert [p.id for p in config.PARTICIPANTS] == list(config.ROLE_IDS)


def test_advocate_sides_are_explicit_and_balanced():
    sides = {advocate.id: advocate.side for advocate in config.ADVOCATES}
    assert sides == {
        "jon-snow": "for",
        "tyrion-lannister": "for",
        "daenerys-targaryen": "against",
        "grey-worm": "against",
    }
    assert list(sides.values()).count("for") == 2
    assert list(sides.values()).count("against") == 2
    assert set(sides.values()) <= set(config.SIDE_LABELS)


def test_every_profile_reads_its_side_from_the_file_not_its_name():
    raw = config.PROFILES_FILE.read_text(encoding="utf-8")
    for advocate in config.ADVOCATES:
        expected = f"### {advocate.title}\nID: {advocate.id}\nSide: {config.SIDE_LABELS[advocate.side]}"
        assert expected in raw.replace("\r\n", "\n")
        assert advocate.profile
        assert "Side:" not in advocate.profile
        assert "ID:" not in advocate.profile
    for judge in config.JUDGES:
        assert f"### {judge.title}" in raw
        assert f"ID: {judge.id}" in raw
        assert judge.profile
        assert "Judge profile based on" in judge.profile


def test_parse_profiles_requires_explicit_side():
    markdown = """
## Advocates
### A
Side: justified
Profile A
### B
Side: justified
Profile B
### C
Side: not justified
Profile C
### D
Side: not justified
Profile D
## Judges
### J1
Judge one
### J2
Judge two
### J3
Judge three
"""
    advocates, judges = config.parse_profiles(markdown)
    assert [a.side for a in advocates] == ["for", "for", "against", "against"]
    assert [a.id for a in advocates] == ["a", "b", "c", "d"]
    assert len(judges) == 3

    missing_side = markdown.replace("Side: justified\nProfile B", "Profile B")
    with pytest.raises(config.ConfigError, match="Side"):
        config.parse_profiles(missing_side)

    bad_side = markdown.replace("Side: justified\nProfile B", "Side: maybe\nProfile B")
    with pytest.raises(config.ConfigError, match="Side"):
        config.parse_profiles(bad_side)


def test_parse_profiles_checks_counts_and_duplicate_ids():
    incomplete = "## Advocates\n### A\nSide: justified\nText\n## Judges\n### J\nText\n"
    with pytest.raises(config.ConfigError, match="4 advocates"):
        config.parse_profiles(incomplete)

    duplicate = """
## Advocates
### Same
ID: one
Side: justified
Text one
### Same
ID: one
Side: justified
Text two
### Third
Side: not justified
Text three
### Fourth
Side: not justified
Text four
## Judges
### J1
Text
### J2
Text
### J3
Text
"""
    with pytest.raises(config.ConfigError, match="unique"):
        config.parse_profiles(duplicate)


def test_models_for_version_1_uses_first_model_for_all_roles():
    models = config.models_for(1)
    assert list(models) == list(config.ROLE_IDS)
    assert len(models) == 7
    first_model = next(iter(config.V2_MODELS.values()))
    assert set(models.values()) == {first_model}


def test_models_for_version_2_has_seven_distinct_models():
    models = config.models_for(2)
    assert list(models) == list(config.ROLE_IDS)
    assert models == config.V2_MODELS
    assert len(set(models.values())) == 7
    assert all(isinstance(model, str) and model.strip() for model in models.values())


def test_models_for_returns_a_fresh_copy():
    first = config.models_for(1)
    first["jon-snow"] = "changed/model"
    assert config.models_for(1)["jon-snow"] != "changed/model"

    second = config.models_for(2)
    second.clear()
    assert len(config.models_for(2)) == 7


@pytest.mark.parametrize("version", [0, 3, -1, "1", None, True, 1.0])
def test_models_for_rejects_unknown_versions(version):
    with pytest.raises(config.ConfigError, match="Unknown version"):
        config.models_for(version)


def test_version_2_rejects_fewer_than_seven_distinct_models(monkeypatch):
    duplicated = dict(config.V2_MODELS)
    first, second = list(duplicated)[:2]
    duplicated[second] = duplicated[first]
    monkeypatch.setattr(config, "V2_MODELS", duplicated)
    with pytest.raises(config.ConfigError, match="distinct"):
        config.models_for(2)


def test_version_2_rejects_missing_role(monkeypatch):
    incomplete = dict(config.V2_MODELS)
    del incomplete["judge-c"]
    monkeypatch.setattr(config, "V2_MODELS", incomplete)
    with pytest.raises(config.ConfigError, match="missing role"):
        config.models_for(2)


def test_version_2_rejects_empty_model_and_unknown_role(monkeypatch):
    blank = dict(config.V2_MODELS)
    blank["jon-snow"] = "  "
    monkeypatch.setattr(config, "V2_MODELS", blank)
    with pytest.raises(config.ConfigError, match="no model"):
        config.models_for(2)

    extra = dict(config.V2_MODELS)
    extra["extra-role"] = "openai/gpt-5-nano"
    monkeypatch.setattr(config, "V2_MODELS", extra)
    with pytest.raises(config.ConfigError, match="unknown role"):
        config.models_for(2)
