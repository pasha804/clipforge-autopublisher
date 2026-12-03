@echo off
title ClipForge AutoPublisher - Account Session Connector
cd /d "%~dp0.."
set PYTHONPATH=%cd%\src
echo ==================================================
echo   CLIPFORGE AUTOPUBLISHER - SESSION CONNECTOR
echo ==================================================
echo [1] Connect YouTube Studio
echo [2] Connect TikTok Studio
echo [3] Connect Instagram
echo [4] Connect All Platforms
set /p choice=Select option (1-4): 
if "%choice%"=="1" python -m clipforge.cli connect --platform youtube
if "%choice%"=="2" python -m clipforge.cli connect --platform tiktok
if "%choice%"=="3" python -m clipforge.cli connect --platform instagram
if "%choice%"=="4" python -m clipforge.cli connect --platform all
pause
