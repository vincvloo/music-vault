@echo off
rem The dev version: http://localhost:8766, with the practice data in dev\data.
title Music Vault DEV - close this window to stop
set "VAULT_DEV=1"
set "VAULT_NO_SCHEDULER=1"
set "VAULT_DB=%~dp0data\vault.db"
cd /d "%~dp0frontend"
if not exist node_modules call npm ci || goto failed
call npm run build || goto failed
cd /d "%~dp0backend"
rem python -m: vault.exe would stay locked and block uv while dev runs
uv run python -m vault.cli serve --host 127.0.0.1 --port 8766 %* && exit /b 0
:failed
pause
exit /b 1
