// node --test app/vscode/test/*.test.js (pytest runs it too: app/tests/test_vscode_ext.py)
const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const crypto = require("node:crypto");
const install = require("../install");

const BANNED_WORDS = /\b(config|yml|json|slug|params|facet|pytest|repo|commit|branch|PR|API|schema|traceback)\b/i;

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

// exec fake: records every call; `tar` writes the files the archive would hold
function fakes({ uvOnPath = true, fail = [] } = {}) {
  const calls = [];
  const exec = async (command, args, options) => {
    const label = [path.basename(command, ".exe"), args[0], ...(args[0] === "run" ? [args[2]] : [])].join(" ");
    calls.push({ command, args, options, label });
    if (fail.some((f) => label.startsWith(f))) return { code: 1 };
    if (command === "uv" && args[0] === "--version") return { code: uvOnPath ? 0 : 1 };
    if (command === "tar") {
      const into = args[args.indexOf("-C") + 1];
      fs.mkdirSync(path.join(into, "uv-pkg"), { recursive: true });
      for (const name of ["uv", "uvx"]) fs.writeFileSync(path.join(into, "uv-pkg", name), "binary");
    }
    if (args[0] === "--version") return { code: fs.existsSync(command) ? 0 : 1 };
    return { code: 0 };
  };
  return { calls, exec };
}

function opts(s, extra = {}) {
  const f = fakes(extra.fakes);
  const lines = [];
  return {
    f, lines,
    o: { ai: "claude", programDir: s.programDir, fs, exec: f.exec, download: async () => { throw new Error("no internet"); },
      say: (l) => lines.push(l), env: { PATH: "/bin" }, home: s.home, platform: "win32", arch: "x64", ...extra.o },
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
  assert.ok(!f.calls.some((c) => c.command === "tar"));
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
          if (c === "tar") {
            const into = a[a.indexOf("-C") + 1];
            for (const n of ["uv", "uvx"]) fs.renameSync(path.join(into, "uv-pkg", n), path.join(into, `${n}.exe`));
          }
          return r;
        };
      }
      assert.strictEqual(await install.ensureUv(ctx), install.SAY.uvInstalled);
      assert.deepStrictEqual(urls, [install.UV_URL + asset.name]);
      assert.ok(install.UV_URL.includes(`/download/${install.UV_VERSION}/`));
      const tar = f.calls.find((c) => c.command === "tar");
      assert.strictEqual(tar.args[0], "-xf");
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
  assert.deepStrictEqual(Object.keys(walk(s.dir)).sort(), [path.join(".data", "ai"), path.join("app", "jobs.py"), "pyproject.toml"].sort());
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
  const { o, f, lines } = opts(s);
  const got = await install.setUp(o);
  assert.deepStrictEqual(got, { ok: true, folder: s.dir });
  assert.deepStrictEqual(f.calls.map((c) => c.label), [
    "uv --version", "powershell -NoProfile", "uv sync", "powershell -NoProfile", "uv run window-setup", "uv run desktop-icon", "cmd /c",
  ]);
  assert.deepStrictEqual(f.calls.filter((c) => c.args[0] === "run").map((c) => c.args[2]), ["window-setup", "desktop-icon"]);
  assert.ok(f.calls[2].options.cwd === s.dir && f.calls[2].command === "uv");
  assert.ok(f.calls.at(-1).args[1].endsWith("start-windows.bat"));
  assert.deepStrictEqual(install.STEP_NAMES, ["uv", "program", "environment", "window", "icon", "start"]);
  assert.strictEqual(lines.length, 1 + install.STEP_NAMES.length);
  assert.ok(fs.existsSync(path.join(s.dir, "app", "jobs.py")));
});

test("steps run in order on a Mac: no venv script, uv sync only, bash start script", async () => {
  const s = scratch();
  const { o, f } = opts(s, { o: { platform: "darwin", arch: "arm64" } });
  assert.strictEqual((await install.setUp(o)).ok, true);
  assert.deepStrictEqual(f.calls.map((c) => c.command), ["uv", "uv", "uv", "uv", "bash"]);
  assert.deepStrictEqual(f.calls.slice(0, -1).map((c) => c.label), ["uv --version", "uv sync", "uv run window-setup", "uv run desktop-icon"]);
  assert.ok(f.calls.at(-1).args[0].endsWith("start-mac.sh"));
  assert.ok(f.calls[0].options.env.PATH.includes("/opt/homebrew/bin"));
});

test("a failed step gives its plain sentence and the steps after it do not run", async () => {
  for (const [fail, step, line] of [["uv sync", "environment", install.FAIL.ready]]) {
    const s = scratch();
    const { o, f, lines } = opts(s, { fakes: { fail: [fail] } });
    const got = await install.setUp(o);
    assert.deepStrictEqual(got, { ok: false, step, line });
    assert.ok(!f.calls.some((c) => c.args[0] === "run" || c.command === "cmd"));
    assert.strictEqual(lines.length, 3);
    assert.ok(!BANNED_WORDS.test(line), line);
  }
  const s = scratch();
  const { o, f } = opts(s, { fakes: { fail: ["cmd"] } });
  const got = await install.setUp(o);
  assert.deepStrictEqual(got, { ok: false, step: "start", line: install.FAIL.start });
  assert.ok(f.calls.at(-1).command === "cmd");
});

test("window setup that fails falls back to the AI panel; both failing stops the steps after", async () => {
  const s = scratch();
  const first = opts(s, { fakes: { fail: ["uv run window-setup", "code"] } });
  const got = await install.setUp(first.o);
  assert.deepStrictEqual(got, { ok: false, step: "window", line: install.FAIL.window });
  assert.ok(first.f.calls.some((c) => c.command === "code" && c.args[1] === "anthropic.claude-code"));
  assert.ok(!first.f.calls.some((c) => c.command === "cmd"));
  const copilot = opts(scratch(), { o: { ai: "copilot" }, fakes: { fail: ["uv run window-setup"] } });
  assert.strictEqual((await install.setUp(copilot.o)).ok, true);
  assert.ok(!copilot.f.calls.some((c) => c.command === "code"));
});

test("a refused Desktop icon says so and the start still runs", async () => {
  const s = scratch();
  const { o, f, lines } = opts(s, { fakes: { fail: ["uv run desktop-icon"] } });
  const got = await install.setUp(o);
  assert.strictEqual(got.ok, true);
  assert.ok(lines.includes(install.SAY.iconSkipped));
  assert.ok(f.calls.some((c) => c.command === "cmd"));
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
