// One cold start through the start script of the scratch folder. Prints the seconds until the
// script returns and until the window writes its ready file.
// Usage: node cold.js <jobs dir> <vscode scratch dir> <shim bin dir> [offline]
const childProcess = require("child_process");
const fs = require("fs");
const path = require("path");

const [jobsDir, vscodeDir, shimBin, mode] = process.argv.slice(2);
const READY_LIMIT_MS = 120000;
const POLL_MS = 200;
const ready = path.join(jobsDir, ".data", "window-ready");
const offline = mode === "offline";

const env = { ...process.env, JOBS_DIR: jobsDir, JOBS_VSCODE_DIR: vscodeDir, PATH: shimBin + path.delimiter + process.env.PATH };
delete env.PYTHONUTF8;
delete env.VIRTUAL_ENV;
if (offline) {
  // A dead proxy stands in for no network: VS Code and uv both read these variables.
  Object.assign(env, { REHEARSAL_OFFLINE: "1", HTTPS_PROXY: "http://127.0.0.1:9", HTTP_PROXY: "http://127.0.0.1:9", UV_OFFLINE: "1" });
}
const mtime = () => { try { return fs.statSync(ready).mtimeMs; } catch { return 0; } };
const before = mtime();
const started = Date.now();
const bat = path.join(jobsDir, "app", "install", "start-windows.bat");
const ran = childProcess.spawnSync("cmd.exe", ["/d", "/s", "/c", `""${bat}""`], { cwd: jobsDir, env, windowsVerbatimArguments: true, encoding: "utf8", timeout: 280000 });
const scriptSeconds = (Date.now() - started) / 1000;
console.log(`start script: ${scriptSeconds.toFixed(1)}s exit ${ran.status}`);
console.log(String(ran.stdout || "").trim().split(/\r?\n/).slice(-6).join("\n"));
console.log(String(ran.stderr || "").trim().split(/\r?\n/).slice(-4).join("\n"));
const wait = setInterval(() => {
  if (mtime() > before) {
    console.log(`window ready: ${((mtime() - started) / 1000).toFixed(1)}s after the start`);
    clearInterval(wait);
  } else if (Date.now() - started > READY_LIMIT_MS) {
    console.log("window ready: not written in time");
    clearInterval(wait);
  }
}, POLL_MS);
