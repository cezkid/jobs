// Words for the chat of a window whose folder is not Job Finder's, and the personal Claude skill they call.
// Pure (no vscode, no disk): extension.js reads and writes. Tests: node --test app/vscode/test/*.test.js
const path = require("path");

const SKILL_NAME = "job-finder";
// a skill file of this name without the mark is the user's own: never replaced (app/launch.py reads it too)
const SKILL_MARK = "Written by CEZ Job Finder.";
// this window's id for the programs its chat starts: `jobs.py open` answers to that window (app/jobs.py)
const WINDOW_ENV = "JOBS_WINDOW";
const GATED_TOOLS = "Bash|PowerShell|Read|Grep|Glob|Edit|Write|WebFetch";
const GATE_TIMEOUT_S = 20;
// Python ends with code 2 when its file is gone, and Claude reads code 2 as "blocked": an update that swaps the
// program, or a removed folder, must leave the chat's calls to Claude's own questions
const RUN_IF_THERE = "import os, runpy, sys; os.path.isfile(sys.argv[1]) and runpy.run_path(sys.argv[1], run_name='__main__')";

const forward = (file) => file.split(path.win32.sep).join("/");

function rulesFile(root) {
  return `${forward(root)}/AGENTS.md`;
}

function gateFile(root) {
  return `${forward(root)}/app/chat_gate.py`;
}

function skillFile({ home, configDir }) {
  return path.join(configDir || path.join(home, ".claude"), "skills", SKILL_NAME, "SKILL.md");
}

// text = the file in place, null when there is none
function mayReplaceSkill(text) {
  return text === null || text.includes(SKILL_MARK);
}

function pythonOf(root, platform) {
  return `${forward(root)}/.venv/${platform === "win32" ? "Scripts/python.exe" : "bin/python"}`;
}

// JSON strings are YAML strings: a folder name with a quote, a colon or a "#" stays one value.
// The hook stays on for the whole chat; `allowed-tools` ends with the first answer (app-window.md af)
function skillText({ root, platform }) {
  const quoted = (text) => JSON.stringify(text);
  return `---
name: ${SKILL_NAME}
description: CEZ Job Finder, the user's own job search program on this computer. Its side tab calls this skill.
disable-model-invocation: true
hooks:
  PreToolUse:
    - matcher: ${quoted(GATED_TOOLS)}
      hooks:
        - type: command
          command: ${quoted(pythonOf(root, platform))}
          args: ["-I", "-c", ${quoted(RUN_IF_THERE)}, ${quoted(gateFile(root))}]
          timeout: ${GATE_TIMEOUT_S}
---

${SKILL_MARK} The program is in the folder "${forward(root)}".

Read "${rulesFile(root)}" in full first, then follow it for the rest of this chat. This chat's own folder is
another one, so its section "Chat in another folder" applies.

If no request comes with this text, run its \`today --brief\` command and say what is next.
`;
}

// skill = the skill file above is in place. Without it, and for every other AI, the words name the rules file
function chatWords({ ai, root, words, skill }) {
  if (ai === "claude" && skill) return `/${SKILL_NAME} ${words}`;
  return `${words} (CEZ Job Finder: read and follow "${rulesFile(root)}")`.trimStart();
}

module.exports = { SKILL_NAME, SKILL_MARK, WINDOW_ENV, rulesFile, gateFile, skillFile, mayReplaceSkill, skillText, chatWords };
