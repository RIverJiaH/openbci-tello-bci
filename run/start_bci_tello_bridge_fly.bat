@echo off
cd /d "%~dp0.."
".venv\Scripts\python.exe" ".\code\bci_tello_bridge.py" --land-on-exit --log ".\logs\gui_lsl\gui_lsl_cca_log_4freq.csv"
pause
