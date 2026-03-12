@echo off
setlocal

set "PROJECT_DIR=%~dp0"
set "LOG_DIR=%PROJECT_DIR%logs"
if not exist "%LOG_DIR%" mkdir "%LOG_DIR%"
set "LOG_FILE=%LOG_DIR%\launcher_stop.log"

echo ================================================ > "%LOG_FILE%"
echo STOP %date% %time% >> "%LOG_FILE%"
echo Project: %PROJECT_DIR% >> "%LOG_FILE%"
echo ================================================ >> "%LOG_FILE%"

where docker >nul 2>&1
if errorlevel 1 (
  echo [ERROR] Docker no esta disponible.
  echo [ERROR] docker no encontrado >> "%LOG_FILE%"
  pause
  exit /b 1
)

cd /d "%PROJECT_DIR%"
echo [INFO] Ejecutando: docker compose down >> "%LOG_FILE%"
docker compose down >> "%LOG_FILE%" 2>&1

echo Listo. Contenedor detenido.
timeout /t 2 /nobreak >nul
exit /b 0
