@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" whatsapp\app.py %*
) else (
  python whatsapp\app.py %*
)
