// Stand-in for the Marketplace listing before it exists: an install of the window extension by
// id gets the local vsix. Every other call goes to the real VS Code CLI unchanged.
const { spawnSync } = require("child_process");

const REAL_CODE = process.env.REHEARSAL_REAL_CODE;
const VSIX = process.env.REHEARSAL_VSIX;
const EXTENSION_ID = "cez-job-finder.window";

const args = process.argv.slice(2).map((arg, i, all) =>
  arg.toLowerCase() === EXTENSION_ID && all[i - 1] === "--install-extension" && VSIX && process.env.REHEARSAL_OFFLINE !== "1"
    ? VSIX : arg);
const quoted = [REAL_CODE, ...args].map((part) => `"${part}"`).join(" ");
const ran = spawnSync("cmd.exe", ["/d", "/s", "/c", `"${quoted}"`], { stdio: "inherit", windowsVerbatimArguments: true });
process.exit(typeof ran.status === "number" ? ran.status : 1);
