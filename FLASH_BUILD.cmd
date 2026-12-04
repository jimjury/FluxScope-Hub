@echo off
setlocal
cd /d "%~dp0"
where idf.py >nul 2>nul
if errorlevel 1 (
 echo Open ESP-IDF 5.5.x Command Prompt and run this file. No firmware binary is shipped.
 pause
 exit /b 1
)
set PROFILE=%~1
if "%PROFILE%"=="" set PROFILE=rndis
if /i "%PROFILE%"=="rndis" (
 set DEFAULTS=sdkconfig.defaults;sdkconfig.rndis
) else if /i "%PROFILE%"=="ncm" (
 set DEFAULTS=sdkconfig.defaults
) else (
 echo Use rndis or ncm.
 exit /b 1
)
python tools\stage_web.py || exit /b 1
python tools\ota_package.py bundle firmware\web_image firmware\FluxScope-Hub-web.bin || exit /b 1
cd firmware
idf.py -B build-%PROFILE% -D SDKCONFIG=sdkconfig.%PROFILE%.generated -D "SDKCONFIG_DEFAULTS=%DEFAULTS%" set-target esp32s3 || exit /b 1
idf.py -B build-%PROFILE% -D SDKCONFIG=sdkconfig.%PROFILE%.generated -D "SDKCONFIG_DEFAULTS=%DEFAULTS%" build || exit /b 1
cd build-%PROFILE%
python -m esptool --chip esp32s3 merge_bin -o FluxScope-Hub-%PROFILE%.bin @flash_args || exit /b 1
copy /Y fluxscope_hub.bin FluxScope-Hub-%PROFILE%-ota.bin >nul || exit /b 1
python -c "from pathlib import Path; assert 0 < Path('FluxScope-Hub-%PROFILE%-ota.bin').stat().st_size <= 3145728" || exit /b 1
echo Firmware image built: %CD%\FluxScope-Hub-%PROFILE%.bin
pause
