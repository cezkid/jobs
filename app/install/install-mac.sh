#!/bin/bash
# Paste-line install (docs/index.html): curl -fsSL <raw url of this file> | bash
# One line for everyone: AI asked below, not on the page (JOBS_AI or an argument skips it:
# 1|claude, 2|chatgpt, 3|copilot).
# Per-user installs only => no admin prompt, no Apple developer tools.
set -euo pipefail
ZIP_URL=https://github.com/cezkid/jobs/archive/refs/heads/main.zip
DIR="${JOBS_DIR:-$HOME/jobs}"
BIN="$HOME/.local/bin"
export PATH="$BIN:$PATH"
STEP_COUNT=5
VSCODE_APP="/Applications/Visual Studio Code.app"
[ -d "$VSCODE_APP" ] || VSCODE_APP="$HOME/Applications/Visual Studio Code.app"

step() { printf '\n\033[1mStep %s of %s: %s\033[0m\n' "$1" "$STEP_COUNT" "$2"; }
fail() {
  printf '\n\033[31mThe installation stopped. %s\033[0m\n' "$1"
  echo "Do the same steps again. If it fails two times, send a photo of this window to the person who gave you CEZ Job Finder."
  exit 1
}
have() { command -v "$1" >/dev/null 2>&1; }
# 1|claude 2|chatgpt 3|copilot, any case => the word; anything else => nothing (asked again)
ai_word() {
  case "$(tr '[:upper:]' '[:lower:]' <<<"$1" | tr -d ' \r')" in
    1|claude) echo claude ;;
    2|chatgpt) echo chatgpt ;;
    3|copilot) echo copilot ;;
  esac
}
# asked first, while the user is still at the window; stdin is the piped script => ask on /dev/tty
# Copilot never guessed from extensions: its chat is built into VS Code for everyone
pick_ai() {
  local word
  word=$(ai_word "${1:-${JOBS_AI:-}}")
  if [ -z "$word" ] && [ -f "$DIR/.data/ai" ]; then word=$(ai_word "$(cat "$DIR/.data/ai")"); fi
  if [ -z "$word" ] && have code; then  # re-run to repair => keep the AI already set up, no question
    local have_ext
    have_ext=$(code --list-extensions 2>/dev/null | tr '[:upper:]' '[:lower:]' || true)
    if grep -qx anthropic.claude-code <<<"$have_ext"; then word=claude
    elif grep -qx openai.chatgpt <<<"$have_ext"; then word=chatgpt; fi
    # AI found, so no question below: still one keypress that accepts the terms (clickwrap, not just a notice)
    if [ -n "$word" ] && { : >/dev/tty; } 2>/dev/null; then
      printf 'To stop, close this window. To accept the terms and install, press Return: ' >/dev/tty
      read -r _ </dev/tty || return 1
    fi
  fi
  if [ -n "$word" ]; then echo "$word"; return; fi
  if ! { : >/dev/tty; } 2>/dev/null; then
    printf '\n\033[31mThe installation stopped. The installer could not ask which AI you use.\033[0m\n' >&2
    echo "Open the Terminal app. Paste the install line there. Then press Return." >&2
    return 1
  fi
  printf '\n\033[1mWhich AI do you use?\033[0m\n  1 = Claude (Pro or Max)\n  2 = ChatGPT (Plus or Pro)\n  3 = GitHub Copilot Pro ($10 a month)\n' >/dev/tty
  local answer
  while true; do
    printf 'Your answer accepts the terms above. Type 1, 2 or 3. Then press Return: ' >/dev/tty
    if ! read -r answer </dev/tty; then
      printf '\n\033[31mThe installation stopped. You did not tell the installer which AI you use.\033[0m\n' >&2
      echo "Open the Terminal app. Paste the install line there. Then press Return." >&2
      return 1
    fi
    word=$(ai_word "$answer")
    if [ -n "$word" ]; then echo "$word"; return; fi
  done
}

