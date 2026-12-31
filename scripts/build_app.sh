#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
HUD_DIR="$ROOT_DIR/macos_hud"
DIST_DIR="$ROOT_DIR/dist"
APP_BUNDLE="$DIST_DIR/TokenCraft.app"

echo "🔨 Building TokenCraftHUD (release)..."
cd "$HUD_DIR"
SCRATCH_DIR="/tmp/tokencraft-hud-build"
swift build -c release --build-system native --scratch-path "$SCRATCH_DIR"

BIN_PATH="$(swift build -c release --build-system native --scratch-path "$SCRATCH_DIR" --show-bin-path)/TokenCraftHUD"
if [[ ! -f "$BIN_PATH" ]]; then
  echo "❌ Build succeeded but binary not found at $BIN_PATH"
  exit 1
fi

echo "📦 Packaging $APP_BUNDLE..."
rm -rf "$APP_BUNDLE"
mkdir -p "$APP_BUNDLE/Contents/MacOS"
mkdir -p "$APP_BUNDLE/Contents/Resources/tokencraft_cli/bin"

cp "$BIN_PATH" "$APP_BUNDLE/Contents/MacOS/TokenCraft"
chmod +x "$APP_BUNDLE/Contents/MacOS/TokenCraft"

# Copy AppIcon.icns if present
if [[ -f "$HUD_DIR/AppIcon.icns" ]]; then
  cp "$HUD_DIR/AppIcon.icns" "$APP_BUNDLE/Contents/Resources/AppIcon.icns"
fi

# Bundle Python CLI + package so the app works standalone for general users
cp "$ROOT_DIR/bin/tokencraft" "$APP_BUNDLE/Contents/Resources/tokencraft_cli/bin/tokencraft"
chmod +x "$APP_BUNDLE/Contents/Resources/tokencraft_cli/bin/tokencraft"
cp -R "$ROOT_DIR/tokencraft" "$APP_BUNDLE/Contents/Resources/tokencraft_cli/tokencraft"
cp -R "$ROOT_DIR/templates" "$APP_BUNDLE/Contents/Resources/tokencraft_cli/templates"
find "$APP_BUNDLE/Contents/Resources/tokencraft_cli" -name "__pycache__" -type d -exec rm -rf {} +

cat > "$APP_BUNDLE/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key>
  <string>en</string>
  <key>CFBundleExecutable</key>
  <string>TokenCraft</string>
  <key>CFBundleIconFile</key>
  <string>AppIcon</string>
  <key>CFBundleIdentifier</key>
  <string>com.tokencraft.hud</string>
  <key>CFBundleInfoDictionaryVersion</key>
  <string>6.0</string>
  <key>CFBundleName</key>
  <string>TokenCraft</string>
  <key>CFBundleDisplayName</key>
  <string>TokenCraft</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleShortVersionString</key>
  <string>0.2.0</string>
  <key>CFBundleVersion</key>
  <string>1</string>
  <key>LSMinimumSystemVersion</key>
  <string>14.0</string>
  <key>LSUIElement</key>
  <true/>
  <key>NSDocumentsFolderUsageDescription</key>
  <string>TokenCraft scans local Git repositories in Documents to check and configure agent routing rules.</string>
  <key>NSHighResolutionCapable</key>
  <true/>
</dict>
</plist>
PLIST

SIGN_ID="${DEVELOPER_ID:-$(security find-identity -v -p codesigning 2>/dev/null | awk -F'"' '/Developer ID Application/{print $2; exit}')}"
if [[ -n "$SIGN_ID" ]]; then
  echo "🔏 Signing with Developer ID: $SIGN_ID"
  codesign --force --deep --options runtime --timestamp --sign "$SIGN_ID" "$APP_BUNDLE"
else
  echo "ℹ️  No Developer ID Application certificate found; using ad-hoc signature."
  codesign --force --deep --sign - "$APP_BUNDLE" >/dev/null 2>&1 || true
fi

echo "✅ Built $APP_BUNDLE"
echo "   Launch with: open \"$APP_BUNDLE\""
