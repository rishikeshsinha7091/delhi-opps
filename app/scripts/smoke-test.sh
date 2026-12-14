#!/usr/bin/env bash
# Launch the app on the CI emulator and report whether it stays up, plus any crash log.
set -u
APK="$1"
PKG=com.delhiopps.app
adb install -r "$APK"
adb logcat -c
adb shell monkey -p "$PKG" -c android.intent.category.LAUNCHER 1 >/dev/null
sleep 40
echo "===== process ====="
if adb shell pidof "$PKG"; then echo "APP RUNNING"; STATUS=0; else echo "APP NOT RUNNING"; STATUS=1; fi
echo "===== crash / JS errors ====="
adb logcat -d -b crash,main,system | grep -E "FATAL|AndroidRuntime|ReactNativeJS|ReactNative|Exception|Error:|expo" | grep -v "^--------" | head -150
echo "===== on-screen text ====="
adb shell uiautomator dump /sdcard/ui.xml >/dev/null 2>&1
adb shell cat /sdcard/ui.xml | grep -o 'text="[^"]*"' | grep -v 'text=""' | head -60
adb exec-out screencap -p > smoke.png
adb logcat -d > logcat.txt
exit $STATUS
