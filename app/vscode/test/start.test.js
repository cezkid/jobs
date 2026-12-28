// node --test app/vscode/test/*.test.js (pytest runs it too: app/tests/test_vscode_ext.py)
const test = require("node:test");
const assert = require("node:assert");
const start = require("../start");

const NOW = Date.parse("2026-10-03T12:00:00Z");

test("only Job Finder's own folder is one", () => {
  assert.equal(start.isJobFinder((rel) => [".data", "My Resume"].includes(rel)), true);
  assert.equal(start.isJobFinder((rel) => rel === ".data"), false);
  assert.equal(start.isJobFinder(() => false), false);
});

// Dock + Desktop icon start with a short PATH: uv in ~/.local/bin would never be found
test("uv looked for where its installer puts it, then PATH", () => {
  const mac = start.uvCandidates({ platform: "darwin", home: "/Users/you", envPath: "/usr/bin:/usr/local/bin" });
  assert.deepEqual(mac, ["/Users/you/.local/bin/uv", "/opt/homebrew/bin/uv", "/usr/local/bin/uv", "/usr/bin/uv"]);
  const win = start.uvCandidates({ platform: "win32", home: "C:\\Users\\you", userProfile: "C:\\Users\\you", envPath: "C:\\Tools;C:\\Windows" });
  assert.deepEqual(win, ["C:\\Users\\you\\.local\\bin\\uv.exe", "C:\\Tools\\uv.exe", "C:\\Windows\\uv.exe"]);
});

// Today's status click runs jobs.py in the Job Finder folder; a failed run must reach the page as a failure
test("runJobs: uv run app/jobs.py + args in the folder; rejects on a failed run", async () => {
  const calls = [];
  const exec = (fail) => (file, args, opts, cb) => { calls.push([file, args, opts.cwd]); cb(fail ? new Error("exit 1") : null, "ok\n"); };
  assert.equal(await start.runJobs({ execFile: exec(false), uv: "/bin/uv", root: "/jf", args: ["status", "set", "12", "applied"] }), "ok\n");
  assert.deepEqual(calls[0], ["/bin/uv", ["run", "app/jobs.py", "status", "set", "12", "applied"], "/jf"]);
  await assert.rejects(start.runJobs({ execFile: exec(true), uv: "/bin/uv", root: "/jf", args: ["status"] }));
});

// opened w/o the Desktop icon: a VS Code word ("Restricted Mode", "workspace") the user can't act on
test("the lines of a refused click name the icon, never a Desktop icon or a window of Job Finder's own", () => {
  for (const line of [start.UNTRUSTED_LINE, start.OTHER_FOLDER_LINE]) {
    assert.match(line, /icon/);
    assert.doesNotMatch(line, /Desktop|Job Finder window|workspace|extension/i);
  }
});

// jobs.py open "<link>" => a tab in the window (app/jobs.py send_to_window): only its own request
// files, only http(s), never a leftover from a run that already opened the browser
test("open-link request: http(s) link from a fresh request file of this window only", () => {
  const path = require("path");
  assert.equal(start.LINK_DIR, path.join(".data", "open-link"));
  const link = (text, now) => (start.windowRequest(text, now) || {}).url || null;
  const req = (over) => JSON.stringify({ url: "https://boards.greenhouse.io/acme/jobs/123?gh_src=a%20b", t: NOW, ...over });
  assert.deepEqual(start.windowRequest(req(), NOW), { url: "https://boards.greenhouse.io/acme/jobs/123?gh_src=a%20b" });
  assert.equal(link(req({ url: "http://example.com/about" }), NOW + 9000), "http://example.com/about");
  assert.equal(start.windowRequest(req(), NOW + start.LINK_MAX_AGE_MS + 1), null);
  for (const url of ["javascript:alert(1)", "vscode://anthropic.claude-code/open", "file:///etc/passwd", "mailto:a@b.example",
    "not a link", "", 42, null]) {
    assert.equal(start.windowRequest(req({ url }), NOW), null, String(url));
  }
  for (const text of ["{half", "null", "[]", "\"https://example.com\"", JSON.stringify({ url: "https://example.com" }),
    JSON.stringify({ url: "https://example.com", t: "now" }), req({ do: "open" })]) {
    assert.equal(start.windowRequest(text, NOW), null, text);
  }
  const id = "0123456789abcdef0123456789abcdef";
  assert.equal(start.isLinkFile(`${id}-4711.json`, "4711"), true);
  for (const name of [`${id}-471.json`, `${id}-47110.json`, `${id}-.json`, `${id}.json`, `${id}-4711.json.taken`, "0123456789abcdef0123456789abcdef.tmp", "0123456789abcdef0123456789abcdef.json.taken", "x.json",
    "0123456789abcdef0123456789abcdef.done", "../0123456789abcdef0123456789abcdef.json", null]) {
    assert.equal(start.isLinkFile(name, "4711"), false, String(name));
  }
});

