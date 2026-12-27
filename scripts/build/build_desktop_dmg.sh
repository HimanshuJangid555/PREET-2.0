#!/bin/zsh
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"

echo "Checking prerequisites for Tauri 2 .dmg build..."
missing=0
for tool in node npm cargo rustc; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "Missing required tool: $tool"
    missing=1
  fi
done

if [ "$missing" -ne 0 ]; then
  echo ""
  echo "Install Node.js (LTS) and Rust (https://rustup.rs) first, then run:"
  echo "  cd \"$ROOT_DIR/desktop-app/ui\" && npm install && npm run tauri build"
  exit 1
fi

cd "$ROOT_DIR/desktop-app/ui"
npm install
npm run tauri build
echo "Built installers in $ROOT_DIR/desktop-app/src-tauri/target/release/bundle/"
