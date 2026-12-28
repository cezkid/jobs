#!/bin/bash
cd "$(dirname "$0")/../.."
# Desktop app starts with the system's bare PATH => uv and VS Code's code need adding
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
uv run app/jobs.py launch || osascript -e 'display alert "CEZ Job Finder could not open VS Code" message "Open VS Code, then click the CEZ Job Finder icon on its left."'
uv run app/jobs.py update
