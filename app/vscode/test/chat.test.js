// node --test app/vscode/test/*.test.js (pytest runs it too: app/tests/test_vscode_ext.py)
const test = require("node:test");
const assert = require("node:assert");
const path = require("path");
const chat = require("../chat");

const ROOT = "C:\\Users\\Your Name\\jobs";

test("Claude gets the skill's name in front of the words; every other chat gets the rules file's full path", () => {
  const words = "apply to job 12";
  assert.equal(chat.chatWords({ ai: "claude", root: ROOT, words, skill: true }), "/job-finder apply to job 12");
  const plain = 'apply to job 12 (CEZ Job Finder: read and follow "C:/Users/Your Name/jobs/AGENTS.md")';
  assert.equal(chat.chatWords({ ai: "claude", root: ROOT, words, skill: false }), plain);
  for (const ai of ["chatgpt", "copilot", null]) assert.equal(chat.chatWords({ ai, root: ROOT, words, skill: true }), plain, String(ai));
});

test("the skill is called by a button only, and its hook lasts for the whole chat", () => {
  const text = chat.skillText({ root: ROOT, platform: "win32" });
  assert.match(text, /^---\nname: job-finder\n/);
  assert.match(text, /\ndisable-model-invocation: true\n/);
  assert.match(text, /\n {2}PreToolUse:\n/);
  assert.ok(text.includes('command: "C:/Users/Your Name/jobs/.venv/Scripts/python.exe"'));
  assert.match(text, /\n {10}args: \["-I", "-c", ".*", "C:\/Users\/Your Name\/jobs\/app\/chat_gate\.py"\]\n/);
  assert.ok(text.includes('Read "C:/Users/Your Name/jobs/AGENTS.md" in full first'));
  assert.doesNotMatch(text, /allowed-tools/);
  assert.ok(chat.skillText({ root: "/Users/me/jobs", platform: "darwin" }).includes('command: "/Users/me/jobs/.venv/bin/python"'));
});

test("a skill of the user's own with the same name is never replaced", () => {
  assert.equal(chat.mayReplaceSkill(null), true);
  assert.equal(chat.mayReplaceSkill(chat.skillText({ root: ROOT, platform: "win32" })), true);
  assert.equal(chat.mayReplaceSkill("---\nname: job-finder\n---\nmine"), false);
});

test("the skill sits in Claude's own folder, also when the user moved it", () => {
  assert.equal(chat.skillFile({ home: "h", configDir: "" }), path.join("h", ".claude", "skills", "job-finder", "SKILL.md"));
  assert.equal(chat.skillFile({ home: "h", configDir: "c" }), path.join("c", "skills", "job-finder", "SKILL.md"));
});
