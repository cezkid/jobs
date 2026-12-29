@echo off
cd /d "%~dp0..\.."
set "PATH=%USERPROFILE%\.local\bin;%LOCALAPPDATA%\Programs\Microsoft VS Code\bin;%PATH%"
:: the sign that the start runs, until the side tab is up
start "" /b powershell -NoProfile -ExecutionPolicy Bypass -File app\install\starting-windows.ps1 >nul 2>&1
:: venv-windows.ps1: .venv on a signed Python, else Smart App Control blocks it. Its signature checks are
:: slow: before the side tab only when Python does not start
set "VENV=powershell -NoProfile -ExecutionPolicy Bypass -File app\install\venv-windows.ps1"
:: one line: update swaps this file mid-run, cmd re-reads it by byte offset
(uv run python -c "" >nul 2>&1 || %VENV%) & (uv run app/jobs.py launch && (%VENV% & uv run app/jobs.py update & exit /b 0)) & (type nul >.data\start-done) 2>nul & %VENV% & uv run app/jobs.py update & powershell -NoProfile -Command "[void](New-Object -ComObject WScript.Shell).Popup('CEZ Job Finder could not open VS Code. Open VS Code, then click the CEZ Job Finder icon on its left.', 0, 'CEZ Job Finder', 48)" & exit /b 0
