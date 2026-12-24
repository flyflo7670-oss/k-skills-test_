@echo off
start "" http://localhost:8790/
python -m http.server 8790 --bind 127.0.0.1 --directory "%~dp0site"
pause
