#!/usr/bin/env bash
set -uo pipefail
mkdir -p ../reports/android-app/emulator
python3 ../tools/stage_web.py
stage_result=$?
if test "$stage_result" -ne 0; then exit "$stage_result"; fi
python3 tools/device_fixture.py > ../reports/android-app/emulator/synthetic-fixture.log 2>&1 &
fixture_pid=$!
trap 'kill "$fixture_pid" 2>/dev/null || true' EXIT
python3 - <<'PY'
import time,urllib.request
for attempt in range(20):
    try:
        urllib.request.urlopen('http://127.0.0.1:18943/api/mobile/state',timeout=2).read()
        break
    except OSError:
        if attempt==19: raise
        time.sleep(.1)
PY
if test "$?" -ne 0; then exit 1; fi
adb shell getprop ro.build.version.release > ../reports/android-app/emulator/android-version.txt
adb shell dumpsys webviewupdate > ../reports/android-app/emulator/webview-provider.txt
adb shell mkdir -p /sdcard/Android/media/com.fluxscope.android.preview/additional_test_output
bash gradlew --no-daemon --console=plain connectedDebugAndroidTest
result=$?
# Only this synthetic test application's evidence is collected.
adb pull /sdcard/Android/data/com.fluxscope.android.preview/files/test-evidence ../reports/android-app/emulator/ || true
adb exec-out screencap -p > ../reports/android-app/emulator/final-screen.png || true
adb logcat -d -t 300 AndroidRuntime:E '*:S' > ../reports/android-app/emulator/runtime-errors.txt || true
exit "$result"
