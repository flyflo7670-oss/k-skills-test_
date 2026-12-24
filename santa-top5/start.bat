@echo off
start "" http://localhost:8780/
python -m http.server 8780 --bind 127.0.0.1 --directory "%~dp0site"
pause
