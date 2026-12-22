@echo off
setlocal
cd /d "%~dp0"

title AstroSlice - Launching

REM Check Python availability
where python >nul 2>nul
if errorlevel 1 (
    echo [LOI] Khong tim thay Python trong PATH. Vui long cai dat Python 3.10+ tai https://www.python.org/
    pause
    exit /b 1
)

REM Create local virtual environment on first run
if not exist ".venv\Scripts\python.exe" (
    echo [1/2] Dang tao moi truong ao Python .venv ...
    python -m venv .venv
    if errorlevel 1 (
        echo [LOI] Khong the tao moi truong ao .venv.
        pause
        exit /b 1
    )
)

REM Install dependencies if PySide6 or Pillow is missing
".venv\Scripts\python.exe" -c "import PySide6, PIL" >nul 2>nul
if errorlevel 1 (
    echo [2/2] Dang cai dat thu vien PySide6 va Pillow, vui long doi 1-2 phut...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [LOI] Cai dat thu vien that bai. Kiem tra ket noi mang va thu lai.
        pause
        exit /b 1
    )
)

REM Launch desktop app
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" main.py
) else (
    start "" ".venv\Scripts\python.exe" main.py
)
endlocal
