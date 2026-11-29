@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
  start "" ".venv\Scripts\pythonw.exe" "%~dp0run_widget.py"
) else (
  start "" pyw "%~dp0run_widget.py"
)
