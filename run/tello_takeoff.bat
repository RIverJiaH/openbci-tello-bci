@echo off
cd /d "%~dp0.."
".venv\Scripts\python.exe" ".\code\tello_three_drone_control.py" single takeoff --yes
pause
