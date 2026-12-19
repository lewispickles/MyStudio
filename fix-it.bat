@echo off
title My Music Studio - Repair
echo.
echo   My Music Studio - Repair
echo   ------------------------
echo   This checks everything and fixes anything that's broken.
echo   Your songs are safe and won't be touched.
echo.
echo   Close the studio first if it's open.
echo.
pause
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0studio\tools\setup.ps1" %*
if errorlevel 1 (
  echo.
  echo   Something went wrong - see the message above.
  echo   If it keeps failing, run:  fix-it.bat -Rebuild   to rebuild everything from scratch.
)
echo.
pause
