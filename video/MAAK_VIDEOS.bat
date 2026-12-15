@echo off
rem ==========================================================
rem  WRM video-maker: maakt video's van de nieuwste AI-concepten
rem  en opent daarna het keurscherm. Er wordt NIETS geupload.
rem ==========================================================
cd /d "%~dp0"

rem ---- Instellingen (pas aan als je wilt) ----
set AANTAL=3
rem ---------------------------------------------

python maak_videos.py --max %AANTAL% %*
echo.
echo Keurscherm openen... (sluit dit venster als je klaar bent)
python keuren.py
pause
