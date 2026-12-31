#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
DIST_DIR="$ROOT_DIR/dist"
APP_BUNDLE="$DIST_DIR/TokenCraft.app"
VERSION="0.2.0"
ARCH="$(uname -m)"
DMG_PATH="$DIST_DIR/TokenCraft-${VERSION}-${ARCH}.dmg"
STAGE_DIR="/tmp/tokencraft-dmg-stage"

if [[ ! -d "$APP_BUNDLE" ]]; then
  "$ROOT_DIR/scripts/build_app.sh"
fi

echo "💿 Creating $DMG_PATH..."
rm -rf "$STAGE_DIR" "$DMG_PATH"
mkdir -p "$STAGE_DIR"
cp -R "$APP_BUNDLE" "$STAGE_DIR/TokenCraft.app"
ln -s /Applications "$STAGE_DIR/Applications"

hdiutil create \
  -volname "TokenCraft" \
  -srcfolder "$STAGE_DIR" \
  -ov \
  -format UDZO \
  "$DMG_PATH" >/dev/null

rm -rf "$STAGE_DIR"
echo "✅ Created $DMG_PATH ($(du -h "$DMG_PATH" | cut -f1))"
