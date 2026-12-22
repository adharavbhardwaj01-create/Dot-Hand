@echo off
REM Builds DOTHAND.exe into the dist folder. Run this from the project folder on Windows.
REM Needs Python 3.10 or 3.11 installed (MediaPipe 0.10.14 has no wheels for newer versions).

setlocal
cd /d "%~dp0"

where py >nul 2>nul
if %errorlevel%==0 (set PY=py -3.11) else (set PY=python)

echo [1/3] Creating build environment...
%PY% -m venv .build-venv || goto :fail
call .build-venv\Scripts\activate.bat || goto :fail

echo [2/3] Installing dependencies...
python -m pip install --upgrade pip || goto :fail
pip install -r requirements.txt pyinstaller || goto :fail

echo [3/3] Building DOTHAND.exe...
pyinstaller --noconfirm --clean --onefile --name DOTHAND --icon dothand.ico ^
  --collect-all mediapipe --hidden-import pyautogui dothand.py || goto :fail

echo.
echo Done: dist\DOTHAND.exe
echo Windows SmartScreen may warn that the app is unsigned. Choose "More info" then "Run anyway".
exit /b 0

:fail
echo.
echo Build failed. Check the messages above.
exit /b 1
