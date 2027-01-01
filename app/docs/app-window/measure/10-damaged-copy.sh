#!/bin/bash
# Measures a damaged program copy in the installed extension, setup's program step and the extension's activation time.
# usage: 10-damaged-copy.sh <scratch dir> <repo root>
M=$1; REPO=$2
[ -n "$M" ] && [ -n "$REPO" ] || exit 1
rm -rf "$M"; mkdir -p "$M/jobs" "$M/vs/data/User/globalStorage" "$M/home" "$M/empty"; cd "$M" || exit 1
echo '{"workbench.startupEditor":"none"}' > vs/data/User/settings.json
echo '{"userDataProfiles":[{"location":"cez-job-finder","name":"CEZ Job Finder","icon":"briefcase"}]}' > vs/data/User/globalStorage/storage.json
git -C "$REPO" archive HEAD | tar -x -C "$M/jobs"
mkdir -p jobs/.data; printf claude > jobs/.data/ai
A="--user-data-dir $M/vs/data --extensions-dir $M/vs/ext --shared-data-dir $M/vs/shared"
export JOBS_VSCODE_DIR="$(cygpath -w "$M/vs")" JOBS_DIR="$(cygpath -w "$M/jobs")" USERPROFILE="$(cygpath -w "$M/home")"
unset PYTHONUTF8 VIRTUAL_ENV
code $A --profile "CEZ Job Finder" --install-extension cez.job-finder --force 2>&1 | tail -1
EXT() { ls -d vs/ext/cez.job-finder-* 2>/dev/null | tail -1; }
echo "## setup's program step, the installed copy into an empty folder"
for n in 1 2 3; do
  node -e '
    const install = require(process.argv[1]);
    const dir = process.argv[3];
    const t = process.hrtime.bigint();
    install.layProgram({ fs: require("fs"), dir, programDir: process.argv[2], ai: "claude" });
    console.log("  program step", Number(process.hrtime.bigint() - t) / 1e6 | 0, "ms");
  ' "$(cygpath -w "$M/jobs/app/vscode/install.js")" "$(cygpath -w "$M/$(EXT)/program")" "$(cygpath -w "$M/laid$n")"
done
echo "## the whole copy of the listing, read by the doctor of this build"
(cd jobs && uv run --quiet app/jobs.py doctor 2>&1 | grep "Program updates")
echo "## the digest file is damaged"
printf x > "$(EXT)/program-digest.json"
(cd jobs && uv run --quiet app/update.py 2>&1 | tail -1 && uv run --quiet app/jobs.py doctor 2>&1 | grep -A1 "Program updates")
echo "## the extension is removed, then the update installs it again"
(cd jobs && uv run --quiet app/jobs.py remove-extension 2>&1 | tail -2)
echo "  extension folders: $(ls vs/ext | tr '\n' ' ')"
(cd jobs && uv run --quiet app/update.py 2>&1 | tail -1)
echo "  extension folders: $(ls vs/ext | tr '\n' ' ')"
(cd jobs && uv run --quiet app/jobs.py doctor 2>&1 | grep "Program updates")
echo "## a window of the default list: start of the extension host, then the extension's activation"
code $A --install-extension cez.job-finder --force 2>&1 | tail -1
code $A --new-window "$M/empty" --disable-workspace-trust >/dev/null 2>&1 &
for i in $(seq 40); do [ -f vs/data/code.lock ] && break; sleep 1; done; sleep 25
LOG=$(ls -d vs/data/logs/*/window1/exthost/exthost.log | tail -1)
head -1 "$(dirname "$(dirname "$LOG")")/renderer.log" | cut -c1-120
head -1 "$LOG" | cut -c1-120
grep -e "_doActivateExtension cez" -e "Eager extensions activated" "$LOG" | cut -c1-200
PID=$(tr -dc 0-9 < vs/data/code.lock 2>/dev/null); [ -n "$PID" ] && taskkill //PID $PID >/dev/null 2>&1
for i in $(seq 20); do [ -f vs/data/code.lock ] || break; sleep 1; done
