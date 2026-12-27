#!/bin/zsh
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
MAC_DIR="$SCRIPT_DIR/../../device-agents/macos"
TMP_PLIST="$(mktemp /tmp/preet_agent_info.XXXXXX.plist)"
trap 'rm -f "$TMP_PLIST"' EXIT
cat > "$TMP_PLIST" << 'PLIST'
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
PLIST
swiftc \
  -O \
  -framework AppKit \
  -framework ApplicationServices \
  -framework AVFoundation \
  -framework CoreGraphics \
  -framework CoreWLAN \
  -framework CryptoKit \
  -framework IOBluetooth \
  -framework PDFKit \
  -Xlinker -sectcreate -Xlinker __TEXT -Xlinker __info_plist -Xlinker "$TMP_PLIST" \
  "$MAC_DIR/Sources/PreetAgent/PreetMacCore.swift" \
  "$MAC_DIR/Sources/PreetAgent/main.swift" \
  -o "$MAC_DIR/PreetMacAgent"
codesign --force --sign - --identifier "com.hj.preet.agent" "$MAC_DIR/PreetMacAgent"
echo "Built $MAC_DIR/PreetMacAgent"
