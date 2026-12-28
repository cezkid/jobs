// node --test app/vscode/test/*.test.js (pytest runs it too: app/tests/test_vscode_ext.py)
const test = require("node:test");
const assert = require("node:assert");
const start = require("../start");

const HOUR = 60 * 60 * 1000;
const NOW = Date.parse("2026-10-03T12:00:00Z");

// any folder opened in Job Finder's profile would get a Today tab it never asked for
test("only Job Finder's own folder gets a start page", () => {
  assert.equal(start.isJobFinder((rel) => [".data", "My Resume"].includes(rel)), true);
  assert.equal(start.isJobFinder((rel) => rel === ".data"), false);
  assert.equal(start.isJobFinder(() => false), false);
});

// wrong path or name => the loading splash never sees the signal and stays up to its cap
test("ready signal lands in the folder's .data, named as the launcher names it", () => {
  const path = require("path");
  const { file, text } = start.readyFile(path.join("/Users", "Your Name", "jobs"), NOW);
  assert.equal(file, path.join("/Users", "Your Name", "jobs", ".data", "window-ready"));
  assert.equal(text, "2026-10-03T12:00:00.000Z\n");
  assert.equal(start.READY, path.join(".data", "window-ready"));
});

// launcher picked + rebuilt the page => the window shows that one, not a guess
test("launcher's marker names the page", () => {
  assert.equal(start.choosePage({ marker: "Today.md\n", settingsExist: true, todayExists: true }), "Today.md");
  assert.equal(start.choosePage({ marker: "START HERE.md\n", settingsExist: false, todayExists: false }), "START HERE.md");
});

// a marker naming anything else (a path out of the folder) never opens it
test("marker naming another file is ignored", () => {
  for (const marker of ["../secret.md", "My Resume/Resume details.yml", "", "   "]) {
    assert.equal(start.choosePage({ marker, settingsExist: true, todayExists: true }), "Today.md");
  }
});

// opened from the Dock: returning users must not land on "type set me up"
test("no marker: Today once set up, START HERE before", () => {
  assert.equal(start.choosePage({ marker: null, settingsExist: true, todayExists: true }), "Today.md");
  assert.equal(start.choosePage({ marker: null, settingsExist: false, todayExists: true }), "START HERE.md");
  assert.equal(start.choosePage({ marker: null, settingsExist: true, todayExists: false }), "START HERE.md");
});

// launcher + extension both rebuilding => one waits a minute on today.lock, then fails
test("launcher just rebuilt Today => no second rebuild", () => {
  assert.equal(start.needsRefresh({ marker: "Today.md", settingsExist: true, todayMtime: NOW - 5 * HOUR, stampMtime: null, now: NOW }), false);
});

// before setup there is no search to build a Today page from
test("no rebuild before setup", () => {
  assert.equal(start.needsRefresh({ marker: null, settingsExist: false, todayMtime: null, stampMtime: null, now: NOW }), false);
});

// opened from the Dock days later => yesterday's news on the page
test("no marker: stale or missing Today is rebuilt, a fresh one is not", () => {
  const base = { marker: null, settingsExist: true, stampMtime: NOW - 3 * HOUR, now: NOW };
  assert.equal(start.needsRefresh({ ...base, todayMtime: null }), true);
  assert.equal(start.needsRefresh({ ...base, todayMtime: NOW - 2 * HOUR }), true);
  assert.equal(start.needsRefresh({ ...base, todayMtime: NOW - 10 * 60 * 1000 }), false);
  // older than the last launch: that launch's rebuild failed
  assert.equal(start.needsRefresh({ ...base, stampMtime: NOW - 60 * 1000, todayMtime: NOW - 5 * 60 * 1000 }), true);
});

// Dock + Desktop icon start with a short PATH: uv in ~/.local/bin would never be found
test("uv looked for where its installer puts it, then PATH", () => {
  const mac = start.uvCandidates({ platform: "darwin", home: "/Users/you", envPath: "/usr/bin:/usr/local/bin" });
  assert.deepEqual(mac, ["/Users/you/.local/bin/uv", "/opt/homebrew/bin/uv", "/usr/local/bin/uv", "/usr/bin/uv"]);
  const win = start.uvCandidates({ platform: "win32", home: "C:\\Users\\you", userProfile: "C:\\Users\\you", envPath: "C:\\Tools;C:\\Windows" });
  assert.deepEqual(win, ["C:\\Users\\you\\.local\\bin\\uv.exe", "C:\\Tools\\uv.exe", "C:\\Windows\\uv.exe"]);
});

