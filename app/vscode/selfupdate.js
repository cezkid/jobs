// The extension's own update, as rules with no VS Code call: which copy this profile holds, whether VS
// Code's update settings let a newer one install now, and what the Marketplace says is newest.
const path = require("path");

const HOUR_MS = 60 * 60 * 1000;
const CHECK_EVERY_MS = HOUR_MS;
const FIRST_CHECK_AFTER_MS = 30 * 1000;
const REQUEST_LIMIT_MS = 20 * 1000;
const LAST_CHECK_KEY = "selfUpdate.lastCheck";
const SETTINGS = "extensions";
const AUTO_UPDATE = "autoUpdate";
const AUTO_UPDATE_DELAY = "autoUpdateDelay";
// the values with which VS Code itself updates nothing on its own (its getAutoUpdateValue, read 1.151)
const AUTO_UPDATE_OFF = ["off", false, "onlySelectedExtensions"];
const INSTALL_COMMAND = "workbench.extensions.installExtension";
const MANIFEST = "extensions.json";
const PROFILES = "profiles";
const PACKAGE = "package.json";
const SHELL_MAIN = "./shell.js";
const GALLERY_URL = "https://marketplace.visualstudio.com/_apis/public/gallery/extensionquery";
const GALLERY_ACCEPT = "application/json;api-version=3.0-preview.1";
const BY_NAME = 7;
const NEWEST_VERSION_ONLY = 0x1 | 0x200;

function versionParts(version) {
  const found = /^(\d+)\.(\d+)\.(\d+)$/.exec(String(version || "").trim());
  return found ? found.slice(1).map(Number) : null;
}

function newer(version, than) {
  const a = versionParts(version);
  const b = versionParts(than);
  if (!a || !b) return false;
  const at = a.findIndex((part, i) => part !== b[i]);
  return at !== -1 && a[at] > b[at];
}

// VS Code keeps one list of installed extensions per profile: beside the extensions for the default
// profile, in the profile's own folder for each other one. globalStorage sits in that same folder.
function manifestPath({ copyFolder, globalStoragePath }) {
  const profile = path.dirname(path.dirname(globalStoragePath));
  const named = path.basename(path.dirname(profile)) === PROFILES;
  return path.join(named ? profile : path.dirname(copyFolder), MANIFEST);
}

// the copy that this profile's list names: { version, folder, pinned }, null when the list cannot be read.
// The folder is one name inside the extensions folder, never a path from the list.
function installedCopy(manifestText, { id, extensionsDir }) {
  let rows;
  try {
    rows = JSON.parse(manifestText);
  } catch {
    return null;
  }
  if (!Array.isArray(rows)) return null;
  const own = String(id).toLowerCase();
  const row = rows.find((r) => r && r.identifier && String(r.identifier.id).toLowerCase() === own);
  if (!row || !versionParts(row.version)) return null;
  const name = row.relativeLocation;
  if (typeof name !== "string" || path.basename(name) !== name || !name.toLowerCase().startsWith(`${own}-${row.version}`)) return null;
  return { version: row.version, folder: path.join(extensionsDir, name), pinned: !!(row.metadata && row.metadata.pinned) };
}

function swapTarget({ running, installed, failed }) {
  return installed && newer(installed.version, running) && !failed.has(installed.version) ? installed : null;
}

// a copy this shell can run: its own package file names that version and starts through the shell
function isShellCopy(packageText, version) {
  try {
    const pkg = JSON.parse(packageText);
    return pkg.version === version && pkg.main === SHELL_MAIN;
  } catch {
    return false;
  }
}

function checkDue({ last, now }) {
  return !(Number.isFinite(last) && last <= now && now - last < CHECK_EVERY_MS);
}

function updatesAllowed({ autoUpdate, pinned }) {
  return !pinned && !AUTO_UPDATE_OFF.includes(autoUpdate);
}

// VS Code holds an update back for `extensions.autoUpdateDelay` hours after its release. A VS Code
// with no such setting holds nothing back.
function installNow({ newest, installed, delayHours, now }) {
  if (!newest || !newer(newest.version, installed)) return false;
  const delay = Number.isFinite(delayHours) && delayHours > 0 ? delayHours * HOUR_MS : 0;
  return Number.isFinite(newest.lastUpdated) && now - newest.lastUpdated >= delay;
}

function galleryBody(id) {
  return JSON.stringify({ filters: [{ criteria: [{ filterType: BY_NAME, value: id }] }], flags: NEWEST_VERSION_ONLY });
}

// { version, lastUpdated in ms } of the one extension asked for, null for any other answer
function newestOf(answerText, id) {
  try {
    const found = JSON.parse(answerText).results[0].extensions[0];
    const name = `${found.publisher.publisherName}.${found.extensionName}`;
    const version = found.versions[0].version;
    const lastUpdated = Date.parse(found.lastUpdated);
    return name.toLowerCase() === String(id).toLowerCase() && versionParts(version) && Number.isFinite(lastUpdated) ? { version, lastUpdated } : null;
  } catch {
    return null;
  }
}

// request = https.request. Sends the extension's name and nothing else; null when the answer is no record
function fetchNewest(request, id) {
  return new Promise((resolve) => {
    const body = galleryBody(id);
    const asked = request(GALLERY_URL, { method: "POST", timeout: REQUEST_LIMIT_MS,
      headers: { Accept: GALLERY_ACCEPT, "Content-Type": "application/json", "Content-Length": Buffer.byteLength(body) } }, (answer) => {
      const parts = [];
      answer.on("data", (part) => parts.push(part));
      answer.on("error", () => resolve(null));
      answer.on("end", () => resolve(answer.statusCode === 200 ? newestOf(Buffer.concat(parts).toString("utf8"), id) : null));
    });
    asked.on("timeout", () => asked.destroy());
    asked.on("error", () => resolve(null));
    asked.end(body);
  });
}

module.exports = {
  CHECK_EVERY_MS, FIRST_CHECK_AFTER_MS, LAST_CHECK_KEY, SETTINGS, AUTO_UPDATE, AUTO_UPDATE_DELAY, INSTALL_COMMAND, PACKAGE, SHELL_MAIN,
  GALLERY_URL, versionParts, newer, manifestPath, installedCopy, swapTarget, isShellCopy, checkDue, updatesAllowed, installNow,
  galleryBody, newestOf, fetchNewest,
};
