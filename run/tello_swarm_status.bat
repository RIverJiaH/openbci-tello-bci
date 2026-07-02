@echo off
cd /d "%~dp0.."
echo Edit this file and replace IPs with your three Tello EDU/router IPs if needed.
".venv\Scripts\python.exe" ".\code\tello_three_drone_control.py" swarm status --ips "192.168.10.101,192.168.10.102,192.168.10.103"
pause
