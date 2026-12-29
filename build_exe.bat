@echo off
setlocal
cd /d "%~dp0"

title AstroSlice - Build Windows EXE

if not exist ".venv\Scripts\python.exe" (
    echo [1/4] Creating Python virtual environment...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create .venv.
        pause
        exit /b 1
    )
)

echo [2/4] Ensuring dependencies and PyInstaller are installed...
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt pyinstaller
if errorlevel 1 (
    echo [ERROR] Dependency installation failed.
    pause
    exit /b 1
)

echo [3/4] Building AstroSlice.exe via PyInstaller...
".venv\Scripts\pyinstaller.exe" ^
    --noconfirm ^
    --clean ^
    --windowed ^
    --onedir ^
    --name "AstroSlice" ^
    --icon "assets\icon.ico" ^
    --add-data "assets;assets" ^
    --collect-data "certifi" ^
    --exclude-module PySide6.QtWebEngine ^
    --exclude-module PySide6.QtWebEngineCore ^
    --exclude-module PySide6.QtWebEngineWidgets ^
    --exclude-module PySide6.QtWebEngineQuick ^
    --exclude-module PySide6.QtQuick ^
    --exclude-module PySide6.QtQuickWidgets ^
    --exclude-module PySide6.QtQml ^
    --exclude-module PySide6.Qt3DCore ^
    --exclude-module PySide6.Qt3DRender ^
    --exclude-module PySide6.Qt3DInput ^
    --exclude-module PySide6.Qt3DLogic ^
    --exclude-module PySide6.Qt3DAnimation ^
    --exclude-module PySide6.Qt3DExtras ^
    --exclude-module PySide6.QtPdf ^
    --exclude-module PySide6.QtPdfWidgets ^
    --exclude-module PySide6.QtMultimedia ^
    --exclude-module PySide6.QtMultimediaWidgets ^
    --exclude-module PySide6.QtSql ^
    --exclude-module PySide6.QtCharts ^
    --exclude-module PySide6.QtGraphs ^
    --exclude-module PySide6.QtBluetooth ^
    --exclude-module PySide6.QtNfc ^
    --exclude-module PySide6.QtPositioning ^
    --exclude-module PySide6.QtSensors ^
    --exclude-module PySide6.QtSerialPort ^
    --exclude-module PySide6.QtTest ^
    --exclude-module PySide6.QtNetworkAuth ^
    main.py

if errorlevel 1 (
    echo [ERROR] PyInstaller build failed.
    pause
    exit /b 1
)

echo [4/4] Packaging dist\AstroSlice-Windows.zip for GitHub Releases...
if exist "dist\AstroSlice-Windows.zip" del /f /q "dist\AstroSlice-Windows.zip"
powershell -NoProfile -Command "Compress-Archive -Path 'dist\AstroSlice\*' -DestinationPath 'dist\AstroSlice-Windows.zip' -Force"

echo.
echo [DONE] Build complete!
echo   EXE: dist\AstroSlice\AstroSlice.exe
echo   ZIP: dist\AstroSlice-Windows.zip
echo.
pause
endlocal
