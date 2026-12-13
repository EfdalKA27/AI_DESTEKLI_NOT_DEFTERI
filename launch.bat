@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo NotZeka baslatiliyor...
where py >nul 2>&1
if %errorlevel%==0 (
    py app.py
) else (
    python app.py
)
pause
