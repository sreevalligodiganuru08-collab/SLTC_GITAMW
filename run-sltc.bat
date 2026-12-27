@echo off
rem Starts the SLTC portal: Django backend (127.0.0.1:8000) and the React
rem frontend (127.0.0.1:5173), each in its own window, then opens the site.
rem Double-click this file, or run:  run-sltc.bat
rem To stop the app, close the "SLTC Backend" and "SLTC Frontend" windows.
setlocal
cd /d "%~dp0"
set "FRONTEND_URL=http://127.0.0.1:5173/"

echo.
echo ===== SLTC Portal =====
echo.

rem ---- MySQL --------------------------------------------------------------
sc query MySQL80 | find "RUNNING" >nul
if errorlevel 1 (
  echo [!] The MySQL80 service is not running.
  echo     Start it from an administrator terminal:  net start MySQL80
  echo.
  pause
  exit /b 1
)

rem ---- Backend ------------------------------------------------------------
curl.exe -s -o nul --max-time 3 http://127.0.0.1:8000/api/auth/me/
if errorlevel 1 (
  echo Starting backend on http://127.0.0.1:8000 ...
  start "SLTC Backend" /d "%~dp0backend" cmd /k python manage.py runserver 127.0.0.1:8000
) else (
  echo Backend is already running on http://127.0.0.1:8000
)

rem ---- Frontend -----------------------------------------------------------
curl.exe -s -o nul --max-time 3 %FRONTEND_URL%
if errorlevel 1 (
  netstat -ano | findstr "LISTENING" | findstr ":5173 " >nul
  if not errorlevel 1 (
    echo [!] Port 5173 is already used by another program that is not this site.
    echo     Close the old frontend window, then run this file again.
    echo.
    pause
    exit /b 1
  )
  echo Starting frontend on %FRONTEND_URL% ...
  start "SLTC Frontend" /d "%~dp0" cmd /k npx vite --host 127.0.0.1 --port 5173 --strictPort
) else (
  echo Frontend is already running on %FRONTEND_URL%
)

rem ---- Wait until both answer (up to about 2 minutes) -------------------------
echo.
echo Waiting for the servers to be ready...
set /a TRIES=0
:wait
set /a TRIES+=1
curl.exe -s -o nul --max-time 3 http://127.0.0.1:8000/api/auth/me/ || goto notyet
curl.exe -s -o nul --max-time 3 %FRONTEND_URL% || goto notyet
goto ready
:notyet
if %TRIES% geq 60 goto failed
ping -n 3 127.0.0.1 >nul
goto wait

:ready
echo.
echo ==========================================
echo   SLTC Portal is running:
echo   %FRONTEND_URL%
echo ==========================================
echo.
if /i not "%~1"=="nobrowser" start "" %FRONTEND_URL%
echo To stop the app, close the "SLTC Backend" and "SLTC Frontend" windows.
echo.
if /i not "%~1"=="nobrowser" pause
exit /b 0

:failed
echo.
echo [!] The servers did not start in time. Check the "SLTC Backend" and
echo     "SLTC Frontend" windows for error messages.
echo.
if /i not "%~1"=="nobrowser" pause
exit /b 1
