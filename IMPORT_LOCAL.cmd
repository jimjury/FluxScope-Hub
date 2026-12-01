@echo off
setlocal
cd /d "%~dp0"
if "%~1"=="" (
 echo Drag your SOC_View.zip onto this file. Do not run the local application during import.
 pause
 exit /b 1
)
where python >nul 2>nul
if errorlevel 1 (
 py -3 -B tools\import_local_archive.py "%~1"
) else (
 python -B tools\import_local_archive.py "%~1"
)
if errorlevel 1 echo Import failed. Existing files were preserved.
pause
