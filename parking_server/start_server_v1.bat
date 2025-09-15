@echo off
title Parking Control Server - Modularized System
echo ================================================
echo    Starting Parking Control Server
echo    Modularized Dashboard Management System
echo ================================================
echo.

REM Save current directory
set CURRENT_DIR=%cd%

REM Check virtual environment
if not exist "venv" (
    echo [ERROR] Virtual environment not found!
    echo Creating virtual environment...
    python -m venv venv
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment!
        pause
        exit /b 1
    )
    echo [OK] Virtual environment created
)

REM Activate virtual environment
echo [1/4] Activating virtual environment...
call venv\Scripts\activate
if errorlevel 1 (
    echo [ERROR] Failed to activate virtual environment!
    pause
    exit /b 1
)
echo [OK] Virtual environment activated
echo.

REM Check required module files
echo [2/4] Checking required module files...
set ERROR_FLAG=0

echo Checking core modules...
if not exist "main_server_v1.py" (
    echo [X] main_server_v1.py file not found!
    set ERROR_FLAG=1
) else (
    echo [OK] main_server_v1.py
)

if not exist "ParkingStateManager_v1.py" (
    echo [X] ParkingStateManager_v1.py file not found!
    set ERROR_FLAG=1
) else (
    echo [OK] ParkingStateManager_v1.py
)

if not exist "ViolationDashboardManager_v1.py" (
    echo [X] ViolationDashboardManager_v1.py file not found!
    set ERROR_FLAG=1
) else (
    echo [OK] ViolationDashboardManager_v1.py
)

if not exist "EventDashboardManager_v1.py" (
    echo [X] EventDashboardManager_v1.py file not found!
    set ERROR_FLAG=1
) else (
    echo [OK] EventDashboardManager_v1.py
)

if not exist "FireDashboardManager_v1.py" (
    echo [X] FireDashboardManager_v1.py file not found!
    set ERROR_FLAG=1
) else (
    echo [OK] FireDashboardManager_v1.py
)

REM Check ANPR engine
echo.
echo Checking ANPR engine...
if not exist "anpr\tsanpr.dll" (
    if not exist "tsanpr.dll" (
        if not exist "bin\tsanpr.dll" (
            echo [!] WARNING: tsanpr.dll file not found!
            echo    License plate recognition will not work.
            echo    Please copy tsanpr.dll to the current directory.
        ) else (
            echo [OK] tsanpr.dll found in bin directory
        )
    ) else (
        echo [OK] tsanpr.dll found in root directory
    )
) else (
    echo [OK] tsanpr.dll found in anpr directory
)

REM Check templates
echo.
echo Checking template files...
if not exist "templates" (
    mkdir templates
    echo [+] Created templates folder
)

set TEMPLATE_ERROR=0
if not exist "templates\dashboard_motion.html" (
    echo [!] templates\dashboard_motion.html file not found!
    echo    Main dashboard will use default template.
    set TEMPLATE_ERROR=1
)

if not exist "templates\events_motion.html" (
    echo [!] templates\events_motion.html file not found!
    echo    Events page will use default template.
    set TEMPLATE_ERROR=1
)

if not exist "templates\violations.html" (
    echo [!] templates\violations.html file not found!
    echo    Violations page will use default template.
    set TEMPLATE_ERROR=1
)

if not exist "templates\fire_events.html" (
    echo [!] templates\fire_events.html file not found!
    echo    Fire events page will use default template.
    set TEMPLATE_ERROR=1
)

if %TEMPLATE_ERROR%==0 (
    echo [OK] All template files found
)

if %ERROR_FLAG%==1 (
    echo.
    echo [ERROR] Required module files are missing!
    echo Please ensure all Python modules are in the current directory.
    pause
    exit /b 1
)

echo.
echo [OK] All core modules verified
echo.

REM Create necessary directories
echo [3/4] Creating necessary directories...
if not exist "uploads" (
    mkdir uploads
    echo [+] Created uploads folder
) else (
    echo [OK] uploads folder exists
)

if not exist "violations" (
    mkdir violations
    echo [+] Created violations folder for violation images
) else (
    echo [OK] violations folder exists
)

if not exist "static" (
    mkdir static
    echo [+] Created static folder for assets
) else (
    echo [OK] static folder exists
)

if not exist "logs" (
    mkdir logs
    echo [+] Created logs folder for system logs
) else (
    echo [OK] logs folder exists
)

echo.

REM Install/Check Python packages
echo [4/4] Checking required Python packages...
echo.

REM Create requirements check
python -c "import flask" 2>NUL
if errorlevel 1 (
    echo [!] Flask not installed. Installing...
    pip install flask
    if errorlevel 1 (
        echo [ERROR] Failed to install Flask!
        pause
        exit /b 1
    )
) else (
    echo [OK] Flask
)

python -c "import flask_socketio" 2>NUL
if errorlevel 1 (
    echo [!] Flask-SocketIO not installed. Installing...
    pip install flask-socketio
    if errorlevel 1 (
        echo [ERROR] Failed to install Flask-SocketIO!
        pause
        exit /b 1
    )
) else (
    echo [OK] Flask-SocketIO
)

