@echo off
setlocal

if not defined MAYA_PATH set "MAYA_PATH=C:\Program Files\Autodesk\Maya2025\bin"
set "MAYAPY=%MAYA_PATH%\mayapy.exe"
set "SCRIPT_DIR=%~dp0"

if not exist "%MAYAPY%" (
    echo Error: mayapy.exe was not found at "%MAYAPY%".
    echo Set MAYA_PATH to the Maya bin directory and try again.
    if not "%NO_PAUSE%"=="1" pause
    exit /b 1
)

if not exist "%SCRIPT_DIR%config.py" (
    echo Error: maya\config.py was not found.
    echo Launch Command Deck once to create it from config.example.py.
    if not "%NO_PAUSE%"=="1" pause
    exit /b 1
)

if not exist "%SCRIPT_DIR%maya_alembic_exporter.py" (
    echo Error: maya_alembic_exporter.py was not found.
    if not "%NO_PAUSE%"=="1" pause
    exit /b 1
)

chcp 65001 >nul
set PYTHONIOENCODING=utf-8

echo Starting Maya Alembic export...
echo Maya Python: "%MAYAPY%"
echo Exporter: "%SCRIPT_DIR%maya_alembic_exporter.py"
echo.

"%MAYAPY%" "%SCRIPT_DIR%maya_alembic_exporter.py"
set EXPORT_ERROR=%ERRORLEVEL%

echo.
if not "%EXPORT_ERROR%"=="0" (
    echo Export process returned error code %EXPORT_ERROR%.
) else (
    echo Export process completed successfully.
)

if not "%NO_PAUSE%"=="1" pause
exit /b %EXPORT_ERROR%
