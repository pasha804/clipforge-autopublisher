@echo off
title ClipForge Studio v2.1 — Desktop Installer
echo ============================================================
echo   Installing ClipForge Studio v2.1 to Local Programs...
echo ============================================================
set "SRC=%~dp0ClipForgeStudio"
set "DEST=%LOCALAPPDATA%\Programs\ClipForgeStudio"

if not exist "%SRC%\ClipForgeStudio.exe" (
    echo [ERROR] ClipForgeStudio folder not found next to this installer!
    pause
    exit /b 1
)

echo Copying application files to "%DEST%"...
xcopy "%SRC%" "%DEST%\" /E /I /Y /Q >nul

echo Creating Desktop & Start Menu shortcuts...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ws = New-Object -ComObject WScript.Shell; ^
   $d = [Environment]::GetFolderPath('Desktop'); ^
   $s = $ws.CreateShortcut($d + '\ClipForge Studio.lnk'); ^
   $s.TargetPath = '%DEST%\ClipForgeStudio.exe'; ^
   $s.WorkingDirectory = '%DEST%'; ^
   $s.Save(); ^
   $sm = [Environment]::GetFolderPath('Programs') + '\ClipForge Studio.lnk'; ^
   $s2 = $ws.CreateShortcut($sm); ^
   $s2.TargetPath = '%DEST%\ClipForgeStudio.exe'; ^
   $s2.WorkingDirectory = '%DEST%'; ^
   $s2.Save();"

echo.
echo [SUCCESS] ClipForge Studio v2.1 installed!
echo - Desktop shortcut created: ClipForge Studio
echo - Permanent user sessions & queue stored in: %LOCALAPPDATA%\ClipForgeStudio
echo.
start "" "%DEST%\ClipForgeStudio.exe"
exit /b 0
