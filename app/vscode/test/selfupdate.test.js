// node --test app/vscode/test/*.test.js: the rules of the extension's own update
const test = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const { EventEmitter } = require("node:events");
const selfupdate = require("../selfupdate");

const ID = "cez.job-finder";
const HOUR_MS = 60 * 60 * 1000;
const EXTENSIONS = path.join("home", ".vscode", "extensions");
const row = (over = {}) => ({ identifier: { id: ID }, version: "0.51.10", relativeLocation: `${ID}-0.51.10`, metadata: { pinned: false }, ...over });
const listed = (...rows) => JSON.stringify(rows);

test("a version is newer by its numbers, not by its text", () => {
  assert.equal(selfupdate.newer("0.51.10", "0.51.9"), true);
  assert.equal(selfupdate.newer("0.52.0", "0.51.99"), true);
  assert.equal(selfupdate.newer("0.51.9", "0.51.10"), false);
  assert.equal(selfupdate.newer("0.51.10", "0.51.10"), false);
  assert.equal(selfupdate.newer("0.51.10-beta", "0.51.9"), false);
  assert.equal(selfupdate.newer("0.51.10", undefined), false);
});

test("the list of installed extensions is the profile's own", () => {
  const copyFolder = path.join(EXTENSIONS, `${ID}-0.51.10`);
  const user = path.join("appdata", "Code", "User");
  assert.equal(selfupdate.manifestPath({ copyFolder, globalStoragePath: path.join(user, "globalStorage", ID) }),
    path.join(EXTENSIONS, "extensions.json"));
  assert.equal(selfupdate.manifestPath({ copyFolder, globalStoragePath: path.join(user, "profiles", "abc123", "globalStorage", ID) }),
    path.join(user, "profiles", "abc123", "extensions.json"));
});

test("the installed copy is read from the list, with its folder inside the extensions folder", () => {
  const at = { id: ID, extensionsDir: EXTENSIONS };
  assert.deepEqual(selfupdate.installedCopy(listed({ identifier: { id: "other.one" }, version: "9.9.9", relativeLocation: "other.one-9.9.9" }, row()), at),
    { version: "0.51.10", folder: path.join(EXTENSIONS, `${ID}-0.51.10`), pinned: false });
  assert.equal(selfupdate.installedCopy(listed(row({ identifier: { id: "CEZ.Job-Finder" }, metadata: { pinned: true } })), at).pinned, true);
  assert.equal(selfupdate.installedCopy(listed(row({ metadata: undefined })), at).pinned, false);
});

test("a list that cannot be trusted names no copy", () => {
  const at = { id: ID, extensionsDir: EXTENSIONS };
  for (const text of ["", "not json", "{}", listed({ identifier: { id: "other.one" }, version: "1.0.0", relativeLocation: "other.one-1.0.0" }),
    listed(row({ version: "newest" })), listed(row({ relativeLocation: undefined })),
    listed(row({ relativeLocation: `../${ID}-0.51.10` })), listed(row({ relativeLocation: path.join("deep", `${ID}-0.51.10`) })),
    listed(row({ relativeLocation: "other.one-0.51.10" })), listed(row({ relativeLocation: `${ID}-0.51.9` }))]) {
    assert.equal(selfupdate.installedCopy(text, at), null, text);
  }
});

test("only a newer copy that has not failed here is brought in", () => {
  const installed = { version: "0.51.10", folder: "f", pinned: false };
  assert.equal(selfupdate.swapTarget({ running: "0.51.9", installed, failed: new Set() }), installed);
  assert.equal(selfupdate.swapTarget({ running: "0.51.10", installed, failed: new Set() }), null);
  assert.equal(selfupdate.swapTarget({ running: "0.51.11", installed, failed: new Set() }), null);
  assert.equal(selfupdate.swapTarget({ running: "0.51.9", installed, failed: new Set(["0.51.10"]) }), null);
  assert.equal(selfupdate.swapTarget({ running: "0.51.9", installed: null, failed: new Set() }), null);
});

test("a copy is run only when its package file names the version and the shell", () => {
  assert.equal(selfupdate.isShellCopy(JSON.stringify({ version: "0.51.10", main: selfupdate.SHELL_MAIN }), "0.51.10"), true);
  assert.equal(selfupdate.isShellCopy(JSON.stringify({ version: "0.51.10", main: "./extension.js" }), "0.51.10"), false);
  assert.equal(selfupdate.isShellCopy(JSON.stringify({ version: "0.51.9", main: selfupdate.SHELL_MAIN }), "0.51.10"), false);
  assert.equal(selfupdate.isShellCopy("", "0.51.10"), false);
});

test("the Marketplace is asked at most once in each check period", () => {
  const now = Date.parse("2026-12-28T12:00:00Z");
  assert.equal(selfupdate.checkDue({ last: undefined, now }), true);
  assert.equal(selfupdate.checkDue({ last: now - selfupdate.CHECK_EVERY_MS, now }), true);
  assert.equal(selfupdate.checkDue({ last: now - selfupdate.CHECK_EVERY_MS + 1, now }), false);
  // a clock set back must not stop the checks
  assert.equal(selfupdate.checkDue({ last: now + HOUR_MS, now }), true);
});

