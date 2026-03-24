@echo off
setlocal
cd /d "%~dp0lavalink"
set "LAVALINK_COMPAT_VERSION=4.2.2"
set "YOUTUBE_PLUGIN_VERSION=1.18.0"

if not exist Lavalink.jar (
  echo Lavalink.jar not found in %cd%
  echo Download the Mafic-compatible build:
  echo https://github.com/lavalink-devs/Lavalink/releases/download/%LAVALINK_COMPAT_VERSION%/Lavalink.jar
  pause
  exit /b 1
)

if not exist "plugins" mkdir "plugins"
for %%F in (plugins\youtube-plugin-*.jar) do (
  echo %%~nxF | findstr /i /c:"youtube-plugin-%YOUTUBE_PLUGIN_VERSION%.jar" >nul
  if errorlevel 1 (
    echo Removing old YouTube plugin: %%~nxF
    del /f /q "%%F"
  )
)

if exist "..\.env" (
  for /f "usebackq eol=# tokens=1,* delims==" %%A in ("..\.env") do (
    if /i "%%A"=="LAVALINK_PORT" set "LAVALINK_PORT=%%B"
    if /i "%%A"=="LAVALINK_BIND_ADDRESS" set "LAVALINK_BIND_ADDRESS=%%B"
    if /i "%%A"=="LAVALINK_PASSWORD" set "LAVALINK_PASSWORD=%%B"
    if /i "%%A"=="YOUTUBE_REFRESH_TOKEN" set "YOUTUBE_REFRESH_TOKEN=%%B"
    if /i "%%A"=="YOUTUBE_POTOKEN" set "YOUTUBE_POTOKEN=%%B"
    if /i "%%A"=="YOUTUBE_VISITOR_DATA" set "YOUTUBE_VISITOR_DATA=%%B"
  )
)

for /f "tokens=3" %%v in ('java -version 2^>^&1 ^| findstr /i "version"') do set "JAVA_VERSION=%%~v"
set "JAVA_VERSION=%JAVA_VERSION:"=%"
for /f "tokens=1 delims=." %%m in ("%JAVA_VERSION%") do set "JAVA_MAJOR=%%m"
if not defined JAVA_MAJOR (
  echo Could not detect Java version. Install Java 17+ and retry.
  pause
  exit /b 1
)
if %JAVA_MAJOR% LSS 17 (
  echo Java 17+ is required for Lavalink v4. Current version: %JAVA_VERSION%
  echo Install Temurin 17 and run this file again.
  pause
  exit /b 1
)

echo Recommended Lavalink version for DAVE/E2EE: %LAVALINK_COMPAT_VERSION%
echo Required youtube-plugin version: %YOUTUBE_PLUGIN_VERSION%
if not defined YOUTUBE_REFRESH_TOKEN (
  echo Note: YOUTUBE_REFRESH_TOKEN is empty. Lavalink should print a Google device-login URL on first OAuth startup.
)
if not defined YOUTUBE_POTOKEN (
  echo Note: YOUTUBE_POTOKEN is empty. If YouTube playback fails, set YOUTUBE_POTOKEN and YOUTUBE_VISITOR_DATA in .env.
)
set "JAVA_TOOL_OPTIONS=%JAVA_TOOL_OPTIONS% -Duser.language=en -Duser.country=US"
echo Starting Lavalink from %cd%...
java -jar Lavalink.jar

pause
