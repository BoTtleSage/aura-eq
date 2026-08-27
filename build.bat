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

echo Building AuraEQ.exe ...
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean ^
    --distpath dist --workpath build packaging\AuraEQ.spec || goto :fail

echo.
echo Done:  dist\AuraEQ\AuraEQ.exe
exit /b 0

:fail
echo.
echo Build failed. See the messages above.
pause
exit /b 1