python -c "import cv2" 2>NUL
if errorlevel 1 (
    echo [!] OpenCV not installed. Installing...
    pip install opencv-python
    if errorlevel 1 (
        echo [ERROR] Failed to install OpenCV!
        pause
        exit /b 1
    )
) else (
    echo [OK] OpenCV
)

python -c "import numpy" 2>NUL
if errorlevel 1 (
    echo [!] NumPy not installed. Installing...
    pip install numpy
    if errorlevel 1 (
        echo [ERROR] Failed to install NumPy!
        pause
        exit /b 1
    )
) else (
    echo [OK] NumPy
)

python -c "import requests" 2>NUL
if errorlevel 1 (
    echo [!] Requests not installed. Installing...
    pip install requests
    if errorlevel 1 (
        echo [ERROR] Failed to install Requests!
        pause
        exit /b 1
    )
) else (
    echo [OK] Requests
)

echo.
echo [OK] All required packages verified
echo.

REM Get local IP address
for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /c:"IPv4"') do (
    for /f "tokens=1" %%b in ("%%a") do (
        set LOCAL_IP=%%b
    )
)

REM Display server information
cls
echo ================================================
echo    PARKING CONTROL SERVER - MODULARIZED
echo    Integrated Detection System
echo ================================================
echo    Version: 2.0 (Refactored)
echo    Date: %date% %time%
echo ================================================
echo.
echo SYSTEM ARCHITECTURE:
echo --------------------
echo [Core Modules]
echo  - ParkingStateManager: Vehicle detection/state management
echo  - ViolationDashboard: Violation tracking/enforcement
echo  - EventDashboard: Event history/analytics
echo  - FireDashboard: Fire detection/safety
echo.
echo [System Features]
echo  + Motion Detection (Real-time parking monitoring)
echo  + Fire Detection (Safety monitoring)
echo  + License Plate Recognition (TSANPR Engine)
echo  + Violation Management (Time-based rules)
echo  + WebSocket Real-time Updates
echo  + CSV Export/Reporting
echo.
echo ================================================
echo SERVER INFORMATION:
echo --------------------
echo Local URL:     http://localhost:5000
echo Network URL:   http://%LOCAL_IP%:5000
echo WebSocket:     ws://%LOCAL_IP%:5000/socket.io
echo.
echo ================================================
echo AVAILABLE DASHBOARDS:
echo --------------------
echo [1] Main Dashboard       : http://localhost:5000
echo [2] Event Records        : http://localhost:5000/events
echo [3] Violation Management : http://localhost:5000/violations
echo [4] Fire Events          : http://localhost:5000/fire_events
echo.
echo ================================================
echo API ENDPOINTS:
echo --------------------
echo.
echo [Parking Management]
echo  POST   /api/detect              - Receive motion detection
echo  GET    /api/parking_status      - Current parking status
echo  GET    /api/events_json         - Event list (JSON)
echo  GET    /api/statistics          - System statistics
echo.
echo [Fire Detection]
echo  POST   /api/fire                - Fire detection event
echo  GET    /api/fire_status         - Current fire status
echo  POST   /api/fire_clear          - Clear fire alert
echo  GET    /api/fire_events         - Fire event history
echo  POST   /api/fire_events/{id}/acknowledge
echo.
echo [Violation Management]
echo  GET    /api/violations          - Violation list
echo  POST   /api/violations/{id}/resolve
echo  DELETE /api/violations/{id}
echo.
echo [Export/Reports]
echo  GET    /api/export/events       - Export events CSV
echo  GET    /api/export/violations   - Export violations CSV
echo.
echo [System]
echo  GET    /api/health              - Health check
echo.
echo ================================================
echo VIOLATION RULES:
echo --------------------
echo  General Vehicle : 10+ minutes = Violation
echo  EV (Warning)    : 7+ hours    = Warning
echo  EV (Critical)   : 14+ hours   = Violation
echo.
echo ================================================
echo RASPBERRY PI CLIENTS:
echo --------------------
echo  Ensure Raspberry Pi devices are configured to:
echo  - Send to: http://%LOCAL_IP%:5000/api/detect
echo  - API Key: Bearer your-secure-api-key-here
echo.
echo ================================================
echo.
echo [%date% %time%] Starting server...
echo.

REM Disable Python buffering for real-time logs
set PYTHONUNBUFFERED=1

REM Create log file name with timestamp
set LOG_DATE=%date:~0,4%%date:~5,2%%date:~8,2%
set LOG_TIME=%time:~0,2%%time:~3,2%%time:~6,2%
set LOG_TIME=%LOG_TIME: =0%
set LOG_FILE=logs\server_%LOG_DATE%_%LOG_TIME%.log

echo Server logs will be saved to: %LOG_FILE%
echo.
echo Press Ctrl+C to stop the server.
echo ================================================
echo.

REM Run server with log output
REM Note: tee is not available in Windows by default, so we use Python directly
python main_server_v1.py 2>&1

REM Alternative: If you want to save logs, uncomment the line below
REM python main_server_v1.py > "%LOG_FILE%" 2>&1

REM Server stopped
echo.
echo ================================================
echo    SERVER SHUTDOWN
echo ================================================
echo [%date% %time%] Server has been stopped.
echo.
echo Press any key to exit...
pause >nul