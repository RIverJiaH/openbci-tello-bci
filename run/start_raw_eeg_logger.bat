@echo off
cd /d "%~dp0.."
".venv\Scripts\python.exe" ".\code\openbci_lsl_raw_logger.py" --stream-name obci_eeg1 --stream-type EEG
pause
