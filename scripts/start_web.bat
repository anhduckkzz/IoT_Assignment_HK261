@echo off
rem Double-click or run: scripts\start_web.bat [-Gateway] [-Replay]
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_web.ps1" %*
