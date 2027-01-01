#!/bin/bash
# Measures the move of an old install (old extension ID in Job Finder's profile) to the new ID.
# usage: 9-old-install-moves.sh <scratch dir> <repo root> <old vsix> <new vsix> <dir of 8-code.cmd + shim> <case: closed|open> <8-cold-start.js>
M=$1; REPO=$2; OLD=$3; NEW=$4; BIN=$5; CASE=$6; COLD=$7
rm -rf "$M"; mkdir -p "$M/jobs" "$M/vs/data/User" "$M/home"; cd "$M" || exit 1
echo '{"workbench.startupEditor":"none"}' > vs/data/User/settings.json
mkdir -p vs/data/User/globalStorage
echo '{"userDataProfiles":[{"location":"cez-job-finder","name":"CEZ Job Finder","icon":"briefcase"}]}' > vs/data/User/globalStorage/storage.json
git -C "$REPO" archive HEAD | tar -x -C "$M/jobs"
mkdir -p jobs/.data; printf claude > jobs/.data/ai
A="--user-data-dir $M/vs/data --extensions-dir $M/vs/ext --shared-data-dir $M/vs/shared"
REAL="$(cygpath -w "/c/Program Files/Microsoft VS Code/bin/code.cmd")"
code $A --profile "CEZ Job Finder" --install-extension "$OLD" 2>&1 | tail -1
export JOBS_VSCODE_DIR="$(cygpath -w "$M/vs")" JOBS_DIR="$(cygpath -w "$M/jobs")" REHEARSAL_REAL_CODE="$REAL" REHEARSAL_VSIX="$(cygpath -w "$NEW")"
export USERPROFILE="$(cygpath -w "$M/home")"
unset PYTHONUTF8 VIRTUAL_ENV
lists() { python - "$M/vs" <<'Y'
import json, sys, glob, os
vs = sys.argv[1]
for f in glob.glob(vs + "/data/User/profiles/*/extensions.json") + [vs + "/ext/extensions.json"]:
    try:
        ids = [e["identifier"]["id"] for e in json.load(open(f, encoding="utf-8"))]
    except OSError:
        ids = "no file"
    print("  list", os.path.relpath(f, vs).replace(os.sep, "/")[:40], [i for i in ids if "cez" in i] if ids != "no file" else ids)
Y
}
LOG() { ls -d vs/data/logs/*/window1/exthost/exthost.log | tail -1; }
ACT() { grep -n -e "_doActivateExtension cez" -e "Activating extension cez" -e "already" "$1" | cut -c1-230; }
echo "## before"; lists
if [ "$CASE" = open ]; then
  echo "## window open on the old extension, then the program's update"
  code $A --profile "CEZ Job Finder" --new-window "$M/jobs" --disable-workspace-trust >/dev/null 2>&1 &
  for i in $(seq 40); do [ -f vs/data/code.lock ] && break; sleep 1; done; sleep 20
  ACT "$(LOG)"; cat jobs/.data/window-running.json 2>/dev/null | cut -c1-120; echo
  node "$COLD" "$(cygpath -w "$M/jobs")" "$(cygpath -w "$M/vs")" "$(cygpath -w "$BIN")" 2>&1 | cut -c1-200
  sleep 12
  echo "## exthost log after the update"; ACT "$(LOG)"
  grep -n -i "cez.job-finder" vs/data/logs/*/window1/renderer.log | cut -c1-230 | tail -4
  lists
  PID=$(tr -dc 0-9 < vs/data/code.lock); [ -n "$PID" ] && taskkill //PID $PID >/dev/null 2>&1
  for i in $(seq 20); do [ -f vs/data/code.lock ] || break; sleep 1; done
fi
echo "## cold start through the start script"
node "$COLD" "$(cygpath -w "$M/jobs")" "$(cygpath -w "$M/vs")" "$(cygpath -w "$BIN")" 2>&1 | cut -c1-200
sleep 10
echo "## after"; lists
ACT "$(LOG)"; cat jobs/.data/window-running.json 2>/dev/null | cut -c1-120; echo
PID=$(tr -dc 0-9 < vs/data/code.lock 2>/dev/null); [ -n "$PID" ] && taskkill //PID $PID >/dev/null 2>&1
for i in $(seq 20); do [ -f vs/data/code.lock ] || break; sleep 1; done
ls vs/ext | tr '\n' ' '; echo
