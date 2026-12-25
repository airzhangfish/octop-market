@echo off
chcp 65001 >nul
cd /d "%~dp0"
if "%MARKET_PORT%"=="" set MARKET_PORT=9000
echo Starting Octop Market on port %MARKET_PORT% ...
python app.py
pause
