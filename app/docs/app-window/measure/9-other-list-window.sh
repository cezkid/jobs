#!/bin/bash
# Measures: does an uninstall from Job Finder's profile list restart the extension host of a window on the default list?
# usage: 9-other-list-window.sh <scratch dir of 9-old-install-moves.sh> <old vsix>
M=$1; OLD=$2
cd "$M" || exit 1
A="--user-data-dir $M/vs/data --extensions-dir $M/vs/ext --shared-data-dir $M/vs/shared"
code $A --profile "CEZ Job Finder" --install-extension "$OLD" 2>&1 | tail -1
mkdir -p other
code $A --new-window "$M/other" --disable-workspace-trust >/dev/null 2>&1 &
for i in $(seq 40); do [ -f vs/data/code.lock ] && break; sleep 1; done; sleep 20
DIR=$(ls -d vs/data/logs/*/ | tail -1)
hosts() { grep -c -i -e "extension host.*start" -e "Started local extension host" -e "restart" "$DIR"window1/renderer.log; ls "$DIR"window1/exthost 2>/dev/null | tr '\n' ' '; echo; wc -l < "$DIR"window1/exthost/exthost.log; }
echo "## before the uninstall"; hosts
code $A --profile "CEZ Job Finder" --uninstall-extension cez-job-finder.window 2>&1 | tail -1
sleep 15
echo "## after the uninstall"; hosts
grep -i -e "extension host" -e "restart" "$DIR"window1/renderer.log | cut -c1-200 | tail -6
PID=$(tr -dc 0-9 < vs/data/code.lock 2>/dev/null); [ -n "$PID" ] && taskkill //PID $PID >/dev/null 2>&1
for i in $(seq 20); do [ -f vs/data/code.lock ] || break; sleep 1; done
[ -f vs/data/code.lock ] && echo "VS Code still runs" || echo "VS Code closed"
