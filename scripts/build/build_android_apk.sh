#!/bin/zsh
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
APP_SRC="$ROOT_DIR/device-agents/android/native-apk"
BUILD_DIR="$ROOT_DIR/installers/android/build"
APK_OUT="$ROOT_DIR/installers/android/HJ-PREET-Android-2.0.0.apk"

ANDROID_SDK="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
BUILD_TOOLS="$ANDROID_SDK/build-tools/36.0.0"
PLATFORM_JAR="$ANDROID_SDK/platforms/android-35/android.jar"

if [ ! -d "$BUILD_TOOLS" ] || [ ! -f "$PLATFORM_JAR" ]; then
  echo "Android SDK build-tools 36.0.0 or android-35 missing in $ANDROID_SDK"
  exit 1
fi

rm -rf "$BUILD_DIR"
mkdir -p "$BUILD_DIR/res_compiled" "$BUILD_DIR/gen" "$BUILD_DIR/classes" "$BUILD_DIR/dex" "$ROOT_DIR/installers/android"

echo "0. Generating Android mipmap PNG launcher icons..."
ICON_SRC="$ROOT_DIR/installers/macos/build/hj_1024.png"
if [ ! -f "$ICON_SRC" ]; then
  swiftc -O -framework AppKit "$ROOT_DIR/installers/macos/generate_hj_icon.swift" -o "$BUILD_DIR/gen_icon"
  "$BUILD_DIR/gen_icon" "$BUILD_DIR/hj_1024.png"
  ICON_SRC="$BUILD_DIR/hj_1024.png"
fi

generate_mipmap() {
  local DENSITY="$1"
  local SIZE="$2"
  local DIR="$APP_SRC/res/mipmap-$DENSITY"
  mkdir -p "$DIR"
  sips -z "$SIZE" "$SIZE" "$ICON_SRC" --out "$DIR/ic_launcher.png" >/dev/null
  cp "$DIR/ic_launcher.png" "$DIR/ic_launcher_round.png"
}

generate_mipmap mdpi 48
generate_mipmap hdpi 72
generate_mipmap xhdpi 96
generate_mipmap xxhdpi 144
generate_mipmap xxxhdpi 192

echo "1. Compiling Android resources with aapt2..."
"$BUILD_TOOLS/aapt2" compile --dir "$APP_SRC/res" -o "$BUILD_DIR/res_compiled/resources.zip"

echo "2. Linking base APK & generating R.java..."
"$BUILD_TOOLS/aapt2" link \
  -o "$BUILD_DIR/unsigned.apk" \
  -I "$PLATFORM_JAR" \
  --min-sdk-version 26 \
  --target-sdk-version 34 \
  --manifest "$APP_SRC/AndroidManifest.xml" \
  --java "$BUILD_DIR/gen" \
  "$BUILD_DIR/res_compiled/resources.zip"

echo "3. Compiling Java sources..."
javac --release 11 \
  -classpath "$PLATFORM_JAR" \
  -d "$BUILD_DIR/classes" \
  "$BUILD_DIR/gen/com/hj/preet/R.java" \
  "$APP_SRC/src/com/hj/preet/"*.java

echo "4. Dexing classes with d8..."
"$BUILD_TOOLS/d8" \
  --release \
  --lib "$PLATFORM_JAR" \
  --min-api 26 \
  --output "$BUILD_DIR/dex" \
  "$BUILD_DIR/classes/com/hj/preet/"*.class

echo "5. Adding classes.dex to APK..."
(cd "$BUILD_DIR/dex" && zip -q -u "$BUILD_DIR/unsigned.apk" classes.dex)

echo "6. Aligning & signing HJ-PREET-Android-2.0.0.apk (v1 + v2 + v3)..."
"$BUILD_TOOLS/zipalign" -f 4 "$BUILD_DIR/unsigned.apk" "$BUILD_DIR/aligned.apk"

KEYSTORE="$ROOT_DIR/installers/android/preet-debug.keystore"
if [ ! -f "$KEYSTORE" ]; then
  keytool -genkeypair -v -keystore "$KEYSTORE" -storepass preet123 -keypass preet123 \
    -alias preetkey -keyalg RSA -keysize 2048 -validity 10000 \
    -dname "CN=HJ PREET, OU=Creator Himanshu Sharma, O=HJ, L=IN, C=IN" >/dev/null 2>&1
fi

"$BUILD_TOOLS/apksigner" sign \
  --ks "$KEYSTORE" \
  --ks-pass pass:preet123 \
  --key-pass pass:preet123 \
  --min-sdk-version 26 \
  --v1-signing-enabled true \
  --v2-signing-enabled true \
  --v3-signing-enabled true \
  --out "$APK_OUT" \
  "$BUILD_DIR/aligned.apk"

"$BUILD_TOOLS/apksigner" verify --verbose "$APK_OUT"
echo "Built & verified APK: $APK_OUT"
ls -lh "$APK_OUT"
