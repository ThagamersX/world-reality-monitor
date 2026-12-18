@echo off
rem ==========================================================
rem  Globe Watch Now video-maker: eenmalig installeren (gratis, ongeveer 800 MB)
rem ==========================================================
cd /d "%~dp0"
echo [1/3] Programma's installeren...
python -m pip install --upgrade -r requirements.txt
if errorlevel 1 goto fout
echo Natuurlijke stem (Kokoro) installeren...
python -m pip install --upgrade kokoro-onnx
if errorlevel 1 echo [LET OP] Kokoro lukte niet. De video-maker gebruikt dan de reservestem.
echo.
echo [2/3] Stemmen downloaden (ongeveer 450 MB, even geduld)...
python installeer_stemmen.py
if errorlevel 1 goto fout
echo.
echo [3/3] Testen...
python -c "import wrm_video_tts as t, wrm_video_render as r; t.Speaker(); r.ffmpeg_exe(); print('[OK] Stem en ffmpeg werken (' + t.Speaker().voice_name + '). Je kunt nu VIDEOS_AUTOMATISCH.bat gebruiken.')"
if errorlevel 1 goto fout
pause
exit /b 0
:fout
echo.
echo [FOUT] Er ging iets mis. Maak een foto of kopie van dit venster en stuur het door.
pause
exit /b 1
