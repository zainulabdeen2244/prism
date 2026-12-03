@echo off
title PRISM - AI App Builder
cd /d "%~dp0"

where python >nul 2>nul
if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Python is not in PATH. Install Python 3.10+ first.
    pause
    exit /b 1
)

if not exist ".env" (
    echo [INFO] No .env found - copying .env.example. Put your GLM_API_KEY in prism\.env
    copy .env.example .env >nul
)

python -c "import fastapi, uvicorn, httpx" 2>nul
if %ERRORLEVEL% NEQ 0 (
    echo [INFO] Installing dependencies...
    python -m pip install -r requirements.txt
)

python main.py
pause
