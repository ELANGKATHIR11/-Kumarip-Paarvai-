@echo off
setlocal

set PYTHON_EXE=%USERPROFILE%\miniconda3\envs\dgpu-core\python.exe
if not exist "%PYTHON_EXE%" (
    set PYTHON_EXE=python
)

echo Starting KKH-25 FastAPI Backend on http://127.0.0.1:8000 ...
start "KKH-25 FastAPI Backend" cmd /k ""%PYTHON_EXE%" -m uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload"

echo Starting KKH-25 Angular 22 + React 19 GIS Frontend on http://127.0.0.1:3000 ...
start "KKH-25 Frontend Shell" cmd /k "npm run dev"
