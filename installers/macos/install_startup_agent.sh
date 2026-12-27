#!/bin/zsh
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
OLD_CORE_PLIST="$HOME/Library/LaunchAgents/com.hj.preet.core.plist"
COMP_PLIST="$HOME/Library/LaunchAgents/com.hj.preet.companion.plist"
GUI_DOMAIN="gui/$(id -u)"

mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
launchctl bootout "$GUI_DOMAIN/com.hj.preet.core" 2>/dev/null || true
rm -f "$OLD_CORE_PLIST"

APP_BIN="$ROOT_DIR/HJ-PREET.app/Contents/MacOS/HJ-PREET"
if [ ! -x "$APP_BIN" ]; then
  APP_BIN="/Applications/HJ-PREET.app/Contents/MacOS/HJ-PREET"
fi
if [ ! -x "$APP_BIN" ]; then
  APP_BIN="$ROOT_DIR/installers/macos/build/HJ-PREET.app/Contents/MacOS/HJ-PREET"
fi

cat > "$COMP_PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.hj.preet.companion</string>
    <key>ProgramArguments</key>
    <array>
        <string>$APP_BIN</string>
        <string>--login-startup</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <false/>
    <key>StandardOutPath</key>
    <string>$HOME/Library/Logs/HJ-PREET-Login.log</string>
    <key>StandardErrorPath</key>
    <string>$HOME/Library/Logs/HJ-PREET-Login.err.log</string>
</dict>
</plist>
PLIST

launchctl bootout "$GUI_DOMAIN/com.hj.preet.companion" 2>/dev/null || true
launchctl bootstrap "$GUI_DOMAIN" "$COMP_PLIST" 2>/dev/null || launchctl load -w "$COMP_PLIST" 2>/dev/null || true
echo "Installed and activated HJ · PREET Login LaunchAgent: $COMP_PLIST -> $APP_BIN --login-startup"
