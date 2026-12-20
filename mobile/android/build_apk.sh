#!/bin/bash
# 构建 Android debug APK（在 WSL / Linux 下运行；需要 JDK 17 与 Android SDK，并在 mobile/node_modules 下装好 @capacitor/android）
set -euo pipefail
cd "$(dirname "$0")"
export ANDROID_HOME="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-$HOME/Android/Sdk}}"
export ANDROID_SDK_ROOT="$ANDROID_HOME"
export JAVA_HOME="${JAVA_HOME:-/usr/lib/jvm/java-17-openjdk-amd64}"
bash ./gradlew assembleDebug --no-daemon --console=plain
