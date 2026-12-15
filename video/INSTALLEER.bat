@echo off
rem ==========================================================
rem  WRM video-maker: eenmalig installeren (gratis, ongeveer 200 MB)
rem ==========================================================
cd /d "%~dp0"
echo [1/3] Programma's installeren...
python -m pip install --upgrade -r requirements.txt
if errorlevel 1 goto fout
echo.
echo [2/3] Vlaamse stem downloaden (nl_BE-nathalie-medium, ongeveer 60 MB)...
python -m piper_tts.download_voices --download-dir stemmen nl_BE-nathalie-medium
if errorlevel 1 goto fout
echo.
echo [3/3] Testen...
python -c "import wrm_video_tts as t, wrm_video_render as r; t.Speaker(); r.ffmpeg_exe(); print('[OK] Stem en ffmpeg werken. Je kunt nu MAAK_VIDEOS.bat gebruiken.')"
if errorlevel 1 goto fout
pause
exit /b 0
:fout
echo.
echo [FOUT] Er ging iets mis. Maak een foto of kopie van dit venster en stuur het door.
pause
exit /b 1
