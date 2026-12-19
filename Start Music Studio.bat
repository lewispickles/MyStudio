@echo off
rem Starts My Music Studio. It opens in your web browser.
cd /d "%~dp0"
if not exist "runtime\venv\Scripts\pythonw.exe" (
  echo The studio isn't installed yet or is damaged. Running the repair tool...
  call "%~dp0fix-it.bat"
)
start "" "runtime\venv\Scripts\pythonw.exe" "studio\launcher.py"
