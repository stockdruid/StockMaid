@echo off
setlocal

set GPTSOVITS_DIR=C:\Users\User\Downloads\GPT-SoVITS
set MAID_DIR=C:\PersonalFolder\Project_clef\Maid

echo [1/3] Starting GPT-SoVITS api_v2...
start "GPT-SoVITS" /min cmd /c "cd /d %GPTSOVITS_DIR% && venv\Scripts\python.exe api_v2.py -a 127.0.0.1 -p 9880 -c GPT_SoVITS/configs/tts_infer.yaml"

echo [2/3] Waiting for GPT-SoVITS to load models (20s)...
timeout /t 20 /nobreak >nul

echo [3/3] Starting Maid backend...
start "Maid Backend" /min cmd /c "cd /d %MAID_DIR%\dist\maid_backend && maid_backend.exe"

timeout /t 4 /nobreak >nul

echo Starting Electron frontend...
cd /d %MAID_DIR%\frontend
call npm start

endlocal
