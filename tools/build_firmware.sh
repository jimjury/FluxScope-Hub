#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python tools/stage_web.py
python tools/ota_package.py bundle firmware/web_image firmware/FluxScope-Hub-web.bin
# Missing trust key disables OTA verification; never generate a production key in CI.
printf "%s\n" "${FLUXSCOPE_OTA_PUBLIC_KEY_PEM:-OTA_DISABLED_NO_TRUST_KEY}" > firmware/main/ota_trust.pem
profile=${1:-ncm}
if [[ "$profile" == rndis ]]; then defaults="sdkconfig.defaults;sdkconfig.rndis"; elif [[ "$profile" == ncm ]]; then defaults=sdkconfig.defaults; else echo 'profile must be ncm or rndis'; exit 2; fi
cd firmware
idf.py -B "build-$profile" -D "SDKCONFIG=sdkconfig.$profile.generated" -D "SDKCONFIG_DEFAULTS=$defaults" set-target esp32s3
idf.py -B "build-$profile" -D "SDKCONFIG=sdkconfig.$profile.generated" -D "SDKCONFIG_DEFAULTS=$defaults" build
cd "build-$profile"
# Use IDF's actual flasher_args, no guessed offsets.
python -m esptool --chip esp32s3 merge_bin -o "FluxScope-Hub-$profile.bin" @flash_args
app_bin="fluxscope_hub.bin"
[[ -s "$app_bin" ]] || { echo "Missing application image: $app_bin"; exit 1; }
app_size=$(stat -c%s "$app_bin")
(( app_size > 0 && app_size <= 3145728 )) || { echo "OTA app image exceeds the 3 MiB slot: $app_size bytes"; exit 1; }
cp "$app_bin" "FluxScope-Hub-$profile-ota.bin"
echo "OTA application image: $app_size bytes / 3145728 bytes"
