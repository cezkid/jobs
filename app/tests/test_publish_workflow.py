import fnmatch
import json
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


def test_triggers_are_main_push_except_site_only_changes_and_manual():
    # a trigger on package.json alone => a program fix with no version change never reaches a user
    _, doc = load()
    triggers = doc[True]  # YAML reads the key `on` as boolean True
    assert triggers["push"]["branches"] == ["main"]
    assert "paths" not in triggers["push"]
    assert triggers["push"]["paths-ignore"] == ["docs/**"]
    assert "workflow_dispatch" in triggers


def test_trigger_covers_program_changes_and_leaves_out_site_only_changes():
    _, doc = load()
    ignored = doc[True]["push"]["paths-ignore"]

    def publishes(changed):
        return any(not any(fnmatch.fnmatch(f, pattern.replace("**", "*")) for pattern in ignored) for f in changed)

    assert publishes(["app/update.py"])
    assert publishes(["app/vscode/extension.js", "docs/index.html"])
    assert not publishes(["docs/index.html", "docs/research/a.html"])


def test_version_step_joins_the_manifest_minor_and_the_run_number_without_injection():
    text, doc = load()
    steps = doc["jobs"]["publish"]["steps"]
    version = [s for s in steps if s.get("id") == "version"][0]
    assert version["env"]["RUN_NUMBER"] == "${{ github.run_number }}"
    assert "${{" not in version["run"]
    assert "app/vscode/package.json" in version["run"] and "$RUN_NUMBER" in version["run"]
    build = [s for s in steps if s.get("id") == "build"][0]
    assert build["env"]["VERSION"] == "${{ steps.version.outputs.version }}"
    assert '--version "$VERSION"' in build["run"] and "${{" not in build["run"]


def test_manifest_patch_is_zero_because_ci_owns_the_patch_part():
    pkg = json.loads((WORKFLOW.parents[2] / "app" / "vscode" / "package.json").read_text(encoding="utf-8"))
    assert pkg["version"].split(".")[2] == "0", (
        "package.json holds <major>.<minor>.0: CI builds <major>.<minor>.<run number>, and the first CI "
        "version must be higher than the manual first upload")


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
