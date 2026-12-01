@echo off
setlocal
cd /d "%~dp0"
if not "%~1"=="" goto custom
where python >nul 2>nul
if not errorlevel 1 (
 python -B main.py serve
 goto done
)
py -3 --version >nul 2>nul
if not errorlevel 1 (
 py -3 -B main.py serve
 goto done
)
echo Python 3.8+ not found. Open an existing Conda prompt or drag python.exe onto START.cmd.
goto done
:custom
"%~1" -B main.py serve
:done
if errorlevel 1 pause
endlocal
