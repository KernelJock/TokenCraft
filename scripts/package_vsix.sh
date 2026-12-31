#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
EXT_DIR="$ROOT_DIR/extensions/vscode"
DIST_DIR="$ROOT_DIR/dist"
mkdir -p "$DIST_DIR"

cd "$EXT_DIR"
if command -v npx >/dev/null 2>&1; then
  npx --yes @vscode/vsce package --out "$DIST_DIR/tokencraft-vscode.vsix"
  echo "✅ Built $DIST_DIR/tokencraft-vscode.vsix"
  if command -v code >/dev/null 2>&1; then
    echo "   Install with: code --install-extension \"$DIST_DIR/tokencraft-vscode.vsix\""
  fi
else
  echo "❌ npx is required to package .vsix (install Node.js or symlink extensions/vscode)"
  exit 1
fi
