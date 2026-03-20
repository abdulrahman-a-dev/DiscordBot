@echo off
setlocal
set "LAVALINK_COMPAT_VERSION=4.2.2"
set "TARGET_DIR=%~dp0lavalink"
set "TARGET_JAR=%TARGET_DIR%\Lavalink.jar"
set "DOWNLOAD_URL=https://github.com/lavalink-devs/Lavalink/releases/download/%LAVALINK_COMPAT_VERSION%/Lavalink.jar"

if not exist "%TARGET_DIR%" (
  mkdir "%TARGET_DIR%"
)

echo Downloading Lavalink v%LAVALINK_COMPAT_VERSION%...
where curl >nul 2>nul
if not errorlevel 1 (
  curl -L "%DOWNLOAD_URL%" -o "%TARGET_JAR%"
) else (
  powershell -NoProfile -ExecutionPolicy Bypass -Command "Invoke-WebRequest -Uri '%DOWNLOAD_URL%' -OutFile '%TARGET_JAR%'"
)

if not exist "%TARGET_JAR%" (
  echo Download failed. URL: %DOWNLOAD_URL%
  pause
  exit /b 1
)
set "JAR_SIZE="
for %%I in ("%TARGET_JAR%") do set "JAR_SIZE=%%~zI"
echo %JAR_SIZE%| findstr /r "^[0-9][0-9]*$" >nul
if errorlevel 1 (
  echo Could not validate downloaded jar size.
  echo File: %TARGET_JAR%
  pause
  exit /b 1
)
if %JAR_SIZE% LSS 1000000 (
  echo Download appears invalid (file too small: %JAR_SIZE% bytes).
  echo URL used: %DOWNLOAD_URL%
  pause
  exit /b 1
)

echo Lavalink installed at: %TARGET_JAR%
echo Next: run_lavalink.bat
pause
