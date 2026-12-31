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

SIGN_ID="${DEVELOPER_ID:-$(security find-identity -v -p codesigning 2>/dev/null | awk -F'"' '/Developer ID Application/{print $2; exit}')}"
if [[ -n "$SIGN_ID" ]]; then
  echo "🔏 Signing DMG with Developer ID: $SIGN_ID"
  codesign --force --timestamp --sign "$SIGN_ID" "$DMG_PATH"

  if [[ -n "${NOTARY_PROFILE:-}" ]]; then
    echo "🛫 Submitting to Apple Notarization (profile: $NOTARY_PROFILE)..."
    xcrun notarytool submit "$DMG_PATH" --keychain-profile "$NOTARY_PROFILE" --wait
    xcrun stapler staple "$DMG_PATH"
    echo "✅ Notarized and stapled $DMG_PATH"
  else
    echo "ℹ️  Signed DMG. To notarize, store credentials once and re-run with NOTARY_PROFILE:"
    echo "   xcrun notarytool store-credentials \"tokencraft-notary\" --apple-id <email> --team-id <TEAM_ID> --password <app-specific-password>"
    echo "   NOTARY_PROFILE=tokencraft-notary ./scripts/package_dmg.sh"
  fi
fi

echo "✅ Created $DMG_PATH ($(du -h "$DMG_PATH" | cut -f1))"
