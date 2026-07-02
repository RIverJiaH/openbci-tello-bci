@echo off
cd /d "%~dp0.."
".venv\Scripts\python.exe" ".\code\bci_gui_lsl_receiver.py" --stream-name obci_eeg1 --freqs "8,10,12,15" --commands "forward_or_takeoff,turn_left,turn_right,back_or_land" --log ".\logs\gui_lsl\gui_lsl_cca_log_4freq.csv"
pause
