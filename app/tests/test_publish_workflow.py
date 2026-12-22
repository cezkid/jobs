import re
from pathlib import Path

import yaml

WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "publish-extension.yml"
FULL_SHA = re.compile(r"^[0-9a-f]{40}$")


def load():
    text = WORKFLOW.read_text(encoding="utf-8")
    return text, yaml.safe_load(text)


def publish_command(doc):
    steps = doc["jobs"]["publish"]["steps"]
    return [s["run"] for s in steps if "vsce" in s.get("run", "")]


def test_triggers_are_main_push_on_package_json_and_manual():
    _, doc = load()
    triggers = doc[True]  # YAML reads the key `on` as boolean True
    assert triggers["push"]["branches"] == ["main"]
    assert triggers["push"]["paths"] == ["app/vscode/package.json"]
    assert "workflow_dispatch" in triggers


def test_permissions_are_only_id_token_write_and_contents_read():
    _, doc = load()
    assert doc["permissions"] == {"id-token": "write", "contents": "read"}
    assert "permissions" not in doc["jobs"]["publish"]


def test_one_job_and_text_holds_no_secret():
    text, doc = load()
    assert list(doc["jobs"]) == ["publish"]
    assert "secrets." not in text
    assert "VSCE_PAT" not in text
    assert "--pat" not in text


def test_every_action_is_pinned_by_commit_sha():
    _, doc = load()
    uses = [s["uses"] for s in doc["jobs"]["publish"]["steps"] if "uses" in s]
    assert len(uses) >= 3
    for use in uses:
        assert FULL_SHA.match(use.split("@", 1)[1]), use


def test_vsce_publish_uses_oidc_skip_duplicate_package_path_and_exact_version():
    _, doc = load()
    commands = publish_command(doc)
    assert len(commands) == 1
    command = commands[0]
    assert re.search(r"@vscode/vsce@4\.\d+\.\d+ publish ", command)
    for option in ("--oidc", "--skip-duplicate", "--packagePath"):
        assert option in command


def test_vsce_is_the_only_publish_step_and_node_is_22_or_newer():
    _, doc = load()
    steps = doc["jobs"]["publish"]["steps"]
    publishers = [s for s in steps if re.search(r"\bpublish\b", s.get("run", ""))]
    assert len(publishers) == 1
    node = [s for s in steps if s.get("uses", "").startswith("actions/setup-node@")]
    assert int(str(node[0]["with"]["node-version"]).split(".")[0]) >= 22


def test_vsix_comes_from_the_repo_builder():
    _, doc = load()
    build = [s for s in doc["jobs"]["publish"]["steps"] if s.get("id") == "build"]
    assert "uv run app/vscode_ext.py" in build[0]["run"]
    assert "steps.build.outputs.vsix" in publish_command(doc)[0]
