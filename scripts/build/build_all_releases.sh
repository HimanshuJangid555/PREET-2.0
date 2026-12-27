#!/bin/zsh
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
REL_DIR="$ROOT_DIR/releases"

rm -rf "$REL_DIR"
mkdir -p \
  "$REL_DIR/macOS/Intel" \
  "$REL_DIR/macOS/Apple-Silicon" \
  "$REL_DIR/Android" \
  "$REL_DIR/Windows" \
  "$REL_DIR/Linux" \
  "$REL_DIR/iOS-iPadOS"

echo "=== 1. Generating shared HJ AppIcon.icns ==="
TMP_BUILD="$ROOT_DIR/installers/macos/build_multi"
rm -rf "$TMP_BUILD"
mkdir -p "$TMP_BUILD/AppIcon.iconset"
swiftc -O -framework AppKit "$ROOT_DIR/installers/macos/generate_hj_icon.swift" -o "$TMP_BUILD/gen_icon"
"$TMP_BUILD/gen_icon" "$TMP_BUILD/hj_1024.png"

for sz in 16 32 64 128 256 512 1024; do
  sips -z "$sz" "$sz" "$TMP_BUILD/hj_1024.png" --out "$TMP_BUILD/AppIcon.iconset/icon_${sz}.png" >/dev/null
done
python3 - "$TMP_BUILD/AppIcon.iconset" "$TMP_BUILD/AppIcon.icns" << 'PYEOF'
import struct, sys
from pathlib import Path
iconset = Path(sys.argv[1])
out_icns = Path(sys.argv[2])
mapping = [
    (b"icp4", 16), (b"icp5", 32), (b"icp6", 64),
    (b"ic07", 128), (b"ic08", 256), (b"ic09", 512), (b"ic10", 1024),
    (b"ic11", 32), (b"ic12", 64), (b"ic13", 256), (b"ic14", 512),
]
chunks = [tag + struct.pack(">I", (iconset / f"icon_{sz}.png").stat().st_size + 8) + (iconset / f"icon_{sz}.png").read_bytes() for tag, sz in mapping]
body = b"".join(chunks)
out_icns.write_bytes(b"icns" + struct.pack(">I", len(body) + 8) + body)
PYEOF

