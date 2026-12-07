@echo off
chcp 65001 >nul
cd /d %~dp0
if "%~1"=="" (
  python mgd_auto.py users
  echo.
  echo usage: run.bat  [users^|login^|state^|auto^|in^|out^|daemon^|paper]
  echo e.g.:   run.bat auto --dry
) else (
  python mgd_auto.py %*
)
pause
