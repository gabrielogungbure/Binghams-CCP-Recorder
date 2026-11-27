@echo off
setlocal
cd /d "%~dp0"

REM Activate the original Binghams virtual environment before running this script.
python -c "import pandas, openpyxl, PyInstaller" >nul 2>&1
if errorlevel 1 (
  echo ERROR: Required Python packages are not available in this command window.
  echo First activate your Binghams virtual environment and install requirements if needed.
  echo Example: python -m pip install -r requirements.txt pyinstaller
  exit /b 1
)

set "ASSET_ARG="
set "ICON_ARG="
if exist "assets" set "ASSET_ARG=--add-data assets;assets"
if exist "assets\shu_menu_icon.ico" set "ICON_ARG=--icon assets\shu_menu_icon.ico"

python -m PyInstaller --noconfirm --clean --onefile --windowed --name "Binghams_CCP_Recorder" --add-data "config.ini;." %ASSET_ARG% %ICON_ARG% gui.py
if errorlevel 1 (
  echo Build failed. See the log above.
  exit /b 1
)

echo.
echo Build complete: %CD%\dist\Binghams_CCP_Recorder.exe
endlocal