printf '\n\033[1mThe installer now installs CEZ Job Finder. This takes about 5 minutes. Keep this window open.\033[0m\n'
echo 'Free and open source, provided as is, with no warranty. Installing means you accept the terms: https://jobs.enrriquez.com/terms.html'
ai=$(pick_ai "${1:-}") || exit 1
# explicit per AI; copilot => none (Copilot Chat built into VS Code 1.140)
# sign_in = what to do in the window, said once the install ends (nothing here waits for a key)
case "$ai" in
  claude) ai_extension=anthropic.claude-code
    sign_in='If a "Welcome to VS Code" box is in front, it is for GitHub Copilot. Click "Continue without Signing In" in it. On the page on the left, click "Show me the chat". The chat opens on the right. If it asks you to sign in, click Sign in and use your Claude Pro or Max account.' ;;
  chatgpt) ai_extension=openai.chatgpt
    sign_in='If a "Welcome to VS Code" box is in front, it is for GitHub Copilot. Click "Continue without Signing In" in it. On the page on the left, click "Show me the chat". The chat opens on the right. If it asks you to sign in, click Sign in and use your ChatGPT Plus or Pro account.' ;;
  copilot) ai_extension=
    sign_in='If a "Welcome to VS Code" box is in front, click "Continue with GitHub" in it. On the page on the left, click "Show me the chat". The chat opens on the right. If it asks, click Sign in with your GitHub account. Then choose Claude Sonnet in the model list below the chat box. No GitHub account? Make one with your Google or Apple account.' ;;
esac

step 1 "The installer installs uv, the tool that runs CEZ Job Finder."
have uv || curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null || fail "The installer could not install uv."
have uv || fail "The installer could not install uv."

step 2 "The installer installs VS Code."
if ! have code; then
  if [ ! -d "$VSCODE_APP" ]; then
    tmp=$(mktemp -d)
    curl -fsSL -o "$tmp/vscode.zip" https://update.code.visualstudio.com/latest/darwin-universal/stable || fail "The installer could not download VS Code."
    mkdir -p "$HOME/Applications"
    unzip -q "$tmp/vscode.zip" -d "$HOME/Applications"
    VSCODE_APP="$HOME/Applications/Visual Studio Code.app"
  fi
  mkdir -p "$BIN"
  ln -sf "$VSCODE_APP/Contents/Resources/app/bin/code" "$BIN/code"
fi
have code || fail "The installer could not install VS Code."

step 3 "The installer downloads CEZ Job Finder to $DIR."
# My folders + .data never in zip => replacing every top-level entry keeps them
staging="$DIR/.data/install"
rm -rf "$staging"
mkdir -p "$staging"
curl -fsSL -o "$staging/jobs.zip" "$ZIP_URL" || fail "The installer could not download CEZ Job Finder."
unzip -q "$staging/jobs.zip" -d "$staging"
for entry in "$staging"/jobs-main/* "$staging"/jobs-main/.[!.]*; do
  [ -e "$entry" ] || continue
  rm -rf "$DIR/$(basename "$entry")"
  mv "$entry" "$DIR/"
done
rm -rf "$staging"
echo "$ai" >"$DIR/.data/ai"  # private, kept by updates; the side bar + `jobs.py ai` read it

step 4 "The installer sets up CEZ Job Finder."
(cd "$DIR" && uv sync --quiet) || fail "The installer could not set up CEZ Job Finder."

step 5 "The installer adds the AI panel to VS Code."
# AI panel, Job Finder's side bar (plain lines). Fails => the AI panel alone
if ! (cd "$DIR" && uv run app/jobs.py window-setup); then
  if [ -n "$ai_extension" ]; then
    code --install-extension "$ai_extension" --force >/dev/null 2>&1 || fail "The installer could not add the AI panel to VS Code."
  fi
fi

bash "$DIR/app/install/make-icon-mac.sh" || true
# Desktop folder needs the Mac's OK for Terminal: "Don't Allow" => no icon, so never promise one
if [ -d "$HOME/Desktop/CEZ Job Finder.app" ]; then
  next_time='Next time, click the CEZ Job Finder icon on the left of VS Code, or double-click "CEZ Job Finder" on your Desktop.'
else
  next_time="Next time, open VS Code and click the CEZ Job Finder icon on its left. Your Mac did not let the installer put an icon on your Desktop."
fi

# "Done" only once the window is on its way: closing this window earlier stopped the start
printf '\n\033[1mCEZ Job Finder now opens. Keep this window open until it shows.\033[0m\n'
[ -n "${JOBS_NO_LAUNCH:-}" ] || bash "$DIR/app/install/start-mac.sh" || true
printf '\n\033[1mThe installation is complete. You can close this window.\033[0m\n'
if [ ! -f "$DIR/My Settings/Search settings.yml" ]; then  # set up before => no form, no such buttons
  echo "CEZ Job Finder is on the left of VS Code:"
  echo "  1. $sign_in"
  echo "  2. Fill in the page on the left. Then click its yellow button to put your answers in the chat."
fi
echo "$next_time"
