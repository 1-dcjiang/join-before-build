@echo off
setlocal
cd /d "%~dp0"

py -3 -c "import sys" >nul 2>nul
if %errorlevel% equ 0 (
    py -3 "%~dp0start.py" %*
    goto :done
)

python -c "import sys" >nul 2>nul
if %errorlevel% equ 0 (
    python "%~dp0start.py" %*
    goto :done
)

echo [reuse-before-build] Python 3.10+ was not found on PATH.
echo Install Python 3.10+ from https://www.python.org/downloads/ and try again.
pause
exit /b 1

:done
if %errorlevel% neq 0 (
    echo.
    echo [reuse-before-build] Launcher exited with code %errorlevel%.
    pause
    exit /b %errorlevel%
)
exit /b 0
