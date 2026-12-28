// node --test app/vscode/test/*.test.js (pytest runs it too: app/tests/test_vscode_ext.py)
const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const crypto = require("node:crypto");
const { spawnSync } = require("node:child_process");
const install = require("../install");

const BANNED_WORDS = /\b(config|yml|json|slug|params|facet|pytest|repo|commit|branch|PR|API|schema|traceback)\b/i;
const DEAD_PID = "2147483646";
const STOPPED_EXIT = 7;
const CHILD_LIMIT_MS = 30 * 1000;
// well past the age at which setup takes a lock over
const OLD_LOCK_MS = 60 * 60 * 1000;
// longer than the step of a file system's clock
const LATER_MS = 20;

function scratch() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "jobs-install-"));
  const home = path.join(root, "home");
  const programDir = path.join(root, "program");
  fs.mkdirSync(home);
  fs.mkdirSync(path.join(programDir, "app", "install"), { recursive: true });
  fs.writeFileSync(path.join(programDir, "app", "jobs.py"), "# program\n");
  fs.writeFileSync(path.join(programDir, "pyproject.toml"), "[project]\n");
  return { root, home, programDir, dir: path.join(home, "jobs") };
}

function walk(dir, base = dir, out = {}) {
  if (!fs.existsSync(dir)) return out;
  for (const entry of fs.readdirSync(dir)) {
    const full = path.join(dir, entry);
    if (fs.statSync(full).isDirectory()) walk(full, base, out);
    else out[path.relative(base, full)] = fs.readFileSync(full, "utf8");
  }
  return out;
}

// what app/vscode_ext.py writes beside the program folder
function writeList(s) {
  const files = Object.keys(walk(s.programDir)).map((file) => file.split(path.sep).join("/"));
  fs.writeFileSync(path.join(s.root, "program-files.json"), JSON.stringify(files));
}

