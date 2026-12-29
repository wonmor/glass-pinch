#!/bin/bash
# Builds glass-pinch.apk (Glass helper) without Gradle.
# Needs: openjdk-17-jdk-headless aapt dalvik-exchange zipalign apksigner android-sdk-platform-23
set -euo pipefail
cd "$(dirname "$0")"
JAR=/usr/lib/android-sdk/platforms/android-23/android.jar
JAVAC=/usr/lib/jvm/java-17-openjdk-amd64/bin/javac
KEYTOOL=/usr/lib/jvm/java-17-openjdk-amd64/bin/keytool
rm -rf build && mkdir -p build/classes

"$JAVAC" --release 8 -nowarn -cp "$JAR" -d build/classes $(find src -name '*.java')
dalvik-exchange --dex --min-sdk-version=19 --output=build/classes.dex build/classes
aapt package -f -M AndroidManifest.xml -I "$JAR" -F build/unsigned.apk
(cd build && aapt add unsigned.apk classes.dex >/dev/null)
zipalign -f 4 build/unsigned.apk build/aligned.apk

KS=debug.keystore
[ -f "$KS" ] || "$KEYTOOL" -genkeypair -keystore "$KS" -storepass android -keypass android \
    -alias glass-pinch -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=GlassPinch" >/dev/null 2>&1
apksigner sign --ks "$KS" --ks-pass pass:android --key-pass pass:android \
    --min-sdk-version 19 --out ../glass-pinch.apk build/aligned.apk
echo "Built $(cd .. && pwd)/glass-pinch.apk"
