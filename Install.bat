@echo off
rem Advance OBS installer.
rem   Double-click: the installer window (installer.ps1) - checks this PC, installs what is missing, sets up OBS.
rem   With options (e.g. Install.bat --yes): the console installer (install.py, options in its header).
rem Your old OBS files are backed up before anything is changed.
cd /d "%~dp0"
if "%~1"=="" (
    start "" powershell.exe -NoProfile -ExecutionPolicy Bypass -STA -WindowStyle Hidden -File "%~dp0installer.ps1"
    exit /b
)
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 -I install.py %*
) else (
    python -I install.py %* || echo Python 3 is needed: https://www.python.org/downloads/  ^(tick "Add python.exe to PATH"^), then run this again.
)
echo.
pause