// exec fake: records every call; `tar` writes the files the archive would hold
function fakes({ uvOnPath = true, fail = [] } = {}) {
  const calls = [];
  const exec = async (command, args, options) => {
    const base = path.win32.basename(command, ".exe");
    // a .cmd or .bat goes through cmd.exe: the label names the script inside the quoted line
    const inner = base === "cmd" ? /^""([^"]*)"/.exec(args[3])[1] : null;
    const label = inner ? `cmd ${path.basename(inner)}` : [base, args[0], ...(args[0] === "run" ? [args[2]] : [])].join(" ");
    calls.push({ command, args, options, label });
    if (fail.some((f) => label.startsWith(f))) return { code: 1 };
    if (command === "uv" && args[0] === "--version") return { code: uvOnPath ? 0 : 1, stdout: uvOnPath ? `uv ${install.UV_VERSION} (test)` : "" };
    if (base === "tar") {
      const into = args[args.indexOf("-C") + 1];
      fs.mkdirSync(path.join(into, "uv-pkg"), { recursive: true });
      for (const name of ["uv", "uvx"]) fs.writeFileSync(path.join(into, "uv-pkg", name), "binary");
    }
    if (args[0] === "--version") return { code: fs.existsSync(command) ? 0 : 1, stdout: `uv ${install.UV_VERSION} (test)` };
    return { code: 0 };
  };
  return { calls, exec };
}

function opts(s, extra = {}) {
  writeList(s);
  const f = fakes(extra.fakes);
  const lines = [];
  const added = [];
  return {
    f, lines, added,
    o: { ai: "claude", programDir: s.programDir, fs, exec: f.exec, download: async () => { throw new Error("no internet"); },
      addExtension: async (id) => { added.push(id); if ((extra.refuse || []).includes(id)) throw new Error("no internet"); },
      needsPdfViewer: true, say: (l) => lines.push(l), env: { PATH: "/bin" }, home: s.home, platform: "win32", arch: "x64", ...extra.o },
  };
}

test("ai word: 1-3 or the word, any case; anything else is refused", () => {
  assert.deepStrictEqual(["1", " Claude ", "2", "ChatGPT", "3", "COPILOT"].map(install.aiWord),
    ["claude", "claude", "chatgpt", "chatgpt", "copilot", "copilot"]);
  for (const bad of ["", "4", "gemini", null, undefined]) assert.strictEqual(install.aiWord(bad), null);
});

test("folder: ~/jobs by default, JOBS_DIR overrides it", () => {
  assert.strictEqual(install.jobsFolder({ env: {}, home: "/h" }), path.join("/h", "jobs"));
  assert.strictEqual(install.jobsFolder({ env: { JOBS_DIR: "/scratch/j" }, home: "/h" }), path.resolve("/scratch/j"));
});

test("folder rules: missing, empty, or a Job Finder folder is used; other files and a file are refused", () => {
  const s = scratch();
  const at = (name) => path.join(s.root, name);
  assert.deepStrictEqual(install.checkFolder(fs, at("missing")), { fresh: true });
  fs.mkdirSync(at("empty"));
  assert.deepStrictEqual(install.checkFolder(fs, at("empty")), { fresh: true });
  for (const marker of [["app", "jobs.py"], ["My Resume", "cv.pdf"], [".data", "ai"]]) {
    const dir = at(`jf-${marker[0]}`);
    fs.mkdirSync(path.join(dir, marker[0]), { recursive: true });
    fs.writeFileSync(path.join(dir, ...marker), "x");
    assert.deepStrictEqual(install.checkFolder(fs, dir), { fresh: false });
  }
  fs.mkdirSync(at("other"));
  fs.writeFileSync(path.join(at("other"), "notes.txt"), "mine");
  assert.throws(() => install.checkFolder(fs, at("other")), { message: install.FAIL.folderBusy(at("other")) });
  fs.writeFileSync(at("afile"), "x");
  assert.throws(() => install.checkFolder(fs, at("afile")), { message: install.FAIL.notFolder(at("afile")) });
});

test("a refused folder stops everything: no program call, nothing written, one plain line", async () => {
  const s = scratch();
  fs.mkdirSync(s.dir);
  fs.writeFileSync(path.join(s.dir, "notes.txt"), "mine");
  const { o, f } = opts(s);
  const got = await install.setUp(o);
  assert.deepStrictEqual(got, { ok: false, step: "folder", line: install.FAIL.folderBusy(s.dir) });
  assert.strictEqual(f.calls.length, 0);
  assert.deepStrictEqual(Object.keys(walk(s.dir)), ["notes.txt"]);
});

test("uv asset name: each platform and processor; others have none", () => {
  const name = (p, a) => (install.uvAsset(p, a) || {}).name;
  assert.strictEqual(name("win32", "x64"), "uv-x86_64-pc-windows-msvc.zip");
  assert.strictEqual(name("win32", "arm64"), "uv-aarch64-pc-windows-msvc.zip");
  assert.strictEqual(name("darwin", "x64"), "uv-x86_64-apple-darwin.tar.gz");
  assert.strictEqual(name("darwin", "arm64"), "uv-aarch64-apple-darwin.tar.gz");
  assert.strictEqual(install.uvAsset("linux", "x64"), null);
  assert.strictEqual(install.uvAsset("win32", "ia32"), null);
  for (const a of Object.values(install.UV_ASSETS)) assert.match(a.sha256, /^[0-9a-f]{64}$/);
  assert.match(install.UV_VERSION, /^\d+\.\d+\.\d+$/);
});

test("uv: the one on PATH is used, nothing is downloaded", async () => {
  const s = scratch();
  const { o, f } = opts(s);
  const ctx = { ...o, platform: "win32", arch: "x64", childEnv: {} };
  assert.strictEqual(await install.ensureUv(ctx), install.SAY.uvFound);
  assert.strictEqual(ctx.uv, "uv");
  assert.strictEqual(f.calls.length, 1);
});

test("uv: a wrong sha256 stops the step and leaves no file", async () => {
  const s = scratch();
  const { o, f, lines } = opts(s, { fakes: { uvOnPath: false }, o: { download: async () => Buffer.from("not uv") } });
  const got = await install.setUp(o);
  assert.deepStrictEqual(got, { ok: false, step: "uv", line: install.FAIL.uvChecked });
  assert.deepStrictEqual(fs.readdirSync(s.home), []);
  assert.ok(!f.calls.some((c) => c.label === "tar -xf"));
  assert.strictEqual(lines.length, 1);
});

test("uv: a download that fails gives one plain line", async () => {
  const s = scratch();
  const { o } = opts(s, { fakes: { uvOnPath: false } });
  const got = await install.setUp(o);
  assert.deepStrictEqual(got, { ok: false, step: "uv", line: install.FAIL.uvDownload });
  assert.deepStrictEqual(fs.readdirSync(s.home), []);
});

for (const [platform, arch] of [["win32", "x64"], ["win32", "arm64"], ["darwin", "x64"], ["darwin", "arm64"]]) {
  test(`uv: ${platform} ${arch} downloads its asset, checks it, extracts with tar, puts uv in ~/.local/bin`, async () => {
    const s = scratch();
    const asset = install.UV_ASSETS[`${platform}-${arch}`];
    const bytes = Buffer.from(`archive for ${platform} ${arch}`);
    const was = asset.sha256;
    asset.sha256 = crypto.createHash("sha256").update(bytes).digest("hex");
    try {
      const urls = [];
      const { o, f } = opts(s, { fakes: { uvOnPath: false }, o: { platform, arch, download: async (url) => (urls.push(url), bytes) } });
      const ctx = { ...o, childEnv: {} };
      ctx.home = s.home;
      const dll = platform === "win32" ? ".exe" : "";
      // the fake tar writes `uv` and `uvx`; the Windows archive names end in .exe
      if (platform === "win32") {
        const exec = o.exec;
        ctx.exec = async (c, a, opt) => {
          const r = await exec(c, a, opt);
          if (path.win32.basename(c, ".exe") === "tar") {
            const into = a[a.indexOf("-C") + 1];
            for (const n of ["uv", "uvx"]) fs.renameSync(path.join(into, "uv-pkg", n), path.join(into, `${n}.exe`));
          }
          return r;
        };
      }
      assert.strictEqual(await install.ensureUv(ctx), install.SAY.uvInstalled);
      assert.deepStrictEqual(urls, [install.UV_URL + asset.name]);
      assert.ok(install.UV_URL.includes(`/download/${install.UV_VERSION}/`));
      const tar = f.calls.find((c) => c.label === "tar -xf");
      assert.strictEqual(tar.args[0], "-xf");
      assert.strictEqual(tar.command, install.tarCommand(platform, {}));
      assert.strictEqual(ctx.uv, path.join(s.home, ".local", "bin", `uv${dll}`));
      assert.ok(fs.existsSync(ctx.uv) && fs.existsSync(path.join(s.home, ".local", "bin", `uvx${dll}`)));
      assert.deepStrictEqual(fs.readdirSync(path.join(s.home, ".local")), ["bin"]);
    } finally {
      asset.sha256 = was;
    }
  });
}

test("program: copied into a new folder, never a private entry, .data/ai written", async () => {
  const s = scratch();
  fs.mkdirSync(path.join(s.programDir, "My Resume"));
  fs.writeFileSync(path.join(s.programDir, "My Resume", "x.pdf"), "from the program");
  fs.mkdirSync(path.join(s.programDir, ".data"));
  fs.writeFileSync(path.join(s.programDir, ".data", "ai"), "copilot");
  const { o } = opts(s);
  const ctx = { ...o, dir: s.dir, ai: "chatgpt" };
  assert.strictEqual(install.layProgram(ctx), install.SAY.programCopied);
  assert.deepStrictEqual(Object.keys(walk(s.dir)).sort(), [path.join(".data", "ai"), install.SETUP_RUNS, path.join("app", "jobs.py"), "pyproject.toml"].sort());
  assert.strictEqual(fs.readFileSync(path.join(s.dir, ".data", "ai"), "utf8").trim(), "chatgpt");
});

test("an existing install: private folders and its program stay byte for byte, only .data/ai is written", async () => {
  const s = scratch();
  const files = {
    [path.join("My Resume", "cv.pdf")]: "resume", [path.join("My Jobs", "1 To apply", "5 - A - B", "Job posting.md")]: "posting",
    [path.join("My Settings", "Search settings.yml")]: "search", [path.join(".data", "jobs.db")]: "db",
    [path.join("app", "jobs.py")]: "# edited here\n", "Today.md": "today",
  };
  for (const [rel, body] of Object.entries(files)) {
    fs.mkdirSync(path.dirname(path.join(s.dir, rel)), { recursive: true });
    fs.writeFileSync(path.join(s.dir, rel), body);
  }
  const before = walk(s.dir);
  const { o, lines } = opts(s, { o: { ai: "3" } });
  const got = await install.setUp(o);
  assert.deepStrictEqual(got, { ok: true, folder: s.dir });
  const after = walk(s.dir);
  assert.strictEqual(after[path.join(".data", "ai")].trim(), "copilot");
  delete after[path.join(".data", "ai")];
  assert.deepStrictEqual(after, before);
  assert.ok(lines.includes(install.SAY.programKept));
});

test("steps run in order on Windows, each says one line", async () => {
  const s = scratch();
  const { o, f, lines, added } = opts(s);
  const got = await install.setUp(o);
  assert.deepStrictEqual(got, { ok: true, folder: s.dir });
  // no start script: setup ends in the window that it started in
  assert.deepStrictEqual(f.calls.map((c) => c.label), [
    "uv --version", "powershell -NoProfile", "uv sync", "powershell -NoProfile", "uv run desktop-icon",
  ]);
  assert.deepStrictEqual(added, ["anthropic.claude-code", "tomoki1207.pdf"]);
  for (const name of [".data", "My Resume", "My Jobs", "My Settings"]) assert.ok(fs.existsSync(path.join(s.dir, name)), name);
  assert.ok(f.calls[2].options.cwd === s.dir && f.calls[2].command === "uv");
  assert.deepStrictEqual(install.STEP_NAMES, ["uv", "program", "environment", "extensions", "icon"]);
  assert.strictEqual(lines.length, 1 + install.STEP_NAMES.length);
  assert.ok(fs.existsSync(path.join(s.dir, "app", "jobs.py")));
});

test("steps run in order on a Mac: no venv script, uv sync only", async () => {
  const s = scratch();
  const { o, f } = opts(s, { o: { platform: "darwin", arch: "arm64" } });
  assert.strictEqual((await install.setUp(o)).ok, true);
  assert.deepStrictEqual(f.calls.map((c) => c.command), ["uv", "uv", "uv"]);
  assert.deepStrictEqual(f.calls.map((c) => c.label), ["uv --version", "uv sync", "uv run desktop-icon"]);
  assert.ok(f.calls[0].options.env.PATH.includes("/opt/homebrew/bin"));
});

test("a failed step gives its plain sentence and the steps after it do not run", async () => {
  for (const [fail, step, line] of [["uv sync", "environment", install.FAIL.ready]]) {
    const s = scratch();
    const { o, f, lines } = opts(s, { fakes: { fail: [fail] } });
    const got = await install.setUp(o);
    assert.deepStrictEqual(got, { ok: false, step, line });
    assert.ok(!f.calls.some((c) => c.args[0] === "run" || c.label.startsWith("cmd ")));
    assert.strictEqual(lines.length, 3);
    assert.ok(!BANNED_WORDS.test(line), line);
  }
});

test("a setup that stopped leaves a folder that is not set up, and the next one ends it", async () => {
  const s = scratch();
  const refused = opts(s, { refuse: ["anthropic.claude-code"] });
  // the start script of a real program
  const script = path.join(s.programDir, install.START_SCRIPT.win32);
  fs.mkdirSync(path.dirname(script), { recursive: true });
  fs.writeFileSync(script, "");
  writeList(s);
  assert.strictEqual((await install.setUp({ ...refused.o, programDigest: "abc" })).ok, false);
  assert.ok(fs.existsSync(path.join(s.dir, install.START_SCRIPT.win32)));
  assert.strictEqual(install.isStartable(fs, s.dir, "win32"), false, "Set up went away though setup did not end");
  assert.strictEqual(fs.readFileSync(path.join(s.dir, install.PROGRAM_DIGEST), "utf8"), "abc", "the first task updates a program that is new");
  assert.strictEqual((await install.setUp(opts(s).o)).ok, true);
  assert.strictEqual(install.isStartable(fs, s.dir, "win32"), true);
});

test("no chat add-on stops setup with a plain line; no PDF viewer does not; Copilot's chat is part of VS Code", async () => {
  const chat = opts(scratch(), { refuse: ["anthropic.claude-code"] });
  assert.deepStrictEqual(await install.setUp(chat.o), { ok: false, step: "extensions", line: install.FAIL.chat });
  assert.ok(!chat.f.calls.some((c) => c.label === "uv run desktop-icon"));
  const viewer = opts(scratch(), { refuse: ["tomoki1207.pdf"], o: { ai: "chatgpt" } });
  assert.strictEqual((await install.setUp(viewer.o)).ok, true);
  assert.deepStrictEqual(viewer.added, ["openai.chatgpt", "tomoki1207.pdf"]);
  const copilot = opts(scratch(), { o: { ai: "copilot" } });
  assert.strictEqual((await install.setUp(copilot.o)).ok, true);
  assert.deepStrictEqual(copilot.added, ["tomoki1207.pdf"]);
  const hasViewer = opts(scratch(), { o: { needsPdfViewer: false } });
  assert.strictEqual((await install.setUp(hasViewer.o)).ok, true);
  assert.deepStrictEqual(hasViewer.added, ["anthropic.claude-code"]);
});

test("a refused Desktop icon says so and does not stop setup", async () => {
  const s = scratch();
  const { o, f, lines } = opts(s, { fakes: { fail: ["uv run desktop-icon"] } });
  const got = await install.setUp(o);
  assert.strictEqual(got.ok, true);
  assert.ok(lines.includes(install.SAY.iconSkipped));
});

test("no step quits or installs VS Code, runs a remote script or reaches outside the folders", async () => {
  const s = scratch();
  const { o, f } = opts(s, { fakes: { uvOnPath: false }, o: { download: async () => Buffer.from("x") } });
  await install.setUp(o);
  const text = f.calls.map((c) => [c.command, ...c.args].join(" ")).join("\n");
  assert.ok(!/curl|irm|iex|winget|brew|install\.sh|install\.ps1|taskkill|quit/i.test(text), text);
  assert.ok(!/--install-extension/.test(text));
  assert.deepStrictEqual(fs.readdirSync(s.home), []);
});

test("every failure sentence is plain words", () => {
  for (const v of Object.values(install.FAIL)) {
    const line = typeof v === "function" ? v("/x/jobs") : v;
    assert.ok(!BANNED_WORDS.test(line), line);
    assert.ok(line.endsWith("."), line);
  }
});

// fake `https.get`: one scripted answer per URL; destroy() is recorded
function fakeGet(table) {
  const { EventEmitter } = require("node:events");
  const seen = [];
  const get = (url, onResponse) => {
    seen.push(url);
    const req = new EventEmitter();
    req.destroy = () => {};
    const answer = table[url];
    if (answer) {
      setImmediate(() => {
        const res = new EventEmitter();
        res.statusCode = answer.status;
        res.headers = answer.headers || {};
        res.resume = () => {};
        res.destroy = () => {};
        onResponse(res);
        for (const chunk of answer.chunks || []) res.emit("data", Buffer.from(chunk));
        if (answer.chunks) res.emit("end");
      });
    }
    return req;
  };
  return { get, seen };
}

test("download follows redirects, relative ones too, and joins the chunks", async () => {
  const f = fakeGet({
    "https://a.example/x": { status: 302, headers: { location: "https://b.example/y" } },
    "https://b.example/y": { status: 301, headers: { location: "/z" } },
    "https://b.example/z": { status: 200, chunks: ["ab", "cd"] },
  });
  const bytes = await install.fetchBytes(f.get, "https://a.example/x", { timeout: 1000 });
  assert.equal(bytes.toString(), "abcd");
  assert.deepStrictEqual(f.seen, ["https://a.example/x", "https://b.example/y", "https://b.example/z"]);
});

test("download refuses http, a bad status, a redirect to http and a redirect loop", async () => {
  await assert.rejects(install.fetchBytes(fakeGet({}).get, "http://a.example/x", { timeout: 1000 }));
  const bad = fakeGet({ "https://a.example/x": { status: 404 } });
  await assert.rejects(install.fetchBytes(bad.get, "https://a.example/x", { timeout: 1000 }));
  const toHttp = fakeGet({ "https://a.example/x": { status: 302, headers: { location: "http://a.example/y" } } });
  await assert.rejects(install.fetchBytes(toHttp.get, "https://a.example/x", { timeout: 1000 }));
  const loop = fakeGet({ "https://a.example/x": { status: 302, headers: { location: "https://a.example/x" } } });
  await assert.rejects(install.fetchBytes(loop.get, "https://a.example/x", { timeout: 1000 }));
  assert.equal(loop.seen.length, install.MAX_REDIRECTS + 1);
});

test("download ends at its time limit", async () => {
  await assert.rejects(install.fetchBytes(fakeGet({}).get, "https://a.example/slow", { timeout: 20 }), /timed out/);
});

test("download: a redirect to a broken address and a body over the limit end at once", async () => {
  const broken = fakeGet({ "https://a.example/x": { status: 302, headers: { location: "https://[bad" } } });
  const started = Date.now();
  await assert.rejects(install.fetchBytes(broken.get, "https://a.example/x", { timeout: 5000 }));
  assert.ok(Date.now() - started < 1000);
  const declared = fakeGet({ "https://a.example/x": { status: 200, headers: { "content-length": "100" }, chunks: ["a"] } });
  await assert.rejects(install.fetchBytes(declared.get, "https://a.example/x", { timeout: 1000, maxBytes: 10 }), /too big/);
  const streamed = fakeGet({ "https://a.example/x": { status: 200, chunks: ["aaaaaa", "bbbbbb"] } });
  await assert.rejects(install.fetchBytes(streamed.get, "https://a.example/x", { timeout: 1000, maxBytes: 10 }), /too big/);
  const fits = fakeGet({ "https://a.example/x": { status: 200, chunks: ["aaaaaa", "bbbb"] } });
  assert.equal((await install.fetchBytes(fits.get, "https://a.example/x", { timeout: 1000, maxBytes: 10 })).length, 10);
  assert.ok(install.MAX_DOWNLOAD_BYTES >= 2 * 17705571);
});

test("folder: .venv alone is no Job Finder folder, and OS litter alone is an empty one", () => {
  const s = scratch();
  const at = (name) => path.join(s.root, name);
  fs.mkdirSync(path.join(at("venv"), ".venv"), { recursive: true });
  assert.equal(install.isJobFinderFolder(fs, at("venv")), false);
  assert.throws(() => install.checkFolder(fs, at("venv")), { message: install.FAIL.folderBusy(at("venv")) });
  fs.mkdirSync(at("litter"));
  for (const name of install.OS_LITTER) fs.writeFileSync(path.join(at("litter"), name), "x");
  assert.deepStrictEqual(install.checkFolder(fs, at("litter")), { fresh: true });
  fs.writeFileSync(path.join(at("litter"), "notes.txt"), "mine");
  assert.throws(() => install.checkFolder(fs, at("litter")), { message: install.FAIL.folderBusy(at("litter")) });
});

function stranger(s) {
  const mine = {
    [path.join(".data", "cache.bin")]: "x", [path.join("app", "main.py")]: "my app", [path.join("app", "models", "user.py")]: "mine",
    "README.md": "my readme", [path.join(".github", "workflows", "ci.yml")]: "my ci", "pyproject.toml": "my project",
    "uv.lock": "my lock", ".gitignore": "mine", LICENSE: "mine", "notes.txt": "kept",
  };
  for (const [rel, body] of Object.entries(mine)) {
    fs.mkdirSync(path.dirname(path.join(s.dir, rel)), { recursive: true });
    fs.writeFileSync(path.join(s.dir, rel), body);
  }
  for (const entry of ["README.md", ".github", "uv.lock", ".gitignore", "LICENSE"]) {
    fs.mkdirSync(path.dirname(path.join(s.programDir, entry)), { recursive: true });
    fs.writeFileSync(path.join(s.programDir, entry), "program");
  }
  fs.rmSync(path.join(s.programDir, ".github"), { force: true });
  fs.mkdirSync(path.join(s.programDir, ".github"));
  fs.writeFileSync(path.join(s.programDir, ".github", "x.yml"), "program");
  return mine;
}

test("program: a folder with one mark and the user's own same-name files loses nothing", async () => {
  const s = scratch();
  const mine = stranger(s);
  const { o, lines } = opts(s);
  const result = await install.setUp(o);
  assert.equal(result.ok, true);
  // the window shows this folder after setup: a progress line is gone in seconds
  assert.ok(result.replaced.startsWith(path.join(s.dir, ".data", "replaced-")) && fs.existsSync(result.replaced));
  assert.ok(install.SAY.filesKept(result.replaced).includes(result.replaced));
  const after = walk(s.dir);
  const kept = Object.keys(after).filter((rel) => rel.startsWith(`.data${path.sep}replaced-`));
  for (const [rel, body] of Object.entries(mine)) {
    const here = after[rel] === body;
    const aside = kept.some((k) => k.endsWith(path.sep + rel) && after[k] === body);
    assert.ok(here || aside, `${rel} is neither in place nor in .data/replaced-*`);
  }
  assert.equal(after["notes.txt"], "kept");
  assert.equal(after[path.join("app", "jobs.py")], "# program\n");
  assert.ok(lines.some((l) => l.includes(`${path.sep}.data${path.sep}replaced-`) && l.startsWith("CEZ Job Finder is on this computer.")), lines.join("|"));
  assert.ok(!fs.existsSync(path.join(s.dir, ".data", "program-new")));
});

test("program: the user's .claude/settings.local.json survives a replaced .claude entry", () => {
  const s = scratch();
  fs.mkdirSync(path.join(s.programDir, ".claude"));
  fs.writeFileSync(path.join(s.programDir, ".claude", "settings.json"), "program");
  fs.mkdirSync(path.join(s.dir, ".claude"), { recursive: true });
  fs.writeFileSync(path.join(s.dir, ".claude", "settings.local.json"), "mine");
  fs.writeFileSync(path.join(s.dir, ".claude", "edited.md"), "my edit");
  fs.mkdirSync(path.join(s.dir, "My Resume"));
  const { o } = opts(s);
  install.layProgram({ ...o, dir: s.dir, ai: "claude" });
  assert.equal(fs.readFileSync(path.join(s.dir, ".claude", "settings.local.json"), "utf8"), "mine");
  assert.equal(fs.readFileSync(path.join(s.dir, ".claude", "settings.json"), "utf8"), "program");
  const aside = fs.readdirSync(path.join(s.dir, ".data")).find((name) => name.startsWith("replaced-"));
  assert.equal(fs.readFileSync(path.join(s.dir, ".data", aside, ".claude", "edited.md"), "utf8"), "my edit");
});

test("program: a stopped copy is finished by the next run, and a stale staging folder goes", async () => {
  const s = scratch();
  fs.writeFileSync(path.join(s.programDir, "uv.lock"), "lock");
  const staging = path.join(s.dir, ".data", "program-new");
  fs.mkdirSync(path.join(staging, "stale"), { recursive: true });
  const stop = { ...fs, renameSync: (from, to) => { if (to === path.join(s.dir, "app")) throw new Error("stopped"); return fs.renameSync(from, to); } };
  const first = opts(s, { o: { fs: stop } });
  const failed = await install.setUp(first.o);
  assert.deepStrictEqual(failed, { ok: false, step: "program", line: install.FAIL.program });
  assert.ok(!fs.existsSync(path.join(s.dir, "app")) && !fs.existsSync(path.join(s.dir, "pyproject.toml")), "rolled back");
  assert.ok(!install.isStartable(fs, s.dir, "win32"));
  const second = opts(s);
  assert.deepStrictEqual(await install.setUp(second.o), { ok: true, folder: s.dir });
  assert.deepStrictEqual(["app/jobs.py", "pyproject.toml", "uv.lock"].filter((rel) => !fs.existsSync(path.join(s.dir, rel))), []);
  assert.ok(!fs.existsSync(staging));
});

test("program: a stop between two entries leaves no done mark, and the next run completes it", async () => {
  const s = scratch();
  const { o } = opts(s);
  const dir = s.dir;
  const stopAfterFirst = { ...fs, renameSync: (from, to) => { if (to === path.join(dir, "app")) throw new Error("stopped"); return fs.renameSync(from, to); } };
  assert.throws(() => install.layProgram({ ...o, fs: stopAfterFirst, dir, ai: "claude" }), { message: install.FAIL.program });
  assert.ok(!fs.existsSync(path.join(dir, "app", "jobs.py")));
  assert.equal(install.layProgram({ ...o, dir, ai: "claude" }), install.SAY.programCopied);
  assert.ok(fs.existsSync(path.join(dir, "app", "jobs.py")) && fs.existsSync(path.join(dir, "pyproject.toml")));
});

// a child process exits for real inside the first `op` whose source is `from` (any source when none): no rollback runs
function stopChild(s, { op = "renameSync", from = null, after = false } = {}) {
  writeList(s);
  const script = path.join(s.root, "stop.js");
  fs.writeFileSync(script, `const fs = require("node:fs");
const install = require(${JSON.stringify(path.resolve(__dirname, "../install"))});
const from = ${JSON.stringify(from)};
const stop = { ...fs, ${op}: (source, to) => {
  const hit = from === null || source === from;
  if (hit && !${after}) process.exit(${STOPPED_EXIT});
  fs.${op}(source, to);
  if (hit) process.exit(${STOPPED_EXIT});
} };
install.layProgram({ fs: stop, dir: ${JSON.stringify(s.dir)}, programDir: ${JSON.stringify(s.programDir)}, ai: "claude" });
`);
  return spawnSync(process.execPath, [script], { timeout: CHILD_LIMIT_MS }).status;
}

const stagingOf = (s) => path.join(s.dir, ".data", "program-new");
const lockOf = (s) => path.join(s.dir, ".data", "program-new.lock");
const keptFolders = (s) => fs.readdirSync(path.join(s.dir, ".data")).filter((name) => name.startsWith("replaced-"));

function holdLock(s, ...names) {
  fs.mkdirSync(lockOf(s), { recursive: true });
  for (const name of names) fs.writeFileSync(path.join(lockOf(s), name), "");
}

function lay(s, extra = {}) {
  const ctx = { ...opts(s).o, dir: s.dir, ai: "claude", ...extra };
  return { ctx, line: install.layProgram(ctx) };
}

function usersFolder(s) {
  fs.mkdirSync(path.join(s.programDir, ".claude"));
  fs.writeFileSync(path.join(s.programDir, ".claude", "settings.json"), "program");
  fs.mkdirSync(path.join(s.dir, ".claude"), { recursive: true });
  fs.writeFileSync(path.join(s.dir, ".claude", "settings.local.json"), "mine");
  fs.writeFileSync(path.join(s.dir, ".claude", "edited.md"), "my edit");
  fs.writeFileSync(path.join(s.dir, "pyproject.toml"), "my project");
  fs.mkdirSync(path.join(s.dir, "My Resume"));
}

test("program: a process that stops between two renames leaves a marked staging folder", () => {
  const s = scratch();
  usersFolder(s);
  assert.equal(stopChild(s, { from: path.join(s.dir, "pyproject.toml") }), STOPPED_EXIT);
  const staging = stagingOf(s);
  assert.ok(fs.readdirSync(staging).some((name) => name.startsWith(".complete-replaced-")) && fs.existsSync(path.join(staging, "pyproject.toml")));
  assert.ok(!fs.existsSync(path.join(s.dir, "app", "jobs.py")));
});

test("program: after a real stop the next run names one kept folder and keeps each kept file", () => {
  const s = scratch();
  usersFolder(s);
  assert.equal(stopChild(s, { from: path.join(s.dir, "pyproject.toml") }), STOPPED_EXIT);
  const { o } = opts(s);
  const ctx = { ...o, dir: s.dir, ai: "claude" };
  const line = install.layProgram(ctx);
  const kept = fs.readdirSync(path.join(s.dir, ".data")).filter((name) => name.startsWith("replaced-"));
  assert.equal(kept.length, 1);
  assert.equal(ctx.replaced, path.join(s.dir, ".data", kept[0]));
  assert.equal(line, install.SAY.programReplaced(ctx.replaced));
  assert.deepStrictEqual(walk(ctx.replaced), {
    "pyproject.toml": "my project",
    [path.join(".claude", "settings.local.json")]: "mine",
    [path.join(".claude", "edited.md")]: "my edit",
  });
  assert.equal(fs.readFileSync(path.join(s.dir, ".claude", "settings.local.json"), "utf8"), "mine");
  assert.equal(fs.readFileSync(path.join(s.dir, ".claude", "settings.json"), "utf8"), "program");
  assert.ok(fs.existsSync(path.join(s.dir, "app", "jobs.py")));
  assert.ok(!fs.existsSync(path.join(s.dir, ".data", "program-new")));
});

test("program: a stop after the user's entry moved out and before its kept file is copied keeps the kept file", () => {
  const s = scratch();
  usersFolder(s);
  assert.equal(stopChild(s, { op: "copyFileSync" }), STOPPED_EXIT);
  assert.ok(!fs.existsSync(path.join(s.dir, ".claude")));
  const { o } = opts(s);
  const ctx = { ...o, dir: s.dir, ai: "claude" };
  install.layProgram(ctx);
  assert.equal(fs.readFileSync(path.join(s.dir, ".claude", "settings.local.json"), "utf8"), "mine");
  assert.equal(fs.readdirSync(path.join(s.dir, ".data")).filter((name) => name.startsWith("replaced-")).length, 1);
  assert.ok(fs.existsSync(path.join(ctx.replaced, ".claude", "edited.md")));
});

test("program: a live lock from another window stops setup with its own line, and a dead owner's lock is taken over", async () => {
  const s = scratch();
  holdLock(s, String(process.ppid));
  assert.throws(() => lay(s), { message: install.FAIL.otherWindow });
  assert.deepStrictEqual(await install.setUp(opts(s).o), { ok: false, step: "program", line: install.FAIL.otherWindow });
  assert.ok(!fs.existsSync(path.join(s.dir, "app")));
  assert.deepStrictEqual(fs.readdirSync(path.join(s.dir, ".data")), ["program-new.lock", "setup-running"]);
  fs.rmSync(path.join(lockOf(s), String(process.ppid)));
  holdLock(s, DEAD_PID);
  assert.equal(lay(s).line, install.SAY.programCopied);
  assert.ok(!fs.existsSync(lockOf(s)));
});

test("program: a file of the system in a lock folder never changes who owns the lock", () => {
  const s = scratch();
  holdLock(s, ".DS_Store", String(process.ppid));
  assert.throws(() => lay(s), { message: install.FAIL.otherWindow });
  assert.deepStrictEqual(fs.readdirSync(lockOf(s)).sort(), [".DS_Store", String(process.ppid)].sort());
  fs.rmSync(lockOf(s), { recursive: true });
  holdLock(s, ".DS_Store", DEAD_PID);
  assert.equal(lay(s).line, install.SAY.programCopied);
  assert.ok(!fs.existsSync(lockOf(s)));
});

test("program: an empty lock folder is taken over", () => {
  const s = scratch();
  holdLock(s);
  assert.equal(lay(s).line, install.SAY.programCopied);
  assert.ok(!fs.existsSync(lockOf(s)));
});

test("program: the lock is never at its path without the file of its owner", () => {
  const s = scratch();
  const seen = [];
  const look = (call) => (...args) => {
    const out = call(...args);
    if (fs.existsSync(lockOf(s))) seen.push(fs.readdirSync(lockOf(s)));
    return out;
  };
  lay(s, { fs: { ...fs, mkdirSync: look(fs.mkdirSync), renameSync: look(fs.renameSync) } });
  assert.ok(seen.length > 0);
  assert.deepStrictEqual(seen.filter((names) => !names.includes(String(process.pid))), []);
  assert.deepStrictEqual(fs.readdirSync(path.join(s.dir, ".data")), ["ai", "setup-running"]);
});

test("program: a window that judged a lock dead leaves the lock that another window put there since", () => {
  const s = scratch();
  holdLock(s, DEAD_PID);
  let taken = false;
  const late = { ...fs, readdirSync: (target, ...rest) => {
    const names = fs.readdirSync(target, ...rest);
    if (target === lockOf(s) && !taken) {
      taken = true;
      fs.rmSync(path.join(lockOf(s), DEAD_PID));
      holdLock(s, String(process.ppid));
    }
    return names;
  } };
  assert.throws(() => lay(s, { fs: late }), { message: install.FAIL.otherWindow });
  assert.deepStrictEqual(fs.readdirSync(lockOf(s)), [String(process.ppid)]);
});

test("program: a lock with this process's own number, or older than the step limit, is taken over", () => {
  const own = scratch();
  holdLock(own, String(process.pid));
  fs.mkdirSync(`${lockOf(own)}-${process.pid}`);
  assert.equal(lay(own).line, install.SAY.programCopied);
  const old = scratch();
  holdLock(old, String(process.ppid));
  const then = new Date(Date.now() - OLD_LOCK_MS);
  fs.utimesSync(path.join(lockOf(old), String(process.ppid)), then, then);
  assert.equal(lay(old).line, install.SAY.programCopied);
  assert.ok(!fs.existsSync(lockOf(own)) && !fs.existsSync(lockOf(old)));
});

test("program: a window that gets the lock after another one finished moves nothing", () => {
  const s = scratch();
  usersFolder(s);
  const finished = { ...fs, renameSync: (from, to) => {
    fs.renameSync(from, to);
    if (to !== lockOf(s)) return;
    fs.mkdirSync(path.join(s.dir, "app"));
    fs.writeFileSync(path.join(s.dir, "app", "jobs.py"), "# from the other window\n");
  } };
  const { ctx, line } = lay(s, { fs: finished });
  assert.equal(line, install.SAY.programKept);
  assert.equal(ctx.replaced, undefined);
  assert.deepStrictEqual(keptFolders(s), []);
  assert.equal(fs.readFileSync(path.join(s.dir, "pyproject.toml"), "utf8"), "my project");
  assert.ok(!fs.existsSync(lockOf(s)));
});

test("program: a lock that cannot be deleted does not fail a good setup", () => {
  const s = scratch();
  const inLock = (target) => target === lockOf(s) || target.startsWith(lockOf(s) + path.sep);
  const held = (call) => (target, ...rest) => { if (inLock(target)) throw new Error("held"); return call(target, ...rest); };
  assert.equal(lay(s, { fs: { ...fs, rmSync: held(fs.rmSync), rmdirSync: held(fs.rmdirSync) } }).line, install.SAY.programCopied);
  assert.ok(fs.existsSync(path.join(s.dir, "app", "jobs.py")));
});

test("program: a failed run names the kept folder, one failed restore does not stop the others, and the next run finishes", async () => {
  const s = scratch();
  usersFolder(s);
  const refused = (from, to) => to === path.join(s.dir, "app") || (from.includes("replaced-") && to === path.join(s.dir, "pyproject.toml"));
  const failing = { ...fs, renameSync: (from, to) => { if (refused(from, to)) throw new Error("refused"); return fs.renameSync(from, to); } };
  const got = await install.setUp(opts(s, { o: { fs: failing } }).o);
  const kept = path.join(s.dir, ".data", keptFolders(s)[0]);
  assert.deepStrictEqual(got, { ok: false, step: "program", line: install.FAIL.program, replaced: kept });
  assert.deepStrictEqual(walk(kept), { "pyproject.toml": "my project" });
  assert.equal(fs.readFileSync(path.join(s.dir, ".claude", "edited.md"), "utf8"), "my edit");
  assert.ok(!fs.existsSync(path.join(s.dir, "pyproject.toml")));
  const { ctx } = lay(s);
  assert.equal(ctx.replaced, kept);
  assert.ok(fs.existsSync(path.join(s.dir, "app", "jobs.py")) && fs.existsSync(path.join(s.dir, "pyproject.toml")));
});

test("program: a program entry that cannot move back keeps the user's file aside, and the next run copies again", () => {
  const s = scratch();
  fs.mkdirSync(s.dir, { recursive: true });
  fs.writeFileSync(path.join(s.dir, "pyproject.toml"), "my project");
  const refused = [path.join(s.dir, "app"), path.join(stagingOf(s), "pyproject.toml")];
  const failing = { ...fs, renameSync: (from, to) => { if (refused.includes(to)) throw new Error("refused"); return fs.renameSync(from, to); } };
  const ctx = { ...opts(s).o, fs: failing, dir: s.dir, ai: "claude" };
  assert.throws(() => install.layProgram(ctx), { message: install.FAIL.program });
  const [first] = keptFolders(s);
  assert.equal(ctx.replaced, path.join(s.dir, ".data", first));
  assert.deepStrictEqual(walk(s.dir), {
    [install.SETUP_RUNS]: "",
    "pyproject.toml": "[project]\n",
    [path.join(".data", first, "pyproject.toml")]: "my project",
    [path.join(".data", "program-new", "app", "jobs.py")]: "# program\n",
  });
  assert.ok(!fs.existsSync(lockOf(s)));
  // a kept folder's name holds the time: the second run must start at a later one
  for (const firstRunEnd = Date.now(); Date.now() === firstRunEnd;);
  lay(s);
  const second = keptFolders(s).find((name) => name !== first);
  assert.deepStrictEqual(walk(s.dir), {
    "pyproject.toml": "[project]\n",
    [path.join("app", "jobs.py")]: "# program\n",
    [path.join(".data", "ai")]: "claude\n",
    [install.SETUP_RUNS]: "",
    [path.join(".data", first, "pyproject.toml")]: "my project",
    [path.join(".data", second, "pyproject.toml")]: "[project]\n",
  });
});

for (const [entry, file, remade, inPlace] of [
  [".claude", path.join(".claude", "settings.local.json"), "newer", "newer"],
  ["pyproject.toml", "pyproject.toml", "made again", "[project]\n"],
]) {
  test(`program: ${entry} made again after a stop is kept beside the first copy, never over it`, () => {
    const s = scratch();
    usersFolder(s);
    assert.equal(stopChild(s, { from: path.join(stagingOf(s), entry) }), STOPPED_EXIT);
    const first = fs.readFileSync(path.join(s.dir, ".data", keptFolders(s)[0], file), "utf8");
    fs.mkdirSync(path.dirname(path.join(s.dir, file)), { recursive: true });
    fs.writeFileSync(path.join(s.dir, file), remade);
    const { ctx } = lay(s);
    assert.equal(fs.readFileSync(path.join(ctx.replaced, file), "utf8"), first);
    assert.equal(fs.readFileSync(path.join(ctx.replaced, file.replace(entry, `${entry}.2`)), "utf8"), remade);
    assert.equal(fs.readFileSync(path.join(s.dir, file), "utf8"), inPlace);
    assert.ok(fs.existsSync(path.join(s.dir, "app", "jobs.py")));
  });
}

test("program: after a stop past the last rename the next run names the kept folder and leaves no lock", () => {
  const s = scratch();
  usersFolder(s);
  assert.equal(stopChild(s, { from: path.join(stagingOf(s), "app"), after: true }), STOPPED_EXIT);
  assert.ok(fs.existsSync(path.join(s.dir, "app", "jobs.py")) && fs.existsSync(lockOf(s)) && fs.existsSync(stagingOf(s)));
  const { ctx, line } = lay(s);
  assert.equal(ctx.replaced, path.join(s.dir, ".data", keptFolders(s)[0]));
  assert.equal(line, install.SAY.programReplaced(ctx.replaced));
  assert.ok(!fs.existsSync(lockOf(s)) && !fs.existsSync(stagingOf(s)));
});

test("program: a marked staging folder with no program fails, and the next run copies it", () => {
  const s = scratch();
  fs.mkdirSync(stagingOf(s), { recursive: true });
  fs.writeFileSync(path.join(stagingOf(s), ".complete-replaced-x"), "");
  fs.mkdirSync(path.join(s.dir, "app"));
  assert.throws(() => lay(s), { message: install.FAIL.program });
  const { ctx, line } = lay(s);
  assert.equal(line, install.SAY.programReplaced(ctx.replaced));
  assert.ok(fs.existsSync(path.join(s.dir, "app", "jobs.py")));
});

test("program: only the files that the build lists are copied, and a build with no list copies nothing", () => {
  const s = scratch();
  const { o } = opts(s);
  fs.writeFileSync(path.join(s.programDir, "stray.txt"), "stray");
  fs.writeFileSync(path.join(s.programDir, "app", "stray.pyc"), "stray");
  assert.equal(install.layProgram({ ...o, dir: s.dir, ai: "claude" }), install.SAY.programCopied);
  assert.deepStrictEqual(Object.keys(walk(s.dir)).sort(), [path.join(".data", "ai"), install.SETUP_RUNS, path.join("app", "jobs.py"), "pyproject.toml"].sort());
  const bare = scratch();
  const unlisted = opts(bare).o;
  fs.rmSync(path.join(bare.root, "program-files.json"));
  assert.throws(() => install.layProgram({ ...unlisted, dir: bare.dir, ai: "claude" }), { message: install.FAIL.program });
  assert.ok(!fs.existsSync(path.join(bare.dir, "app")));
});

test("program: a lock folder left aside by a dead process goes, one of a live process stays", () => {
  const s = scratch();
  assert.equal(stopChild(s), STOPPED_EXIT);
  const data = path.join(s.dir, ".data");
  const aside = () => fs.readdirSync(data).filter((name) => name.startsWith("program-new.lock-")).sort();
  assert.equal(aside().length, 1);
  const others = [`program-new.lock-${process.ppid}`, "program-new.lock-note"].sort();
  for (const name of others) fs.mkdirSync(path.join(data, name));
  assert.equal(lay(s).line, install.SAY.programCopied);
  assert.deepStrictEqual(aside(), others);
  fs.mkdirSync(path.join(data, `program-new.lock-${DEAD_PID}`));
  assert.equal(lay(s).line, install.SAY.programKept);
  assert.deepStrictEqual(aside(), others);
});

test("program: a program that is here leaves the lock of a live process, and removes a dead one", () => {
  const s = scratch();
  lay(s);
  holdLock(s, String(process.ppid));
  assert.equal(lay(s).line, install.SAY.programKept);
  assert.deepStrictEqual(fs.readdirSync(lockOf(s)), [String(process.ppid)]);
  fs.rmSync(lockOf(s), { recursive: true });
  holdLock(s, DEAD_PID);
  assert.equal(lay(s).line, install.SAY.programKept);
  assert.ok(!fs.existsSync(lockOf(s)));
});

test("program: a resumed setup copies again each staged file that is empty or gone", () => {
  const s = scratch();
  assert.equal(stopChild(s, { from: path.join(stagingOf(s), "pyproject.toml") }), STOPPED_EXIT);
  fs.writeFileSync(path.join(stagingOf(s), "pyproject.toml"), "");
  fs.rmSync(path.join(stagingOf(s), "app", "jobs.py"));
  assert.equal(lay(s).line, install.SAY.programCopied);
  assert.equal(fs.readFileSync(path.join(s.dir, "pyproject.toml"), "utf8"), "[project]\n");
  assert.equal(fs.readFileSync(path.join(s.dir, "app", "jobs.py"), "utf8"), "# program\n");
});

test("program: a setup resumed in the middle of placement copies no placed entry again", () => {
  const s = scratch();
  usersFolder(s);
  assert.equal(stopChild(s, { from: path.join(stagingOf(s), "app") }), STOPPED_EXIT);
  fs.writeFileSync(path.join(stagingOf(s), "app", "jobs.py"), "");
  const { ctx } = lay(s);
  assert.equal(fs.readFileSync(path.join(s.dir, "app", "jobs.py"), "utf8"), "# program\n");
  assert.deepStrictEqual(walk(ctx.replaced), {
    "pyproject.toml": "my project",
    [path.join(".claude", "settings.local.json")]: "mine",
    [path.join(".claude", "edited.md")]: "my edit",
  });
});

function stoppedBeforePlacement() {
  const s = scratch();
  assert.equal(stopChild(s, { from: path.join(stagingOf(s), "pyproject.toml") }), STOPPED_EXIT);
  return s;
}

test("program: a resumed setup takes a staged file or folder of the wrong kind from the program again", () => {
  const s = stoppedBeforePlacement();
  fs.rmSync(path.join(stagingOf(s), "app"), { recursive: true });
  fs.writeFileSync(path.join(stagingOf(s), "app"), "a file");
  fs.rmSync(path.join(stagingOf(s), "pyproject.toml"));
  fs.mkdirSync(path.join(stagingOf(s), "pyproject.toml"));
  assert.equal(lay(s).line, install.SAY.programCopied);
  assert.equal(fs.readFileSync(path.join(s.dir, "pyproject.toml"), "utf8"), "[project]\n");
  assert.equal(fs.readFileSync(path.join(s.dir, "app", "jobs.py"), "utf8"), "# program\n");
});

test("program: a resumed setup places no staged file that the build does not list", () => {
  const s = stoppedBeforePlacement();
  fs.writeFileSync(path.join(stagingOf(s), "app", "stale.py"), "stale");
  fs.writeFileSync(path.join(stagingOf(s), "stale.txt"), "stale");
  assert.equal(lay(s).line, install.SAY.programCopied);
  assert.deepStrictEqual(Object.keys(walk(s.dir)).sort(), [path.join(".data", "ai"), install.SETUP_RUNS, path.join("app", "jobs.py"), "pyproject.toml"].sort());
});

test("program: a resumed setup places a new entry that is in neither the staging folder nor the folder", () => {
  const s = stoppedBeforePlacement();
  fs.writeFileSync(path.join(s.programDir, "uv.lock"), "lock");
  assert.equal(lay(s).line, install.SAY.programCopied);
  assert.equal(fs.readFileSync(path.join(s.dir, "uv.lock"), "utf8"), "lock");
});

// the program in place, with no staging folder ever made: NTFS gives a remade name its old birth time
function placedProgram() {
  const s = scratch();
  fs.mkdirSync(path.join(s.dir, "app"), { recursive: true });
  fs.writeFileSync(path.join(s.dir, "app", "jobs.py"), "# program\n");
  fs.mkdirSync(path.join(s.dir, ".data"));
  return s;
}

const oldKept = (s) => fs.mkdirSync(path.join(s.dir, ".data", "replaced-20260101T000000000Z"));

function assertNamesNoFolder(s) {
  const { ctx, line } = lay(s);
  assert.equal(line, install.SAY.programKept);
  assert.equal(ctx.replaced, undefined);
}

test("program: with no staging folder, a kept folder of an older setup is not named", () => {
  const s = placedProgram();
  oldKept(s);
  assertNamesNoFolder(s);
});

test("program: a kept folder made before the staging folder is not named", () => {
  const s = placedProgram();
  oldKept(s);
  for (const made = Date.now(); Date.now() - made < LATER_MS;);
  fs.mkdirSync(stagingOf(s));
  assertNamesNoFolder(s);
});

test("program: a file with the name of a kept folder is not named", () => {
  const s = placedProgram();
  fs.mkdirSync(stagingOf(s));
  fs.writeFileSync(path.join(s.dir, ".data", "replaced-notes.txt"), "mine");
  assertNamesNoFolder(s);
});

test("program: a stop in the removal of the staging folder still names the newest kept folder", async () => {
  const s = scratch();
  lay(s);
  fs.mkdirSync(stagingOf(s));
  const data = path.join(s.dir, ".data");
  for (const name of ["replaced-20260102T000000000Z", "replaced-20260101T000000000Z"]) {
    fs.mkdirSync(path.join(data, name));
    fs.writeFileSync(path.join(data, name, "notes.txt"), "mine");
  }
  const newest = path.join(data, "replaced-20260102T000000000Z");
  const { o, lines } = opts(s);
  assert.deepStrictEqual(await install.setUp(o), { ok: true, folder: s.dir, replaced: newest });
  assert.ok(lines.includes(install.SAY.programReplaced(newest)), lines.join("|"));
  assert.ok(!fs.existsSync(stagingOf(s)));
});

test("program: a lock with a time far in the future is taken over", () => {
  const s = scratch();
  holdLock(s, String(process.ppid));
  const later = new Date(Date.now() + OLD_LOCK_MS);
  fs.utimesSync(path.join(lockOf(s), String(process.ppid)), later, later);
  assert.equal(lay(s).line, install.SAY.programCopied);
  assert.ok(!fs.existsSync(lockOf(s)));
});

test("program: a file at the path of the lock is removed, also where no rename replaces it", () => {
  const s = scratch();
  fs.mkdirSync(path.join(s.dir, ".data"), { recursive: true });
  fs.writeFileSync(lockOf(s), "");
  // Windows replaces the file in a rename: this is the answer of Linux and a Mac
  const posix = { ...fs, renameSync: (from, to) => {
    if (to === lockOf(s) && fs.existsSync(to) && fs.statSync(to).isFile()) throw Object.assign(new Error("not a folder"), { code: "ENOTDIR" });
    return fs.renameSync(from, to);
  } };
  assert.equal(lay(s, { fs: posix }).line, install.SAY.programCopied);
  assert.ok(!fs.existsSync(lockOf(s)));
});

test("folder: a .data that is a link to something that is gone is refused with its own line", async (t) => {
  const s = scratch();
  const data = path.join(s.dir, ".data");
  const target = path.join(s.root, "elsewhere");
  fs.mkdirSync(path.join(s.dir, "My Resume"), { recursive: true });
  fs.mkdirSync(target);
  try {
    fs.symlinkSync(target, data, "junction");
  } catch (e) {
    return t.skip("this system makes no link here");
  }
  fs.rmdirSync(target);
  assert.deepStrictEqual(await install.setUp(opts(s).o), { ok: false, step: "folder", line: install.FAIL.deadLink(data) });
});

// this fs says that `data` is on a disk of its own
const otherDiskFs = (data) => ({ ...fs, statSync: (target, ...rest) => {
  const stats = fs.statSync(target, ...rest);
  if (target === data) stats.dev += 1;
  return stats;
} });

test("folder: a .data that is a link to a different disk is refused with its own line", async (t) => {
  const s = scratch();
  const data = path.join(s.dir, ".data");
  fs.mkdirSync(s.dir);
  fs.mkdirSync(path.join(s.root, "elsewhere"));
  try {
    fs.symlinkSync(path.join(s.root, "elsewhere"), data, "junction");
  } catch (e) {
    return t.skip("this system makes no link here");
  }
  const got = await install.setUp(opts(s, { o: { fs: otherDiskFs(data) } }).o);
  assert.deepStrictEqual(got, { ok: false, step: "folder", line: install.FAIL.otherDisk(data) });
});

test("folder: a plain .data folder is never refused for its disk number", async () => {
  const s = scratch();
  const data = path.join(s.dir, ".data");
  fs.mkdirSync(data, { recursive: true });
  assert.deepStrictEqual(await install.setUp(opts(s, { o: { fs: otherDiskFs(data) } }).o), { ok: true, folder: s.dir });
});

function layWithList(s, extra) {
  const { o } = opts(s);
  const list = path.join(s.root, "program-files.json");
  fs.writeFileSync(list, JSON.stringify([...JSON.parse(fs.readFileSync(list, "utf8")), ...extra]));
  // a source that is not there is passed over, so only the check of the list can stop the copy
  const lenient = { ...fs, cpSync: (from, to, options) => { if (fs.existsSync(from)) fs.cpSync(from, to, options); } };
  return install.layProgram({ ...o, fs: lenient, dir: s.dir, ai: "claude" });
}

for (const bad of ["../outside.txt", "app\\..\\..\\outside.txt", "/outside.txt", "\\outside.txt", "C:/outside.txt", "C:outside.txt", "", ".", 5]) {
  test(`program: a list with the path ${JSON.stringify(bad)} is a broken copy`, () => {
    const s = scratch();
    fs.writeFileSync(path.join(s.root, "outside.txt"), "outside");
    assert.throws(() => layWithList(s, [bad]), { message: install.FAIL.program });
    assert.ok(!fs.existsSync(path.join(s.dir, "app")));
    assert.ok(!fs.existsSync(path.join(s.dir, ".data", "outside.txt")));
  });
}

for (const name of ["my resume/x.txt", "MY RESUME\\x.txt", "./my resume/x.txt"]) {
  test(`program: ${JSON.stringify(name)} in the list is a private file, in any letter case`, () => {
    const s = scratch();
    fs.mkdirSync(path.join(s.programDir, "my resume"));
    fs.writeFileSync(path.join(s.programDir, "my resume", "x.txt"), "from the program");
    fs.mkdirSync(path.join(s.dir, "My Resume"), { recursive: true });
    fs.writeFileSync(path.join(s.dir, "My Resume", "cv.pdf"), "resume");
    const { o } = opts(s);
    const list = path.join(s.root, "program-files.json");
    const listed = JSON.parse(fs.readFileSync(list, "utf8")).filter((file) => !file.startsWith("my resume"));
    fs.writeFileSync(list, JSON.stringify([...listed, name]));
    assert.equal(install.layProgram({ ...o, dir: s.dir, ai: "claude" }), install.SAY.programCopied);
    assert.deepStrictEqual(fs.readdirSync(path.join(s.dir, "My Resume")), ["cv.pdf"]);
    assert.deepStrictEqual(keptFolders(s), []);
  });
}

test("program: a dead link with the name of a program entry moves to the kept folder", (t) => {
  const s = scratch();
  fs.mkdirSync(s.dir, { recursive: true });
  const link = path.join(s.dir, "pyproject.toml");
  try {
    fs.symlinkSync(path.join(s.root, "gone"), link, "junction");
  } catch (e) {
    return t.skip("this system makes no link here");
  }
  const { ctx, line } = lay(s);
  assert.equal(line, install.SAY.programReplaced(ctx.replaced));
  assert.ok(fs.lstatSync(path.join(ctx.replaced, "pyproject.toml")).isSymbolicLink());
  assert.equal(fs.readFileSync(link, "utf8"), "[project]\n");
});

test("folder: a .data that is a file beside a Job Finder mark is refused with its own line", async () => {
  const s = scratch();
  fs.mkdirSync(path.join(s.dir, "My Resume"), { recursive: true });
  fs.writeFileSync(path.join(s.dir, ".data"), "x");
  assert.deepStrictEqual(await install.setUp(opts(s).o), { ok: false, step: "folder", line: install.FAIL.notFolder(path.join(s.dir, ".data")) });
});

test("program: a .data that is a file is no Job Finder mark", () => {
  const s = scratch();
  fs.mkdirSync(s.dir, { recursive: true });
  fs.writeFileSync(path.join(s.dir, ".data"), "x");
  assert.equal(install.isJobFinderFolder(fs, s.dir), false);
});

test("a % or another refused character in the folder path stops setup first, with a plain line", async () => {
  const s = scratch();
  const dir = path.join(s.home, "100%jobs");
  const { o, f } = opts(s, { o: { env: { PATH: "/bin", JOBS_DIR: dir } } });
  const got = await install.setUp(o);
  assert.deepStrictEqual(got, { ok: false, step: "folder", line: install.FAIL.folderCharacter(dir, "the character %") });
  assert.match(got.line, /%/);
  assert.match(got.line, /Pick a folder without it/);
  assert.strictEqual(f.calls.length, 0);
  assert.ok(!fs.existsSync(dir));
  assert.equal(install.folderCharacterLine("darwin", dir), null);
});

test("open needs the program AND the start script of the platform", () => {
  const s = scratch();
  const put = (rel) => {
    fs.mkdirSync(path.dirname(path.join(s.dir, rel)), { recursive: true });
    fs.writeFileSync(path.join(s.dir, rel), "x");
  };
  for (const name of [".venv", ".data", "My Resume", "My Jobs", "My Settings"]) fs.mkdirSync(path.join(s.dir, name), { recursive: true });
  assert.equal(install.isStartable(fs, s.dir, "win32"), false);
  put(path.join("app", "jobs.py"));
  assert.equal(install.isStartable(fs, s.dir, "win32"), false);
  put(install.START_SCRIPT.win32);
  assert.equal(install.isStartable(fs, s.dir, "win32"), true);
  assert.equal(install.isStartable(fs, s.dir, "darwin"), false);
  assert.equal(install.isStartable(fs, s.dir, "linux"), false);
});

test("a stopped setup resumes: private folders and no program set up again, without an error", async () => {
  const s = scratch();
  fs.mkdirSync(path.join(s.dir, "My Resume"), { recursive: true });
  fs.writeFileSync(path.join(s.dir, "My Resume", "cv.pdf"), "resume");
  const { o } = opts(s);
  assert.deepStrictEqual(await install.setUp(o), { ok: true, folder: s.dir });
  assert.ok(fs.existsSync(path.join(s.dir, "app", "jobs.py")));
  assert.equal(fs.readFileSync(path.join(s.dir, "My Resume", "cv.pdf"), "utf8"), "resume");
});

test("code folder: a Mac has it in <appRoot>/bin, Windows in a parent of appRoot", () => {
  const exists = (...files) => (f) => files.includes(f);
  const mac = "/Applications/Visual Studio Code.app/Contents/Resources/app";
  assert.equal(install.codeBinDir({ appRoot: mac, platform: "darwin", exists: exists(`${mac}/bin/code`) }), `${mac}/bin`);
  assert.equal(install.codeBinDir({ appRoot: mac, platform: "darwin", exists: exists() }), null);
  assert.equal(install.codeBinDir({ appRoot: undefined, platform: "darwin", exists: exists() }), null);
  const win = "C:\\Program Files (x86)\\Microsoft VS Code\\resources\\app";
  const bin = "C:\\Program Files (x86)\\Microsoft VS Code\\bin";
  assert.equal(install.codeBinDir({ appRoot: win, platform: "win32", exists: exists(`${bin}\\code.cmd`) }), bin);
  assert.equal(install.codeBinDir({ appRoot: win, platform: "win32", exists: exists() }), null);
  const base = "C:\\Users\\a\\AppData\\Local\\Programs\\Microsoft VS Code";
  assert.equal(install.codeBinDir({ appRoot: `${base}\\4b2c1f\\resources\\app`, platform: "win32", exists: exists(`${base}\\bin\\code.cmd`) }), `${base}\\bin`);
});

test("child PATH: uv's folder first, then VS Code's own code folder", () => {
  const env = install.childEnv({ env: { PATH: "/bin" }, home: "/h", platform: "darwin", codeBin: "/App/bin" });
  assert.deepStrictEqual(env.PATH.split(path.delimiter).slice(0, 2), [path.join("/h", ".local", "bin"), "/App/bin"]);
  assert.ok(env.PATH.includes("/opt/homebrew/bin") && env.PATH.endsWith("/bin"));
});

// cmd.exe reads `/s /c ""a" "b""`: the outer quotes go, every part stays quoted, so & and ( ) stay text
test("a .cmd or .bat starts through cmd.exe with one quoted line, verbatim", () => {
  const code = "C:\\Program Files (x86)\\A & B\\bin\\code.cmd";
  const plan = install.spawnPlan("win32", { ComSpec: "C:\\Windows\\System32\\cmd.exe" }, code, ["--install-extension", "anthropic.claude-code", "--force"]);
  assert.equal(plan.command, "C:\\Windows\\System32\\cmd.exe");
  assert.deepStrictEqual(plan.args.slice(0, 3), ["/d", "/s", "/c"]);
  assert.equal(plan.args[3], `""${code}" "--install-extension" "anthropic.claude-code" "--force""`);
  assert.deepStrictEqual(plan.options, { windowsVerbatimArguments: true });
  const bat = install.spawnPlan("win32", {}, "D:\\jobs (old) & new\\app\\install\\start-windows.bat", []);
  assert.equal(bat.command, "cmd.exe");
  assert.equal(bat.args[3], '""D:\\jobs (old) & new\\app\\install\\start-windows.bat""');
  assert.throws(() => install.spawnPlan("win32", {}, "C:\\x\\a.bat", ["50%"]));
  assert.throws(() => install.spawnPlan("win32", {}, 'C:\\x\\a"b.bat', []));
  assert.throws(() => install.spawnPlan("win32", {}, "code.cmd", ["--version"]), /full path/);
  assert.throws(() => install.spawnPlan("win32", {}, "app\\start.bat", []), /full path/);
  assert.throws(() => install.spawnPlan("win32", {}, "C:\\x\\a.cmd", ["trail\\", "next"]));
  assert.deepStrictEqual(install.spawnPlan("win32", {}, "C:\\x\\uv.exe", ["sync"]), { command: "C:\\x\\uv.exe", args: ["sync"], options: {} });
  assert.deepStrictEqual(install.spawnPlan("darwin", {}, "/x/a.sh", []), { command: "/x/a.sh", args: [], options: {} });
});

test("a real cmd.exe starts a script in a folder with a space, &, and (x86)", { skip: process.platform !== "win32" }, async () => {
  const { execFile } = require("node:child_process");
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "jobs (x86) & co "));
  const script = path.join(dir, "say.cmd");
  fs.writeFileSync(script, "@echo off\r\necho got %~1\r\n");
  const plan = install.spawnPlan("win32", process.env, script, ["a b"]);
  const out = await new Promise((resolve, reject) => execFile(plan.command, plan.args, plan.options, (e, stdout) => (e ? reject(e) : resolve(stdout))));
  assert.match(out, /got a b/);
});

