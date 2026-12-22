import fnmatch
import json
import re
from pathlib import Path

import yaml

WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "publish-extension.yml"
PUBLISH_TOOLS = WORKFLOW.parents[1] / "publish"
FULL_SHA = re.compile(r"^[0-9a-f]{40}$")
VSIX_IN_RUNNER_TEMP = '"$RUNNER_TEMP/vsix/extension.vsix"'


def load():
    text = WORKFLOW.read_text(encoding="utf-8")
    return text, yaml.safe_load(text)


def steps(doc, job):
    return doc["jobs"][job]["steps"]


def runs(doc, job):
    return [s.get("run", "") for s in steps(doc, job)]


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
    _, doc = load()
    version = [s for s in steps(doc, "build") if s.get("id") == "version"][0]
    assert version["env"]["RUN_NUMBER"] == "${{ github.run_number }}"
    assert "${{" not in version["run"]
    assert "app/vscode/package.json" in version["run"] and "$RUN_NUMBER" in version["run"]
    assert 'echo "version=$(' not in version["run"], "a command substitution inside echo hides a failed read"
    build = [s for s in steps(doc, "build") if s.get("id") == "build"][0]
    assert build["env"]["VERSION"] == "${{ steps.version.outputs.version }}"
    assert '--version "$VERSION"' in build["run"] and "${{" not in build["run"]


def test_manifest_patch_is_zero_because_ci_owns_the_patch_part():
    pkg = json.loads((WORKFLOW.parents[2] / "app" / "vscode" / "package.json").read_text(encoding="utf-8"))
    assert pkg["version"].split(".")[2] == "0", (
        "package.json holds <major>.<minor>.0: CI builds <major>.<minor>.<run number>, and the first CI "
        "version must be higher than the manual first upload")


def test_only_the_publish_job_can_get_the_marketplace_token():
    # A test, a dev dependency or the build runs repo code: none of it runs where id-token is live.
    _, doc = load()
    assert doc["permissions"] == {"contents": "read"}
    assert "permissions" not in doc["jobs"]["build"]
    assert doc["jobs"]["publish"]["permissions"] == {"id-token": "write", "contents": "read"}
    assert "environment" not in doc["jobs"]["build"]


def test_publish_job_runs_no_repo_code():
    _, doc = load()
    job = doc["jobs"]["publish"]
    assert job["needs"] == "build"
    checkout = [s for s in job["steps"] if s.get("uses", "").startswith("actions/checkout@")][0]
    assert checkout["with"]["sparse-checkout"] == ".github/publish"
    assert checkout["with"]["sparse-checkout-cone-mode"] is False
    for name in doc["jobs"]:
        kept = [s["with"]["persist-credentials"] for s in steps(doc, name) if s.get("uses", "").startswith("actions/checkout@")]
        assert kept == [False], "the checkout leaves no repository token on disk for a later step"
    commands = [run for run in runs(doc, "publish") if run]
    assert [run.split()[0] for run in commands] == ["npm", ".github/publish/node_modules/.bin/vsce"]
    assert all("\n" not in run.strip() for run in commands)


def test_two_jobs_and_text_holds_no_secret():
    text, doc = load()
    assert list(doc["jobs"]) == ["build", "publish"]
    assert "secrets." not in text
    assert "VSCE_PAT" not in text
    assert "--pat" not in text


def test_every_action_is_pinned_by_commit_sha_and_uv_by_version():
    _, doc = load()
    for job in doc["jobs"]:
        uses = [s["uses"] for s in steps(doc, job) if "uses" in s]
        assert uses
        for use in uses:
            assert FULL_SHA.match(use.split("@", 1)[1]), use
    uv = [s for s in steps(doc, "build") if s.get("uses", "").startswith("astral-sh/setup-uv@")][0]
    assert re.fullmatch(r"\d+\.\d+\.\d+", uv["with"]["version"])


def test_vsce_publish_uses_oidc_skip_duplicate_and_the_built_vsix():
    _, doc = load()
    commands = [run for run in runs(doc, "publish") if "vsce publish" in run]
    assert len(commands) == 1
    for option in ("--oidc", "--skip-duplicate", f"--packagePath {VSIX_IN_RUNNER_TEMP}"):
        assert option in commands[0]
    assert "${{" not in commands[0]


def test_vsce_comes_from_the_lockfile_and_runs_no_install_script():
    # The publish right is live in this job: npx with no lockfile lets a new release of any
    # package in the vsce tree run there.
    text, doc = load()
    assert "npx" not in text
    install = [s for s in steps(doc, "publish") if s.get("run", "").startswith("npm ci")]
    assert len(install) == 1 and "--ignore-scripts" in install[0]["run"]
    assert install[0]["working-directory"] == PUBLISH_TOOLS.relative_to(WORKFLOW.parents[2]).as_posix()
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
    for job in ("build", "publish"):
        assert "github.repository == 'cezkid/jobs'" in doc["jobs"][job]["if"]
        assert "github.ref == 'refs/heads/main'" in doc["jobs"][job]["if"]
    assert doc["jobs"]["publish"]["environment"] == "marketplace"


def test_tests_run_before_the_build_and_a_failed_build_fails_the_job():
    _, doc = load()
    build_runs = runs(doc, "build")
    tested = [i for i, run in enumerate(build_runs) if "pytest" in run]
    built = [i for i, run in enumerate(build_runs) if "uv run app/vscode_ext.py" in run]
    assert tested and tested[0] < built[0]
    for name in ("test_vscode_ext.py", "test_update.py", "test_bridge.py"):
        assert name in build_runs[tested[0]]
    build = build_runs[built[0]]
    assert 'echo "vsix=$(' not in build, "a command substitution inside echo hides a failed build"
    assert 'test -f "$vsix"' in build


def test_vsce_is_the_only_publish_step_and_node_is_22_or_newer():
    _, doc = load()
    publishers = [run for job in doc["jobs"] for run in runs(doc, job) if " publish " in run]
    assert len(publishers) == 1
    for job in doc["jobs"]:
        node = [s for s in steps(doc, job) if s.get("uses", "").startswith("actions/setup-node@")]
        assert int(str(node[0]["with"]["node-version"]).split(".")[0]) >= 22


def test_the_vsix_that_the_repo_builder_made_is_the_one_published():
    _, doc = load()
    build = [s for s in steps(doc, "build") if s.get("id") == "build"][0]
    assert "uv run app/vscode_ext.py" in build["run"]
    assert f'cp "$vsix" {VSIX_IN_RUNNER_TEMP}' in build["run"]
    upload = [s for s in steps(doc, "build") if s.get("uses", "").startswith("actions/upload-artifact@")][0]
    download = [s for s in steps(doc, "publish") if s.get("uses", "").startswith("actions/download-artifact@")][0]
    assert upload["with"]["name"] == download["with"]["name"]
    assert upload["with"]["path"] == "${{ runner.temp }}/vsix/extension.vsix"
    assert upload["with"]["if-no-files-found"] == "error"
    assert download["with"]["path"] == "${{ runner.temp }}/vsix"
