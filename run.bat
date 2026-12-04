@echo off
rem Starts EtherBits: double-click this file, or run it from a prompt. Arguments are passed on,
rem for example:   run.bat doctor     run.bat setup --vivado D:\tools\Xilinx\2025.1.1\Vivado
rem On a machine's first start the site runs setup, which finds Vivado and Icarus Verilog and
rem writes what it found under workspace\. This file names no folder of any one machine.
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0"
set "EB_CMD="
set "EB_ARG="
set "EB_EXE="
set "EB_OLD="
set "EB_OLDV="
set "EB_REC="

rem The Python to use, without help from PATH: the one setup recorded, else the py launcher,
rem else python or python3 on PATH when it really runs (Windows has a stand-in of that name
rem that only points to the Store), else the usual Anaconda and Miniconda folders.
if exist "workspace\launcher-python.txt" set /p EB_REC=<"workspace\launcher-python.txt"
if defined EB_REC call :try "%EB_REC%"
if not defined EB_CMD call :try py -3
if not defined EB_CMD call :try python
if not defined EB_CMD call :try python3
if not defined EB_CMD call :try "%USERPROFILE%\anaconda3\python.exe"
if not defined EB_CMD call :try "%USERPROFILE%\miniconda3\python.exe"
if not defined EB_CMD call :try "%LOCALAPPDATA%\anaconda3\python.exe"
if not defined EB_CMD call :try "%LOCALAPPDATA%\miniconda3\python.exe"
if not defined EB_CMD call :try "%ProgramData%\anaconda3\python.exe"
if not defined EB_CMD call :try "%ProgramData%\miniconda3\python.exe"
if not defined EB_CMD call :try "%SystemDrive%\anaconda3\python.exe"
if not defined EB_CMD call :try "%SystemDrive%\miniconda3\python.exe"
if not defined EB_CMD goto nopython

rem A Python of a conda installation needs its folders on PATH, as an activated prompt has
rem them; they are added for this window only, without calling conda.
set "EB_DIR="
if defined EB_EXE for %%F in ("%EB_EXE%") do set "EB_DIR=%%~dpF"
if not defined EB_DIR goto run
set "EB_DIR=%EB_DIR:~0,-1%"
if not exist "%EB_DIR%\conda-meta\" goto run
set "CONDA_PREFIX=%EB_DIR%"
set "CONDA_SHLVL=1"
set "CONDA_DEFAULT_ENV=base"
for %%A in ("%EB_DIR%\..") do if /i "%%~nxA"=="envs" for %%B in ("%EB_DIR%") do set "CONDA_DEFAULT_ENV=%%~nxB"
set "PATH=%EB_DIR%;%EB_DIR%\Library\mingw-w64\bin;%EB_DIR%\Library\usr\bin;%EB_DIR%\Library\bin;%EB_DIR%\Scripts;%EB_DIR%\bin;%PATH%"

:run
if defined EB_EXE if exist "%EB_EXE%" goto run_exe
call "%EB_CMD%" %EB_ARG% etherbits.py --launcher %*
goto ran
:run_exe
"%EB_EXE%" etherbits.py --launcher %*
:ran
if errorlevel 1 goto failed
exit /b 0

:failed
set "EB_RC=%ERRORLEVEL%"
echo.
echo This window stays open so that you can read what went wrong above. Press a key to close it.
pause >nul
exit /b %EB_RC%

:nopython
if defined EB_OLD goto oldpython
echo Python was not found. Install Python 3.8 or newer (from python.org, or Anaconda), then double-click run.bat again.
goto hold
:oldpython
echo Python %EB_OLDV% was found (%EB_OLD%), but EtherBits needs Python 3.8 or newer. Install a newer Python (from python.org, or Anaconda), then double-click run.bat again.
:hold
echo.
echo Press a key to close this window.
pause >nul
exit /b 1

:try
rem %1: a Python (a full path, or a name on PATH), %2: an option for it (the py launcher's -3).
rem A Python that runs and is 3.8 or newer is kept in EB_CMD and EB_ARG, with its own full path
rem in EB_EXE; the first one that runs but is older, in EB_OLD.
call "%~1" %2 -c "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 3)" >nul 2>&1
if errorlevel 4 goto :eof
if errorlevel 3 goto try_old
if errorlevel 1 goto :eof
set "EB_CMD=%~1"
set "EB_ARG=%~2"
for /f "delims=" %%P in ('call "%~1" %2 -c "import sys; print(sys.executable)"') do set "EB_EXE=%%P"
goto :eof
:try_old
if defined EB_OLD goto :eof
set "EB_OLD=%~1"
for /f "delims=" %%V in ('call "%~1" %2 -c "import sys; print(sys.version.split()[0])"') do set "EB_OLDV=%%V"
goto :eof