build_macos_arch() {
  local TARGET_TRIPLE="$1"
  local ARCH_LABEL="$2"
  local OUT_FOLDER="$3"
  local STAGE="$TMP_BUILD/$ARCH_LABEL"
  local APP_BUNDLE="$STAGE/HJ-PREET.app"
  local DMG_STAGE="$STAGE/dmg-stage"
  local BUNDLE_RES="$APP_BUNDLE/Contents/Resources/preet-bundle"

  echo "=== Building macOS $ARCH_LABEL ($TARGET_TRIPLE) ==="
  mkdir -p "$APP_BUNDLE/Contents/MacOS" "$BUNDLE_RES/core-backend" "$BUNDLE_RES/desktop-app/standalone" "$BUNDLE_RES/device-agents/macos" "$BUNDLE_RES/shared" "$DMG_STAGE"

  cp "$TMP_BUILD/AppIcon.icns" "$APP_BUNDLE/Contents/Resources/AppIcon.icns"

  cat > "$APP_BUNDLE/Contents/Info.plist" << 'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key><string>en</string>
  <key>CFBundleExecutable</key><string>HJ-PREET</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundleIdentifier</key><string>com.hj.preet</string>
  <key>CFBundleInfoDictionaryVersion</key><string>6.0</string>
  <key>CFBundleName</key><string>HJ-PREET</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>2.0.0</string>
  <key>CFBundleVersion</key><string>2</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSMicrophoneUsageDescription</key><string>PREET uses your microphone to understand your voice commands locally.</string>
  <key>NSSpeechRecognitionUsageDescription</key><string>PREET converts spoken commands into actions locally on your Mac.</string>
  <key>NSBluetoothAlwaysUsageDescription</key><string>PREET uses Bluetooth to auto-link and verify your paired SONAM companion device in range.</string>
  <key>NSBluetoothPeripheralUsageDescription</key><string>PREET connects with paired Bluetooth companion devices locally.</string>
  <key>NSCameraUsageDescription</key><string>PREET accesses your camera only when you explicitly ask to capture a photo.</string>
  <key>NSLocationWhenInUseUsageDescription</key><string>PREET checks local Wi-Fi network info only when requested.</string>
  <key>NSLocalNetworkUsageDescription</key><string>PREET communicates with your paired companion device over your local Wi-Fi network.</string>
  <key>NSDesktopFolderUsageDescription</key><string>PREET needs Desktop access only when working with approved Desktop files.</string>
  <key>NSDocumentsFolderUsageDescription</key><string>PREET indexes Documents only when approved.</string>
  <key>NSDownloadsFolderUsageDescription</key><string>PREET helps organize or scan Downloads only when requested.</string>
  <key>NSAppleEventsUsageDescription</key><string>PREET uses macOS Automation events only for owner-approved app, browser, and media commands.</string>
  <key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
</dict>
</plist>
PLIST

  cat > "$STAGE/agent-info.plist" << 'APLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleIdentifier</key><string>com.hj.preet.agent</string>
  <key>CFBundleName</key><string>PreetMacAgent</string>
  <key>NSMicrophoneUsageDescription</key><string>PREET uses your microphone to understand your voice commands locally.</string>
  <key>NSSpeechRecognitionUsageDescription</key><string>PREET converts spoken commands into actions locally on your Mac.</string>
  <key>NSBluetoothAlwaysUsageDescription</key><string>PREET uses Bluetooth to auto-link and verify your paired SONAM companion device in range.</string>
  <key>NSBluetoothPeripheralUsageDescription</key><string>PREET connects with paired Bluetooth companion devices locally.</string>
  <key>NSCameraUsageDescription</key><string>PREET accesses your camera only when you explicitly ask to capture a photo.</string>
  <key>NSLocationWhenInUseUsageDescription</key><string>PREET checks local Wi-Fi network info only when requested.</string>
  <key>NSAppleEventsUsageDescription</key><string>PREET uses macOS Automation events only for owner-approved app, browser, and media commands.</string>
</dict>
</plist>
APLIST

  swiftc -O -target "$TARGET_TRIPLE" \
    -framework AppKit -framework ApplicationServices -framework AVFoundation -framework CoreGraphics -framework CoreWLAN -framework CryptoKit -framework IOBluetooth -framework PDFKit \
    -Xlinker -sectcreate -Xlinker __TEXT -Xlinker __info_plist -Xlinker "$STAGE/agent-info.plist" \
    "$ROOT_DIR/device-agents/macos/Sources/PreetAgent/PreetMacCore.swift" \
    "$ROOT_DIR/device-agents/macos/Sources/PreetAgent/main.swift" \
    -o "$BUNDLE_RES/device-agents/macos/PreetMacAgent"
  chmod +x "$BUNDLE_RES/device-agents/macos/PreetMacAgent"

  swiftc -O -target "$TARGET_TRIPLE" \
    -framework AppKit -framework WebKit -framework AVFoundation -framework CoreAudio -framework Speech -framework ApplicationServices -framework CoreGraphics -framework CoreWLAN -framework CryptoKit -framework IOBluetooth -framework PDFKit \
    -Xlinker -sectcreate -Xlinker __TEXT -Xlinker __info_plist -Xlinker "$APP_BUNDLE/Contents/Info.plist" \
    "$ROOT_DIR/device-agents/macos/Sources/PreetAgent/PreetMacCore.swift" \
    "$ROOT_DIR/installers/macos/AppLauncher/main.swift" \
    -o "$APP_BUNDLE/Contents/MacOS/HJ-PREET"
  chmod +x "$APP_BUNDLE/Contents/MacOS/HJ-PREET"

  cp -R "$ROOT_DIR/core-backend/." "$BUNDLE_RES/core-backend/"
  find "$BUNDLE_RES/core-backend" -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true
  find "$BUNDLE_RES/core-backend/storage/db" -maxdepth 1 -type f -delete 2>/dev/null || true
  cp -R "$ROOT_DIR/shared/." "$BUNDLE_RES/shared/"
  cp -R "$ROOT_DIR/desktop-app/standalone/." "$BUNDLE_RES/desktop-app/standalone/"

  local SIGN_ID="${PREET_CODESIGN_IDENTITY:--}"
  codesign --force --sign "$SIGN_ID" --identifier "com.hj.preet.agent" "$BUNDLE_RES/device-agents/macos/PreetMacAgent"
  codesign --force --sign "$SIGN_ID" --identifier "com.hj.preet" "$APP_BUNDLE"
  codesign --verify --verbose=2 "$BUNDLE_RES/device-agents/macos/PreetMacAgent"
  codesign --verify --deep --strict --verbose=2 "$APP_BUNDLE"

  # 1. Create DMG with one-click Install-HJ-PREET.command helper
  cp -R "$APP_BUNDLE" "$DMG_STAGE/HJ-PREET.app"
  ln -s /Applications "$DMG_STAGE/Applications"
  cp "$ROOT_DIR/installers/macos/install_startup_agent.sh" "$DMG_STAGE/Enable-Startup-Service.command"
  chmod +x "$DMG_STAGE/Enable-Startup-Service.command"
  cat > "$DMG_STAGE/Install-HJ-PREET.command" << 'INSTCMD'
#!/bin/zsh
set -euo pipefail
DMG_DIR="$(cd "$(dirname "$0")" && pwd)"
echo "Installing HJ · PREET v2.0.0 into /Applications..."
pkill -f '/Applications/HJ-PREET.app' 2>/dev/null || true
rm -rf /Applications/HJ-PREET.app
ditto "$DMG_DIR/HJ-PREET.app" /Applications/HJ-PREET.app
xattr -dr com.apple.quarantine /Applications/HJ-PREET.app 2>/dev/null || true
chmod +x /Applications/HJ-PREET.app/Contents/MacOS/HJ-PREET
chmod +x /Applications/HJ-PREET.app/Contents/Resources/preet-bundle/device-agents/macos/PreetMacAgent
"$DMG_DIR/Enable-Startup-Service.command" || true
open /Applications/HJ-PREET.app
echo "Done! Grant Microphone, Speech Recognition & Accessibility when prompted."
INSTCMD
  chmod +x "$DMG_STAGE/Install-HJ-PREET.command"
  hdiutil create -volname "HJ PREET 2.0.0 ($ARCH_LABEL)" -srcfolder "$DMG_STAGE" -ov -format UDZO \
    "$OUT_FOLDER/HJ-PREET-2.0.0-macOS-$ARCH_LABEL.dmg" >/dev/null

  # 2. Create PKG installer with postinstall setup
  local PKG_SCRIPTS="$STAGE/pkg-scripts"
  mkdir -p "$PKG_SCRIPTS"
  cat > "$PKG_SCRIPTS/postinstall" << 'POSTINST'
#!/bin/zsh
xattr -dr com.apple.quarantine /Applications/HJ-PREET.app 2>/dev/null || true
chmod +x /Applications/HJ-PREET.app/Contents/MacOS/HJ-PREET 2>/dev/null || true
chmod +x /Applications/HJ-PREET.app/Contents/Resources/preet-bundle/device-agents/macos/PreetMacAgent 2>/dev/null || true
exit 0
POSTINST
  chmod +x "$PKG_SCRIPTS/postinstall"
  pkgbuild --component "$APP_BUNDLE" --install-location /Applications --scripts "$PKG_SCRIPTS" \
    "$OUT_FOLDER/HJ-PREET-2.0.0-macOS-$ARCH_LABEL.pkg" >/dev/null

  # Keep local host arch ready in installers/macos/build/HJ-PREET.app & device-agents/macos/PreetMacAgent
  local HOST_ARCH
  HOST_ARCH="$(uname -m)"
  if [[ ("$ARCH_LABEL" == "Intel" && "$HOST_ARCH" == "x86_64") || ("$ARCH_LABEL" == "AppleSilicon" && "$HOST_ARCH" == "arm64") ]]; then
    mkdir -p "$ROOT_DIR/installers/macos/build"
    rm -rf "$ROOT_DIR/installers/macos/build/HJ-PREET.app" "$ROOT_DIR/HJ-PREET.app"
    cp -R "$APP_BUNDLE" "$ROOT_DIR/installers/macos/build/HJ-PREET.app"
    cp -R "$APP_BUNDLE" "$ROOT_DIR/HJ-PREET.app"
    cp "$BUNDLE_RES/device-agents/macos/PreetMacAgent" "$ROOT_DIR/device-agents/macos/PreetMacAgent"
    chmod +x "$ROOT_DIR/device-agents/macos/PreetMacAgent"
    cp "$OUT_FOLDER/HJ-PREET-2.0.0-macOS-$ARCH_LABEL.dmg" "$ROOT_DIR/installers/macos/HJ-PREET-2.0.0-macOS.dmg"
  fi

  echo "  -> $OUT_FOLDER/HJ-PREET-2.0.0-macOS-$ARCH_LABEL.dmg"
  echo "  -> $OUT_FOLDER/HJ-PREET-2.0.0-macOS-$ARCH_LABEL.pkg"
  file "$APP_BUNDLE/Contents/MacOS/HJ-PREET"
}

