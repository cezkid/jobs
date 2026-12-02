# .venv on a signed Python, so Smart App Control lets it run.
# Smart App Control (Windows 11; switched on by a Windows update, 2026-12) blocks a program w/o a
# signature or enough cloud reputation: "Failed to spawn: `python` - An Application Control policy
# has blocked this file. (os error 4551)" => every `uv run` failed, the window opened then closed,
# reinstalling changed nothing. Blocked: the python.exe uv writes into .venv\Scripts (its own
# unsigned launcher), and uv's own Python builds by reputation only - measured on one PC: base
# python.exe allowed, pythonw.exe (daily check) blocked. python.org's builds are signed (Python
# Software Foundation) => .venv made on one + its own signed venv launcher in place of uv's.
# Run by the installer before `uv sync` and by start-windows.bat at each start: uv rewrites the
# launcher whenever it remakes .venv. Fast no-op once done; any failure leaves .venv as it was
# (the start goes on, the next one retries). No admin: per-user Python, PATH left alone.
param([string]$Root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$Venv = Join-Path $Root '.venv'
$Release = 'Python.Python.3.13'  # winget id, installed only when no signed 3.11+ is here

function Signed($file) {
    (Test-Path -LiteralPath $file) -and (Get-AuthenticodeSignature -LiteralPath $file).Status -eq 'Valid'
}
function Launchers($dir) { Join-Path $dir 'Lib\venv\scripts\nt' }
# python.exe, pythonw.exe (daily check) and the venv launchers all signed, or the interpreter is no use
function Usable($dir) {
    $dir -and (Signed (Join-Path $dir 'python.exe')) -and (Signed (Join-Path $dir 'pythonw.exe')) -and
        (Signed (Join-Path (Launchers $dir) 'venvlauncher.exe')) -and (Signed (Join-Path (Launchers $dir) 'venvwlauncher.exe'))
}
function Venv-Home {
    $cfg = Join-Path $Venv 'pyvenv.cfg'
    if (-not (Test-Path -LiteralPath $cfg)) { return $null }
    $m = Select-String -LiteralPath $cfg -Pattern '^\s*home\s*=\s*(.+?)\s*$' | Select-Object -First 1
    if ($m) { $m.Matches[0].Groups[1].Value }
}
# python.org installs register here (PEP 514); uv's own builds don't. Newest usable 3.11+ first.
function Find-Signed {
    $found = foreach ($hive in 'HKCU:', 'HKLM:') {
        Get-ChildItem "$hive\Software\Python\PythonCore" -ErrorAction SilentlyContinue | ForEach-Object {
            if ($_.PSChildName -match '^3\.(\d+)(-arm64)?$' -and [int]$Matches[1] -ge 11) {
                $exe = (Get-ItemProperty (Join-Path $_.PSPath 'InstallPath') -ErrorAction SilentlyContinue).ExecutablePath
                if ($exe -and (Usable (Split-Path $exe))) { [pscustomobject]@{ Minor = [int]$Matches[1]; Exe = $exe } }
            }
        }
    }
    ($found | Sort-Object Minor -Descending | Select-Object -First 1).Exe
}

try {
    $dir = Venv-Home
    if (-not (Usable $dir)) {
        $py = Find-Signed
        if (-not $py -and (Get-Command winget -ErrorAction SilentlyContinue)) {
            winget install --id $Release -e --silent --scope user --accept-package-agreements --accept-source-agreements `
                --override '/quiet InstallAllUsers=0 PrependPath=0 Include_launcher=0 Include_test=0 Shortcuts=0' *> $null
            $py = Find-Signed
        }
        if (-not $py) { exit 0 }  # none to be had: uv's own Python stays (fine while Smart App Control is off)
        Push-Location $Root
        try {
            uv venv --clear --quiet --python $py *> $null
            if ($LASTEXITCODE) { exit 0 }  # window open (files in use) => next start
            uv sync --quiet --python $py *> $null
        } finally { Pop-Location }
        $dir = Venv-Home
        if (-not (Usable $dir)) { exit 0 }
    }
    # uv's launcher (unsigned) -> CPython's own (signed), as `python -m venv` makes it
    foreach ($pair in ('venvlauncher.exe', 'python.exe'), ('venvwlauncher.exe', 'pythonw.exe')) {
        $from = Join-Path (Launchers $dir) $pair[0]
        $to = Join-Path $Venv "Scripts\$($pair[1])"
        if (-not (Test-Path -LiteralPath $to) -or (Get-FileHash -LiteralPath $from).Hash -ne (Get-FileHash -LiteralPath $to).Hash) {
            try { Copy-Item -LiteralPath $from -Destination $to -Force } catch {}  # in use => next start
        }
    }
} catch {}
exit 0
