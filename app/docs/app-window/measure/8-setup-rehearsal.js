// Runs the setup steps of the installed extension copy with real child processes, against
// scratch folders only. Usage: node rehearse.js <extension dir> <jobs dir> <vscode scratch dir> <home> <code bin dir>
const childProcess = require("child_process");
const fs = require("fs");
const https = require("https");
const path = require("path");

const [extensionDir, jobsDir, vscodeDir, home, codeBin] = process.argv.slice(2);
const install = require(path.join(extensionDir, "install.js"));
const STEP_LIMIT_MS = 280000;
const DOWNLOAD_LIMIT_MS = 120000;

const env = { ...process.env, JOBS_DIR: jobsDir, JOBS_VSCODE_DIR: vscodeDir };
const started = Date.now();
const seconds = () => ((Date.now() - started) / 1000).toFixed(1);

function exec(command, args, { cwd, env: childEnv, timeout, windowsVerbatimArguments }) {
  return new Promise((resolve) => {
    const limit = Math.min(timeout || STEP_LIMIT_MS, STEP_LIMIT_MS);
    const at = Date.now();
    childProcess.execFile(command, args, { cwd, env: childEnv, timeout: limit, windowsHide: true, windowsVerbatimArguments, maxBuffer: 64 * 1024 * 1024 },
      (err, stdout, stderr) => {
        const code = err ? (typeof err.code === "number" ? err.code : 1) : 0;
        const tail = String(stderr || stdout || "").trim().split(/\r?\n/).slice(-2).join(" | ").slice(0, 300);
        console.log(`    ${((Date.now() - at) / 1000).toFixed(1)}s exit ${code}: ${path.basename(command)} ${args.join(" ").slice(0, 150)}${code ? "  << " + tail : ""}`);
        resolve({ code, stdout: String(stdout || "") });
      });
  });
}

// the extension asks VS Code itself; outside a window the `code` command does it
async function addExtension(id) {
  const code = path.join(codeBin, process.platform === "win32" ? "code.cmd" : "code");
  const scratch = vscodeDir ? ["--user-data-dir", path.join(vscodeDir, "data"), "--extensions-dir", path.join(vscodeDir, "ext"),
    "--shared-data-dir", path.join(vscodeDir, "shared")] : [];
  const plan = install.spawnPlan(process.platform, env, code, [...scratch, "--install-extension", id, "--force"]);
  const result = await exec(plan.command, plan.args, { env, ...plan.options });
  if (result.code !== 0) throw new Error(`${id} is not here`);
}

install.setUp({
  ai: "claude", env, home, fs, codeBin, exec, addExtension,
  programDir: path.join(extensionDir, "program"),
  download: (url, { timeout }) => install.fetchBytes(https.get, url, { timeout: Math.min(timeout || DOWNLOAD_LIMIT_MS, DOWNLOAD_LIMIT_MS) }),
  say: (line) => console.log(`${seconds()}s  ${line}`),
}).then((result) => {
  console.log(`${seconds()}s  result: ${JSON.stringify(result)}`);
  process.exit(result.ok ? 0 : 1);
});
