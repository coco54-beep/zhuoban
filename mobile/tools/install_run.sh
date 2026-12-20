#!/bin/bash
# 安装并启动已构建的 debug APK，然后把 WebView 调试端口转发到本机 9222（供 tools/cdp_eval.py 使用）
set -e
ADB="${ADB:-adb}"
HERE="$(cd "$(dirname "$0")" && pwd)"
APK="${1:-$HERE/../android/app/build/outputs/apk/debug/app-debug.apk}"
"$ADB" start-server >/dev/null 2>&1
timeout 120 bash -c "until \"$ADB\" shell getprop sys.boot_completed 2>/dev/null | grep -q 1; do sleep 2; done"
"$ADB" install -r "$APK" 2>&1 | tail -1
"$ADB" shell am force-stop com.zhuoban.pet || true
"$ADB" shell am start -n com.zhuoban.pet/.MainActivity >/dev/null
sleep 3
PID=$("$ADB" shell pidof com.zhuoban.pet | tr -d '\r')
"$ADB" forward tcp:9222 localabstract:webview_devtools_remote_$PID >/dev/null
echo "pid=$PID"
