@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title VIROCARE - local launcher
echo.
echo ==============================================================
echo   VIROCARE - automatic setup and launcher ^(Windows^)
echo   First run: installs what is missing, then starts the site.
echo ==============================================================
echo.

if not exist "backend\main.py" (
  echo ERROR: this file must stay inside the VIROCARE folder ^(the one that contains the "backend" folder^).
  echo        If you opened it from inside a .zip file, extract the whole zip first.
  goto :fail
)

rem ---------------------------------------------------------------
rem 1. Python 3.11 - 3.13 (prefers 3.12, the tested version)
rem ---------------------------------------------------------------
call :find_python
if defined PYEXE goto :python_ready

echo [1/4] Python 3.11 - 3.13 was not found on this computer.
echo       Installing Python 3.12 for the current user ^(no administrator rights needed^)...
call :install_python_winget
call :find_python
if defined PYEXE goto :python_ready
call :install_python_download
call :find_python
if defined PYEXE goto :python_ready

echo.
echo ERROR: Python could not be installed automatically.
echo   - Check the internet connection ^(proxy / firewall / antivirus^) and run this file again, OR
echo   - Install Python 3.12 yourself from https://www.python.org/downloads/windows/
echo     ^(tick "Add python.exe to PATH"^) and run this file again.
goto :fail

:python_ready
echo [1/4] Python found: %PYEXE%

rem ---------------------------------------------------------------
rem 2. Private virtual environment (.venv) - nothing is installed system-wide
rem ---------------------------------------------------------------
set "VENVPY=%CD%\.venv\Scripts\python.exe"
if exist "%VENVPY%" (
  "%VENVPY%" -c "import sys" >nul 2>nul
  if errorlevel 1 (
    echo [2/4] The existing .venv is broken ^(Python was moved or removed^) - recreating it...
    rmdir /s /q ".venv"
  )
)
if not exist "%VENVPY%" (
  echo [2/4] Creating the private Python environment ^(.venv^)...
  "%PYEXE%" -m venv ".venv"
  if errorlevel 1 (
    echo ERROR: could not create the virtual environment. Is the folder writable?
    goto :fail
  )
) else (
  echo [2/4] Private Python environment found ^(.venv^).
)

rem ---------------------------------------------------------------
rem 3. Required packages (exact versions from requirements.txt)
rem ---------------------------------------------------------------
echo [3/4] Checking / installing the required packages ^(first time: a few minutes^)...
"%VENVPY%" -m pip install --disable-pip-version-check --no-input -r requirements.txt
if errorlevel 1 (
  echo.
  echo ERROR: package installation failed.
  echo   - Check the internet connection ^(proxy / firewall^) and run this file again.
  echo   - If you are not using Python 3.12, installing Python 3.12 is the safest fix.
  goto :fail
)

rem ---------------------------------------------------------------
rem 4. Configuration, database, demo data, servers, browser (scripts\launcher.py)
rem ---------------------------------------------------------------
echo [4/4] Starting VIROCARE...
echo.
"%VENVPY%" -m scripts.launcher %*
if errorlevel 1 goto :fail
goto :end

:fail
echo.
echo VIROCARE did not start. Read the messages above ^(logs are in the "logs" folder^).
pause
endlocal
exit /b 1

:end
endlocal
exit /b 0

rem ===============================================================
rem Subroutines
rem ===============================================================

:find_python
set "PYEXE="
for %%V in (3.12 3.13 3.11) do (
  if not defined PYEXE (
    for /f "usebackq delims=" %%P in (`py -%%V -c "import sys;print(sys.executable)" 2^>nul`) do set "PYEXE=%%P"
  )
)
if defined PYEXE exit /b 0
for %%D in ("%LocalAppData%\Programs\Python\Python312" "%LocalAppData%\Programs\Python\Python313" "%LocalAppData%\Programs\Python\Python311" "%ProgramFiles%\Python312" "%ProgramFiles%\Python313" "%ProgramFiles%\Python311") do (
  if not defined PYEXE if exist "%%~D\python.exe" set "PYEXE=%%~D\python.exe"
)
if defined PYEXE exit /b 0
for /f "usebackq delims=" %%P in (`python -c "import sys;print(sys.executable) if sys.version_info[:2] in ((3,11),(3,12),(3,13)) else None" 2^>nul`) do set "PYEXE=%%P"
exit /b 0

:install_python_winget
where winget >nul 2>nul
if errorlevel 1 (
  echo       winget is not available on this Windows version - using the direct download instead.
  exit /b 1
)
echo       Trying winget ^(Windows package manager^)...
winget install -e --id Python.Python.3.12 --source winget --scope user --silent --accept-package-agreements --accept-source-agreements
exit /b 0

:install_python_download
set "PYURL=https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe"
set "PYSETUP=%TEMP%\virocare-python-3.12.10-amd64.exe"
echo       Downloading Python 3.12.10 from python.org...
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -UseBasicParsing -Uri '%PYURL%' -OutFile '%PYSETUP%' } catch { exit 1 }"
if errorlevel 1 (
  echo       Download failed.
  exit /b 1
)
echo       Verifying the digital signature of the installer ^(must be signed by the Python Software Foundation^)...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s = Get-AuthenticodeSignature '%PYSETUP%'; if ($s.Status -eq 'Valid' -and $s.SignerCertificate.Subject -like '*Python Software Foundation*') { exit 0 } else { exit 1 }"
if errorlevel 1 (
  echo       ERROR: the installer signature is not valid - it will NOT be run.
  del "%PYSETUP%" >nul 2>nul
  exit /b 1
)
echo       Installing Python 3.12 ^(about a minute^)...
start "" /wait "%PYSETUP%" /quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1 Include_test=0 Include_doc=0
del "%PYSETUP%" >nul 2>nul
exit /b 0