// jobs.py open <file> <link>: the files' tabs first, shown by the window itself (the link waits
// for its answer) - absolute paths only, a handful, fresh
test("show-files request: absolute paths from a fresh request only", () => {
  const show = (over) => JSON.stringify({ do: start.SHOW_REQUEST, files: ["/f/My Jobs/1 To apply/12 - Acme/First_Last_Resume.pdf"], t: NOW, ...over });
  assert.equal(start.SHOW_REQUEST, "show-files");
  assert.deepEqual(start.windowRequest(show(), NOW), { files: ["/f/My Jobs/1 To apply/12 - Acme/First_Last_Resume.pdf"] });
  assert.deepEqual(start.windowRequest(show({ files: ["C:\\Users\\a\\jobs\\Today.md", "/f/a.yml"] }), NOW), { files: ["C:\\Users\\a\\jobs\\Today.md", "/f/a.yml"] });
  assert.equal(start.windowRequest(show(), NOW + start.LINK_MAX_AGE_MS + 1), null);
  const many = Array.from({ length: start.SHOW_MAX_FILES + 1 }, (_, i) => `/f/${i}.md`);
  for (const files of [[], many, ["relative/a.md"], ["https://example.com/a"], ["vscode://x/y"], ["/f/a\0.md"], [42], "/f/a.md", null, undefined]) {
    assert.equal(start.windowRequest(show({ files }), NOW), null, JSON.stringify(files));
  }
  // never a link along with it: the link is its own request, sent after the answer
  assert.deepEqual(start.windowRequest(show({ url: "https://example.com" }), NOW), { files: ["/f/My Jobs/1 To apply/12 - Acme/First_Last_Resume.pdf"] });
});

// stranger's folder may carry its own app/jobs.py: program runs only when trusted AND Job Finder's own
test("mayRunProgram: needs a trusted folder, Job Finder's own folder and the window's own folder", () => {
  assert.equal(start.mayRunProgram({ trusted: true, jobFinder: true, own: true }), true);
  assert.equal(start.mayRunProgram({ trusted: false, jobFinder: true, own: true }), false);
  assert.equal(start.mayRunProgram({ trusted: true, jobFinder: false, own: true }), false);
  assert.equal(start.mayRunProgram({ trusted: true, jobFinder: true, own: false }), false);
  assert.equal(start.mayRunProgram({ trusted: true, jobFinder: true }), false);
  assert.equal(start.mayRunProgram({ trusted: undefined, jobFinder: true, own: true }), false);
});

test("refusal line: the untrusted line for the window's own folder, the other-folder line otherwise", () => {
  assert.equal(start.refusalLine({ trusted: true, jobFinder: true, own: true }), null);
  assert.equal(start.refusalLine({ trusted: false, jobFinder: true, own: true }), start.UNTRUSTED_LINE);
  assert.equal(start.refusalLine({ trusted: true, jobFinder: true, own: false }), start.OTHER_FOLDER_LINE);
  assert.equal(start.refusalLine({ trusted: false, jobFinder: true, own: false }), start.OTHER_FOLDER_LINE);
});

test("own folder: the first folder of the window by real path, case-blind on Windows and Mac only", () => {
  const table = { "/link/jobs": "/Users/a/Jobs", "/x/missing": null };
  const real = (p) => (p in table ? table[p] : p);
  const realpath = (p) => {
    const r = real(p);
    if (r === null) throw new Error("ENOENT");
    return r;
  };
  const own = (root, first, platform) => start.isOwnFolder({ root, first, platform, realpath });
  assert.equal(own("/Users/a/Jobs", "/Users/a/Jobs", "darwin"), true);
  assert.equal(own("/Users/a/Jobs/", "/Users/a/Jobs", "darwin"), true);
  assert.equal(own("/link/jobs", "/Users/a/jobs", "darwin"), true);
  assert.equal(own("/Users/a/jobs", "/Users/a/Jobs", "linux"), false);
  assert.equal(own("C:\\Users\\a\\JOBS", "C:\\Users\\a\\jobs", "win32"), true);
  assert.equal(own("/Users/b/Jobs", "/Users/a/Jobs", "darwin"), false);
  assert.equal(own("/x/missing", "/x/missing", "darwin"), false);
  assert.equal(own("/Users/a/Jobs", null, "darwin"), false);
  assert.equal(own(null, "/Users/a/Jobs", "darwin"), false);
});

