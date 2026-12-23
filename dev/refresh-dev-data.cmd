@echo off
rem Replaces the dev data with a copy of the app's, without keys, tokens and PIN.
title Refresh the dev data
cd /d "%~dp0backend"
uv run python ..\scripts\refresh_dev_data.py
set "code=%errorlevel%"
if not "%~1"=="--no-pause" pause
exit /b %code%
