@echo off
rem One-time: connect to your Kick channel so Start Streaming copies the live YouTube title to Kick.
rem Before running: copy kick_app.example.json to kick_app.json and paste your Kick app's Client ID and Secret.
cd /d "%~dp0"
if not exist kick_app.json (
    echo First copy kick_app.example.json to kick_app.json and paste your Kick app's Client ID and Client Secret into it.
    pause
    exit /b 1
)
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 -I kick_sync.py auth
) else (
    python -I kick_sync.py auth
)
echo.
pause
