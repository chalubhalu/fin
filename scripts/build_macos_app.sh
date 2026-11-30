#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_NAME="Fin - Personal Wealth"
DMG_NAME="Fin-Personal-Wealth-macOS.dmg"
DIST_DIR="$ROOT_DIR/dist"

echo "==> Building static React frontend..."
pnpm --dir "$ROOT_DIR/frontend" install --frozen-lockfile
pnpm --dir "$ROOT_DIR/frontend" build

echo "==> Packaging macOS .app via PyInstaller..."
ICON_ARGS=()
if [[ -f "$ROOT_DIR/frontend/public/fin-icon.png" ]]; then
  ICON_ARGS=(--icon "$ROOT_DIR/frontend/public/fin-icon.png")
fi

cd "$ROOT_DIR/backend"
uv run pyinstaller \
  --noconfirm \
  --clean \
  --windowed \
  --name "$APP_NAME" \
  --add-data "$ROOT_DIR/frontend/dist:frontend/dist" \
  "${ICON_ARGS[@]}" \
  --distpath "$DIST_DIR" \
  app/desktop.py

if [[ -d "$DIST_DIR/$APP_NAME.app" ]]; then
  echo "==> Creating macOS .dmg installer..."
  hdiutil create \
    -volname "$APP_NAME" \
    -srcfolder "$DIST_DIR/$APP_NAME.app" \
    -ov \
    -format UDZO \
    "$DIST_DIR/$DMG_NAME"
  echo "==> Built: $DIST_DIR/$DMG_NAME"
else
  echo "ERROR: Expected $DIST_DIR/$APP_NAME.app was not produced." >&2
  exit 1
fi
