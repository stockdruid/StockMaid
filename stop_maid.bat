@echo off
echo Stopping Maid services...
taskkill /FI "WINDOWTITLE eq GPT-SoVITS*" /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq Maid Backend*" /F >nul 2>&1
taskkill /IM electron.exe /F >nul 2>&1
echo Done.
timeout /t 2 >nul
