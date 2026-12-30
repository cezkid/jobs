#!/bin/bash
# Says what the runner already holds, then removes what a new computer would not have.
set -u
say() { printf '%s\n' "$*"; }
say "system: $(uname -a)"
for tool in uv code winget python python3 node git; do say "preinstalled $tool: $(command -v "$tool" || echo none)"; done
if [ "${RUNNER_OS}" = Windows ]; then
  powershell -NoProfile -Command '
    [Environment]::OSVersion.Version.ToString()
    (Get-CimInstance Win32_OperatingSystem).Caption
    Get-ChildItem HKLM:\SOFTWARE\Python\PythonCore, HKCU:\SOFTWARE\Python\PythonCore -ErrorAction SilentlyContinue | ForEach-Object { "registered Python " + $_.PSChildName }
    Remove-Item HKLM:\SOFTWARE\Python\PythonCore, HKCU:\SOFTWARE\Python\PythonCore -Recurse -Force -ErrorAction SilentlyContinue
    Get-Command uv -All -ErrorAction SilentlyContinue | ForEach-Object { Remove-Item $_.Source -Force; "removed " + $_.Source }
    foreach ($scope in "Machine", "User") {
      $kept = [Environment]::GetEnvironmentVariable("Path", $scope) -split ";" | Where-Object { $_ -notmatch "Python" }
      [Environment]::SetEnvironmentVariable("Path", $kept -join ";", $scope)
    }
    Set-ExecutionPolicy Restricted -Scope LocalMachine -Force -ErrorAction SilentlyContinue
    "execution policy " + (Get-ExecutionPolicy -Scope LocalMachine)'
else
  sw_vers
  while command -v uv >/dev/null; do say "removed $(command -v uv)"; sudo rm -f "$(command -v uv)"; hash -r; done
  if command -v code >/dev/null; then say "removed $(command -v code)"; sudo rm -f "$(command -v code)"; fi
  sudo rm -rf "/Applications/Visual Studio Code.app"
  # a new Mac has no Python: uv fetches its own, never the runner's
  echo "UV_PYTHON_PREFERENCE=only-managed" >> "$GITHUB_ENV"
fi
