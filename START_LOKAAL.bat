@echo off
rem ==========================================================
rem  World Reality Monitor - gratis op je eigen pc
rem  Scant elke 2 minuten, controleert met een lokaal AI-model
rem  (Ollama) en toont alles op http://127.0.0.1:8080
rem ==========================================================
cd /d "%~dp0"

rem ---- Instellingen (pas aan als je wilt) ----
set MINUTEN=2
set WRM_AI_ENABLED=1
set WRM_AI_PLAN=lokaal
set WRM_OLLAMA_MODEL=qwen3.5:9b
rem Geen AI? Zet WRM_AI_ENABLED hierboven op 0.
rem ---------------------------------------------

echo Eerste ronde...
cd scanner
python main.py --site
cd ..
start "WRM dashboard (niet sluiten)" /min python -m http.server 8080 --bind 127.0.0.1 --directory _site_local
timeout /t 2 >nul
start "" http://127.0.0.1:8080
cd scanner
python main.py --loop %MINUTEN% --site
pause
