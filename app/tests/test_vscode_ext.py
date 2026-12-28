import hashlib
import io
import json
import re
import shutil
import struct
import subprocess
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pytest

import launch
import vscode_ext

NS = {"v": "http://schemas.microsoft.com/developer/vsx-schema/2011"}


def test_vsix_holds_a_manifest_vscode_accepts(tmp_path):
    # malformed vsix => install fails at launch and the window opens without its start page
    path = vscode_ext.build(tmp_path)
    pkg = vscode_ext.manifest()
    assert path.name == f"cez.job-finder-{pkg['version']}.vsix"
    with zipfile.ZipFile(path) as z:
        own = sorted(n for n in z.namelist() if not n.startswith(vscode_ext.PROGRAM_DIR + "/"))
        assert own == ["[Content_Types].xml", "extension.vsixmanifest", "extension/LICENSE.txt", "extension/README.md",
                       "extension/chat.js", "extension/extension.js", "extension/install.js", "extension/jobs.js", "extension/media/activity.svg",
                       "extension/media/fonts/OFL-literata.txt", "extension/media/fonts/literata-italic.woff2",
                       "extension/media/fonts/literata.woff2", "extension/media/icon.png", "extension/package.json",
                       "extension/program-digest.json", "extension/program-files.json",
                       "extension/say.json", "extension/selfupdate.js", "extension/setup-form.json", "extension/setup.js",
                       "extension/shell.js", "extension/start.js", "extension/today.js"]
        identity = ElementTree.fromstring(z.read("extension.vsixmanifest")).find("v:Metadata/v:Identity", NS)
        ElementTree.fromstring(z.read("[Content_Types].xml"))
        packed = json.loads(z.read("extension/package.json"))
    assert (identity.get("Publisher"), identity.get("Id"), identity.get("Version")) == (
        pkg["publisher"], pkg["name"], pkg["version"])
    assert packed == pkg
    assert not list(tmp_path.glob("*.tmp"))


STAMP = "9.8.765"


def stamped_parts(tmp_path):
    path = vscode_ext.build(tmp_path, version=STAMP)
    with zipfile.ZipFile(path) as z:
        return path, {n: z.read(n) for n in z.namelist()}


def test_stamped_build_carries_the_version_in_both_manifests_and_the_file_name(tmp_path):
    # the folder's manifest and the installed extension disagree => the window says it is out of date forever
    path, parts = stamped_parts(tmp_path)
    assert path.name == f"cez.job-finder-{STAMP}.vsix"
    assert json.loads(parts["extension/package.json"])["version"] == STAMP
    assert json.loads(parts[vscode_ext.PROGRAM_DIR + "/app/vscode/package.json"])["version"] == STAMP
    identity = ElementTree.fromstring(parts["extension.vsixmanifest"]).find("v:Metadata/v:Identity", NS)
    assert identity.get("Version") == STAMP
    plain = {**json.loads(parts[vscode_ext.PROGRAM_DIR + "/app/vscode/package.json"]), "version": vscode_ext.manifest()["version"]}
    assert plain == vscode_ext.manifest()


def test_stamped_build_digest_matches_the_program_the_swap_records(tmp_path):
    # a digest of the unstamped program => every window start runs the update again
    import update
    _, parts = stamped_parts(tmp_path)
    prefix = vscode_ext.PROGRAM_DIR + "/"
    program = tmp_path / "program"
    for name, data in parts.items():
        if name.startswith(prefix):
            target = program / name[len(prefix):]
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
    (tmp_path / update.PROGRAM_LIST).write_bytes(parts[vscode_ext.LIST_FILE])
    (tmp_path / update.PROGRAM_DIGEST).write_bytes(parts[vscode_ext.DIGEST_FILE])
    assert json.loads(parts[vscode_ext.LIST_FILE]) == sorted(p.relative_to(program).as_posix() for p in program.rglob("*") if p.is_file())
    carried = json.loads(parts[vscode_ext.DIGEST_FILE])["digest"]
    assert carried == vscode_ext.program_digest(update.shipped(program))
    root = tmp_path / "root"
    root.mkdir()
    assert update.swap_in(program, root)
    assert (root / update.DIGEST).read_text(encoding="utf-8") == carried
    assert json.loads((root / "app" / "vscode" / "package.json").read_text(encoding="utf-8"))["version"] == STAMP


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_install_from_before_the_list_updates_once_to_the_digest_the_build_carries(tmp_path):
    # 0.51.x recorded the digest of its own file set: the new build is behind once, then never again
    import update
    _, parts = stamped_parts(tmp_path)
    prefix = vscode_ext.PROGRAM_DIR + "/"
    program = tmp_path / "ext" / "program"
    for name, data in parts.items():
        if name.startswith(prefix):
            (program / name[len(prefix):]).parent.mkdir(parents=True, exist_ok=True)
            (program / name[len(prefix):]).write_bytes(data)
    (program.parent / update.PROGRAM_LIST).write_bytes(parts[vscode_ext.LIST_FILE])
    (program.parent / update.PROGRAM_DIGEST).write_bytes(parts[vscode_ext.DIGEST_FILE])
    (program / "stray.txt").write_text("a stray file", encoding="utf-8")
    carried = json.loads(parts[vscode_ext.DIGEST_FILE])["digest"]
    root = tmp_path / "root"
    (root / ".data").mkdir(parents=True)
    (root / update.DIGEST).write_text("digest-of-the-0.51-file-set", encoding="utf-8")

    def behind() -> bool:
        recorded = (root / update.DIGEST).read_text(encoding="utf-8")
        code = ("const s = require(process.argv[1]); const [c, r] = process.argv.slice(2);"
                "process.stdout.write(JSON.stringify(s.programBehind({hasGit: false, carried: c, recorded: r})));")
        run = subprocess.run(["node", "-e", code, str(vscode_ext.SOURCE / "start.js"), carried, recorded],
                             capture_output=True, text=True, encoding="utf-8", timeout=60)
        return json.loads(run.stdout)

    assert behind()
    assert update.swap_in(program, root)
    assert not behind()
    assert not update.swap_in(program, root)
    assert not behind()
    assert not (root / "stray.txt").exists()


