#!/bin/bash
# Installs (or updates) Custodia on a Mac. Run it with:
#   curl -fsSL https://github.com/thaqif0709/custodia/releases/download/latest-build/install-mac.sh | bash
# curl doesn't mark what it downloads as "from the internet", so macOS opens the app without
# the "Custodia Not Opened" prompt that a browser download gets.
set -euo pipefail
URL="https://github.com/thaqif0709/custodia/releases/download/latest-build/Custodia-macOS.zip"
DEST="/Applications"
[ -w "$DEST" ] || { DEST="$HOME/Applications"; mkdir -p "$DEST"; }

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
echo "Downloading Custodia..."
curl -fL --progress-bar -o "$TMP/Custodia.zip" "$URL"

if pgrep -f "Custodia.app/Contents/MacOS/Custodia" >/dev/null; then
  echo "Closing the running Custodia..."
  pkill -f "Custodia.app/Contents/MacOS/Custodia" || true
  sleep 1
fi

echo "Installing to $DEST..."
rm -rf "$DEST/Custodia.app"
ditto -x -k "$TMP/Custodia.zip" "$DEST"
xattr -dr com.apple.quarantine "$DEST/Custodia.app" 2>/dev/null || true

echo "Starting Custodia (look for the camera icon in the menu bar)."
open "$DEST/Custodia.app"
