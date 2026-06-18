@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Local environment not found. Running setup...
    call setup.bat
    if errorlevel 1 exit /b 1
)

".venv\Scripts\python.exe" app.py
set APP_ERROR=%ERRORLEVEL%

if not "%APP_ERROR%"=="0" (
    echo.
    echo Command Deck exited with error code %APP_ERROR%.
    pause
)

exit /b %APP_ERROR%
