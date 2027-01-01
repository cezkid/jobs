#!/bin/bash
cd "$(dirname "$0")/../.."
# Desktop app starts with the system's bare PATH => uv and VS Code's code need adding
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
# the sign that the start runs, until the side bar is up
osascript -l JavaScript app/install/starting-mac.js "$PWD" >/dev/null 2>&1 &
uv run app/jobs.py launch
launched=$?
# a launch that never ran leaves the sign up
[ $launched -eq 0 ] || { mkdir -p .data && touch .data/start-done; }
# before the message: it waits for a click, and an update can repair the start
uv run app/jobs.py update
[ $launched -eq 0 ] || osascript -e 'display alert "CEZ Job Finder could not open VS Code" message "Open VS Code, then click the CEZ Job Finder icon on its left."'
