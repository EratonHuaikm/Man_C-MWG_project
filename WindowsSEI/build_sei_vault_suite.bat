@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
title Costruzione Vettore SEI Vault Suite (UNIFIED ADB)
color 0A

echo [SEI-VAULT] Inizializzazione perimetro di compilazione unificato...
echo.

:: =====================================================================
:: 1. ANCORAGGIO FORZATO ALLA DIRECTORY FISICA DELLO SCRIPT .BAT
:: =====================================================================
set "SCRIPT_DIR=%~dp0"
cd /d "%SCRIPT_DIR%" || (
    echo [!] ERRORE CRITICO: Impossibile accedere a "%SCRIPT_DIR%".
    pause
    exit /b 1
)

set "APP_NAME=SEI_Vault_Suite"
set "SRC_NAME=sei_vault_suite.py"
set "PY_FIXED=C:\Users\Utente\AppData\Local\Programs\Python\Python312\python.exe"
set "WORK_DIR=%SCRIPT_DIR%"
set "SRC_SCRIPT="

if exist "%SCRIPT_DIR%SEI-VAULT\%SRC_NAME%" (
    set "WORK_DIR=%SCRIPT_DIR%SEI-VAULT\"
    set "SRC_SCRIPT=%WORK_DIR%%SRC_NAME%"
) else if exist "%SCRIPT_DIR%%SRC_NAME%" (
    set "WORK_DIR=%SCRIPT_DIR%"
    set "SRC_SCRIPT=%WORK_DIR%%SRC_NAME%"
) else if exist "%SCRIPT_DIR%COMET-ADB\%SRC_NAME%" (
    set "WORK_DIR=%SCRIPT_DIR%COMET-ADB\"
    set "SRC_SCRIPT=%WORK_DIR%%SRC_NAME%"
) else (
    echo [!] ERRORE CRITICO: %SRC_NAME% non trovato in "%SCRIPT_DIR%" o sottocartelle note.
    pause
    exit /b 1
)

cd /d "%WORK_DIR%" || (
    echo [!] ERRORE CRITICO: Impossibile entrare in "%WORK_DIR%".
    pause
    exit /b 1
)

set "LOG_FILE=%WORK_DIR%build_sei_vault_suite.log"
> "%LOG_FILE%" echo === BUILD LOG %DATE% %TIME% ===
>> "%LOG_FILE%" echo WORK_DIR=%WORK_DIR%
>> "%LOG_FILE%" echo SRC_SCRIPT=%SRC_SCRIPT%

echo [>] Directory operativa attiva: %CD%
echo [>] File sorgente selezionato:  %SRC_SCRIPT%
echo [>] Target eseguibile finale:   %WORK_DIR%%APP_NAME%.exe
echo [>] Log build:                  %LOG_FILE%
echo.

:: =====================================================================
:: 2. RISOLUZIONE INTERPRETE PYTHON 3.12 E INTEGRITA' BINARI
:: =====================================================================
set "PY_BIN="
set "PY_ARGS="

if exist "%PY_FIXED%" (
    "%PY_FIXED%" --version >nul 2>&1
    if not errorlevel 1 (
        set "PY_BIN=%PY_FIXED%"
    )
)

if not defined PY_BIN (
    where py >nul 2>&1
    if not errorlevel 1 (
        py -3.12 --version >nul 2>&1
        if not errorlevel 1 (
            set "PY_BIN=py"
            set "PY_ARGS=-3.12"
        )
    )
)

if not defined PY_BIN (
    where python >nul 2>&1
    if not errorlevel 1 (
        python --version >nul 2>&1
        if not errorlevel 1 (
            set "PY_BIN=python"
        )
    )
)

if not defined PY_BIN (
    echo [!] ERRORE CRITICO: Nessun interprete Python 3.12 valido trovato.
    >> "%LOG_FILE%" echo [ERR] Python 3.12 non trovato.
    pause
    exit /b 1
)

echo [>] Interprete selezionato: "%PY_BIN%" %PY_ARGS%
"%PY_BIN%" %PY_ARGS% --version >> "%LOG_FILE%" 2>&1

set "MISSING=0"
for %%F in ("%SRC_SCRIPT%" "%WORK_DIR%adb.exe" "%WORK_DIR%AdbWinApi.dll" "%WORK_DIR%AdbWinUsbApi.dll") do (
    if not exist "%%~F" (
        echo [!] FILE MANCANTE: "%%~F"
        >> "%LOG_FILE%" echo [ERR] Missing: %%~F
        set "MISSING=1"
    )
)

if "%MISSING%"=="1" (
    echo.
    echo [!] Compilazione annullata: verifica sorgente, adb.exe e le 2 DLL.
    pause
    exit /b 1
)

:: =====================================================================
:: 3. SBLOCCO PROCESSI ATTIVI (CONFERMA SU ADB SE RICHIESTO)
:: =====================================================================
taskkill /f /im "%APP_NAME%.exe" >nul 2>&1
taskkill /f /im "COMET_v3.exe" >nul 2>&1
taskkill /f /im "Comet.exe" >nul 2>&1
taskkill /f /im "AdbAI.exe" >nul 2>&1
if /i not "%~1"=="--keep-adb" (
    taskkill /f /im "adb.exe" >nul 2>&1
)

:: =====================================================================
:: 4. VERIFICA DIPENDENZE PYTHON (CRYPTOGRAPHY + PYINSTALLER)
:: =====================================================================
"%PY_BIN%" %PY_ARGS% -c "import cryptography" >nul 2>&1
if errorlevel 1 (
    echo [!] Modulo 'cryptography' assente. Installazione in corso...
    "%PY_BIN%" %PY_ARGS% -m pip install --upgrade cryptography >> "%LOG_FILE%" 2>&1
    if errorlevel 1 (
        echo [!] ERRORE CRITICO: Installazione di 'cryptography' fallita.
        pause
        exit /b 1
    )
)