test("VS Code's own switch for automatic updates and a pinned version stop the update", () => {
  for (const autoUpdate of [true, "on", "onlyEnabledExtensions", undefined]) assert.equal(selfupdate.updatesAllowed({ autoUpdate, pinned: false }), true, String(autoUpdate));
  for (const autoUpdate of [false, "off", "onlySelectedExtensions"]) assert.equal(selfupdate.updatesAllowed({ autoUpdate, pinned: false }), false, String(autoUpdate));
  assert.equal(selfupdate.updatesAllowed({ autoUpdate: true, pinned: true }), false);
});

test("a newer version installs only after VS Code's release delay", () => {
  const now = Date.parse("2026-12-28T12:00:00Z");
  const newest = { version: "0.51.11", lastUpdated: now - 12 * HOUR_MS };
  assert.equal(selfupdate.installNow({ newest, installed: "0.51.10", delayHours: 12, now }), true);
  assert.equal(selfupdate.installNow({ newest: { ...newest, lastUpdated: now - 12 * HOUR_MS + 1 }, installed: "0.51.10", delayHours: 12, now }), false);
  assert.equal(selfupdate.installNow({ newest: { ...newest, lastUpdated: now }, installed: "0.51.10", delayHours: 0, now }), true);
  // a VS Code with no delay setting holds nothing back
  assert.equal(selfupdate.installNow({ newest: { ...newest, lastUpdated: now }, installed: "0.51.10", delayHours: undefined, now }), true);
  assert.equal(selfupdate.installNow({ newest, installed: "0.51.11", delayHours: 0, now }), false);
  assert.equal(selfupdate.installNow({ newest: null, installed: "0.51.10", delayHours: 0, now }), false);
  assert.equal(selfupdate.installNow({ newest: { version: "0.51.11", lastUpdated: NaN }, installed: "0.51.10", delayHours: 0, now }), false);
});

const answerFor = (over = {}) => JSON.stringify({ results: [{ extensions: [{ publisher: { publisherName: "cez" }, extensionName: "job-finder",
  lastUpdated: "2026-12-28T01:37:49.303Z", versions: [{ version: "0.51.10" }], ...over }] }] });

test("the Marketplace answer counts only when it is this extension's record", () => {
  assert.deepEqual(selfupdate.newestOf(answerFor(), ID), { version: "0.51.10", lastUpdated: Date.parse("2026-12-28T01:37:49.303Z") });
  assert.equal(selfupdate.newestOf(answerFor({ extensionName: "other" }), ID), null);
  assert.equal(selfupdate.newestOf(answerFor({ versions: [] }), ID), null);
  assert.equal(selfupdate.newestOf(answerFor({ lastUpdated: "soon" }), ID), null);
  assert.equal(selfupdate.newestOf(JSON.stringify({ results: [{ extensions: [] }] }), ID), null);
  assert.equal(selfupdate.newestOf("<html>", ID), null);
});

function fakeRequest({ status = 200, text = answerFor(), fail = null } = {}) {
  const seen = {};
  const request = (url, options, onAnswer) => {
    Object.assign(seen, { url, options });
    const asked = new EventEmitter();
    asked.destroy = () => asked.emit("error", new Error("destroyed"));
    asked.end = (body) => {
      seen.body = body;
      if (fail) return asked.emit(fail);
      const answer = new EventEmitter();
      answer.statusCode = status;
      onAnswer(answer);
      answer.emit("data", Buffer.from(text));
      answer.emit("end");
    };
    return asked;
  };
  return { request, seen };
}

test("the request to the Marketplace carries the extension's name and nothing about the user", async () => {
  const { request, seen } = fakeRequest();
  assert.deepEqual(await selfupdate.fetchNewest(request, ID), { version: "0.51.10", lastUpdated: Date.parse("2026-12-28T01:37:49.303Z") });
  assert.equal(seen.url, selfupdate.GALLERY_URL);
  assert.equal(seen.options.method, "POST");
  assert.deepEqual(Object.keys(seen.options.headers).sort(), ["Accept", "Content-Length", "Content-Type"]);
  assert.deepEqual(JSON.parse(seen.body), { filters: [{ criteria: [{ filterType: 7, value: ID }] }], flags: 513 });
  assert.ok(seen.options.timeout > 0 && seen.options.timeout <= 300 * 1000);
});

test("a Marketplace that fails, refuses or stalls gives no version", async () => {
  assert.equal(await selfupdate.fetchNewest(fakeRequest({ status: 503 }).request, ID), null);
  assert.equal(await selfupdate.fetchNewest(fakeRequest({ fail: "error" }).request, ID), null);
  assert.equal(await selfupdate.fetchNewest(fakeRequest({ fail: "timeout" }).request, ID), null);
});
