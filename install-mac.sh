#!/bin/bash
# Installs (or updates) Custodia on a Mac. Run it with:
#   curl -fsSL https://github.com/thaqif0709/custodia/releases/latest/download/install-mac.sh | bash
# curl doesn't mark what it downloads as "from the internet", so macOS opens the app without
# the "Custodia Not Opened" prompt that a browser download gets.
set -euo pipefail
URL="https://github.com/thaqif0709/custodia/releases/latest/download/Custodia-macOS.zip"
DEST="/Applications"
[ -w "$DEST" ] || { DEST="$HOME/Applications"; mkdir -p "$DEST"; }

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
echo "Downloading Custodia..."
curl -fL --progress-bar -o "$TMP/Custodia.zip" "$URL"

# Zip Slip: refuse an archive whose entries would land outside the app (../, absolute
# paths, or symbolic links pointing out of it) before anything is unpacked.
Z="$TMP/Custodia.zip"
unsafe() { echo "The download is not safe to unpack ($1). Nothing was installed." >&2; exit 1; }
link_ok() {   # $1 = entry name, $2 = its link target: must stay inside the archive's folder
  local depth comp IFS=/
  [[ "$2" == /* ]] && return 1
  depth=0
  for comp in $(dirname "$1"); do [[ -n "$comp" && "$comp" != "." ]] && depth=$((depth + 1)); done
  for comp in $2; do
    case "$comp" in
      ""|.) ;;
      ..) depth=$((depth - 1)); [ "$depth" -lt 0 ] && return 1 ;;
      *) depth=$((depth + 1)) ;;
    esac
  done
  return 0
}
names="$(zipinfo -1 "$Z")" || unsafe "not a zip file"
if grep -qE '(^/|^[A-Za-z]:|\\|(^|/)\.\.(/|$))' <<<"$names"; then
  unsafe "$(grep -m1 -E '(^/|^[A-Za-z]:|\\|(^|/)\.\.(/|$))' <<<"$names")"
fi
grep -qvE '^Custodia\.app(/|$)' <<<"$names" && unsafe "files outside Custodia.app"
while IFS= read -r link; do
  [ -n "$link" ] || continue
  link_ok "$link" "$(unzip -p "$Z" "$link")" || unsafe "link out of the app: $link"
done < <(zipinfo "$Z" | awk '$1 ~ /^l/ { for (i = 0; i < 8; i++) sub(/^[^ ]+ +/, ""); print }')

if pgrep -f "Custodia.app/Contents/MacOS/Custodia" >/dev/null; then
  echo "Closing the running Custodia..."
  pkill -f "Custodia.app/Contents/MacOS/Custodia" || true
  sleep 1
fi

echo "Installing to $DEST..."
rm -rf "$DEST/Custodia.app"
ditto -x -k "$Z" "$DEST"
xattr -dr com.apple.quarantine "$DEST/Custodia.app" 2>/dev/null || true

echo "Starting Custodia (look for the camera icon in the menu bar)."
open "$DEST/Custodia.app"
