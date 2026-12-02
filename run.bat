@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv (
  echo تجهيز البيئة لأول مرة...
  python -m venv .venv || (echo لم يتم العثور على Python. ثبته من python.org & pause & exit /b 1)
  .venv\Scripts\python -m pip install -r requirements.txt || (pause & exit /b 1)
)
.venv\Scripts\python app.py
pause
