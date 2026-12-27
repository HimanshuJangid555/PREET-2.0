#!/bin/zsh
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
OUT_DIR="$ROOT_DIR/installers/macos/build"
APP_BUNDLE="$OUT_DIR/HJ-PREET.app"
DMG_STAGE="$OUT_DIR/dmg-stage"
DMG_OUT="$ROOT_DIR/installers/macos/HJ-PREET-2.0.0-macOS.dmg"

echo "1. Building PreetMacAgent..."
"$ROOT_DIR/scripts/build/build_macos_agent.sh"

echo "2. Generating HJ monogram AppIcon.icns..."
rm -rf "$OUT_DIR"
mkdir -p "$APP_BUNDLE/Contents/MacOS" "$APP_BUNDLE/Contents/Resources/preet-bundle" "$OUT_DIR/AppIcon.iconset"

swiftc -O -framework AppKit "$ROOT_DIR/installers/macos/generate_hj_icon.swift" -o "$OUT_DIR/gen_icon"
"$OUT_DIR/gen_icon" "$OUT_DIR/hj_1024.png"

for sz in 16 32 64 128 256 512 1024; do
  sips -z "$sz" "$sz" "$OUT_DIR/hj_1024.png" --out "$OUT_DIR/AppIcon.iconset/icon_${sz}.png" >/dev/null
done
python3 - "$OUT_DIR/AppIcon.iconset" "$APP_BUNDLE/Contents/Resources/AppIcon.icns" << 'PYEOF'
import struct, sys
from pathlib import Path

iconset = Path(sys.argv[1])
out_icns = Path(sys.argv[2])
mapping = [
    (b"icp4", 16), (b"icp5", 32), (b"icp6", 64),
    (b"ic07", 128), (b"ic08", 256), (b"ic09", 512), (b"ic10", 1024),
    (b"ic11", 32), (b"ic12", 64), (b"ic13", 256), (b"ic14", 512),
]
chunks = []
for tag, sz in mapping:
    data = (iconset / f"icon_{sz}.png").read_bytes()
    chunks.append(tag + struct.pack(">I", len(data) + 8) + data)
body = b"".join(chunks)
out_icns.write_bytes(b"icns" + struct.pack(">I", len(body) + 8) + body)
print(f"Wrote {out_icns} ({out_icns.stat().st_size} bytes)")
PYEOF

echo "3. Compiling HJ-PREET.app native launcher with Speech & AVFoundation..."
swiftc -O -framework AppKit -framework WebKit -framework AVFoundation -framework Speech \
  "$ROOT_DIR/installers/macos/AppLauncher/main.swift" \
  -o "$APP_BUNDLE/Contents/MacOS/HJ-PREET"

cat > "$APP_BUNDLE/Contents/Info.plist" << 'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key>
  <string>en</string>
  <key>CFBundleExecutable</key>
  <string>HJ-PREET</string>
  <key>CFBundleIconFile</key>
  <string>AppIcon</string>
  <key>CFBundleIdentifier</key>
  <string>com.hj.preet</string>
  <key>CFBundleInfoDictionaryVersion</key>
  <string>6.0</string>
  <key>CFBundleName</key>
  <string>HJ-PREET</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleShortVersionString</key>
  <string>2.0.0</string>
  <key>CFBundleVersion</key>
  <string>2</string>
  <key>LSMinimumSystemVersion</key>
  <string>13.0</string>
  <key>NSHighResolutionCapable</key>
  <true/>
  <key>NSMicrophoneUsageDescription</key>
  <string>PREET uses your microphone only when you activate Voice Mode to understand your spoken commands locally.</string>
  <key>NSSpeechRecognitionUsageDescription</key>
  <string>PREET converts your spoken commands into actions locally on your Mac.</string>
  <key>NSCameraUsageDescription</key>
  <string>PREET accesses your camera only when you explicitly ask to capture a photo.</string>
  <key>NSDesktopFolderUsageDescription</key>
  <string>PREET needs Desktop access only when working with approved Desktop files or Desktop mode.</string>
  <key>NSDocumentsFolderUsageDescription</key>
  <string>PREET indexes Documents only if you approve that folder.</string>
  <key>NSAppleEventsUsageDescription</key>
  <string>PREET uses macOS Automation events only for owner-approved app and media commands.</string>
  <key>NSAppTransportSecurity</key>
  <dict>
    <key>NSAllowsLocalNetworking</key>
    <true/>
  </dict>
</dict>
</plist>
PLIST

echo "4. Bundling Core, Shared Schemas, UI & PreetMacAgent inside HJ-PREET.app..."
BUNDLE_RES="$APP_BUNDLE/Contents/Resources/preet-bundle"
mkdir -p "$BUNDLE_RES/core-backend" "$BUNDLE_RES/desktop-app/standalone" "$BUNDLE_RES/device-agents/macos" "$BUNDLE_RES/shared"
cp -R "$ROOT_DIR/core-backend/." "$BUNDLE_RES/core-backend/"
find "$BUNDLE_RES/core-backend/storage/db" -maxdepth 1 -type f -delete 2>/dev/null || true
cp -R "$ROOT_DIR/shared/." "$BUNDLE_RES/shared/"
cp -R "$ROOT_DIR/desktop-app/standalone/." "$BUNDLE_RES/desktop-app/standalone/"
cp "$ROOT_DIR/device-agents/macos/PreetMacAgent" "$BUNDLE_RES/device-agents/macos/PreetMacAgent"
chmod +x "$BUNDLE_RES/device-agents/macos/PreetMacAgent"
codesign --force --deep --sign - "$APP_BUNDLE" 2>/dev/null || true

echo "5. Creating HJ-PREET-2.0.0-macOS.dmg..."
mkdir -p "$DMG_STAGE"
cp -R "$APP_BUNDLE" "$DMG_STAGE/HJ-PREET.app"
ln -s /Applications "$DMG_STAGE/Applications"
cp "$ROOT_DIR/installers/macos/install_startup_agent.sh" "$DMG_STAGE/Enable-Startup-Service.command"
chmod +x "$DMG_STAGE/Enable-Startup-Service.command"

rm -f "$DMG_OUT" "$ROOT_DIR/installers/macos/HJ-PREET-0.1-macOS.dmg"
hdiutil create -volname "HJ PREET 2.0.0" -srcfolder "$DMG_STAGE" -ov -format UDZO "$DMG_OUT" >/dev/null
echo "Created native app & DMG:"
echo "  APP: $APP_BUNDLE"
echo "  DMG: $DMG_OUT"
