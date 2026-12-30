#!/bin/bash
# What a new install must hold. Usage: check.sh <Job Finder folder> <program file list> <claude|chatgpt|copilot>
set -u
dir=$1
list=$2
ai=$3
failed=0
bad() { echo "FAIL: $*"; failed=1; }
export PATH="$HOME/.local/bin:$PATH"
[ "${RUNNER_OS}" = Windows ] && export PATH="$(cygpath "$LOCALAPPDATA")/Programs/Microsoft VS Code/bin:$PATH"

code --version || bad "VS Code is not there"
echo "--- extensions"
code --list-extensions --show-versions | tee /tmp/extensions.txt
grep -qi '^cez\.job-finder@' /tmp/extensions.txt || bad "cez.job-finder is not installed"

echo "--- program folder $dir"
total=0
missing=0
while IFS= read -r file; do
  total=$((total + 1))
  [ -e "$dir/$file" ] || { missing=$((missing + 1)); echo "missing: $file"; }
done < <(tr -d '\r' <"$list")
echo "$total program files, $missing missing"
[ "$total" -gt 0 ] && [ "$missing" -eq 0 ] || bad "program folder is not complete"
[ ! -e "$dir/.data/setup-running" ] || bad "setup did not end"
saved=$(tr -d '\r\n' <"$dir/.data/ai")
[ "$saved" = "$ai" ] || bad "AI is '$saved', not $ai"
case $ai in claude) chat=anthropic.claude-code ;; chatgpt) chat=openai.chatgpt ;; *) chat= ;; esac
[ -z "$chat" ] || grep -qi "^$chat@" /tmp/extensions.txt || bad "$chat is not installed"
echo "venv python: $(grep '^home' "$dir/.venv/pyvenv.cfg")"
uv --version || bad "uv is not there"

echo "--- doctor"
(cd "$dir" && PYTHONUTF8=1 uv run app/jobs.py doctor) || bad "doctor exit $?"
# doctor ends with 0 whatever it finds: a new install has these two to fill in, and nothing else
(cd "$dir" && PYTHONUTF8=1 uv run app/jobs.py doctor --json) | node -e '
  const names = JSON.parse(require("fs").readFileSync(0, "utf8")).filter((r) => !r.ok).map((r) => r.name).sort().join(", ");
  if (names !== "Resume details, Search settings") { console.log("problems: " + names); process.exit(1); }
' || bad "doctor names another problem"
exit $failed
