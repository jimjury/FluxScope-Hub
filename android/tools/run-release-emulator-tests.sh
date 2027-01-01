#!/usr/bin/env bash
set -euo pipefail
mkdir -p ../reports/android-app-release
python3 ../tools/stage_web.py
python3 tools/device_fixture.py > ../reports/android-app-release/synthetic-fixture.log 2>&1 &
fixture_pid=$!
collect_diagnostics() {
    adb shell dumpsys webviewupdate > ../reports/android-app-release/webview-provider.txt 2>&1 || true
    adb logcat -d -b crash > ../reports/android-app-release/crash-buffer.txt 2>&1 || true
    adb logcat -d -t 500 AndroidRuntime:E '*:S' > ../reports/android-app-release/runtime-errors.txt 2>&1 || true
    kill "$fixture_pid" 2>/dev/null || true
}
trap collect_diagnostics EXIT
python3 - <<'PY'
import time,urllib.request
for attempt in range(30):
    try:
        urllib.request.urlopen('http://127.0.0.1:18943/api/mobile/state',timeout=2).read();break
    except OSError:
        if attempt==29:raise
        time.sleep(.1)
PY
version=$(tr -d '\r\n' < VERSION)
adb install --no-streaming -r "../release-input/FluxScope-Android-V$version.apk"
adb install --no-streaming -r -t "../release-input/FluxScope-Android-instrumentation-V$version.apk"
adb shell am start -W -n com.fluxscope.android/.MainActivity > ../reports/android-app-release/cold-start.txt
sleep 5
cold_start_alive=true
adb shell pidof com.fluxscope.android >> ../reports/android-app-release/cold-start.txt || cold_start_alive=false
adb logcat -d -b crash > ../reports/android-app-release/cold-start-crashes.txt
if grep -Fq 'Process: com.fluxscope.android, PID:' ../reports/android-app-release/cold-start-crashes.txt; then cold_start_alive=false; fi
adb shell am force-stop com.fluxscope.android
output=/sdcard/Android/media/com.fluxscope.android/additional_test_output
adb shell mkdir -p "$output"
adb shell am instrument -w -r -e additionalTestOutputDir "$output" -e listener com.fluxscope.android.ReleaseEvidenceListener com.fluxscope.android.test/androidx.test.runner.AndroidJUnitRunner > ../reports/android-app-release/instrumentation.log 2>&1
adb pull "$output" ../reports/android-app-release/test-output
adb shell dumpsys webviewupdate > ../reports/android-app-release/webview-provider.txt
adb logcat -d -t 300 AndroidRuntime:E '*:S' > ../reports/android-app-release/runtime-errors.txt
adb uninstall com.fluxscope.android.test
python3 tools/finish_release_validation.py ../release-input
test "$cold_start_alive" = true