"%PY_BIN%" %PY_ARGS% -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
    echo [!] PyInstaller assente. Installazione in corso...
    "%PY_BIN%" %PY_ARGS% -m pip install --upgrade pyinstaller >> "%LOG_FILE%" 2>&1
    if errorlevel 1 (
        echo [!] ERRORE CRITICO: Installazione di PyInstaller fallita.
        pause
        exit /b 1
    )
)

:: =====================================================================
:: 5. SELF-TEST PRE-COMPILAZIONE
:: =====================================================================
echo [>] Esecuzione self-test pre-compilazione...
"%PY_BIN%" %PY_ARGS% "%SRC_SCRIPT%" --self-test >> "%LOG_FILE%" 2>&1
if errorlevel 1 (
    echo [!] ERRORE CRITICO: Self-test sorgente fallito. Vedi "%LOG_FILE%".
    pause
    exit /b 1
)
echo [OK] Self-test sorgente superato.
echo.

:: =====================================================================
:: 6. BONIFICA ARTEFATTI PRECEDENTI
:: =====================================================================
echo [>] Pulizia residui precedenti...
for %%D in ("obf_cartella" "build" "dist") do (
    if exist "%WORK_DIR%%%~D" rmdir /s /q "%WORK_DIR%%%~D" >nul 2>&1
)
for %%G in ("%APP_NAME%.spec" "COMET_v3.spec" "Comet.spec" "%APP_NAME%.exe") do (
    if exist "%WORK_DIR%%%~G" del /f /q "%WORK_DIR%%%~G" >nul 2>&1
)

:: =====================================================================
:: 7. COMPILAZIONE PYINSTALLER (--onefile --noconsole)
:: =====================================================================
echo [>] Compilazione %APP_NAME%.exe in corso...
"%PY_BIN%" %PY_ARGS% -m PyInstaller --noconfirm --clean --onefile --noconsole --name "%APP_NAME%" ^
    --add-binary "%WORK_DIR%adb.exe;." ^
    --add-binary "%WORK_DIR%AdbWinApi.dll;." ^
    --add-binary "%WORK_DIR%AdbWinUsbApi.dll;." ^
    --collect-submodules cryptography ^
    --collect-binaries cryptography ^
    --hidden-import cryptography.hazmat.primitives.ciphers.aead ^
    --hidden-import tkinter ^
    --hidden-import tkinter.filedialog ^
    --hidden-import tkinter.messagebox ^
    --hidden-import subprocess ^
    --hidden-import threading ^
    --hidden-import queue ^
    --hidden-import re ^
    --hidden-import os ^
    "%SRC_SCRIPT%" >> "%LOG_FILE%" 2>&1

if errorlevel 1 (
    echo.
    echo [!] ERRORE DI COMPILAZIONE PyInstaller. Ultime righe di "%LOG_FILE%":
    findstr /n "^" "%LOG_FILE%" | findstr /rc:"^[1-9][0-9]*:" >nul
    powershell -NoProfile -Command "$p = $env:LOG_FILE; if (Test-Path -LiteralPath $p) { Get-Content -LiteralPath $p -Tail 25 }"
    pause
    exit /b 1
)

:: =====================================================================
:: 8. ESTRAZIONE, BONIFICA, HASH SHA-256 E SELF-TEST POST-BUILD
:: =====================================================================
set "BUILT_EXE=%WORK_DIR%dist\%APP_NAME%.exe"
set "FINAL_EXE=%WORK_DIR%%APP_NAME%.exe"

if not exist "%BUILT_EXE%" (
    echo [!] ERRORE CRITICO: "%BUILT_EXE%" non generato.
    pause
    exit /b 1
)

move /y "%BUILT_EXE%" "%FINAL_EXE%" >nul
if errorlevel 1 (
    echo [!] ERRORE: Impossibile spostare "%FINAL_EXE%".
    pause
    exit /b 1
)

if exist "%WORK_DIR%build" rmdir /s /q "%WORK_DIR%build" >nul 2>&1
if exist "%WORK_DIR%dist" rmdir /s /q "%WORK_DIR%dist" >nul 2>&1
if exist "%WORK_DIR%%APP_NAME%.spec" del /f /q "%WORK_DIR%%APP_NAME%.spec" >nul 2>&1

echo [>] Verifica integrita' runtime del pacchetto %APP_NAME%.exe...
"%FINAL_EXE%" --self-test >> "%LOG_FILE%" 2>&1
if errorlevel 1 (
    echo [!] ATTENZIONE: Self-test post-build fallito. Vedi "%LOG_FILE%".
    pause
    exit /b 1
)

for /f "skip=1 tokens=1" %%H in ('certutil -hashfile "%FINAL_EXE%" SHA256 2^>nul') do (
    if not defined EXE_SHA set "EXE_SHA=%%H"
)
if defined EXE_SHA (
    > "%FINAL_EXE%.sha256" echo %EXE_SHA%  %APP_NAME%.exe
    echo [SHA-256] %EXE_SHA%
)

echo ====================================================================
echo [SUCCESSO 100%%] Compilazione e verifica completate senza errori!
echo [PERCORSO FILE] %FINAL_EXE%
echo [LOG FILE]      %LOG_FILE%
echo ====================================================================
echo.
pause
endlocal
exit /b 0
