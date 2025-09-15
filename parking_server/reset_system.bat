@echo off
title System Reset - Parking Control Server
echo ========================================
echo    Parking Control System Reset
echo ========================================
echo.
echo WARNING: This will delete all data!
echo - All vehicle images
echo - All database records
echo - All event logs
echo.
set /p confirm="Are you sure? (yes/no): "

if /i not "%confirm%"=="yes" (
    echo Reset cancelled.
    pause
    exit /b 0
)

echo.
echo [1/4] Stopping any running servers...
taskkill /F /IM python.exe 2>nul
timeout /t 2 >nul

echo.
echo [2/4] Deleting image files...
if exist "uploads" (
    del /Q uploads\*.jpg 2>nul
    del /Q uploads\*.jpeg 2>nul
    del /Q uploads\*.png 2>nul
    for /d %%i in (uploads\*) do rd /s /q "%%i" 2>nul
    echo Image files deleted.
) else (
    echo No uploads folder found.
)

echo.
echo [3/4] Removing database files...
set db_found=0
if exist "*.db" (
    del /Q *.db
    set db_found=1
)
if exist "*.sqlite" (
    del /Q *.sqlite*
    set db_found=1
)
if %db_found%==1 (
    echo Database files deleted.
) else (
    echo No database files found.
)

echo.
echo [4/4] Creating clean directories...
if not exist "uploads" mkdir uploads
if not exist "templates" mkdir templates

echo.
echo ========================================
echo    System Reset Complete!
echo ========================================
echo.
echo You can now start the server with a clean database.
echo Run: start_server.bat
echo.
pause