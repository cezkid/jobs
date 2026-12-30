#!/bin/bash
# What a new install must hold. Usage: check.sh <Job Finder folder> <program file list, one path per line>
set -u
dir=$1
list=$2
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
echo "ai: $(cat "$dir/.data/ai" 2>/dev/null || echo none)"
uv --version || bad "uv is not there"

echo "--- doctor"
(cd "$dir" && PYTHONUTF8=1 uv run app/jobs.py doctor) || bad "doctor exit $?"
exit $failed
