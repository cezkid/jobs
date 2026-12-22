#!/bin/bash
# Measurement B (Windows): what runs after a CLI install into an open window.
# usage: 7-install-into-open-window.sh <variant: startup|walkthrough> <short scratch dir, e.g. /c/jfb1> <repo root>
V=$1; D=$2; R=$3; rm -rf "$D"; mkdir -p "$D/folder"; cd "$D"
echo "plain" > folder/notes.txt
# no Welcome tab of its own: any tab after the install comes from the install
mkdir -p data/User; echo '{"workbench.startupEditor":"none"}' > data/User/settings.json
t=$(date -u +%FT%TZ)
echo "# 7: install into open window, variant=$V, VS Code $(code --version|head -1), $(cmd //c ver 2>/dev/null | tr -d '\r'), $t"
(cd "$R/app" && uv run python - "$V" "$D" <<'Y'
import sys, vscode_ext
from pathlib import Path
v, d = sys.argv[1], Path(sys.argv[2])
pkg = vscode_ext.manifest(); pkg["version"] = "0.99.1"; pkg.pop("contributes", None)
if v == "startup":
    pkg["activationEvents"] = ["onStartupFinished"]
else:
    pkg["activationEvents"] = []
    pkg["contributes"] = {"walkthroughs": [{"id": "probe", "title": "Probe walkthrough", "description": "probe",
        "steps": [{"id": "s1", "title": "Step", "description": "step", "media": {"markdown": "say.json"}}]}]}
print(vscode_ext.build(d, package=pkg))
Y
)
C() { code --user-data-dir "$D/data" --extensions-dir "$D/ext" "$@" 2>&1 | grep -v -e DEP0169 -e trace-dep; }
echo "## open window on plain folder"
C --new-window "$D/folder" --disable-workspace-trust >/dev/null &
for i in $(seq 40); do [ -f data/code.lock ] && break; sleep 1; done; sleep 15
echo "code.lock: $(cat data/code.lock 2>&1)"
ls data/logs/*/ 2>&1
echo "## install while open (t=$(date -u +%T))"
s=$(python3 -c 'import time;print(time.time())')
C --install-extension "$D/cez-job-finder.window-0.99.1.vsix"
echo "install secs=$(python3 -c "import time;print(round(time.time()-$s,1))")"
sleep 25
echo "## exthost.log lines naming the extension"
grep -rn -i -e "cez-job-finder" data/logs/*/window*/exthost/exthost.log || echo "(none)"
echo "## exthost.log last 5"; tail -5 data/logs/*/window1/exthost/exthost.log
echo "## log lines: walkthrough/gettingStarted/welcome"
grep -rn -i -e walkthrough -e gettingStarted -e "welcome" data/logs/*/window1/*.log data/logs/*/main.log || echo "(none)"
echo "## close window gracefully, read editor state"
PID=$(cat data/code.lock 2>/dev/null | tr -dc 0-9)
[ -n "$PID" ] && taskkill //PID $PID >/dev/null 2>&1
for i in $(seq 20); do [ -f data/code.lock ] || break; sleep 1; done
python3 - <<'Y'
import glob, os, sqlite3
for db in glob.glob("data/User/workspaceStorage/*/state.vscdb"):
    c = sqlite3.connect(db)
    for k, v in c.execute("select key, value from ItemTable where key like '%editor%' or key like '%welcome%' or key like '%walkthrough%'"):
        print(os.path.basename(os.path.dirname(db))[:8], k, str(v)[:600])
Y
echo "## ext dir"; ls ext
