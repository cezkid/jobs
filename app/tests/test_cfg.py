import ast
import importlib
import re
import sys
from pathlib import Path

import pytest

import cfg

# modules whose import-time paths name the user's files; any other loaded app module is checked too
PATH_MODULES = ("about", "ai", "apply.answers", "apply.browser", "apply.lab", "autorun", "daily", "doctor", "jobs",
                "launch", "look", "resume.facts", "resume.feedback", "resume.gaps", "resume.import_pdf",
                "resume.typeface", "sent", "status", "today", "update", "vscode_ext", "workspace")


def test_every_profile_loads_with_defaults():
    profiles = sorted(cfg.PROFILES.glob("*.yml"))
    assert profiles
    for path in profiles:
        config = cfg.load(path)
        assert config["api"]["base"] and config["resume"]["master"], path
        assert config["profile"]["name"] and config["passes"], path


def test_missing_config_names_setup(tmp_path):
    with pytest.raises(SystemExit, match="job-setup"):
        cfg.load(tmp_path / "config.yml")


def test_no_module_path_reaches_the_checkouts_own_files():
    # a seeded never_mention note, resume or Today.md in a checkout changed test results or was overwritten
    for name in PATH_MODULES:
        importlib.import_module(name)
    private = {*cfg.PRIVATE_DIRS, ".data", "Today.md"}
    assert not cfg.PRIVATE.resolve().is_relative_to(cfg.ROOT.resolve())
    leaks = [f"{m.__name__}.{k}" for m in list(sys.modules.values())
             if str(getattr(m, "__file__", None) or "").startswith(str(cfg.APP))
             for k, v in vars(m).items() if isinstance(v, Path) and v.is_relative_to(cfg.ROOT)
             and v.relative_to(cfg.ROOT).parts[:1] and v.relative_to(cfg.ROOT).parts[0] in private]
    assert leaks == []


def test_no_code_joins_the_program_folder_to_the_users_files():
    # cfg.ROOT / ".data" inside a function reached a checkout's own files from a test
    target = r"""f?["'](\.data|My Settings|My Resume|My Jobs|Today\.md)"""
    joins = re.compile(rf"\b(ROOT|SRC|REPO|parents\[\d\]|parent)\)?\s*/\s*{target}|joinpath\(\s*{target}")
    found = [f"{p.relative_to(cfg.ROOT)}:{n}" for p in sorted(cfg.APP.rglob("*.py")) if p.relative_to(cfg.APP).parts[0] != "tests"
             for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if joins.search(line)]
    assert found == []


def test_cfg_imports_only_the_standard_library():
    # app/web/qa.py imports cfg in its own env (playwright only): a pyyaml import on top broke it
    for path in (cfg.APP / "cfg.py", cfg.APP / "software.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names = [a.name.split(".")[0] for n in tree.body if isinstance(n, ast.Import) for a in n.names]
        names += [n.module.split(".")[0] for n in tree.body if isinstance(n, ast.ImportFrom) and n.module]
        assert [n for n in names if n not in sys.stdlib_module_names and n != "software"] == [], path.name


def test_load_reads_the_search_settings_file(tmp_path, monkeypatch):
    path = tmp_path / "mine.yml"
    path.write_text("profile: {name: Nurse roles}\npasses: []\n", encoding="utf-8")
    monkeypatch.setattr(cfg, "SETTINGS", path)
    config = cfg.load()
    assert config["profile"]["name"] == "Nurse roles"
    assert config["api"]["page_limit"] == 100


def test_merge_keeps_sibling_keys_and_replaces_lists():
    merged = cfg.merge({"resume": {"model": "opus", "timeout_s": 180}, "l": [1, 2]}, {"resume": {"model": "sonnet"}, "l": [3]})
    assert merged == {"resume": {"model": "sonnet", "timeout_s": 180}, "l": [3]}


def test_q_only_as_one_title_phrase(tmp_path):
    """Alone, q matches posting prose; the job search has no OR, so a list can't mean either form."""
    path = tmp_path / "c.yml"
    path.write_text("passes: [{tier: a, label: A, params: {category: [healthcare]}}]\n", encoding="utf-8")
    assert cfg.load(path)["passes"][0]["params"]["category"] == ["healthcare"]
    path.write_text("passes: [{tier: a, label: A, params: {q: nurse}}]\n", encoding="utf-8")
    with pytest.raises(ValueError, match="q_fields: title"):
        cfg.load(path)
    path.write_text("passes: [{tier: a, label: A, params: {q: [registered nurse, RN], q_fields: title}}]\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no OR"):
        cfg.load(path)
    path.write_text("passes: [{tier: a, label: A, params: {q: RN, q_fields: title, countries: [us]}}]\n", encoding="utf-8")
    assert cfg.load(path)["passes"][0]["params"]["q"] == "RN"


def test_mixed_geography_rejected(tmp_path):
    path = tmp_path / "c.yml"
    path.write_text("passes: [{tier: a, label: A, params: {countries: [us], cities: [Springfield]}}]\n", encoding="utf-8")
    with pytest.raises(ValueError, match="OR together"):
        cfg.load(path)


# "hide" belongs to the blocklist: a misspelled staffing choice stops at load, never sorts silently
def test_staffing_lower_or_keep(tmp_path):
    path = tmp_path / "c.yml"
    path.write_text("passes: [{tier: a, label: A, params: {countries: [us]}}]\nrank: {staffing: keep}\n", encoding="utf-8")
    assert cfg.load(path)["rank"]["staffing"] == "keep"
    path.write_text("passes: [{tier: a, label: A, params: {countries: [us]}}]\nrank: {staffing: hide}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="blocklist.staffing"):
        cfg.load(path)
