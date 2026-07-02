@echo off
cd /d "%~dp0.."
".venv\Scripts\python.exe" ".\code\bci_gui_lsl_receiver.py" --stream-name obci_eeg1 --freqs "9.25,11.25,13.25,9.75,11.75,13.75,10.25,12.25,14.25,10.75,12.75,14.75" --commands "1,2,3,4,5,6,7,8,9,0,star,hash" --log ".\logs\gui_lsl\gui_lsl_cca_log_12freq.csv"
pause