build_macos_arch "x86_64-apple-macos13.0" "Intel" "$REL_DIR/macOS/Intel"
build_macos_arch "arm64-apple-macos13.0" "AppleSilicon" "$REL_DIR/macOS/Apple-Silicon"

echo "=== 2. Building Android APK (SONAM) ==="
zsh "$ROOT_DIR/scripts/build/build_android_apk.sh"
cp "$ROOT_DIR/installers/android/HJ-PREET-Android-2.0.0.apk" "$REL_DIR/Android/HJ-SONAM-Android-2.0.0.apk"

echo "=== 3. Packaging Linux Bundle ==="
LINUX_STAGE="$TMP_BUILD/linux-stage/HJ-PREET-2.0.0-Linux"
mkdir -p "$LINUX_STAGE/core-backend" "$LINUX_STAGE/desktop-app/standalone" "$LINUX_STAGE/device-agents/linux" "$LINUX_STAGE/shared"
cp -R "$ROOT_DIR/core-backend/." "$LINUX_STAGE/core-backend/"
find "$LINUX_STAGE/core-backend" -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true
find "$LINUX_STAGE/core-backend/storage/db" -maxdepth 1 -type f -delete 2>/dev/null || true
cp -R "$ROOT_DIR/desktop-app/standalone/." "$LINUX_STAGE/desktop-app/standalone/"
cp -R "$ROOT_DIR/device-agents/linux/." "$LINUX_STAGE/device-agents/linux/"
cp -R "$ROOT_DIR/shared/." "$LINUX_STAGE/shared/"
cp "$ROOT_DIR/installers/linux/preet-agent.service" "$LINUX_STAGE/"
cat > "$LINUX_STAGE/start_preet_linux.sh" << 'SH'
#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3.10+ is required. Install python3 first."
  exit 1
