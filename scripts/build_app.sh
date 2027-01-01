#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
HUD_DIR="$ROOT_DIR/macos_hud"
DIST_DIR="$ROOT_DIR/dist"
APP_BUNDLE="$DIST_DIR/TokenWhack.app"
STAGE_APP="/tmp/tokenwhack-app-stage/TokenWhack.app"

echo "🔨 Building TokenWhackHUD (release)..."
cd "$HUD_DIR"
SCRATCH_DIR="/tmp/tokenwhack-hud-build"
swift build -c release --build-system native --scratch-path "$SCRATCH_DIR"

BIN_PATH="$(swift build -c release --build-system native --scratch-path "$SCRATCH_DIR" --show-bin-path)/TokenWhackHUD"
if [[ ! -f "$BIN_PATH" ]]; then
  echo "❌ Build succeeded but binary not found at $BIN_PATH"
  exit 1
fi

echo "📦 Packaging $APP_BUNDLE (staging in /tmp)..."
rm -rf "$STAGE_APP"
mkdir -p "$STAGE_APP/Contents/MacOS"
mkdir -p "$STAGE_APP/Contents/Resources/tokenwhack_cli/bin"

cp "$BIN_PATH" "$STAGE_APP/Contents/MacOS/TokenWhack"
chmod +x "$STAGE_APP/Contents/MacOS/TokenWhack"

# Copy SwiftPM resource bundle if present so Bundle.module resolves inside .app
BIN_DIR="$(dirname "$BIN_PATH")"
for b in "$BIN_DIR"/*.bundle; do
  if [[ -d "$b" ]]; then
    cp -R "$b" "$STAGE_APP/Contents/MacOS/"
  fi
done

# Copy AppIcon.icns if present
if [[ -f "$HUD_DIR/AppIcon.icns" ]]; then
  cp "$HUD_DIR/AppIcon.icns" "$STAGE_APP/Contents/Resources/AppIcon.icns"
fi

# Bundle Python CLI + package so the app works standalone for general users
cp "$ROOT_DIR/bin/tokenwhack" "$STAGE_APP/Contents/Resources/tokenwhack_cli/bin/tokenwhack"
chmod +x "$STAGE_APP/Contents/Resources/tokenwhack_cli/bin/tokenwhack"
cp -R "$ROOT_DIR/tokenwhack" "$STAGE_APP/Contents/Resources/tokenwhack_cli/tokenwhack"
cp -R "$ROOT_DIR/templates" "$STAGE_APP/Contents/Resources/tokenwhack_cli/templates"
find "$STAGE_APP/Contents/Resources/tokenwhack_cli" -name "__pycache__" -type d -exec rm -rf {} +

cat > "$STAGE_APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key>
  <string>en</string>
  <key>CFBundleExecutable</key>
  <string>TokenWhack</string>
  <key>CFBundleIconFile</key>
  <string>AppIcon</string>
  <key>CFBundleIdentifier</key>
  <string>com.tokenwhack.hud</string>
  <key>CFBundleInfoDictionaryVersion</key>
  <string>6.0</string>
  <key>CFBundleName</key>
  <string>TokenWhack</string>
  <key>CFBundleDisplayName</key>
  <string>TokenWhack</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleShortVersionString</key>
  <string>0.8.1</string>
  <key>CFBundleVersion</key>
  <string>1</string>
  <key>LSMinimumSystemVersion</key>
  <string>14.0</string>
  <key>LSUIElement</key>
  <true/>
  <key>NSDocumentsFolderUsageDescription</key>
  <string>TokenWhack scans local Git repositories in Documents to check and configure agent routing rules.</string>
  <key>NSHighResolutionCapable</key>
  <true/>
</dict>
</plist>
PLIST

# Strip Finder/iCloud FileProvider extended attributes that break codesign
xattr -cr "$STAGE_APP"

SIGN_ID="${DEVELOPER_ID:-$(security find-identity -v -p codesigning 2>/dev/null | awk -F'"' '/Developer ID Application/{print $2; exit}')}"
if [[ -n "$SIGN_ID" ]]; then
  echo "🔏 Signing with Developer ID: $SIGN_ID"
  codesign --force --deep --options runtime --timestamp --sign "$SIGN_ID" "$STAGE_APP"
else
  echo "ℹ️  No Developer ID Application certificate found; using ad-hoc signature."
  codesign --force --deep --sign - "$STAGE_APP" >/dev/null 2>&1 || true
fi

mkdir -p "$DIST_DIR"
rm -rf "$APP_BUNDLE"
ditto --norsrc --noextattr "$STAGE_APP" "$APP_BUNDLE"

echo "✅ Built $APP_BUNDLE"
echo "   Launch with: open \"$APP_BUNDLE\""
