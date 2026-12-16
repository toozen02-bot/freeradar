@echo off
chcp 65001 >nul
cd /d "%~dp0"
python -c "import starlette, uvicorn, httpx" 2>nul || (
  echo Встановлюю залежності...
  python -m pip install -r requirements.txt
)
python run.py
pause
