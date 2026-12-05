@echo off
setlocal EnableExtensions
title Yanky
cd /d "%~dp0"

if not exist "yanky_web.py" goto notunzipped

call :findpython
if defined PY goto run

echo.
echo  Yanky needs Python 3, which isn't installed on this PC.
echo.
where winget >nul 2>nul || goto manual
choice /c YN /n /m " Install Python 3.12 now? (uses winget, Windows' own installer; no admin needed) [Y/N] "
if errorlevel 2 goto manual
echo.
winget install --id Python.Python.3.12 --exact --source winget --scope user --accept-package-agreements --accept-source-agreements
call :findpython
if defined PY goto run
echo.
echo  Python is installed, but this window can't see it yet.
echo  Close this window and double-click "Start Yanky.bat" again.
echo.
pause
exit /b 1

:run
start "" %PY% "%~dp0yanky_web.py"
exit /b 0

:findpython
rem Prefer the Python launcher (pyw), then pythonw on PATH, then a per-user install.
set "PY="
for %%L in ("%LOCALAPPDATA%\Programs\Python\Launcher\pyw.exe" "%WINDIR%\pyw.exe") do (
  if not defined PY if exist "%%~L" set PY="%%~L" -3
)
if defined PY exit /b 0
where pyw >nul 2>nul && (set "PY=pyw -3" & exit /b 0)
where pythonw >nul 2>nul && (set "PY=pythonw" & exit /b 0)
for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do (
  if exist "%%~D\pythonw.exe" set PY="%%~D\pythonw.exe"
)
exit /b 0

:notunzipped
echo.
echo  Yanky's files aren't next to this .bat.
echo  If you opened it from inside the zip: right-click the zip, choose "Extract All...",
echo  then run "Start Yanky.bat" from the extracted folder.
echo.
pause
exit /b 1

:manual
echo.
echo  Install Python from https://www.python.org/downloads/
echo  On the first screen, tick "Add python.exe to PATH", then run this again.
echo.
start "" https://www.python.org/downloads/
pause
exit /b 1
