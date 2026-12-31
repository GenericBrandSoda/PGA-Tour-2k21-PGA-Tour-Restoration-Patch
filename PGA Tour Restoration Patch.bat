@echo off
title PGA Tour Restoration Patch
cd /d "%~dp0"
if not exist "python\python.exe" (
  echo Extract the whole zip first, then run this from the extracted folder.
  pause
  exit /b 1
)
"python\python.exe" -I -B "app\launcher.py"
if errorlevel 1 pause