test("tar: Windows uses its own tar.exe, a Mac the tar on PATH", () => {
  assert.equal(install.tarCommand("win32", { SystemRoot: "D:\\Win" }), "D:\\Win\\System32\\tar.exe");
  assert.equal(install.tarCommand("win32", { SYSTEMROOT: "D:\\Win" }), "D:\\Win\\System32\\tar.exe");
  assert.equal(install.tarCommand("win32", {}), "C:\\Windows\\System32\\tar.exe");
  assert.equal(install.tarCommand("darwin", {}), "tar");
});

test("Mac: the code link goes into ~/.local/bin once, never over a working one, and a dead one is made again", () => {
  const made = [];
  const have = new Set();
  const dead = new Set();
  const fake = {
    existsSync: (p) => have.has(p) && !dead.has(p),
    unlinkSync: (p) => { if (!have.has(p)) throw new Error("ENOENT"); have.delete(p); dead.delete(p); },
    mkdirSync: () => {},
    symlinkSync: (target, link) => { made.push([target, link]); have.add(link); },
  };
  const link = path.join("/h", ".local", "bin", "code");
  const ctx = { platform: "darwin", home: "/h", codeBin: "/App/bin", fs: fake };
  install.linkCode(ctx);
  install.linkCode(ctx);
  assert.deepStrictEqual(made, [[path.join("/App/bin", "code"), link]]);
  dead.add(link);
  install.linkCode(ctx);
  assert.equal(made.length, 2);
  assert.ok(fake.existsSync(link));
  install.linkCode({ ...ctx, platform: "win32" });
  install.linkCode({ ...ctx, codeBin: null });
  assert.equal(made.length, 2);
});
