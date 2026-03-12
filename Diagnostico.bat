@echo off
setlocal

set "PROJECT_DIR=%~dp0"
set "LOG_DIR=%PROJECT_DIR%logs"
if not exist "%LOG_DIR%" mkdir "%LOG_DIR%"

set "OUT=%LOG_DIR%\diagnostico.txt"

echo ================================================ > "%OUT%"
echo DIAGNOSTICO %date% %time% >> "%OUT%"
echo Project: %PROJECT_DIR% >> "%OUT%"
echo ================================================ >> "%OUT%"
echo. >> "%OUT%"

echo ---- DOCKER VERSION ---- >> "%OUT%"
where docker >> "%OUT%" 2>&1
docker --version >> "%OUT%" 2>&1
echo. >> "%OUT%"

echo ---- DOCKER INFO ---- >> "%OUT%"
docker info >> "%OUT%" 2>&1
echo. >> "%OUT%"

echo ---- COMPOSE PS ---- >> "%OUT%"
cd /d "%PROJECT_DIR%"
docker compose ps >> "%OUT%" 2>&1
echo. >> "%OUT%"

echo ---- CONTAINER LOGS (ultimas 200 lineas) ---- >> "%OUT%"
docker logs --tail 200 medellin_simulator >> "%OUT%" 2>&1
echo. >> "%OUT%"

echo Diagnostico generado en: %OUT%
pause
exit /b 0