// VS Code updated the extension w/o the Desktop icon: the folder's program is behind when its digest differs
test("programBehind: a differing digest updates; .git or no carried digest never does", () => {
  assert.equal(start.programBehind({ hasGit: false, carried: "abc", recorded: "abc\n" }), false);
  assert.equal(start.programBehind({ hasGit: false, carried: "abc", recorded: "abd" }), true);
  assert.equal(start.programBehind({ hasGit: false, carried: "abc", recorded: "" }), true);
  assert.equal(start.programBehind({ hasGit: true, carried: "abc", recorded: "abd" }), false);
  assert.equal(start.programBehind({ hasGit: false, carried: "", recorded: "abd" }), false);
});

// The update keeps an edit made on this computer and writes no digest, only `.data/update-skipped` with the
// digest of the program it did not swap in. Only that program stops the window; a newer one runs the update.
test("programBehind: a skipped update stops only the program it skipped", () => {
  const mine = "abc";
  assert.equal(start.programBehind({ hasGit: false, carried: mine, recorded: "abd", skipped: mine }), false);
  assert.equal(start.programBehind({ hasGit: false, carried: mine, recorded: "abd", skipped: "old" }), true);
  assert.equal(start.programBehind({ hasGit: false, carried: mine, recorded: "abd", skipped: "" }), true);
  assert.equal(start.programBehind({ hasGit: false, carried: mine, recorded: "abd" }), true);
  assert.equal(start.UPDATE_SKIPPED, require("path").join(".data", "update-skipped"));
});

test("skippedDigest: the first line `digest: <hex>`; an older file or nothing has none", () => {
  assert.equal(start.skippedDigest(`${start.SKIPPED_DIGEST_PREFIX}abc123\napp/a.py\n`), "abc123");
  assert.equal(start.skippedDigest(`${start.SKIPPED_DIGEST_PREFIX}abc123\r\napp/a.py\r\n`), "abc123");
  assert.equal(start.skippedDigest("app/a.py\napp/b.py\n"), "");
  assert.equal(start.skippedDigest(`app/a.py\n${start.SKIPPED_DIGEST_PREFIX}abc123\n`), "");
  assert.equal(start.skippedDigest(""), "");
  assert.equal(start.skippedDigest(undefined), "");
  const text = `${start.SKIPPED_DIGEST_PREFIX}abc\nx.py\n`;
  assert.equal(start.programBehind({ hasGit: false, carried: "abc", recorded: "z", skipped: start.skippedDigest(text) }), false);
  assert.equal(start.programBehind({ hasGit: false, carried: "abd", recorded: "z", skipped: start.skippedDigest(text) }), true);
});

test("a folder that is no Job Finder folder gets the other-folder line, never the untrusted line", () => {
  assert.equal(start.refusalLine({ trusted: false, jobFinder: false, own: true }), start.OTHER_FOLDER_LINE);
  assert.equal(start.refusalLine({ trusted: true, jobFinder: false, own: true }), start.OTHER_FOLDER_LINE);
  assert.equal(start.refusalLine({ trusted: false, jobFinder: true, own: true }), start.UNTRUSTED_LINE);
});

// the notice is a question, so it never comes in a folder VS Code does not trust, in a Job Finder
// folder, where setup already ran, or twice
test("setup notice: once, supported, trusted, not set up yet", () => {
  const base = { supported: true, trusted: true, ready: false, asked: false };
  assert.equal(start.showSetupNotice(base), true);
  assert.equal(start.showSetupNotice({ ...base, supported: false }), false);
  assert.equal(start.showSetupNotice({ ...base, trusted: false }), false);
  assert.equal(start.showSetupNotice({ ...base, trusted: undefined }), false);
  assert.equal(start.showSetupNotice({ ...base, ready: true }), false);
  assert.equal(start.showSetupNotice({ ...base, asked: true }), false);
});

test("setup command: unsupported and untrusted windows say a line, a ready folder shows its page, else setup", () => {
  const act = (supported, trusted, ready) => start.setupAction({ supported, trusted, ready });
  assert.equal(act(false, true, false), "unsupported");
  assert.equal(act(false, false, true), "unsupported");
  assert.equal(act(true, false, false), "hold");
  assert.equal(act(true, false, true), "hold");
  assert.equal(act(true, true, true), "show");
  assert.equal(act(true, true, false), "setup");
});

