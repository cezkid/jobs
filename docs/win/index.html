# Paste-line install (docs/index.html), pasted into PowerShell:
#   irm <raw url of this file> | iex
# Runs in the user's own window, no second powershell: a child started w/ -ExecutionPolicy Bypass
# got an empty download on a real PC while the same irm in the window got the whole file. iex
# ignores execution policy; Bypass for uv's installer is set below. AI asked below, not on the page
# (JOBS_AI or an argument skips it: 1|claude, 2|chatgpt, 3|copilot).
# Per-user installs only => no admin prompt.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$ZipUrl = 'https://github.com/cezkid/jobs/archive/refs/heads/main.zip'
$Dir = if ($env:JOBS_DIR) { $env:JOBS_DIR } else { Join-Path $HOME 'jobs' }
$AiArg = if ($args.Count) { "$($args[0])" } else { $env:JOBS_AI }
$VsCodeBin = "$env:LOCALAPPDATA\Programs\Microsoft VS Code\bin"
$StepCount = 5

function Step($n, $msg) { Write-Host "`nStep $n of ${StepCount}: $msg" -ForegroundColor Cyan }
function Have($cmd) { [bool](Get-Command $cmd -ErrorAction SilentlyContinue) }
function Refresh-Path {
    $env:Path = @([Environment]::GetEnvironmentVariable('Path', 'Machine'),
        [Environment]::GetEnvironmentVariable('Path', 'User'), "$HOME\.local\bin", $VsCodeBin) -join ';'
}
function Check($what) { if ($LASTEXITCODE) { throw "The installer could not $what." } }
# 1|claude 2|chatgpt 3|copilot, any case => the word; anything else => $null (asked again)
function Ai-Word($text) {
    switch ("$text".Trim().ToLower()) {
        { $_ -in '1', 'claude' } { return 'claude' }
        { $_ -in '2', 'chatgpt' } { return 'chatgpt' }
        { $_ -in '3', 'copilot' } { return 'copilot' }
    }
    return $null
}
# asked first, while the user is still at the window
# Copilot never guessed from extensions: its chat is built into VS Code for everyone
function Pick-Ai {
    $word = Ai-Word $AiArg
    $saved = Join-Path $Dir '.data\ai'
    if (-not $word -and (Test-Path $saved)) { $word = Ai-Word (Get-Content $saved -Raw) }
    if (-not $word -and (Have 'code')) {  # re-run to repair => keep the AI already set up, no question
        $have = @(cmd /c 'code --list-extensions 2>nul' | ForEach-Object { "$_".ToLower() })
        if ($have -contains 'anthropic.claude-code') { $word = 'claude' }
        elseif ($have -contains 'openai.chatgpt') { $word = 'chatgpt' }
        # AI found, so no question below: still one keypress that accepts the terms (clickwrap, not just a notice)
        if ($word -and [Environment]::UserInteractive -and -not [Console]::IsInputRedirected) {
            [void](Read-Host 'To stop, close this window. To accept the terms and install, press Enter')
        }
    }
    if ($word) { return $word }
    if (-not [Environment]::UserInteractive -or [Console]::IsInputRedirected) {
        throw 'The installer could not ask which AI you use. Open PowerShell. Paste the install line there. Then press Enter.'
    }
    Write-Host "`nWhich AI do you use?" -ForegroundColor Cyan
    Write-Host '  1 = Claude (Pro or Max)'
    Write-Host '  2 = ChatGPT (Plus or Pro)'
    Write-Host '  3 = GitHub Copilot Pro ($10 a month)'
    while ($true) {
        $word = Ai-Word (Read-Host 'Your answer accepts the terms above. Type 1, 2 or 3. Then press Enter')
        if ($word) { return $word }
    }
}

