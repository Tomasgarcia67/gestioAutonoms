@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

echo ============================================
echo  Synthétix SmartInvoice - Build d'instal·lacio
echo ============================================
echo.

where py >nul 2>&1
if errorlevel 1 (
    echo [ERROR] No s'ha trobat Python. Instal·la Python 3.11+ des de python.org
    exit /b 1
)

echo [1/5] Instal·lant dependencies...
py -3 -m pip install -r requirements.txt pyinstaller --quiet --disable-pip-version-check
if errorlevel 1 exit /b 1

echo [2/5] Generant icona...
py -3 assets\create_icon.py
if errorlevel 1 echo [AVIS] No s'ha pogut generar la icona, es continua igualment.

echo [3/5] Compilant amb PyInstaller...
py -3 -m PyInstaller --noconfirm SmartInvoice.spec
if errorlevel 1 exit /b 1

echo [4/5] Preparant carpeta de distribucio...
if not exist "dist\SmartInvoice\storage" mkdir "dist\SmartInvoice\storage"
if not exist "dist\SmartInvoice\storage\db" mkdir "dist\SmartInvoice\storage\db"
if not exist "dist\SmartInvoice\storage\attachments" mkdir "dist\SmartInvoice\storage\attachments"
if not exist "dist\SmartInvoice\storage\exports" mkdir "dist\SmartInvoice\storage\exports"
if not exist "dist\SmartInvoice\src\config" mkdir "dist\SmartInvoice\src\config"

copy /Y requirements.txt "dist\SmartInvoice\" >nul
copy /Y LICENSE.txt "dist\SmartInvoice\" >nul
if exist "assets\synthetix-logo.png" copy /Y "assets\synthetix-logo.png" "dist\SmartInvoice\assets\" >nul
if exist "src\config\credentials.json" copy /Y "src\config\credentials.json" "dist\SmartInvoice\src\config\" >nul
if exist ".env" copy /Y ".env" "dist\SmartInvoice\" >nul

echo [5/5] Build completat: dist\SmartInvoice\SmartInvoice.exe
echo.
echo Seguent pas: obrir smartinvoice_installer.iss amb Inno Setup i prem F9
echo.
pause
