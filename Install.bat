@echo off
rem Advance OBS installer.
rem   Double-click: the installer window (installer.ps1). It does every chore by itself:
rem     - a git clone: gets the newest files from GitHub first
rem     - installs what is missing (OBS Studio, Python, FFmpeg) with winget
rem     - at Install: downloads the 2 OBS plugins (tested builds, checksum checked), sets up OBS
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
