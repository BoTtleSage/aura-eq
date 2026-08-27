@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment missing. Run run.bat once first.
    pause
    exit /b 1
)

echo Installing build dependencies...
".venv\Scripts\python.exe" -m pip install --quiet pyinstaller pillow || goto :fail

echo Generating icon...
".venv\Scripts\python.exe" packaging\make_icon.py || goto :fail

echo Building dist\AuraEQ\AuraEQ.exe (fast start, needs its folder) ...
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean ^
    --distpath dist --workpath build packaging\AuraEQ.spec || goto :fail

echo Building dist-portable\AuraEQ.exe (single portable file) ...
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean ^
    --distpath dist-portable --workpath build-portable ^
    packaging\AuraEQ-portable.spec || goto :fail

echo.
echo Done:
echo   dist\AuraEQ\AuraEQ.exe          - install-style, starts fastest
echo   dist-portable\AuraEQ.exe        - one file, copy anywhere
exit /b 0

:fail
echo.
echo Build failed. See the messages above.
pause
exit /b 1
