@echo off
rem ==========================================================
rem  Globe Watch Now video-maker - AUTOMATISCH
rem  Kijkt elke 10 minuten of de scanner nieuwe AI-concepten heeft
rem  en maakt er video's van. Het keurscherm staat open op
rem  http://127.0.0.1:8090. Er wordt NIETS geupload.
rem  Laat START_LOKAAL.bat ook draaien (die maakt de concepten).
rem ==========================================================
cd /d "%~dp0"

rem ---- Instellingen (pas aan als je wilt) ----
set MINUTEN=10
set AANTAL=3
set WRM_OLLAMA_MODEL=qwen3.5:4b
rem Beelden uit de bronnen (Telegram, Bluesky, nieuwssites) gebruiken: 1 = ja, 0 = nee
set WRM_BRONBEELDEN=1
set WRM_NIEUWSFOTOS=1
set WRM_ANALYSE=1
rem ---------------------------------------------

start "Keurscherm video's (niet sluiten)" /min python keuren.py
python maak_videos.py --loop %MINUTEN% --max %AANTAL%
pause
