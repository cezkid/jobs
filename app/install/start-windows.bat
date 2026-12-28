@echo off
cd /d "%~dp0..\.."
set "PATH=%USERPROFILE%\.local\bin;%LOCALAPPDATA%\Programs\Microsoft VS Code\bin;%PATH%"
:: one line: update swaps this file mid-run, cmd re-reads it by byte offset
:: venv-windows.ps1: .venv on a signed Python, else Smart App Control blocks it
powershell -NoProfile -ExecutionPolicy Bypass -File app\install\venv-windows.ps1 & (uv run app/jobs.py launch && (uv run app/jobs.py update & exit /b 0)) & uv run app/jobs.py update & powershell -NoProfile -Command "[void](New-Object -ComObject WScript.Shell).Popup('CEZ Job Finder could not open VS Code. Open VS Code, then click the CEZ Job Finder icon on its left.', 0, 'CEZ Job Finder', 48)" & exit /b 0
