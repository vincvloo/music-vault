@echo off
title Music Vault - close this window to stop
call "%~dp0vault.cmd" serve --open
if errorlevel 1 pause
