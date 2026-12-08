@echo off
rem One-time: connect to your Twitch channel so Start Streaming copies the live YouTube title to Twitch.
rem Before running: copy twitch_app.example.json to twitch_app.json and paste your Twitch app's Client ID and Secret.
cd /d "%~dp0"
if not exist twitch_app.json (
    echo First copy twitch_app.example.json to twitch_app.json and paste your Twitch app's Client ID and Client Secret into it.
    pause
    exit /b 1
)
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 -I twitch_sync.py auth
) else (
    python -I twitch_sync.py auth
)
echo.
pause
