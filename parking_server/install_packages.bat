@echo off
echo ========================================
echo    Python 패키지 설치
echo ========================================
echo.

REM 가상환경 확인
if not exist "venv" (
    echo [오류] 가상환경이 없습니다!
    echo setup_all.bat을 먼저 실행하세요.
    pause
    exit /b 1
)

REM 가상환경 활성화
call venv\Scripts\activate
if errorlevel 1 (
    echo [오류] 가상환경 활성화 실패!
    pause
    exit /b 1
)

echo pip 업그레이드 중...
python -m pip install --upgrade pip
echo.

if exist "requirements.txt" (
    echo requirements.txt 파일로 설치 중...
    pip install -r requirements.txt
) else (
    echo requirements.txt가 없어 개별 설치합니다...
    echo.
    echo [1/6] Flask 설치 중...
    pip install Flask
    
    echo [2/6] Flask-SocketIO 설치 중...
    pip install Flask-SocketIO
    
    echo [3/6] OpenCV 설치 중...
    pip install opencv-python
    
    echo [4/6] NumPy 설치 중...
    pip install numpy
    
    echo [5/6] Eventlet 설치 중...
    pip install eventlet
    
    echo [6/6] 기타 패키지 설치 중...
    pip install python-socketio requests
)

echo.
echo ========================================
echo ✅ 패키지 설치 완료!
echo ========================================
pause