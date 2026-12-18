#!/usr/bin/env bash
set -euo pipefail

SDK="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-/opt/android-sdk-linux}}"
BT="$(ls -d "$SDK"/build-tools/* | sort -V | tail -n 1)"
ANDROID_JAR="$SDK/platforms/android-34/android.jar"

# Generate CharmConfig.java silently from local.properties
TOKEN="$(sed -n 's/^charm\.token=//p' local.properties | tr -d '\r\n')"
cat << JAVA > src/com/charm/launcher/CharmConfig.java
package com.charm.launcher;
final class CharmConfig {
    static final String TOKEN = "${TOKEN}";
}
JAVA

rm -rf build charm-launcher.apk
mkdir -p build/res build/gen build/obj build/dex

"$BT/aapt2" compile --dir res -o build/res/res.zip
"$BT/aapt2" link -I "$ANDROID_JAR" \
  --manifest AndroidManifest.xml \
  -A assets \
  -o build/unsigned.apk \
  --java build/gen \
  build/res/res.zip

javac -source 8 -target 8 -cp "$ANDROID_JAR" -d build/obj $(find src build/gen -name '*.java')
"$BT/d8" --lib "$ANDROID_JAR" --min-api 33 --output build/dex $(find build/obj -name '*.class')

python3 - << 'PY'
import zipfile
with zipfile.ZipFile("build/unsigned.apk", "a", compression=zipfile.ZIP_DEFLATED) as z:
    z.write("build/dex/classes.dex", "classes.dex")
PY

"$BT/zipalign" -f -p 4 build/unsigned.apk build/aligned.apk
if [ ! -f debug.keystore ]; then
  keytool -genkeypair -keystore debug.keystore -storepass android -keypass android \
    -alias androiddebugkey -keyalg RSA -keysize 2048 -validity 10000 \
    -dname "CN=Charm,O=Charm,C=US" >/dev/null 2>&1
fi

"$BT/apksigner" sign --ks debug.keystore --ks-pass pass:android --out charm-launcher.apk build/aligned.apk
ls -lh charm-launcher.apk
