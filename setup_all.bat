@echo off
setlocal enabledelayedexpansion

echo === KKH-25 Panchayat Infrastructure Digital Twin: Bare-Metal Setup (No Docker) ===

set PYTHON_EXE=%USERPROFILE%\miniconda3\envs\dgpu-core\python.exe
if not exist "%PYTHON_EXE%" (
    set PYTHON_EXE=python
)

echo [1/5] Using Python: %PYTHON_EXE%
if not exist backend\.env (
    copy backend\.env.example backend\.env >nul
    "%PYTHON_EXE%" backend\scripts\generate_keys.py >> backend\.env
    echo Created backend\.env with generated RS256 keys. Please set DATABASE_URL in backend\.env.
)

echo [2/5] Installing Python dependencies...
"%PYTHON_EXE%" -m pip install -r backend\requirements-cloud.txt
if errorlevel 1 exit /b 1

echo [3/5] Installing Node.js workspace dependencies...
call npm install
if errorlevel 1 exit /b 1

echo [4/5] Building frontend monorepo (shared-core -> react-gis-studio -> angular-shell)...
call npm run build
if errorlevel 1 exit /b 1

echo [5/5] Running verification tests...
call npm run test
if errorlevel 1 exit /b 1
"%PYTHON_EXE%" -m pytest backend\tests -q
if errorlevel 1 exit /b 1

echo === Setup complete! Run start_all.bat to launch backend and frontend. ===
