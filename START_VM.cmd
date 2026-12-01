@echo off
setlocal
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
 py -3 -B tools\start_vm.py %*
) else (
 python -B tools\start_vm.py %*
)
pause