def test_stamped_build_changes_nothing_when_no_version_is_given(tmp_path):
    first = vscode_ext.build(tmp_path / "a")
    second = vscode_ext.build(tmp_path / "b")
    with zipfile.ZipFile(first) as one, zipfile.ZipFile(second) as two:
        assert {n: one.read(n) for n in one.namelist()} == {n: two.read(n) for n in two.namelist()}
        assert json.loads(one.read("extension/package.json")) == vscode_ext.manifest()
        assert json.loads(one.read(vscode_ext.PROGRAM_DIR + "/app/vscode/package.json")) == vscode_ext.manifest()


def test_program_in_the_vsix_is_the_download_file_set_with_a_content_type_per_entry(tmp_path):
    # a missing content type => the Marketplace or VS Code refuses the package
    path = vscode_ext.build(tmp_path)
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        types = ElementTree.fromstring(z.read("[Content_Types].xml"))
    prog = vscode_ext.PROGRAM_DIR + "/"
    assert prog + "app/jobs.py" in names and prog + "AGENTS.md" in names
    assert not [n for n in names if n.startswith(prog + "docs/")]
    private = (*vscode_ext.cfg.PRIVATE_DIRS, ".data", ".venv", ".git")
    assert not [n for n in names if n.startswith(tuple(prog + d + "/" for d in private))]
    ns = "{http://schemas.openxmlformats.org/package/2006/content-types}"
    exts = {e.get("Extension") for e in types.iter(ns + "Default")}
    parts = {e.get("PartName") for e in types.iter(ns + "Override")}
    for name in names:
        if name == "[Content_Types].xml":
            continue
        suffix = Path(name).suffix
        assert (suffix in exts) if suffix else ("/" + name in parts), name


def test_vsix_build_needs_a_git_checkout(tmp_path, monkeypatch):
    # an installed folder has no .git => it never builds, it installs by id
    monkeypatch.setattr(vscode_ext.cfg, "ROOT", tmp_path)
    with pytest.raises(RuntimeError, match="git checkout"):
        vscode_ext.build(tmp_path / "out")


def test_extension_never_reads_files_from_the_program_folder():
    # Windows locks app/ files an extension holds open => the program update fails half way
    for name in vscode_ext.SHIPPED:
        if not name.endswith(".js"):
            continue
        source = (vscode_ext.SOURCE / name).read_text(encoding="utf-8")
        local = re.findall(r"require\(\s*['\"](\.[^'\"]*)", source)
        known = (*vscode_ext.SHIPPED, Path(vscode_ext.DIGEST_FILE).name)
        assert all(Path(r).name in known or f"{Path(r).name}.js" in known for r in local), (
            f"{name}: local require not shipped")
        if name == "shell.js":
            # the entry reads the installed copies of the extension itself, in VS Code's extensions folder: a
            # module of a copy (file), VS Code's list of installed extensions (file), a copy's package file
            assert re.findall(r"readFile\w*\(([^,)]+)", source) == ["file", "file", "path.join(folder"]
            continue
        assert "__dirname" not in source and "extensionPath" not in source
        # extension's own folder (installed copy, never app/) only as the Today page's font folder and
        # the program folder that setup and an update take the program from (a click, never activation)
        uses = re.findall(r"[^\n]*extensionUri[^\n]*", source)
        assert all("joinPath(context.extensionUri, ...today.FONT_DIR)" in u
                   or "context.extensionUri.fsPath, start.PROGRAM_FOLDER)" in u for u in uses), uses
        # files read: launcher's start-page marker, the dashboard's data, the look, which AI, a
        # link jobs.py hands over (taken = renamed in start.LINK_DIR) - all under .data/, never app/;
        # the skill this extension wrote for Claude (file = chat.skillFile);
        # the welcome page's saved answers (setup.ANSWERS); a scratch probe driver's request (reqFile,
        # JOBS_VSCODE_PROBE_HOLD's folder)
        # + resume import's own record of the file it just read (setup.SOURCE)
        # + the build's file list beside the program folder (setup's copy, a click)
        reads = ["file", "path.join(root", "path.join(root", "at(start.MARKER", "at(today.DATA", "path.join(root", "path.join(root", "path.join(root",
                 "path.join(root", "path.join(root", "file", "reqFile"] if name == "extension.js" else (
                     ["path.join(path.dirname(programDir"] if name == "install.js" else [])
        assert re.findall(r"readFile\w*\(([^,)]+)", source) == reads
    starts = (vscode_ext.SOURCE / "start.js").read_text(encoding="utf-8")
    assert 'MARKER = path.join(".data", ' in starts and 'AI_FILE = path.join(".data", ' in starts
    assert 'LINK_DIR = path.join(".data", ' in starts
    setups = (vscode_ext.SOURCE / "setup.js").read_text(encoding="utf-8")
    assert 'ANSWERS = path.join(".data", ' in setups and 'SOURCE = path.join(".data", ' in setups
    todays = (vscode_ext.SOURCE / "today.js").read_text(encoding="utf-8")
    assert 'DATA = path.join(".data", ' in todays and 'LOOK_FILE = path.join(".data", ' in todays


def test_extension_probe_runs_only_when_a_measurement_asks():
    # probe quits the window => on a user's computer it would close Job Finder at every start
    source = (vscode_ext.SOURCE / "extension.js").read_text(encoding="utf-8")
    body = source.split("function activate(context) {", 1)[1].split("\n}\n", 1)[0]
    # only the stand-down beside the retired add-on and the dashboard's registration run before it
    assert body.lstrip().startswith("if (vscode.extensions.getExtension(start.RETIRED_EXTENSION_ID)) return;\n"
                                    "  context.subscriptions.push(vscode.window.registerCustomEditorProvider(today.VIEW_TYPE")
    assert "const out = process.env[PROBE_ENV];" in body
    assert body.index("if (!out) return;") < body.index("PROBE_EDITOR_ENV") < body.index("probe(context, out, opened, warmed)")
    assert body.count("probe(") == 1


