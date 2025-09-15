@echo off
echo ========================================
echo    로그 및 이미지 정리
echo ========================================
echo.
echo 이 작업은 되돌릴 수 없습니다!
echo.
echo 삭제될 항목:
echo - uploads 폴더의 모든 이미지
echo - 로그 파일
echo.
set /p CONFIRM="계속하시겠습니까? (Y/N): "
if /i not "%CONFIRM%"=="Y" (
    echo 취소되었습니다.
    pause
    exit /b 0
)

echo.
echo 정리 중...

REM 이미지 삭제
if exist "uploads" (
    del /q uploads\*.jpg 2>nul
    del /q uploads\*.png 2>nul
    echo ✅ 이미지 파일 삭제됨
)

if exist "violations" (
    del /q violations\*.jpg 2>nul
    del /q violations
    \*.png 2>nul
    echo ✅ 이미지 파일 삭제됨
)

REM 로그 파일 삭제
if exist "*.log" (
    del /q *.log 2>nul
    echo ✅ 로그 파일 삭제됨
)

echo.
echo ========================================
echo 정리 완료!
echo ========================================
pause