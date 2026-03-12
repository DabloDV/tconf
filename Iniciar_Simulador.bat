@echo off
setlocal

REM ===== Paths =====
set "PROJECT_DIR=%~dp0"
set "LOG_DIR=%PROJECT_DIR%logs"
if not exist "%LOG_DIR%" mkdir "%LOG_DIR%"
set "LOG_FILE=%LOG_DIR%\launcher_start.log"

echo ================================================ > "%LOG_FILE%"
echo START %date% %time% >> "%LOG_FILE%"
echo Project: %PROJECT_DIR% >> "%LOG_FILE%"
echo ================================================ >> "%LOG_FILE%"

REM ===== Check docker =====
where docker >nul 2>&1
if errorlevel 1 goto ERR_NO_DOCKER

REM ===== Choose compose command =====
docker compose version >nul 2>&1
if errorlevel 1 (
  set "COMPOSE=docker-compose"
) else (
  set "COMPOSE=docker compose"
)

REM ===== Check daemon =====
docker info >nul 2>&1
if errorlevel 1 goto START_DOCKER_DESKTOP

goto UP

:START_DOCKER_DESKTOP
echo Docker Desktop no parece estar corriendo. Intentando abrirlo...
echo [INFO] Docker daemon no responde. Abriendo Docker Desktop... >> "%LOG_FILE%"

if exist "%ProgramFiles%\Docker\Docker\Docker Desktop.exe" (
  start "" "%ProgramFiles%\Docker\Docker\Docker Desktop.exe"
) else (
  echo [WARN] No encontre Docker Desktop en %ProgramFiles%. Abre Docker Desktop manualmente. >> "%LOG_FILE%"
)

echo Esperando a que Docker este listo (max 180s)...
set /a WAIT_SECS=0

:WAIT_LOOP
timeout /t 3 /nobreak >nul
set /a WAIT_SECS=WAIT_SECS+3

docker info >nul 2>&1
if errorlevel 1 (
  if %WAIT_SECS% GEQ 180 goto ERR_DOCKER_TIMEOUT
  goto WAIT_LOOP
)

goto UP

:UP
cd /d "%PROJECT_DIR%"

echo [INFO] Ejecutando: %COMPOSE% up -d --build >> "%LOG_FILE%"
%COMPOSE% up -d --build >> "%LOG_FILE%" 2>&1
if errorlevel 1 goto ERR_COMPOSE_UP

REM ===== Wait for Streamlit to respond =====
echo Esperando a que la app responda en http://localhost:8501 ...
echo [INFO] Esperando endpoint localhost:8501 (max 60s) >> "%LOG_FILE%"

set /a WAIT_WEB=0

:WAIT_WEB_LOOP
powershell -NoProfile -Command ^
  "try { $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 http://localhost:8501; exit 0 } catch { exit 1 }" >nul 2>&1

if errorlevel 1 (
  timeout /t 2 /nobreak >nul
  set /a WAIT_WEB=WAIT_WEB+2
  if %WAIT_WEB% GEQ 60 goto OPEN_BROWSER
  goto WAIT_WEB_LOOP
)

:OPEN_BROWSER
echo Abriendo la aplicacion en el navegador...
echo [INFO] Abriendo navegador en http://localhost:8501 >> "%LOG_FILE%"
cmd /c start "" "http://localhost:8501"

echo [OK] App iniciada. >> "%LOG_FILE%"
echo Listo. Para cerrar: doble click en Detener_Simulador.bat
timeout /t 2 /nobreak >nul
exit /b 0

:ERR_NO_DOCKER
echo [ERROR] Docker no esta instalado o no esta en PATH.
echo Instala Docker Desktop y reintenta.
echo [ERROR] docker no encontrado >> "%LOG_FILE%"
pause
exit /b 1

:ERR_DOCKER_TIMEOUT
echo [ERROR] Docker no quedo listo despues de 180 segundos.
echo Abre Docker Desktop, espera que termine de iniciar y reintenta.
echo [ERROR] Timeout esperando docker info >> "%LOG_FILE%"
pause
exit /b 2

:ERR_COMPOSE_UP
echo [ERROR] Fallo el comando de compose.
echo Revisa el log: %LOG_FILE%
pause
exit /b 3