test("setup is for Windows and Mac on the user's own computer, never a remote window", () => {
  assert.equal(start.setupSupported({ platform: "win32", remoteName: undefined }), true);
  assert.equal(start.setupSupported({ platform: "darwin", remoteName: undefined }), true);
  assert.equal(start.setupSupported({ platform: "linux", remoteName: undefined }), false);
  assert.equal(start.setupSupported({ platform: "win32", remoteName: "ssh-remote" }), false);
});

test("the questions before setup name the folder path in full", () => {
  const dir = "C:\\Program Files (x86)\\A & B\\jobs";
  assert.ok(start.repairNotice(dir).includes(dir));
  assert.ok(start.setupPicks(dir).placeHolder.includes(dir));
});

test("uv's own folder is put on PATH only when uv is not on it yet and sits in ~/.local/bin", () => {
  const home = "/Users/a";
  const have = (...files) => (f) => files.includes(f);
  const add = (envPath, exists) => start.uvFolderToAdd({ platform: "darwin", home, envPath, exists });
  assert.equal(add("/usr/bin:/bin", have("/Users/a/.local/bin/uv")), "/Users/a/.local/bin");
  assert.equal(add("/usr/bin:/Users/a/.local/bin", have("/Users/a/.local/bin/uv")), null);
  assert.equal(add("/usr/bin:/opt/homebrew/bin", have("/opt/homebrew/bin/uv", "/Users/a/.local/bin/uv")), null);
  assert.equal(add("/usr/bin", have()), null);
  const win = (envPath, exists) => start.uvFolderToAdd({ platform: "win32", home: "C:\\Users\\a", envPath, exists });
  assert.equal(win("C:\\Windows", have("C:\\Users\\a\\.local\\bin\\uv.exe")), "C:\\Users\\a\\.local\\bin");
  assert.equal(win("C:\\Windows;C:\\USERS\\A\\.local\\bin\\", have("C:\\Users\\a\\.local\\bin\\uv.exe")), null);
});

test("setup pick list: three AIs, the terms line on top", () => {
  const picks = start.setupPicks();
  assert.deepStrictEqual(picks.items, [
    { label: "Claude (Pro or Max)", ai: "claude" },
    { label: "ChatGPT (Plus or Pro)", ai: "chatgpt" },
    { label: "GitHub Copilot Pro ($10 a month)", ai: "copilot" },
  ]);
  assert.equal(picks.title, "Free and open source, provided as is, with no warranty. Installing means you accept the terms: https://jobs.enrriquez.com/terms.html");
  const install = require("../install");
  for (const { ai } of picks.items) assert.equal(install.aiWord(ai), ai);
});

test("setup texts are plain words", () => {
  const jargon = /\b(config|yml|json|slug|params|facet|pytest|repo|commit|branch|PR|API|schema|trust|workspace|extension)\b/i;
  for (const line of [start.SETUP_NOTICE, start.READY_HERE_LINE, start.repairNotice("/x"), start.OTHER_FOLDER_LINE, start.SETUP_UNSUPPORTED_LINE, start.SETUP_UNTRUSTED_LINE, start.SETUP_TITLE]) {
    assert.ok(!jargon.test(line), line);
  }
});

test("a skip file of the released program holds back the carried program; a leftover beside a recorded program holds nothing", () => {
  const old = "app/today.js" + String.fromCharCode(10);
  assert.equal(start.heldBack(old, "abc", ""), "abc");
  assert.equal(start.heldBack(old, "abc", "older"), "");
  assert.equal(start.heldBack(start.SKIPPED_DIGEST_PREFIX + "abc" + String.fromCharCode(10) + "app/today.js", "xyz", ""), "abc");
  assert.equal(start.heldBack("", "abc", ""), "");
  assert.equal(start.programBehind({ hasGit: false, carried: "abc", recorded: "", skipped: start.heldBack(old, "abc", "") }), false);
});

test("skippedFiles lists the file names, never the digest line", () => {
  const text = [start.SKIPPED_DIGEST_PREFIX + "abc", "app/today.js", "README.md", ""].join(String.fromCharCode(13, 10));
  assert.deepStrictEqual(start.skippedFiles(text), ["app/today.js", "README.md"]);
  assert.deepStrictEqual(start.skippedFiles(""), []);
});
