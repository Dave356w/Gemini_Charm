#!/bin/bash
echo "Chromebook Linux"
df -h .
python3 --version
python3 -m pip --version
java -version
for tool in adb sdkmanager gradle; do command -v "$tool" || echo "$tool missing from PATH"; done
if [ -n "${GEMINI_API_KEY:-}" ]; then echo 'Gemini key set (untested)'; else echo 'Gemini key unset'; fi
command -v adb >/dev/null || exit 1
adb get-state || exit 1
adb shell 'getprop ro.product.model; wm size; wm density; df -h /data'
adb shell getevent -lp | grep -E 'add device|name:'
echo 'Roll up, roll down, press and release the side button. Stop with Ctrl+C.'
adb shell getevent -lt
