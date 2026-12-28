const path = require("path");

const MANIFEST = "extensions.json";
const PACKAGE = "package.json";
const SHELL_MAIN = "./shell.js";
// what VS Code reads from a copy's package file when a window starts, and keeps until the window restarts its extensions
const WINDOW_KEEPS = ["contributes", "activationEvents", "capabilities", "engines", "extensionKind", "extensionDependencies", "enabledApiProposals"];

function versionParts(version) {
  const found = /^(\d+)\.(\d+)\.(\d+)$/.exec(String(version || ""));
  return found ? found.slice(1).map(Number) : null;
}

function newer(version, than) {
  const a = versionParts(version);
  const b = versionParts(than);
  if (!a || !b) return false;
  const at = a.findIndex((part, i) => part !== b[i]);
  return at !== -1 && a[at] > b[at];
}

// VS Code's list of the extensions in its extensions folder. It is the default profile's: VS Code gives
// an extension no path of a named profile (app/docs/app-window.md #Own update).
function manifestPath(copyFolder) {
  return path.join(path.dirname(copyFolder), MANIFEST);
}

// the copy that the list names: { version, folder }, null when the list cannot be read.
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
  const plain = `${own}-${row.version}`;
  if (typeof name !== "string" || path.basename(name) !== name) return null;
  // a build for one platform carries that platform after the version
  if (name.toLowerCase() !== plain && !name.toLowerCase().startsWith(`${plain}-`)) return null;
  return { version: row.version, folder: path.join(extensionsDir, name) };
}

function sameFolder(a, b, platform) {
  const flat = (folder) => (platform === "linux" ? path.resolve(folder) : path.resolve(folder).toLowerCase());
  return flat(a) === flat(b);
}

function swapTarget({ running, installed, failed }) {
  return installed && newer(installed.version, running) && !failed.has(installed.version) ? installed : null;
}

// A copy that this window can run in place of the one it started: that version, started through the
// shell, and with nothing changed in the parts of the package file that the window keeps.
function fitsWindow(packageText, version, started) {
  try {
    const pkg = JSON.parse(packageText);
    const kept = (from) => JSON.stringify(WINDOW_KEEPS.map((key) => from[key]));
    return pkg.version === version && pkg.main === SHELL_MAIN && kept(pkg) === kept(started);
  } catch {
    return false;
  }
}

module.exports = { MANIFEST, PACKAGE, SHELL_MAIN, WINDOW_KEEPS, versionParts, newer, manifestPath, installedCopy, sameFolder, swapTarget, fitsWindow };