// restored tabs: opening again made a second Today tab beside the one that came back
test("formatted page tab from last time is found, never a second", () => {
  const page = "/home/you/jobs/Today.md";
  const tabs = [
    { kind: "text", fsPath: "/home/you/jobs/Notes.md", label: "Notes.md" },
    { kind: "custom", fsPath: page, viewType: "vscode.markdown.preview.editor", label: "Today.md" },
  ];
  assert.equal(start.pageTabs(tabs, page, "darwin").formatted, tabs[1]);
  const webview = [{ kind: "webview", label: "Preview Today.md" }];
  assert.equal(start.pageTabs(webview, page, "darwin").formatted, webview[0]);
  assert.equal(start.pageTabs([{ kind: "custom", fsPath: "/elsewhere/Today.md", label: "Today.md" }], page, "darwin").formatted, null);
});

// a plain-text Today from an older launch came back as text on every start
test("plain-text tabs of the page are picked out to close", () => {
  const page = "C:\\Users\\you\\jobs\\Today.md";
  const tabs = [
    { kind: "text", fsPath: "c:\\users\\you\\jobs\\Today.md", label: "Today.md" },
    { kind: "text", fsPath: "C:\\Users\\you\\jobs\\Notes.md", label: "Notes.md" },
  ];
  const seen = start.pageTabs(tabs, page, "win32");
  assert.deepEqual(seen.text, [tabs[0]]);
  assert.equal(seen.formatted, null);
});