try {
    Write-Host "`nThe installer now installs CEZ Job Finder. This takes about 5 minutes. Keep this window open." -ForegroundColor Cyan
    # Windows 10's console pauses the script while text is selected: a stray click looked like a hang
    Write-Host 'If you click inside this window, it pauses. If it seems to stop, press Esc.'
    Write-Host 'Free and open source, provided as is, with no warranty. Installing means you accept the terms: https://jobs.enrriquez.com/terms.html'
    Refresh-Path
    $Ai = Pick-Ai
    # explicit per AI; copilot => none (Copilot Chat built into VS Code 1.140)
    # SignIn = what to do in the window, said once the install ends (nothing here waits for a key)
    $AiExtension, $SignIn = switch ($Ai) {
        'claude' { 'anthropic.claude-code', 'If a "Welcome to VS Code" box is in front, it is for GitHub Copilot. Click "Continue without Signing In" in it. On the page on the left, click "Show me the chat". The chat opens on the right. If it asks you to sign in, click Sign in and use your Claude Pro or Max account.' }
        'chatgpt' { 'openai.chatgpt', 'If a "Welcome to VS Code" box is in front, it is for GitHub Copilot. Click "Continue without Signing In" in it. On the page on the left, click "Show me the chat". The chat opens on the right. If it asks you to sign in, click Sign in and use your ChatGPT Plus or Pro account.' }
        'copilot' { '', 'If a "Welcome to VS Code" box is in front, click "Continue with GitHub" in it. On the page on the left, click "Show me the chat". The chat opens on the right. If it asks, click Sign in with your GitHub account. Then choose Claude Sonnet in the model list below the chat box. No GitHub account? Make one with your Google or Apple account.' }
    }

    # uv's installer refuses Windows' default policy (Restricted) => this window only, nothing saved
    try { Set-ExecutionPolicy Bypass -Scope Process -Force } catch {}

    Step 1 'The installer installs uv, the tool that runs CEZ Job Finder.'
    if (-not (Have 'uv')) {
        try { Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression *> $null } catch {}
        Refresh-Path
    }
    # policy locked by computer's owner (work laptop) => uv's installer still refuses; winget doesn't check
    if (-not (Have 'uv') -and (Have 'winget')) {
        winget install --id astral-sh.uv -e --silent --scope user --accept-package-agreements --accept-source-agreements
        Refresh-Path
    }
    if (-not (Have 'uv')) { throw 'The installer could not install uv.' }

    Step 2 'The installer installs VS Code.'
    if (-not (Have 'code')) {
        $arch = if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64') { 'arm64' } else { 'x64' }
        $setup = Join-Path $env:TEMP 'VSCodeUserSetup.exe'
        # -UseBasicParsing: Dec 2025 update (CVE-2025-54100) asks before IE-engine parsing, Enter = cancel
        Invoke-WebRequest -UseBasicParsing "https://update.code.visualstudio.com/latest/win32-$arch-user/stable" -OutFile $setup
        Start-Process $setup -ArgumentList '/VERYSILENT', '/NORESTART', '/MERGETASKS=!runcode' -Wait
        Refresh-Path
    }
    if (-not (Have 'code')) { throw 'The installer could not install VS Code.' }

    Step 3 "The installer downloads CEZ Job Finder to $Dir."
    # staging under $Dir => Move-Item stays on one drive; My folders + .data never in zip
    $staging = Join-Path $Dir '.data\install'
    if (Test-Path $staging) { Remove-Item $staging -Recurse -Force }
    New-Item -ItemType Directory -Force $staging | Out-Null
    Invoke-WebRequest -UseBasicParsing $ZipUrl -OutFile "$staging\jobs.zip"
    Expand-Archive "$staging\jobs.zip" $staging
    Get-ChildItem -Force "$staging\jobs-main" | ForEach-Object {
        $dest = Join-Path $Dir $_.Name
        if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }
        Move-Item $_.FullName $dest
    }
    Remove-Item $staging -Recurse -Force
    # private, kept by updates; the side bar + `jobs.py ai` read it
    Set-Content -Path (Join-Path $Dir '.data\ai') -Value $Ai -Encoding ascii

    Step 4 'The installer sets up CEZ Job Finder.'
    # .venv on python.org's signed Python first: Smart App Control blocked uv's own (os error 4551);
    # no signed one to be had => uv sync below makes it the usual way
    powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Dir 'app\install\venv-windows.ps1') $Dir
    Push-Location $Dir
    uv sync --quiet
    Pop-Location
    Check 'set up CEZ Job Finder'
    # uv sync above may have made .venv => its launcher swapped for the signed one (no-op if done)
    powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Dir 'app\install\venv-windows.ps1') $Dir

    Step 5 'The installer adds the AI panel to VS Code.'
    # AI panel, Job Finder's side bar (plain lines). Fails => the AI panel alone
    Push-Location $Dir
    uv run app/jobs.py window-setup
    $setupFailed = $LASTEXITCODE
    Pop-Location
    if ($setupFailed) {
        if ($AiExtension) {
            cmd /c "code --install-extension $AiExtension --force >nul 2>&1"
            Check 'add the AI panel to VS Code'
        }
    }

    $start = Join-Path $Dir 'app\install\start-windows.bat'
    Push-Location $Dir
    uv run app/jobs.py desktop-icon
    $iconFailed = $LASTEXITCODE
    Pop-Location
    if ($iconFailed) { throw 'The installer could not put the CEZ Job Finder icon on your Desktop.' }

    # "Done" only once the window is on its way: closing this window earlier stopped the start
    Write-Host "`nCEZ Job Finder now opens. Keep this window open until it shows." -ForegroundColor Cyan
    if (-not $env:JOBS_NO_LAUNCH) { & $start }
    Write-Host "`nThe installation is complete. You can close this window." -ForegroundColor Green
    if (-not (Test-Path (Join-Path $Dir 'My Settings\Search settings.yml'))) {  # set up before => no form, no such buttons
        Write-Host 'CEZ Job Finder is on the left of VS Code:'
        Write-Host "  1. $SignIn"
        Write-Host '  2. Fill in the page on the left. Then click its yellow button to put your answers in the chat.'
    }
    Write-Host 'Next time, click the CEZ Job Finder icon on the left of VS Code, or double-click "CEZ Job Finder" on your Desktop.'
} catch {
    Write-Host "`nThe installation stopped. $($_.Exception.Message)" -ForegroundColor Red
    Write-Host 'Do the same steps again. If it fails two times, send a photo of this window to the person who gave you CEZ Job Finder.'
    if ([Console]::IsInputRedirected) { exit 1 }  # no window to keep open
    Read-Host 'Press Enter to close this window'
}
