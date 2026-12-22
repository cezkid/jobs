import fnmatch
import json
import re
from pathlib import Path

import yaml

WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "publish-extension.yml"
PUBLISH_TOOLS = WORKFLOW.parents[1] / "publish"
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


def test_vsce_publish_uses_oidc_skip_duplicate_and_package_path():
    _, doc = load()
    commands = publish_command(doc)
    assert len(commands) == 1
    command = commands[0]
    for option in ("--oidc", "--skip-duplicate", "--packagePath"):
        assert option in command


def test_vsce_comes_from_the_lockfile_and_runs_no_install_script():
    # The publish right is live in this job: npx with no lockfile lets a new release of any
    # package in the vsce tree run there.
    text, doc = load()
    steps = doc["jobs"]["publish"]["steps"]
    assert "npx" not in text
    install = [s for s in steps if s.get("run", "").startswith("npm ci")]
    assert len(install) == 1 and "--ignore-scripts" in install[0]["run"]
    assert install[0]["working-directory"] == PUBLISH_TOOLS.relative_to(WORKFLOW.parents[2]).as_posix()
    assert publish_command(doc)[0].startswith(".github/publish/node_modules/.bin/vsce publish ")
    pkg = json.loads((PUBLISH_TOOLS / "package.json").read_text(encoding="utf-8"))
    assert re.fullmatch(r"4\.\d+\.\d+", pkg["dependencies"]["@vscode/vsce"])
    lock = json.loads((PUBLISH_TOOLS / "package-lock.json").read_text(encoding="utf-8"))
    assert lock["packages"]["node_modules/@vscode/vsce"]["version"] == pkg["dependencies"]["@vscode/vsce"]
    for name, entry in lock["packages"].items():
        if name:
            assert entry.get("integrity", "").startswith("sha512-"), name


def test_only_main_of_this_repository_publishes():
    # workflow_dispatch runs from any branch, and a fork's main gets the push trigger too
    _, doc = load()
    job = doc["jobs"]["publish"]
    assert "github.repository == 'cezkid/jobs'" in job["if"]
    assert "github.ref == 'refs/heads/main'" in job["if"]
    assert job["environment"] == "marketplace"


def test_tests_run_before_the_version_is_public_and_a_failed_build_fails_the_job():
    _, doc = load()
    steps = doc["jobs"]["publish"]["steps"]
    runs = [s.get("run", "") for s in steps]
    tested = [i for i, run in enumerate(runs) if "pytest" in run]
    published = [i for i, run in enumerate(runs) if "vsce publish" in run]
    assert tested and tested[0] < published[0]
    for name in ("test_vscode_ext.py", "test_update.py", "test_bridge.py"):
        assert name in runs[tested[0]]
    build = [s for s in steps if s.get("id") == "build"][0]["run"]
    assert 'echo "vsix=$(' not in build, "a command substitution inside echo hides a failed build"
    assert 'test -f "$vsix"' in build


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
    publish = [s for s in doc["jobs"]["publish"]["steps"] if "vsce publish" in s.get("run", "")][0]
    assert publish["env"]["VSIX"] == "${{ steps.build.outputs.vsix }}"
    assert '--packagePath "$VSIX"' in publish["run"] and "${{" not in publish["run"]
