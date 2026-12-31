#!/usr/bin/env bash
set -uo pipefail
mkdir -p ../reports/android-app/emulator
adb shell getprop ro.build.version.release > ../reports/android-app/emulator/android-version.txt
adb shell dumpsys webviewupdate > ../reports/android-app/emulator/webview-provider.txt
bash gradlew --no-daemon --console=plain connectedDebugAndroidTest
result=$?
# Only this synthetic test application's evidence is collected.
adb pull /sdcard/Android/data/com.fluxscope.android.preview/files/test-evidence ../reports/android-app/emulator/ || true
adb exec-out screencap -p > ../reports/android-app/emulator/final-screen.png || true
adb logcat -d -t 300 AndroidRuntime:E '*:S' > ../reports/android-app/emulator/runtime-errors.txt || true
exit "$result"