fi
if curl -fsS http://127.0.0.1:8765/api/v1/health >/dev/null 2>&1; then
  echo "HJ · PREET 2.0 is already running at http://127.0.0.1:8765/"
else
  export PREET_BIND="0.0.0.0"
  nohup python3 "$HERE/device-agents/linux/preet_linux_agent.py" >/tmp/preet_linux_agent.log 2>&1 &
  nohup python3 "$HERE/core-backend/server.py" >/tmp/preet_linux_core.log 2>&1 &
  sleep 1.6
fi
APP_URL="http://127.0.0.1:8765/"
if command -v google-chrome >/dev/null 2>&1; then
  nohup google-chrome --app="$APP_URL" >/dev/null 2>&1 &
elif command -v chromium >/dev/null 2>&1; then
  nohup chromium --app="$APP_URL" >/dev/null 2>&1 &
elif command -v chromium-browser >/dev/null 2>&1; then
  nohup chromium-browser --app="$APP_URL" >/dev/null 2>&1 &
else
  xdg-open "$APP_URL" 2>/dev/null || true
fi
echo "HJ · PREET 2.0 daemon active in background at http://127.0.0.1:8765/ (keeps working after closing window)"
SH
chmod +x "$LINUX_STAGE/start_preet_linux.sh"

cat > "$LINUX_STAGE/install_preet_linux.sh" << 'LINST'
#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$HOME/.local/share/applications"
cat > "$HOME/.local/share/applications/hj-preet.desktop" << DESK
[Desktop Entry]
Type=Application
Name=HJ PREET
Comment=Offline-First Personal AI Assistant
Exec=$HERE/start_preet_linux.sh
Terminal=false
Categories=Utility;
DESK
echo "Desktop app launcher created: $HOME/.local/share/applications/hj-preet.desktop"
exec "$HERE/start_preet_linux.sh"
LINST
chmod +x "$LINUX_STAGE/install_preet_linux.sh"

