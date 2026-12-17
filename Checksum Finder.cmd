@echo off
setlocal
cd /d "%~dp0" || goto failed
where py.exe >nul 2>nul
if errorlevel 1 goto python
py -3 main.py
if errorlevel 1 goto failed
exit /b 0
:python
python main.py
if errorlevel 1 goto failed
exit /b 0
:failed
echo.
echo Checksum Finder did not exit successfully. Check that Python 3.10 or newer is installed.
pause
exit /b 1
