@echo off
title ClipForge AutoPublisher - Multi-Platform Publisher
cd /d "%~dp0.."
set PYTHONPATH=%cd%\src
set /p video=Drag and drop MP4 file here: 
set /p streamer=Streamer name: 
set /p game=Game title: 
set /p hook=Viral hook text: 
python -m clipforge.cli publish --video %video% --streamer "%streamer%" --game "%game%" --hook "%hook%" --platform all
pause
