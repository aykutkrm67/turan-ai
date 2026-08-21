@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "TURAN_HOME=%ROOT%"

:MENU
cls
echo ========================================================
echo               TURAN AI V23 - WINDOWS INTELLIGENCE CONTROL
echo ========================================================
echo  [1] Turan'i Baslat
echo  [2] Core / Regression Test
echo  [3] Full Hardware Test (kamera-mikrofon dahil)
echo  [4] Backup Snapshot
echo  [5] Kill-Switch Ac / Kapat
echo  [6] Ayarlar Dosyasini Ac
echo  [7] Temiz Kurulum (eski Turan'a dokunmaz)
echo  [8] Verified Core Durumu
echo  [9] Canli Beyin Degistir (Ollama)
echo  [10] Cikis
echo ========================================================
set /p choice=Secim: 
if "%choice%"=="1" goto START
if "%choice%"=="2" goto TEST
if "%choice%"=="3" goto HTEST
if "%choice%"=="4" goto BACKUP
if "%choice%"=="5" goto KILL
if "%choice%"=="6" goto SETTINGS
if "%choice%"=="7" goto INSTALL
if "%choice%"=="8" goto V20STATUS
if "%choice%"=="9" goto BRAIN
if "%choice%"=="10" exit /b 0
goto MENU

:PY
set "VPY=%ROOT%\.venv\Scripts\python.exe"
if not exist "%VPY%" (
  echo .venv bulunamadi. Once [7] Temiz Kurulum secenegini calistir.
  pause
  goto MENU
)
goto :eof

:START
call :PY
if not exist "%VPY%" goto MENU
cd /d "%ROOT%"
set "TURAN_HOME=%ROOT%"
"%VPY%" run.py
pause
goto MENU

:TEST
call :PY
if not exist "%VPY%" goto MENU
cd /d "%ROOT%"
set "TURAN_HOME=%ROOT%"
"%VPY%" -m turan.diagnostics
pause
goto MENU

:HTEST
call :PY
if not exist "%VPY%" goto MENU
cd /d "%ROOT%"
set "TURAN_HOME=%ROOT%"
"%VPY%" -m turan.diagnostics --hardware
pause
goto MENU

:BACKUP
call :PY
if not exist "%VPY%" goto MENU
cd /d "%ROOT%"
set "TURAN_HOME=%ROOT%"
"%VPY%" -c "from turan.config import Settings; from turan.backup import BackupManager; s=Settings(); print(BackupManager(s.home).snapshot('manual'))"
pause
goto MENU

:KILL
if exist "%ROOT%\KILL_SWITCH" (
  del /q "%ROOT%\KILL_SWITCH"
  echo Kill-switch KAPATILDI.
) else (
  echo TURAN KILL SWITCH>"%ROOT%\KILL_SWITCH"
  echo Kill-switch ACILDI. Yeni/aktif tasklar durdurulur.
)
pause
goto MENU

:SETTINGS
if not exist "%ROOT%\config\settings.json" (
  echo Ayar dosyasi ilk calistirmada olusur.
  pause
) else (
  start "" notepad "%ROOT%\config\settings.json"
)
goto MENU

:V20STATUS
call :PY
if not exist "%VPY%" goto MENU
cd /d "%ROOT%"
set "TURAN_HOME=%ROOT%"
"%VPY%" -c "import json; from turan.runtime import Runtime; r=Runtime(); print(json.dumps(r.engine.v20.status(), ensure_ascii=False, indent=2))"
pause
goto MENU

:BRAIN
call :PY
if not exist "%VPY%" goto MENU
cd /d "%ROOT%"
set "TURAN_HOME=%ROOT%"
"%VPY%" -m turan.brain_cli
pause
goto MENU

:INSTALL
if exist "%ROOT%\.venv\Scripts\python.exe" (
  echo Bu klasor zaten kurulu bir Turan kopyasi gibi gorunuyor.
  echo Temiz yeniden kurulum icin ZIP'ten cikardigin dagitim klasorundeki TURAN.bat'i kullan.
  pause
  goto MENU
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\_setup\install.ps1"
if errorlevel 1 (
  echo Kurulum basarisiz oldu. Bu dagitim klasoru acik birakildi.
  pause
  goto MENU
)
if exist "%ROOT%\LAST_INSTALL_PATH.txt" (
  set /p NEWROOT=<"%ROOT%\LAST_INSTALL_PATH.txt"
  if exist "!NEWROOT!\TURAN.bat" (
    echo Yeni kurulum aciliyor: !NEWROOT!
    start "" "!NEWROOT!\TURAN.bat"
    exit /b 0
  )
)
echo Kurulum tamamlandi ancak yeni hedef otomatik acilamadi.
pause
goto MENU
