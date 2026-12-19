@echo off
chcp 65001 >nul
python "%~dp0scripts\release.py" %*
set "EXIT_CODE=%ERRORLEVEL%"
if %EXIT_CODE% NEQ 0 (
    echo.
    echo [ERROR] 发布未完成（退出码: %EXIT_CODE%），请检查上方报错信息。
    pause
    exit /b %EXIT_CODE%
)
if "%~1"=="" (
    pause
)