// first Today button waited seconds for Claude to start (owner 2026-10-03) => started w/ the page
test("warm-up: the user's chat extension, nothing for Copilot or an unknown AI", () => {
  assert.equal(start.warmUpPlan("claude").id, "anthropic.claude-code");
  assert.equal(start.warmUpPlan("chatgpt").id, "openai.chatgpt");
  for (const ai of ["copilot", null, "nova"]) assert.equal(start.warmUpPlan(ai), null);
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
test("untrusted window line: plain words, says the Desktop icon, one button", () => {
  for (const word of ["restricted", "workspace", "trust", "extension", "vs code"]) {
    assert.ok(!start.UNTRUSTED_LINE.toLowerCase().includes(word), word);
    assert.ok(!start.UNTRUSTED_BUTTON.toLowerCase().includes(word), word);
  }
  assert.match(start.UNTRUSTED_LINE, /Desktop icon/);
  assert.strictEqual(start.UNTRUSTED_COMMAND, "workbench.trust.manage");
});

// jobs.py open "<link>" => a tab in the window (app/jobs.py send_to_window): only its own request
// files, only http(s), never a leftover from a run that already opened the browser
test("open-link request: http(s) link from a fresh request file only", () => {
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
  assert.equal(start.isLinkFile("0123456789abcdef0123456789abcdef.json"), true);
  for (const name of ["0123456789abcdef0123456789abcdef.tmp", "0123456789abcdef0123456789abcdef.json.taken", "x.json",
    "0123456789abcdef0123456789abcdef.done", "../0123456789abcdef0123456789abcdef.json", null]) {
    assert.equal(start.isLinkFile(name), false, String(name));
  }
});

// two windows show Today side by side: a file or link asked for in one chat never lands in the other window
test("a request goes only to the window of the chat that asked", () => {
  const id = "0123456789abcdef0123456789abcdef";
  const side = { window: "4711", jobFinderWindow: false };
  assert.equal(start.isLinkFile(`${id}-4711.json`, side), true);
  for (const name of [`${id}-471.json`, `${id}-47110.json`, `${id}-.json`, `${id}.json`, `${id}-4711.json.taken`]) {
    assert.equal(start.isLinkFile(name, side), false, name);
  }
  assert.equal(start.isLinkFile(`${id}.json`, { window: "4711" }), true);
  assert.equal(start.isLinkFile(`${id}-12.json`, { window: "4711" }), false);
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

// jobs.py clear-signins (before removing the app): same folder, fresh requests only, answered in
// <id>.done written whole (jobs.py reads it the moment the name appears)
test("clear-signins request: fresh only, answered beside it", () => {
  const clear = (over) => JSON.stringify({ do: start.CLEAR_REQUEST, t: NOW, ...over });
  assert.equal(start.CLEAR_REQUEST, "clear-signins");
  assert.deepEqual(start.windowRequest(clear(), NOW), { clear: true });
  assert.deepEqual(start.windowRequest(clear({ url: "https://example.com" }), NOW), { clear: true });
  assert.equal(start.windowRequest(clear(), NOW + start.LINK_MAX_AGE_MS + 1), null);
  assert.equal(start.windowRequest(clear({ t: "now" }), NOW), null);
  const file = "/f/.data/open-link/0123456789abcdef0123456789abcdef.json";
  assert.deepEqual(start.answerFor(file, { ok: true }), {
    temp: "/f/.data/open-link/0123456789abcdef0123456789abcdef.done.tmp",
    done: "/f/.data/open-link/0123456789abcdef0123456789abcdef.done",
    text: "{\"ok\":true}",
  });
});

// in-window fill trial (app/apply/window.py): attach only to jobs.py's own loopback holding page -
// a request naming any site's tab is dropped; detach only by a session id's shape
test("in_window attach-form: only jobs.py's holding page, detach-form: only a session id", () => {
  const ask = (over) => JSON.stringify({ t: NOW, ...over });
  const page = "http://127.0.0.1:52817/jf-0123456789abcdef0123456789abcdef";
  assert.equal(start.ATTACH_REQUEST, "attach-form");
  assert.equal(start.DETACH_REQUEST, "detach-form");
  assert.deepEqual(start.windowRequest(ask({ do: "attach-form", url: page }), NOW), { attach: page });
  for (const url of ["https://job-boards.greenhouse.io/acme/jobs/123", "http://localhost:52817/jf-0123456789abcdef0123456789abcdef",
    "http://127.0.0.1:52817/jf-0123456789abcdef0123456789abcdef/x", "http://127.0.0.1:52817/jf-0123", `${page}?a=1`,
    "http://127.0.0.1.evil.com:52817/jf-0123456789abcdef0123456789abcdef", undefined, 5]) {
    assert.equal(start.windowRequest(ask({ do: "attach-form", url }), NOW), null, String(url));
  }
  assert.equal(start.windowRequest(ask({ do: "attach-form", url: page, t: NOW - start.LINK_MAX_AGE_MS - 1 }), NOW), null);
  assert.deepEqual(start.windowRequest(ask({ do: "detach-form", session: "a1b2-c3_d4" }), NOW), { detach: "a1b2-c3_d4" });
  for (const session of ["", "a b", "../x", "x".repeat(65), undefined, 7]) {
    assert.equal(start.windowRequest(ask({ do: "detach-form", session }), NOW), null, String(session));
  }
});

// update installed a newer copy while the window ran => one quiet line; same or older => none
test("restart line only when a newer copy is installed than the one running", () => {
  assert.equal(start.restartLine({ own: "0.25.0", installed: "0.25.1\n" }), start.RESTART_LINE);
  assert.equal(start.restartLine({ own: "0.24.0", installed: "0.25.0" }), start.RESTART_LINE);
  assert.equal(start.restartLine({ own: "0.9.0", installed: "0.10.0" }), start.RESTART_LINE);
  assert.equal(start.restartLine({ own: "0.25.0", installed: "0.25.0\n" }), null);
  assert.equal(start.restartLine({ own: "0.25.1", installed: "0.25.0" }), null);
  assert.equal(start.restartLine({ own: "0.25.0", installed: "" }), null);
  assert.equal(start.restartLine({ own: null, installed: "0.25.0" }), null);
  assert.match(start.RESTART_LINE, /close its window/);
  assert.deepEqual(start.versionParts("1.2.3"), [1, 2, 3]);
  assert.equal(start.versionParts("1.x"), null);
});

// jobs.py reads it (app/launch.py window_behind): version + extension host pid, in the folder's .data
test("running record names this window's version + extension host", () => {
  const path = require("path");
  const { file, text } = start.runningRecord(path.join("/Users", "Your Name", "jobs"), { version: "0.25.0", pid: 4242, now: NOW });
  assert.equal(file, path.join("/Users", "Your Name", "jobs", ".data", "window-running.json"));
  assert.deepEqual(JSON.parse(text), { version: "0.25.0", pid: 4242, at: "2026-10-03T12:00:00.000Z" });
  assert.equal(start.INSTALLED, path.join(".data", "window-installed"));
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
test("setup notice: once, supported, trusted, outside a Job Finder folder, no startable program yet", () => {
  const base = { supported: true, trusted: true, inFolder: false, defaultStartable: false, asked: false };
  assert.equal(start.showSetupNotice(base), true);
  assert.equal(start.showSetupNotice({ ...base, supported: false }), false);
  assert.equal(start.showSetupNotice({ ...base, trusted: false }), false);
  assert.equal(start.showSetupNotice({ ...base, trusted: undefined }), false);
  assert.equal(start.showSetupNotice({ ...base, inFolder: true }), false);
  assert.equal(start.showSetupNotice({ ...base, defaultStartable: true }), false);
  assert.equal(start.showSetupNotice({ ...base, asked: true }), false);
});

test("setup command: unsupported and untrusted windows say a line, a startable folder opens, else setup", () => {
  const act = (supported, trusted, defaultStartable) => start.setupAction({ supported, trusted, defaultStartable });
  assert.equal(act(false, true, false), "unsupported");
  assert.equal(act(false, false, true), "unsupported");
  assert.equal(act(true, false, false), "hold");
  assert.equal(act(true, false, true), "hold");
  assert.equal(act(true, true, true), "open");
  assert.equal(act(true, true, false), "setup");
});

test("setup is for Windows and Mac on the user's own computer, never a remote window", () => {
  assert.equal(start.setupSupported({ platform: "win32", remoteName: undefined }), true);
  assert.equal(start.setupSupported({ platform: "darwin", remoteName: undefined }), true);
  assert.equal(start.setupSupported({ platform: "linux", remoteName: undefined }), false);
  assert.equal(start.setupSupported({ platform: "win32", remoteName: "ssh-remote" }), false);
});

test("the questions before open and before setup name the folder path in full", () => {
  const dir = "C:\\Program Files (x86)\\A & B\\jobs";
  assert.ok(start.openNotice(dir).includes(dir));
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

test("setup pick list: three AIs, the terms line on top, a sign-in line for each", () => {
  const picks = start.setupPicks();
  assert.deepStrictEqual(picks.items, [
    { label: "Claude (Pro or Max)", ai: "claude" },
    { label: "ChatGPT (Plus or Pro)", ai: "chatgpt" },
    { label: "GitHub Copilot Pro ($10 a month)", ai: "copilot" },
  ]);
  assert.equal(picks.title, "Free and open source, provided as is, with no warranty. Installing means you accept the terms: https://jobs.enrriquez.com/terms.html");
  const install = require("../install");
  for (const { ai } of picks.items) {
    assert.equal(install.aiWord(ai), ai);
    assert.ok(start.signInLine(ai).startsWith("In the chat on the right, click Sign in"));
  }
  assert.equal(start.signInLine("other"), null);
});

test("setup texts are plain words", () => {
  const jargon = /\b(config|yml|json|slug|params|facet|pytest|repo|commit|branch|PR|API|schema|trust|workspace|extension)\b/i;
  for (const line of [start.SETUP_NOTICE, start.openNotice("/x"), start.repairNotice("/x"), start.OTHER_FOLDER_LINE, start.SETUP_UNSUPPORTED_LINE, start.SETUP_UNTRUSTED_LINE, start.SETUP_TITLE, start.OPEN_TITLE, ...start.SETUP_AIS.map((a) => a.signIn)]) {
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

// the side view's line says "has the words" only once a window took the request
test("say request: gone when a window takes it, not gone when none does in the wait", async () => {
  const LIMIT = 300;
  const EVERY = 100;
  const waits = [];
  const wait = async (ms) => { waits.push(ms); };
  let looks = 0;
  const takenAtThirdLook = () => ++looks < 3;
  assert.equal(await start.gone("f", { exists: takenAtThirdLook, limit: LIMIT, every: EVERY, wait }), true);
  assert.deepEqual(waits, [EVERY, EVERY]);
  waits.length = 0;
  assert.equal(await start.gone("f", { exists: () => true, limit: LIMIT, every: EVERY, wait }), false);
  assert.deepEqual(waits, [EVERY, EVERY, EVERY], "the wait ran past its limit");
  assert.equal(await start.gone("f", { exists: () => false, limit: LIMIT, every: EVERY, wait }), true);
  assert.ok(start.SAY_TAKE_WAIT_MS < start.SAY_MAX_AGE_MS, "the side view waits longer than a request lives");
});

// a request that outlived its window, or one that is not short plain words, must type nothing into a chat
test("say request: the words of a fresh request only", () => {
  const path = require("path");
  const NOW = 1700000000000;
  const PID = 4242;
  const { file, temp, text } = start.sayRequestFile("root", "apply to job 12", NOW, PID);
  assert.deepEqual([file, temp], [path.join("root", start.SAY_REQUEST), `${file}.${PID}.tmp`]);
  assert.deepEqual(start.sayRequestPaths("root"), { file, taken: `${file}.taken` });
  assert.equal(start.sayRequest(text, NOW), "apply to job 12");
  assert.equal(start.sayRequest(text, NOW + start.SAY_MAX_AGE_MS), "apply to job 12");
  assert.equal(start.sayRequest(text, NOW + start.SAY_MAX_AGE_MS + 1), null);
  assert.ok(start.SAY_MAX_AGE_MS > start.LINK_MAX_AGE_MS, "a cold start of the window takes longer than a link request lives");
  const bad = [
    "", "not json", "null", JSON.stringify({ words: "apply to job 12" }), JSON.stringify({ t: NOW }),
    JSON.stringify({ t: NOW, words: "" }), JSON.stringify({ t: NOW, words: 12 }), JSON.stringify({ t: String(NOW), words: "x" }),
    JSON.stringify({ t: NOW, words: "x".repeat(start.SAY_MAX_CHARS + 1) }),
  ];
  for (const text of bad) assert.equal(start.sayRequest(text, NOW), null, text.slice(0, 40));
  assert.equal(start.sayRequest(JSON.stringify({ t: NOW, words: "x".repeat(start.SAY_MAX_CHARS) }), NOW).length, start.SAY_MAX_CHARS);
});
