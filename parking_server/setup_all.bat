@echo off
echo ========================================
echo    주차 관제 서버 초기 설정
echo ========================================
echo.

REM Python 버전 확인
python --version >nul 2>&1
if errorlevel 1 (
    echo [오류] Python이 설치되어 있지 않습니다!
    echo Python 3.8 이상을 설치해주세요.
    echo https://www.python.org/downloads/
    pause
    exit /b 1
)

echo [1/5] Python 버전 확인
python --version
echo.

REM 가상환경 생성
echo [2/5] 가상환경 생성 중...
if not exist "venv" (
    python -m venv venv
    if errorlevel 1 (
        echo [오류] 가상환경 생성 실패!
        pause
        exit /b 1
    )
    echo 가상환경 생성 완료!
) else (
    echo 가상환경이 이미 존재합니다.
)
echo.

REM 가상환경 활성화
echo [3/5] 가상환경 활성화 중...
call venv\Scripts\activate
if errorlevel 1 (
    echo [오류] 가상환경 활성화 실패!
    pause
    exit /b 1
)
echo 가상환경 활성화 성공!
echo.

REM pip 업그레이드
echo [4/5] pip 업그레이드 중...
python -m pip install --upgrade pip setuptools wheel
echo.

REM 패키지 설치
echo [5/5] 필요한 패키지 설치 중...
echo 시간이 좀 걸릴 수 있습니다. 잠시만 기다려주세요...
echo.

REM requirements.txt가 있으면 사용, 없으면 개별 설치
if exist "requirements.txt" (
    pip install -r requirements.txt
) else (
    echo requirements.txt 파일이 없습니다. 개별 설치를 진행합니다.
    pip install Flask Flask-SocketIO opencv-python numpy
    pip install python-socketio eventlet requests
)

REM 필요한 디렉토리 생성
echo.
echo 필요한 폴더 생성 중...
if not exist "templates" (
    mkdir templates
    echo templates 폴더 생성됨
)
if not exist "uploads" (
    mkdir uploads
    echo uploads 폴더 생성됨
)

echo.
echo ========================================
echo ✅ 초기 설정이 완료되었습니다!
echo.
echo 다음 파일들이 필요합니다:
echo - parking_server_motion.py
echo - tsanpr.dll
echo - templates\dashboard_motion.html
echo - templates\events_motion.html
echo.
echo 서버를 시작하려면 start_server.bat을 실행하세요.
echo ========================================
pause