ACTIVATE_WITH_FAKE_VSCODE = """
const Module = require('module');
const [extension, retiredId, retired] = process.argv.slice(1);
const seen = {registered: [], executed: []};
const quiet = () => new Proxy(function () {}, {get: (t, k) => (k === Symbol.toPrimitive ? () => '' : quiet()), apply: () => quiet()});
const withFallback = (o) => new Proxy(o, {get: (t, k) => (k in t ? t[k] : quiet())});
const fake = withFallback({
  extensions: withFallback({getExtension: (id) => (retired === 'yes' && id === retiredId ? {id} : undefined)}),
  window: withFallback({registerCustomEditorProvider: (type) => { seen.registered.push(type); return {dispose() {}}; }}),
  workspace: withFallback({workspaceFolders: undefined}),
  commands: withFallback({executeCommand: (c) => { seen.executed.push(c); return Promise.resolve(); }}),
});
const load = Module._load;
Module._load = function (request, ...rest) { return request === 'vscode' ? fake : load.call(this, request, ...rest); };
const context = {subscriptions: [], extensionUri: {fsPath: '.'}, globalState: {get: () => undefined, update: () => Promise.resolve()}};
try { require(extension).activate(context); } catch (error) { seen.error = String(error); }
console.log(JSON.stringify(seen));
"""


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
@pytest.mark.parametrize("retired_listed", [True, False])
def test_window_stands_down_beside_the_retired_add_on_and_runs_without_it(retired_listed):
    # both register the same pages and commands => the one that starts second fails
    run = subprocess.run(["node", "-e", ACTIVATE_WITH_FAKE_VSCODE, str(vscode_ext.SOURCE / "extension.js"),
                          launch.RETIRED_EXTENSION_ID, "yes" if retired_listed else "no"],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert run.returncode == 0, run.stderr
    seen = json.loads(run.stdout)
    if retired_listed:
        assert seen == {"registered": [], "executed": []}
    else:
        # a real, whole activation, so the empty run above means the guard
        assert seen["registered"] and "error" not in seen, seen


def test_open_link_watcher_starts_with_every_window_not_only_a_measured_one():
    # registered after the probe's return => `jobs.py open` links never reach a user's window
    source = (vscode_ext.SOURCE / "extension.js").read_text(encoding="utf-8")
    body = source.split("function activate(context) {", 1)[1].split("\n}\n", 1)[0]
    assert body.count("startProgramWork(context);") == 1 and body.index("startProgramWork(context);") < body.index("if (!out) return;")
    assert "watchLinks(context, programRoot());" in source.split("function startProgramWork(context) {", 1)[1].split("\n}\n", 1)[0]
    watch = source.split("function watchLinks(context, root) {", 1)[1].split("\n}\n", 1)[0]
    assert "path.join(root, start.LINK_DIR)" in watch and "start.LINK_GLOB" in watch


def test_update_records_and_restart_line_alike_on_both_sides():
    # names out of step => Today never says restart, or jobs.py reads a record nobody writes
    import launch
    starts = (vscode_ext.SOURCE / "start.js").read_text(encoding="utf-8")
    assert f'RUNNING = path.join(".data", "{launch.RUNNING_RECORD}")' in starts
    assert f'INSTALLED = path.join(".data", "{launch.INSTALLED_RECORD}")' in starts
    assert f"const RESTART_LINE = {json.dumps(launch.RESTART_LINE)};" in starts
    source = (vscode_ext.SOURCE / "extension.js").read_text(encoding="utf-8")
    body = source.split("function activate(context) {", 1)[1].split("\n}\n", 1)[0]
    assert body.index("noteRunning(context);") < body.index("if (!out) return;")
    # never reloads the window itself: a chat mid-answer would be cut off
    assert "workbench.action.reloadWindow" not in source


def test_program_behind_names_and_gate_alike_on_both_sides():
    # names out of step => the window never updates, or updates on every start
    import launch
    import update
    starts = (vscode_ext.SOURCE / "start.js").read_text(encoding="utf-8")
    assert f'PROGRAM_DIGEST = path.join(".data", "{update.DIGEST.name}")' in starts
    assert f'SKIPPED_DIGEST_PREFIX = "{update.SKIPPED_DIGEST}"' in starts
    assert f'RETIRED_EXTENSION_ID = "{launch.RETIRED_EXTENSION_ID}"' in starts
    kept = ", ".join("path.join(" + ", ".join(f'"{part}"' for part in keep.parts) + ")" for keep in update.KEEP)
    installs = (vscode_ext.SOURCE / "install.js").read_text(encoding="utf-8")
    assert f"KEEP_FILES = [{kept}]" in installs
    source = (vscode_ext.SOURCE / "extension.js").read_text(encoding="utf-8")
    assert f'require("./{Path(vscode_ext.DIGEST_FILE).name}").digest' in source
    body = source.split("function updateProgramWhenBehind(root, carried = null, starting = () => {}) {", 1)[1].split("\n}\n", 1)[0]
    # one try, through the gate, never in a developer folder, no error page
    assert "programUv(root)" in body and "start.programBehind" in body
    assert 'hasGit: fs.existsSync(path.join(root, ".git"))' in body
    assert source.count("updateProgramWhenBehind(") == 3


def test_program_behind_digest_of_the_build_is_what_the_swap_records(tmp_path):
    # build and swap out of step => every window start runs the update again
    import update
    program = tmp_path / "program"
    (program / "app").mkdir(parents=True)
    (program / "app" / "jobs.py").write_text("x", encoding="utf-8")
    (program / "My Jobs").mkdir()
    (program / "My Jobs" / "a.txt").write_text("y", encoding="utf-8")
    (tmp_path / update.PROGRAM_LIST).write_text('["app/jobs.py"]', encoding="utf-8")
    built = vscode_ext.program_digest({"app/jobs.py": hashlib.sha256(b"x").hexdigest()})
    (tmp_path / update.PROGRAM_DIGEST).write_text(json.dumps({"digest": built}), encoding="utf-8")
    root = tmp_path / "root"
    root.mkdir()
    assert update.swap_in(program, root)
    assert (root / update.DIGEST).read_text(encoding="utf-8") == built
    (root / update.DIGEST).unlink()
    assert not update.swap_in(program, root)  # same files: digest written again, nothing swapped
    assert (root / update.DIGEST).read_text(encoding="utf-8") == built


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_program_behind_digest_read_by_node_equals_the_one_python_wrote(tmp_path):
    import update
    program = tmp_path / "program"
    (program / "app").mkdir(parents=True)
    (program / "app" / "jobs.py").write_text("x", encoding="utf-8")
    (tmp_path / update.PROGRAM_LIST).write_text('["app/jobs.py"]', encoding="utf-8")
    built = vscode_ext.program_digest({"app/jobs.py": hashlib.sha256(b"x").hexdigest()})
    (tmp_path / update.PROGRAM_DIGEST).write_text(json.dumps({"digest": built}), encoding="utf-8")
    root = tmp_path / "root"
    root.mkdir()
    update.swap_in(program, root)
    recorded = (root / update.DIGEST).read_text(encoding="utf-8")
    code = ("const s = require(process.argv[1]); const [c, r] = process.argv.slice(2);"
            "process.stdout.write(JSON.stringify([s.programBehind({hasGit: false, carried: c, recorded: r}),"
            "s.programBehind({hasGit: false, carried: c, recorded: ''})]));")
    run = subprocess.run(["node", "-e", code, str(vscode_ext.SOURCE / "start.js"), recorded, recorded],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert json.loads(run.stdout) == [False, True], run.stdout + run.stderr


def test_open_link_folder_and_names_alike_on_both_sides():
    # names out of step => every link waits 2 s, then opens in the browser
    import jobs
    starts = (vscode_ext.SOURCE / "start.js").read_text(encoding="utf-8")
    parts = re.search(r'LINK_DIR = path\.join\(([^)]*)\)', starts)[1]
    assert Path(*json.loads(f"[{parts}]")) == jobs.LINK_DIR
    assert 'LINK_GLOB = "*.json"' in starts
    assert re.search(r"LINK_MAX_AGE_MS = (\d+) \* 1000", starts)[1] == str(int(jobs.LINK_MAX_AGE))
    # temp name outside the pattern: the watcher never sees a half-written request
    source = (vscode_ext.cfg.APP / "jobs.py").read_text(encoding="utf-8")
    assert 'folder / f"{name}.tmp", folder / f"{name}.json"' in source and "uuid.uuid4().hex" in source


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_extension_logic_node_tests_pass():
    # start page logic broken => window opens on the wrong page, or Today rebuilt twice at once
    run = subprocess.run(["node", "--test", *map(str, sorted((vscode_ext.SOURCE / "test").glob("*.test.js")))],
                         capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert run.returncode == 0, run.stdout + run.stderr


def test_extension_has_no_link_handler():
    # a vscode:// handler answers any web page or posting, not just our own page => buttons live inside
    pkg = vscode_ext.manifest()
    assert not any(e.startswith("onUri") for e in pkg["activationEvents"])
    for name in (n for n in vscode_ext.SHIPPED if n.endswith(".js")):
        assert "registerUriHandler" not in (vscode_ext.SOURCE / name).read_text(encoding="utf-8")
    assert "uriHandler" not in json.dumps(pkg)


def test_extension_starts_with_the_folder_not_everywhere():
    # onStartupFinished alone = ~1 s later page on a profile's first start (app-window.md #p); `*`
    # would run it in every folder while it still lives in the default profile
    events = vscode_ext.manifest()["activationEvents"]
    assert "workspaceContains:app/jobs.py" in events and "onStartupFinished" in events
    assert "*" not in events and (vscode_ext.SOURCE.parent / "jobs.py").exists()


def test_extension_signals_ready_on_every_way_the_page_comes_up():
    # start page step (shown or failed) + Today restored w/ the window; a missed one = splash up to its cap
    source = (vscode_ext.SOURCE / "extension.js").read_text(encoding="utf-8")
    assert len(re.findall(r"finally \{\s*markReady\(root\);", source)) == 2
    assert 'READY = path.join(".data", "window-ready")' in (vscode_ext.SOURCE / "start.js").read_text(encoding="utf-8")
    import launch
    assert launch.READY_MARKER == "window-ready"


def test_today_dashboard_takes_today_md_only_in_job_finder_folder():
    # names out of step => Today.md opens as the plain page; association w/o the extension => same, by VS Code
    import workspace
    pkg = vscode_ext.manifest()
    editors = {e["selector"][0]["filenamePattern"]: e for e in pkg["contributes"]["customEditors"]}
    source = (vscode_ext.SOURCE / "today.js").read_text(encoding="utf-8")
    # Today.md => the dashboard; START HERE.md => the welcome page (Set me up button)
    views = {"Today.md": re.search(r'\bVIEW_TYPE = "([^"]+)"', source)[1],
             "START HERE.md": re.search(r'\bWELCOME_TYPE = "([^"]+)"', source)[1]}
    assert set(editors) == set(views)
    for name, view in views.items():
        editor = editors[name]
        assert editor["viewType"] == view == workspace.COMMON["workbench.editorAssociations"][name]
        assert f"onCustomEditor:{view}" in pkg["activationEvents"]
        # option: other folders' files of that name open as usual; only the workspace association picks it
        assert editor["priority"] == "option" and editor["selector"] == [{"filenamePattern": name}]


def test_vsix_carries_literata_and_its_licence(tmp_path):
    # no font in the vsix => the page falls back to Georgia (old-style figures dip "Job 46");
    # fonts w/o their OFL break the licence they ship under
    path = vscode_ext.build(tmp_path)
    styles = re.findall(r'(\w+): "([^"]+)"', (vscode_ext.SOURCE / "today.js").read_text(encoding="utf-8").split("const FONTS = ", 1)[1].split("\n", 1)[0])
    assert styles == [("normal", "literata.woff2"), ("italic", "literata-italic.woff2")]
    with zipfile.ZipFile(path) as z:
        files = {style: z.read(f"extension/media/fonts/{name}") for style, name in styles}
        assert b"SIL Open Font License" in z.read("extension/media/fonts/OFL-literata.txt")
        types = z.read("[Content_Types].xml").decode()
    assert 'Extension=".woff2" ContentType="font/woff2"' in types
    assert all(data[:4] == b"wOF2" for data in files.values())
    # the install site's face (same family, weights, optical size), not the resume's Caladea; reading a woff2
    # needs fontTools + brotli (site build tools, not test deps): `uv run --with fonttools --with brotli pytest`
    ttlib = pytest.importorskip("fontTools.ttLib")
    pytest.importorskip("brotli")
    for style, data in files.items():
        font = ttlib.TTFont(io.BytesIO(data))
        assert font["name"].getDebugName(1) == "Literata"
        assert [(a.axisTag, a.minValue, a.maxValue) for a in font["fvar"].axes] == [("wght", 400, 700)]
        assert bool(font["head"].macStyle & 2) == (style == "italic")
        # names reach past Western Europe: Polish, Czech, Turkish, Vietnamese
        assert all(ord(c) in font.getBestCmap() for c in "łŁčřşğőệ€")


def test_dashboard_colors_are_brand_tokens():
    # a color picked by hand drifts from the window + pages: two yellows, one failing contrast
    from window import brand
    source = (vscode_ext.SOURCE / "today.js").read_text(encoding="utf-8")
    used = {h.lower() for h in re.findall(r"#[0-9a-fA-F]{6}\b", source)}
    assert used and used <= {v.lower() for v in brand.TOKENS.values()}


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_dashboard_keeps_every_button_the_page_offers(tmp_path):
    # Python + the extension out of step => a card w/o its button, or words the extension refuses
    import test_today
    m = test_today.dashboard_model(tmp_path)
    data = tmp_path / "today.json"
    data.write_text(json.dumps(m), encoding="utf-8")
    script = (f"const t = require({json.dumps(str(vscode_ext.SOURCE / 'today.js'))});"
              f"const say = require({json.dumps(str(vscode_ext.SOURCE / 'say.json'))});"
              f"const m = t.model(JSON.parse(require('fs').readFileSync({json.dumps(str(data))}, 'utf8')), say);"
              # every job shown once, in its own section
              "const cards = m.sections.flatMap((s) => s.cards);"
              "console.log(JSON.stringify(cards.map((c) => [c.num, c.say.map((b) => b.words),"
              " !!c.posting, c.resume && c.resume.path, c.folder && c.folder.path]).sort((a, b) => a[0] - b[0])))")
    run = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert run.returncode == 0, run.stderr
    want = sorted(([c["num"], c["say"], bool(c["url"]), c["resume"], c["folder"]] for s in m["sections"] for c in s["cards"]),
                  key=lambda c: c[0])
    assert json.loads(run.stdout) == want
    assert any(c[3] for c in want) and any(c[4] for c in want)


@pytest.mark.skipif(not (shutil.which("node") and shutil.which("uv")), reason="node or uv not installed")
def test_dashboard_sent_click_moves_the_folder_and_undo_moves_it_back(tmp_path):
    # the dashboard's own "I sent it" + Undo (today.statusKeeper over start.runJobs, the extension's
    # path) against a demo job: a click that said "marked" but left the folder put => two truths
    import test_status
    jobs = tmp_path / "My Jobs"
    test_status.make_folder(jobs, "Example Co - Data Analyst", "https://jobs.example.com/1", "Example Co", "Data Analyst", "ex-1")
    settings = tmp_path / "My Settings" / "Search settings.yml"
    settings.parent.mkdir()
    import yaml
    example = yaml.safe_load((vscode_ext.SOURCE.parent / "profiles" / "example.yml").read_text(encoding="utf-8"))
    settings.write_text(yaml.safe_dump({**example, "db": str(tmp_path / "jobs.db"),
                                        "resume": {**example.get("resume", {}), "jobs_dir": str(jobs)}}), encoding="utf-8")
    env = {**__import__("os").environ, "JOBS_PRIVATE_ROOT": str(tmp_path)}
    root = vscode_ext.SOURCE.parent.parent
    subprocess.run(["uv", "run", "app/jobs.py", "status", "sort"], cwd=root, env=env, check=True, capture_output=True)
    [made] = (jobs / "1 To apply").iterdir()
    num = int(made.name.split(" - ")[0])
    script = (f"const t = require({json.dumps(str(vscode_ext.SOURCE / 'today.js'))});"
              f"const s = require({json.dumps(str(vscode_ext.SOURCE / 'start.js'))});"
              "const fs = require('fs'); const told = [];"
              f"const where = () => fs.readdirSync({json.dumps(str(jobs))}).filter((d) => fs.readdirSync("
              f"require('path').join({json.dumps(str(jobs))}, d)).length);"
              "const k = t.statusKeeper({ run: (args) => s.runJobs({ execFile: require('child_process').execFile,"
              f" uv: 'uv', root: {json.dumps(str(root))}, args, env: process.env }}),"
              # a fixed clock: the Undo window counts from the click, and a save under load outlasts it
              " refresh: () => {}, wait: () => 0, clear: () => {}, now: () => 0,"
              " tell: (text, how) => told.push([text, !!(how && how.undo)]) });"
              f"(async () => {{ await k.set({num}, 'sent', 'I sent job {num}'); const sent = where();"
              " await k.undo(); console.log(JSON.stringify({ sent, back: where(), told })); })();")
    run = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=120, env=env)
    assert run.returncode == 0, run.stderr
    out = json.loads(run.stdout)
    assert out["sent"] == ["2 Applied"] and out["back"] == ["1 To apply"], out
    assert out["told"] == [[f"Job {num} marked as sent.", True], [f"Undone - Job {num} is back where it was.", False]]
    assert [d.name for d in (jobs / "1 To apply").iterdir()] == [made.name]


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_a_removed_job_leaves_the_page_at_once_and_undo_puts_it_back(tmp_path):
    # the page side needs a real browser: height, focus and the popover are not in the node tests' fake page
    from playwright.sync_api import sync_playwright

    from apply import browser
    exe = browser.chrome()
    cards = [{"num": n, "title": f"Role {n}", "company": "Example Co", "say": [f"apply to job {n}"]} for n in range(1, 5)]
    raw = {"version": 1, "date": "Monday", "sections": [
        {"id": "best_remote", "title": "Remote", "cards": cards[:2], "total": 40, "more": None},
        {"id": "best_nearby", "title": "Near you", "cards": cards[2:], "total": 2, "more": None}]}
    script = (f"const t = require({json.dumps(str(vscode_ext.SOURCE / 'today.js'))});"
              f"const s = require({json.dumps(str(vscode_ext.SOURCE / 'say.json'))});"
              f"process.stdout.write(t.render(t.model({json.dumps(raw)}, s), {{ mode: 'copy', nonce: 'n1' }}));")
    page_html = subprocess.run(["node", "-e", script], capture_output=True, encoding="utf-8", check=True).stdout
    vscode = ("<script nonce='n1'>window.posted = []; window.acquireVsCodeApi = () => ({ getState: () => null, setState() {},"
              " postMessage: (m) => window.posted.push(m) });</script>")
    with sync_playwright() as p:
        chrome = p.chromium.launch(executable_path=exe)
        page = chrome.new_page(viewport={"width": 360, "height": 700})
        failed = []
        page.on("pageerror", lambda e: failed.append(str(e)))
        page.set_content(page_html.replace("<body ", f"{vscode}<body class='vscode-light' ", 1))
        shown = lambda: page.locator("#p-best-all li[data-job]:visible").evaluate_all("els => els.map((e) => e.dataset.job)")  # noqa: E731
        counts = lambda: page.locator("[data-tab] .count").all_inner_texts()  # noqa: E731
        tell = lambda **how: page.evaluate("(d) => window.postMessage(d, '*')", {"type": "status", "text": "x", **how})  # noqa: E731
        before, counted = shown(), counts()
        assert counted == ["42", "40", "2"]
        num = before[1]
        page.locator(f"#p-best-all [data-job='{num}'] button.dots").click()
        page.locator(".menu:popover-open button").first.click()
        assert "action" in page.evaluate("window.posted.at(-1)")
        tell(leave=int(num), undo=True)
        gone = page.locator(f"#p-best-all [data-job='{num}']")
        gone.wait_for(state="hidden", timeout=2000)
        assert shown() == [n for n in before if n != num] and counts()[0] == "41"
        # keyboard goes on from the next job, not from the top of the page
        assert page.evaluate("document.activeElement.closest('[data-job]').dataset.job") == before[2]
        tell(back=int(num))
        gone.wait_for(state="visible", timeout=2000)
        page.locator(".moving").first.wait_for(state="detached", timeout=2000)
        assert shown() == before and counts() == counted
        # drawn again w/o it meanwhile: Undo asks for a new page instead of doing nothing
        tell(back=99)
        page.wait_for_timeout(50)
        assert page.evaluate("window.posted.at(-1)") == {"redraw": True}
        chrome.close()
    assert not failed


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_the_setup_form_fits_a_narrow_side_bar():
    from playwright.sync_api import sync_playwright

    from apply import browser
    exe, narrow = browser.chrome(), 270
    script = (f"const t = require({json.dumps(str(vscode_ext.SOURCE / 'today.js'))});"
              f"const form = require({json.dumps(str(vscode_ext.SOURCE / 'setup-form.json'))});"
              "process.stdout.write(t.welcome({ mode: 'new', ai: 'claude', nonce: 'n1', form, sideView: true }));")
    html = subprocess.run(["node", "-e", script], capture_output=True, encoding="utf-8", check=True).stdout
    with sync_playwright() as p:
        chrome = p.chromium.launch(executable_path=exe)
        page = chrome.new_page(viewport={"width": narrow, "height": 700})
        page.set_content(html)
        assert page.locator(".pay").count() == 1
        wide = page.evaluate("[...document.querySelectorAll('main *')].filter((e) => e.getBoundingClientRect().right > innerWidth)"
                             ".map((e) => e.outerHTML.slice(0, 80))")
        chrome.close()
    assert wide == []


def test_setup_form_and_job_setup_agree():
    # welcome page form answers feed job-setup (#0): a field or value it doesn't know = asked again,
    # or worse, mapped wrong (work permit)
    form = json.loads((vscode_ext.SOURCE / "setup-form.json").read_text(encoding="utf-8"))
    skill = (vscode_ext.cfg.APP / "skills" / "job-setup.md").read_text(encoding="utf-8")
    section = skill.split("## 0. Setup form", 1)[1].split("\n## 1.", 1)[0]
    fields = [f for s in form["sections"] for f in s["fields"]]
    assert len({f["id"] for f in fields}) == len(fields)
    for f in fields:
        assert f"`{f['id']}`" in section, f["id"]
        if f["id"] in ("work_permit", "level", "training", "news", "hours", "browser"):
            for o in f["options"]:
                assert f"`{o['value']}`" in section, (f["id"], o["value"])
    assert "`resume`" in section and "`no_resume: true`" in section and ".data/setup-form.json" in section
    # the page reads a picked resume with import's first step, before search settings exist
    import resume.import_pdf as imp
    assert "cfg.load_or_defaults()" in Path(imp.__file__).read_text(encoding="utf-8").split("def main(", 1)[1]
    assert "resume-import prepare --file" in section
    # privacy: the training question comes first, before anything about them
    assert fields[0]["id"] == "training"
    assert (vscode_ext.cfg.ROOT / fields[0]["guide"]["path"]).exists()


def test_untrusted_folder_manifest_says_limited():
    # "supported: true" would run the extension at full power in Restricted Mode
    declared = vscode_ext.manifest()["capabilities"]["untrustedWorkspaces"]
    assert declared["supported"] == "limited" and declared["description"]


def test_untrusted_folder_starts_no_child_process():
    # a bare call = a stranger's app/jobs.py runs; every child process starts behind programUv
    lines = (vscode_ext.SOURCE / "extension.js").read_text(encoding="utf-8").splitlines()
    sites = [i for i, l in enumerate(lines) if re.search(r"childProcess[.](execFile|spawn|exec)", l)]
    assert sites
    source = "\n".join(lines)
    setup_exec = source[source.index("function setupExec"):]
    setup_exec = setup_exec[:setup_exec.index("\n}\n")]
    for i in sites:
        if lines[i] in setup_exec:
            continue  # a setup click: the installer runs it, see the next test for what it may start
        assert any("programUv(" in l for l in lines[max(0, i - 12):i]), f"extension.js:{i + 1} runs a program without programUv"
    assert source.count("exec: setupExec") == 1 and source.count("setupExec") == 2
    assert source.count("findUv()") == 2  # its definition + programUv


def test_setup_runs_from_a_click_and_starts_no_other_window():
    source = (vscode_ext.SOURCE / "extension.js").read_text(encoding="utf-8")
    run = source[source.index("async function runSetupCommand"):source.index("// Job Finder folder's path when")]
    repair = "showInformationMessage(start.repairNotice(dir), { modal: true }, start.SETUP_BUTTON)"
    assert run.index("install.isJobFinderFolder(fs, dir)") < run.index(repair) < run.index("install.setUp(")
    assert "start.setupPicks(dir)" in run
    assert run.index('action === "unsupported"') < run.index('action === "hold"') < run.index('action === "show"')
    # no code path of the extension starts the program's own window
    assert "install.start(" not in source and "START_SCRIPT" not in source
    # no notice in a remote or Linux window
    assert "supported: setupIsSupported()" in source[source.index("function offerSetup"):source.index("// runs only from a click")]


def test_a_page_of_another_folder_starts_nothing_and_writes_nothing():
    # Today.md / START HERE.md map by file name in every folder: the page's folder must be the window's own
    source = (vscode_ext.SOURCE / "extension.js").read_text(encoding="utf-8")
    for name, handler in (("showToday", "drawToday("), ("showWelcome", "drawWelcome(")):
        body = source[source.index(f"function {name}("):]
        body = body[:body.index("\n}\n")]
        assert "showOtherFolder(root, panel, fonts)" in body
        assert body.index("showOtherFolder(root, panel, fonts)") < body.index(handler)
    # the dashboard's handler starts from the page (behind showOtherFolder) or from the side view, whose
    # folder is this computer's default one and never a page's or a workspace's
    side = source[source.index("function showSide("):source.index("function drawToday(")]
    assert "const root = defaultFolder();" in side and "document" not in side and "sideView: true" in side
    page = source[source.index("function showToday("):source.index("function showSide(")]
    assert "sideView: false" in page
    # a window that cannot show the icon has no side view's folder
    assert [line.strip() for line in source.splitlines() if "sideFolder =" in line and "let " not in line] == [
        "sideFolder = !inFolder && setupIsSupported() ? defaultFolder() : null;"]
    # a page is the window's own by the window's folder alone; the side view's folder passes the click gate only
    other = source[source.index("function showOtherFolder"):]
    other = other[:other.index("\n}\n")]
    assert "today.notice(" in other and "onDidReceiveMessage" not in other
    assert "isWindowFolder(root)" in other and "ownFolder(" not in other and "isSideFolder(" not in other
    gate = source[source.index("function isWindowFolder"):source.index("// the plain line a refused click shows")]
    assert "fs.realpathSync" in gate and "workspaceFolders" in gate and "own: ownFolder(root)" in gate
    ready = source[source.index("function markReady"):source.index("async function openPage")]
    assert "isWindowFolder(root)" in ready and "ownFolder(" not in ready
    # a look at the side view starts no program: a rebuild runs from a status click or Try again
    draw = source[source.index("function drawToday("):source.index("// a page of another folder than the window's own")]
    assert draw.count("refreshToday(") == 1 and draw.index("const retry = () => {") < draw.index("refreshToday(")
    # every click path that runs a program, writes, or opens a link asks the gate first
    for name in ("switchLook", "chooseResume"):
        body = source[source.index(f"function {name}("):]
        assert "refusal(root)" in body[:body.index("\n}\n")], name
    action = source[source.index("async function doAction"):]
    action = action[:action.index("\n}\n")]
    assert action.index('action.type === "posting" || action.type === "company"') < action.index("openLink(url, ui.sideView ? LINK_OVER : LINK_BESIDE)")
    assert action.index("refusal(root)") < action.index("openLink(url, ui.sideView ? LINK_OVER : LINK_BESIDE)")
    take = source[source.index("async function takeLink"):]
    assert "!mayRun(" in take[:take.index("\n}\n")]


def test_a_side_view_task_passes_the_gate_first_and_starts_no_window():
    source = (vscode_ext.SOURCE / "extension.js").read_text(encoding="utf-8")
    task = source[source.index("async function sayFromSide"):]
    task = task[:task.index("\n}\n")]
    assert task.index("refusal(root)") < task.index("updateProgramWhenBehind(") < task.index("writeChatSkill(root)") < task.index("sayWords(")
    assert "startWindow(" not in task
    # the user's Claude folder is written at a click alone
    assert source.count("writeChatSkill(") == 2
    ready = source[source.index("function readySideWindow"):]
    assert "!mayRun(sideFolder)" in ready[:ready.index("\n}\n")]


def test_uv_folder_goes_on_the_path_of_a_trusted_job_finder_window():
    # the first window after setup belongs to a VS Code that started before ~/.local/bin held uv
    source = (vscode_ext.SOURCE / "extension.js").read_text(encoding="utf-8")
    fn = source[source.index("function putUvOnPath"):source.index("function startProgramWork")]
    assert "persistent = false" in fn and "collection.clear()" in fn and 'collection.append("PATH"' in fn and "prepend" not in fn
    assert "process.env.PATH = [process.env.PATH, dir]" in fn
    body = source[source.index("function startProgramWork"):]
    assert body.index("programRoot()") < body.index("putUvOnPath(context)") < body.index("watchLinks(context, programRoot())")


def test_links_are_gated_like_programs():
    # the manifest says an untrusted folder opens no links: the code must hold that
    declared = vscode_ext.manifest()["capabilities"]["untrustedWorkspaces"]["description"]
    assert "opens no links" in declared
    source = (vscode_ext.SOURCE / "extension.js").read_text(encoding="utf-8")
    assert source.count("function takeLink") == 1


def test_untrusted_folder_starts_no_watcher_before_trust():
    # link + pane watchers start only through startProgramWork, which waits for trust
    source = (vscode_ext.SOURCE / "extension.js").read_text(encoding="utf-8")
    assert len(re.findall(r"^ +watchLinks[(]context, (?:programRoot[(][)]|sideFolder)[)];", source, re.M)) == 2
    assert len(re.findall(r"^ +watchPane[(]context[)];", source, re.M)) == 1
    body = source[source.index("function startProgramWork"):]
    assert body.index("programRoot()") < body.index("watchLinks(context, programRoot())") < body.index("watchPane(context)")
    assert "onDidGrantWorkspaceTrust" in source


def test_extension_is_inert_outside_a_job_finder_folder():
    # onStartupFinished starts it in every folder: before the check only the editors, the commands and the
    # icon's view register, at most one notice shows, and no program starts without a click
    source = (vscode_ext.SOURCE / "extension.js").read_text(encoding="utf-8")
    body = source[source.index("function activate"):]
    before = body[:body.index("if (!inFolder) return;")]
    assert before.count("registerCustomEditorProvider") == 2
    for call in ("showJobs(", "startProgramWork(", "noteRunning(", "openStartPage(", "watchLinks(", "watchPane(",
                 "setupExec", "execFile", "spawn", "showInformationMessage", "install."):
        assert call not in before
    assert before.count("offerSetup(context, inFolder)") == 1
    assert "setContext" in before and "cezJobFinder.inFolder" in before
    jobs = [v for v in vscode_ext.manifest()["contributes"]["views"]["explorer"] if v["id"] == "cezJobFinder.jobs"][0]
    assert jobs["when"] == "cezJobFinder.inFolder"


def test_setup_command_is_in_the_manifest_and_registered_before_the_folder_check():
    pkg = vscode_ext.manifest()
    command = [c for c in pkg["contributes"]["commands"] if c["command"] == "cezJobFinder.setup"]
    assert command and command[0]["title"] == "CEZ Job Finder: Set up"
    hidden = [m["command"] for m in pkg["contributes"]["menus"]["commandPalette"] if m["when"] == "false"]
    assert "cezJobFinder.setup" not in hidden
    source = (vscode_ext.SOURCE / "extension.js").read_text(encoding="utf-8")
    body = source[source.index("function activate"):]
    assert body.index("offerSetup(context, inFolder);") < body.index("if (!inFolder) return;")
    offer = source[source.index("function offerSetup"):source.index("// runs only from a click")]
    assert offer.index("registerCommand(start.SETUP_COMMAND") < offer.index("start.showSetupNotice(")
    # the notice shows once, behind the trust check; starting anything is left to the click handler
    assert "context.globalState.update(start.SETUP_ASKED, true)" in offer and "trusted: vscode.workspace.isTrusted" in offer
    assert "setupExec" not in offer and "install.setUp" not in offer and "execFile" not in offer
    run = source[source.index("async function runSetupCommand"):source.index("// Job Finder folder's path when")]
    assert run.index('action === "hold"') < run.index("showQuickPick") < run.index("install.setUp(")
    assert "SETUP_UNTRUSTED_LINE" in run and "withProgress" in run and "showErrorMessage([result.line, ...kept]" in run


def test_activity_bar_icon_shows_outside_job_finder_with_set_up_or_its_page():
    pkg = vscode_ext.manifest()
    contributes = pkg["contributes"]
    [container] = contributes["viewsContainers"]["activitybar"]
    view, side = contributes["views"][container["id"]]
    # an untrusted window starts no program, so both views stay out of it; the side view takes the home view's place
    shown = "cezJobFinder.showIcon && isWorkspaceTrusted"
    assert view["when"] == f"{shown} && !cezJobFinder.ready"
    assert (side["id"], side["type"], side["when"]) == ("cezJobFinder.side", "webview", f"{shown} && cezJobFinder.ready")
    [welcome] = contributes["viewsWelcome"]
    assert welcome["view"] == view["id"] and "(command:cezJobFinder.setup)" in welcome["contents"]
    [command] = [c for c in contributes["commands"] if c["command"] == "cezJobFinder.open"]
    assert command["title"] == "CEZ Job Finder: Open"
    palette = {m["command"]: m["when"] for m in contributes["menus"]["commandPalette"]}
    assert palette["cezJobFinder.open"] == "cezJobFinder.ready && cezJobFinder.showIcon"
    # VS Code paints the icon as a mask: a second colour would be lost
    icon = ElementTree.fromstring((vscode_ext.SOURCE / container["icon"]).read_text(encoding="ascii"))
    shapes = list(icon)
    assert {shape.get("fill") for shape in shapes} == {"#000000"}
    assert not any(shape.get(name) for shape in shapes for name in ("stroke", "style", "opacity", "class", "id"))
    # the bird is the brand mark's: its body, legs and whole bill, with the eye and the tie as holes
    mark = ElementTree.fromstring((vscode_ext.SOURCE.parent / "install" / "mark.svg").read_text(encoding="utf-8"))
    drawn = {shape.get("class"): shape for shape in reversed(list(mark))}
    [body, legs] = [shape.get("d") for shape in mark if shape.get("class") == "ink"]
    eye = drawn["eye"]
    assert icon.get("viewBox") == mark.get("viewBox")
    [holed, *solid] = [shape.get("d") for shape in shapes]
    assert solid == [legs, drawn["beak"].get("d")]
    assert holed.startswith(body + " M") and shapes[0].get("fill-rule") == "evenodd"
    left = float(eye.get("cx")) - float(eye.get("r"))
    assert f'M{left:g} {eye.get("cy")} a{eye.get("r")} {eye.get("r")} ' in holed
    assert container["icon"] in vscode_ext.SHIPPED and vscode_ext.KNOWN_TYPES[".svg"] == "image/svg+xml"


# the Marketplace takes at most this number of keywords (VS Code doc "Publishing Extensions")
MARKETPLACE_MAX_TAGS = 30


def test_listing_assets_ship_in_the_vsix(tmp_path):
    pkg = vscode_ext.manifest()
    assert pkg["icon"] == "media/icon.png" and pkg["categories"] == ["Other"]
    assert pkg["repository"]["url"] == "https://github.com/cezkid/jobs" and pkg["homepage"].startswith("https://")
    assert "Marketplace" not in pkg["description"]
    assert (vscode_ext.SOURCE / "LICENSE.txt").read_text(encoding="utf-8") == (vscode_ext.cfg.ROOT / "LICENSE").read_text(encoding="utf-8")
    icon = (vscode_ext.SOURCE / "media" / "icon.png").read_bytes()
    assert icon[:8] == b"\x89PNG\r\n\x1a\n" and struct.unpack(">II", icon[16:24]) == (256, 256)
    readme = (vscode_ext.SOURCE / "README.md").read_text(encoding="utf-8")
    assert "http://" not in readme and ".svg" not in readme and "https://jobs.enrriquez.com/privacy.html" in readme
    with zipfile.ZipFile(vscode_ext.build(tmp_path)) as z:
        names = z.namelist()
        manifest = z.read("extension.vsixmanifest").decode()
    for name in ("README.md", "LICENSE.txt", "media/icon.png"):
        assert f"extension/{name}" in names and f'Path="extension/{name}"' in manifest
    for asset in ("Content.Details", "Content.License", "Icons.Default"):
        assert f"Microsoft.VisualStudio.Services.{asset}" in manifest
    # a manifest w/o the Public flag passed the Marketplace's check and was listed as Private (first upload, 2026-12-22)
    meta = ElementTree.fromstring(manifest).find("{http://schemas.microsoft.com/developer/vsx-schema/2011}Metadata")
    field = {child.tag.split("}")[1]: child.text for child in meta}
    assert field["GalleryFlags"] == "Public" and field["Categories"] == "Other"
    assert field["Tags"] == ",".join(pkg["keywords"]) and len(pkg["keywords"]) <= MARKETPLACE_MAX_TAGS
    assert field["License"] == "extension/LICENSE.txt" and field["Icon"] == "extension/media/icon.png"
    properties = {p.get("Id"): p.get("Value") for p in meta.iter("{http://schemas.microsoft.com/developer/vsx-schema/2011}Property")}
    assert properties["Microsoft.VisualStudio.Services.Content.Pricing"] == "Free"
    assert properties["Microsoft.VisualStudio.Services.Links.Source"] == pkg["repository"]["url"]
    assert properties["Microsoft.VisualStudio.Services.Links.Learn"] == pkg["homepage"]
    assert properties["Microsoft.VisualStudio.Code.Engine"] == pkg["engines"]["vscode"]
