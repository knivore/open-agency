@echo off
cd /d "%~dp0.."
if not exist ".venv-desktop\Scripts\python.exe" py -3 -m venv .venv-desktop
".venv-desktop\Scripts\python.exe" -c "from importlib.metadata import version; assert version('pywinauto') == '0.6.9' and version('psutil') == '7.2.2'" >nul 2>&1
if errorlevel 1 ".venv-desktop\Scripts\python.exe" -m pip install -r desktop_companion\requirements.txt
if errorlevel 1 (echo Setup failed. Check Python and internet access. & pause & exit /b 1)
start "Agency Desktop Companion" ".venv-desktop\Scripts\pythonw.exe" -m desktop_companion.app
