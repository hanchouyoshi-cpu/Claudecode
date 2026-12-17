@echo off
rem Meeting AI Assistant - first time setup
cd /d %~dp0
py -3.12 --version >nul 2>&1
if errorlevel 1 (
  echo [NG] Python 3.12 not found. Install Python 3.12 from python.org first.
  pause
  exit /b 1
)
if not exist .venv (
  py -3.12 -m venv .venv
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
if errorlevel 1 (
  echo [NG] pip install failed. Check proxy / network settings.
  pause
  exit /b 1
)
if not exist .env (
  copy .env.example .env >nul
  echo [INFO] .env created. Paste your OPENAI_API_KEY and save.
  notepad .env
)
python check_setup.py
pause
