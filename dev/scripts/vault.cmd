@echo off
rem Runs a command on your real vault, for example: vault.cmd stats
setlocal
set "VAULT_DB=%~dp0data\vault.db"
set "VAULT_WEB=%~dp0program\web"
"%~dp0program\python\Scripts\vault.exe" %*
exit /b %errorlevel%