tar -czf "$REL_DIR/Linux/HJ-PREET-2.0.0-Linux.tar.gz" -C "$TMP_BUILD/linux-stage" "HJ-PREET-2.0.0-Linux"
cp "$ROOT_DIR/installers/linux/preet-agent.service" "$REL_DIR/Linux/preet-agent.service"

echo "=== 4. Preparing Windows & iOS Release Folders ==="
cp "$ROOT_DIR/installers/windows/"* "$REL_DIR/Windows/"
WIN_STAGE="$TMP_BUILD/win-stage/HJ-PREET-2.0.0-Windows"
mkdir -p "$WIN_STAGE/core-backend" "$WIN_STAGE/desktop-app/standalone" "$WIN_STAGE/device-agents/windows" "$WIN_STAGE/shared" "$WIN_STAGE/installers/windows"
cp -R "$ROOT_DIR/core-backend/." "$WIN_STAGE/core-backend/"
find "$WIN_STAGE/core-backend" -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true
find "$WIN_STAGE/core-backend/storage/db" -maxdepth 1 -type f -delete 2>/dev/null || true
cp -R "$ROOT_DIR/desktop-app/standalone/." "$WIN_STAGE/desktop-app/standalone/"
cp -R "$ROOT_DIR/device-agents/windows/." "$WIN_STAGE/device-agents/windows/"
cp -R "$ROOT_DIR/shared/." "$WIN_STAGE/shared/"
cp -R "$ROOT_DIR/installers/windows/." "$WIN_STAGE/installers/windows/"
(cd "$TMP_BUILD/win-stage" && zip -rq "$REL_DIR/Windows/HJ-PREET-2.0.0-Windows-Setup.zip" "HJ-PREET-2.0.0-Windows")
cat > "$REL_DIR/Windows/build_windows_exe.ps1" << 'PS1'
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$Proj = Join-Path $Root "device-agents\windows\PreetAgent\PreetWindowsAgent.csproj"
dotnet publish "$Proj" -c Release -r win-x64 --self-contained false -o "$PSScriptRoot\PreetWindowsAgent-win-x64"
Write-Host "Built PreetWindowsAgent.exe in $PSScriptRoot\PreetWindowsAgent-win-x64\"
PS1
cp "$ROOT_DIR/device-agents/ios/README.md" "$REL_DIR/iOS-iPadOS/README.md"
cp "$ROOT_DIR/device-agents/ios/Package.swift" "$REL_DIR/iOS-iPadOS/Package.swift"

rm -rf "$TMP_BUILD"
echo "=== All releases ready under $REL_DIR ==="
ls -lh "$REL_DIR/macOS/Intel" "$REL_DIR/macOS/Apple-Silicon" "$REL_DIR/Android" "$REL_DIR/Linux" "$REL_DIR/Windows" "$REL_DIR/iOS-iPadOS"
