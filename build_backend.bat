@echo off
setlocal
cd /d %~dp0

echo Activating venv...
call .venv\Scripts\activate.bat

echo Installing PyInstaller (if missing)...
pip install pyinstaller >nul

echo Cleaning previous build...
rmdir /s /q build 2>nul
rmdir /s /q dist\maid_backend 2>nul

echo Building maid_backend (onedir)...
pyinstaller backend.spec --noconfirm

if errorlevel 1 (
    echo Build FAILED.
    pause
    exit /b 1
)

echo.
echo Build OK. Output: dist\maid_backend\maid_backend.exe
echo.
pause
