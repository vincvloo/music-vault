@echo off
rem Tests the code, then installs it in the app folder. Your data isn't touched.
title Update Music Vault
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\update-app.ps1"
set "code=%errorlevel%"
if not "%~1"=="--no-pause" pause
exit /b %code%
