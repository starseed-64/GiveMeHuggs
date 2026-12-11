@echo off
setlocal
set "APP_DIR=%~dp0"

if exist "%APP_DIR%.venv\Scripts\pythonw.exe" (
    start "" "%APP_DIR%.venv\Scripts\pythonw.exe" "%APP_DIR%hf_downloader.pyw"
    exit /b 0
)

where pythonw >nul 2>&1
if %errorlevel% equ 0 (
    start "" pythonw "%APP_DIR%hf_downloader.pyw"
    exit /b 0
)

where py >nul 2>&1
if %errorlevel% equ 0 (
    start "" pyw "%APP_DIR%hf_downloader.pyw"
    exit /b 0
)

echo Python was not found. Create a .venv or install Python 3.10+ from python.org.
pause
exit /b 1
