@echo off
setlocal
title SignTalk - Cloudflare Tunnel

echo ==========================================
echo          SIGNTALK - CLOUDFLARE TUNNEL
echo ==========================================
echo.
echo This window will connect your local website
echo at http://127.0.0.1:5000 to Cloudflare.
echo The fixed URL is https://signtalk.com.vn when configured.
echo.
echo IMPORTANT:
echo 1. Start your SignTalk/Flask website first.
echo 2. Keep the Flask window running.
echo 3. Anyone may be able to access the public website.
echo.

set "CF="

where cloudflared.exe >nul 2>nul
if not errorlevel 1 set "CF=cloudflared.exe"

if not defined CF if exist "%ProgramFiles%\Cloudflare\cloudflared.exe" set "CF=%ProgramFiles%\Cloudflare\cloudflared.exe"
if not defined CF if exist "%ProgramFiles(x86)%\Cloudflare\cloudflared.exe" set "CF=%ProgramFiles(x86)%\Cloudflare\cloudflared.exe"
if not defined CF if exist "%ProgramData%\chocolatey\bin\cloudflared.exe" set "CF=%ProgramData%\chocolatey\bin\cloudflared.exe"
if not defined CF if exist "%LocalAppData%\Programs\cloudflared\cloudflared.exe" set "CF=%LocalAppData%\Programs\cloudflared\cloudflared.exe"

if not defined CF (
  echo ERROR: Windows could not find cloudflared.exe.
  echo.
  echo Open Settings ^> Apps ^> Installed apps and check the Cloudflared entry.
  echo If possible, locate cloudflared.exe in File Explorer.
  echo Then place this BAT file in the same folder as cloudflared.exe and run it again.
  echo.
  pause
  exit /b 1
)

set "CONFIG=%USERPROFILE%\.cloudflared\config.yml"
if not exist "%CONFIG%" goto missing_fixed_config

echo Found Cloudflared: "%CF%"
echo.
echo Starting the fixed domain: https://signtalk.com.vn
echo Keep this window open while people are using SignTalk.
echo Press Ctrl+C to stop the tunnel.
echo.
"%CF%" tunnel --config "%CONFIG%" run signtalk
if errorlevel 1 goto tunnel_failed
goto tunnel_stopped

:missing_fixed_config
echo ERROR: Cloudflare Tunnel config was not found:
echo "%CONFIG%"
echo.
echo [1] Start a temporary public URL (random trycloudflare.com address)
echo [2] Exit and follow the fixed-domain setup in README.md
set "QUICK_TUNNEL_CHOICE=2"
set /p "QUICK_TUNNEL_CHOICE=Choose 1 or 2 (default 2): "
if "%QUICK_TUNNEL_CHOICE%"=="1" goto start_quick_tunnel
echo No tunnel started. Follow README.md to configure the fixed domain.
pause
exit /b 0

:start_quick_tunnel
echo.
echo Starting a temporary public tunnel to http://127.0.0.1:5000
echo The URL is temporary. Anyone with it may access the website.
echo Press Ctrl+C to stop the tunnel.
echo.
"%CF%" tunnel --url http://127.0.0.1:5000
if errorlevel 1 goto tunnel_failed
goto tunnel_stopped

:tunnel_failed
echo.
echo ERROR: Cloudflared could not keep the tunnel running. See the error above.
pause
exit /b 1

:tunnel_stopped
echo.
echo Tunnel has stopped.
pause
