#!/bin/bash
cd "$(dirname "$0")/../.."
# Desktop app starts with the system's bare PATH => uv and VS Code's code need adding
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
uv run app/jobs.py launch
launched=$?
# before the message: it waits for a click, and an update can repair the start
uv run app/jobs.py update
[ $launched -eq 0 ] || osascript -e 'display alert "CEZ Job Finder could not open VS Code" message "Open VS Code, then click the CEZ Job Finder icon on its left."'
