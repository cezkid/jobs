#!/bin/bash
# Measures: the new extension ID lands in a window that runs the old ID, then the old ID leaves.
# usage: 9-two-ids-one-window.sh <scratch dir> <repo root>
D=$1; REPO=$2; rm -rf "$D"; mkdir -p "$D/old" "$D/vsix" "$D/data/User"; cd "$D" || exit 1
echo '{"workbench.startupEditor":"none"}' > data/User/settings.json
git -C "$REPO" archive origin/main | tar -x -C "$D/old"
(cd "$D/old/app" && uv run python - "$D/vsix" <<'Y'
import sys, vscode_ext
from pathlib import Path
print("old:", vscode_ext.build(Path(sys.argv[1])).name)
Y
)
(cd "$REPO/app" && uv run python - "$D/vsix" <<'Y'
import sys, vscode_ext
from pathlib import Path
pkg = vscode_ext.manifest(); pkg["publisher"] = "cez"; pkg["name"] = "job-finder"
print("new:", vscode_ext.build(Path(sys.argv[1]), package=pkg).name)
Y
)
ls vsix
C() { code --user-data-dir "$D/data" --extensions-dir "$D/ext" --shared-data-dir "$D/shared" "$@" 2>&1 | grep -v -e DEP0169 -e trace-dep; }
OLD=$(ls vsix/cez-job-finder.window-*.vsix); NEW=$(ls vsix/cez.job-finder-*.vsix)
C --install-extension "$OLD" | tail -1
echo "## open window on the old program folder"
export JOBS_VSCODE_DIR="$(cygpath -w "$D")" JOBS_DIR="$(cygpath -w "$D/old")"
C --new-window "$D/old" --disable-workspace-trust >/dev/null &
for i in $(seq 40); do [ -f data/code.lock ] && break; sleep 1; done; sleep 20
LOG() { ls -d data/logs/*/window1/exthost/exthost.log | tail -1; }
grep -n "_doActivateExtension cez" "$(LOG)" | cut -c1-200
echo "## install the new ID while the window is open (t=$(date -u +%T))"
C --install-extension "$NEW" | tail -1
sleep 25
grep -n -i -e "_doActivateExtension cez" -e "cez\.job-finder" -e "already exists" -e "Activating extension" "$(LOG)" | cut -c1-320
echo "## renderer log"
grep -n -i -e "cez\.job-finder" -e "already" data/logs/*/window1/renderer.log | cut -c1-320 | tail -12
echo "## uninstall the old ID while the window is open (t=$(date -u +%T))"
C --uninstall-extension cez-job-finder.window | tail -1
sleep 12
tail -4 "$(LOG)" | cut -c1-260
echo "## ext dir"; ls ext
cat old/.data/window-running.json 2>/dev/null | cut -c1-200; echo
echo "## close, then open again"
PID=$(tr -dc 0-9 < data/code.lock); [ -n "$PID" ] && taskkill //PID $PID >/dev/null 2>&1
for i in $(seq 20); do [ -f data/code.lock ] || break; sleep 1; done
C --new-window "$D/old" --disable-workspace-trust >/dev/null &
for i in $(seq 40); do [ -f data/code.lock ] && break; sleep 1; done; sleep 20
L2=$(ls -d data/logs/*/window1/exthost/exthost.log | tail -1)
echo "log: $L2"
grep -n -i -e "_doActivateExtension cez" -e "already exists" -e "Activating extension" "$L2" | cut -c1-320
cat old/.data/window-running.json 2>/dev/null | cut -c1-200; echo
PID=$(tr -dc 0-9 < data/code.lock); [ -n "$PID" ] && taskkill //PID $PID >/dev/null 2>&1
for i in $(seq 20); do [ -f data/code.lock ] || break; sleep 1; done
echo "## ext dir at end"; ls ext
