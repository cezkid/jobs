// node --test app/vscode/test/*.test.js: the rules of the extension's own update, with no VS Code and no disk
const test = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const selfupdate = require("../selfupdate");

const ID = "cez.job-finder";
const EXTENSIONS = path.join("home", ".vscode", "extensions");
const row = (over = {}) => ({ identifier: { id: ID }, version: "0.51.10", relativeLocation: `${ID}-0.51.10`, metadata: { pinned: false }, ...over });
const listed = (...rows) => JSON.stringify(rows);
const copyOf = (text) => selfupdate.installedCopy(text, { id: ID, extensionsDir: EXTENSIONS });

test("a version is newer by its numbers, not by its text", () => {
  assert.equal(selfupdate.newer("0.51.10", "0.51.9"), true);
  assert.equal(selfupdate.newer("0.52.0", "0.51.99"), true);
  assert.equal(selfupdate.newer("1.0.0", "0.99.99"), true);
  assert.equal(selfupdate.newer("0.51.9", "0.51.10"), false);
  assert.equal(selfupdate.newer("0.51.10", "0.51.10"), false);
  for (const odd of ["", "0.51", "0.51.x", "v0.51.10", "0.51.10-beta", null, undefined]) assert.equal(selfupdate.newer(odd, "0.0.1"), false, String(odd));
  assert.equal(selfupdate.newer("0.0.2", "not a version"), false);
});

test("the list of installed extensions is the file beside the copies", () => {
  assert.equal(selfupdate.manifestPath(path.join(EXTENSIONS, `${ID}-0.51.10`)), path.join(EXTENSIONS, selfupdate.MANIFEST));
});

test("the installed copy is read from the list, with its folder inside the extensions folder", () => {
  assert.deepEqual(copyOf(listed(row({ identifier: { id: "other.one" }, version: "9.9.9" }), row())),
    { version: "0.51.10", folder: path.join(EXTENSIONS, `${ID}-0.51.10`) });
  // VS Code writes the id as the publisher typed it, and a build for one platform names that platform
  assert.equal(copyOf(listed(row({ identifier: { id: "CEZ.Job-Finder" } }))).version, "0.51.10");
  assert.equal(copyOf(listed(row({ relativeLocation: `${ID}-0.51.10-win32-x64` }))).folder, path.join(EXTENSIONS, `${ID}-0.51.10-win32-x64`));
});

test("a list that cannot be trusted names no copy", () => {
  for (const text of ["", "{", "{}", "null", listed(), listed(row({ identifier: { id: "other.one" } })), listed(row({ version: "newest" })),
    listed(row({ relativeLocation: undefined })), listed(row({ relativeLocation: path.join("..", "elsewhere", `${ID}-0.51.10`) })),
    listed(row({ relativeLocation: `C:/elsewhere/${ID}-0.51.10` })), listed(row({ relativeLocation: "some.other-0.51.10" })),
    listed(row({ relativeLocation: `${ID}-0.51.9` })), listed(row({ relativeLocation: `${ID}-0.51.100` })),
    listed(row({ relativeLocation: `${ID}-0.51.10 ` })), listed(row({ relativeLocation: `${ID}-0.51.10x` }))]) {
    assert.equal(copyOf(text), null, text);
  }
});

test("a window follows the list only for the folder that it started", () => {
  const folder = path.join(EXTENSIONS, `${ID}-0.51.10`);
  assert.equal(selfupdate.sameFolder(folder, path.join(EXTENSIONS, ".", `${ID}-0.51.10`), "linux"), true);
  assert.equal(selfupdate.sameFolder(folder, path.join(EXTENSIONS, `${ID}-0.51.9`), "win32"), false);
  // Windows and macOS name one folder in either case, Linux does not
  for (const [platform, same] of [["win32", true], ["darwin", true], ["linux", false]]) {
    assert.equal(selfupdate.sameFolder(folder, folder.toUpperCase(), platform), same, platform);
  }
});

test("only a newer copy that has not failed here is brought in", () => {
  const installed = { version: "0.51.10", folder: "x" };
  assert.equal(selfupdate.swapTarget({ running: "0.51.9", installed, failed: new Set() }), installed);
  assert.equal(selfupdate.swapTarget({ running: "0.51.10", installed, failed: new Set() }), null);
  assert.equal(selfupdate.swapTarget({ running: "0.52.0", installed, failed: new Set() }), null);
  assert.equal(selfupdate.swapTarget({ running: "0.51.9", installed, failed: new Set(["0.51.10"]) }), null);
  assert.equal(selfupdate.swapTarget({ running: "0.51.9", installed: null, failed: new Set() }), null);
});

test("a copy runs in a window only as that version, through the shell, with what the window keeps unchanged", () => {
  const started = { version: "1.0.0", main: selfupdate.SHELL_MAIN, description: "words", contributes: { commands: [{ command: "a" }] }, activationEvents: ["onView:x"] };
  const next = (over = {}) => JSON.stringify({ ...started, version: "1.0.1", ...over });
  assert.equal(selfupdate.fitsWindow(next(), "1.0.1", started), true);
  assert.equal(selfupdate.fitsWindow(next({ description: "other words" }), "1.0.1", started), true);
  assert.equal(selfupdate.fitsWindow(next(), "1.0.2", started), false, "the folder holds another version than the list names");
  assert.equal(selfupdate.fitsWindow(next({ main: "./extension.js" }), "1.0.1", started), false);
  assert.equal(selfupdate.fitsWindow("{", "1.0.1", started), false);
  assert.equal(selfupdate.fitsWindow("", "1.0.1", started), false);
  // VS Code read these when the window started: a copy that changes one needs the restart
  for (const key of selfupdate.WINDOW_KEEPS) {
    assert.equal(selfupdate.fitsWindow(next({ [key]: { changed: true } }), "1.0.1", started), false, key);
  }
});
