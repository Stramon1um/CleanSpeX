#!/bin/bash
# Build the app. Run from anywhere:  desktop/packaging/build_app.sh
# macOS: dist/CleanSpeX.app and dist/CleanSpeX.dmg. Windows and Linux (not tried yet):
# dist/CleanSpeX/ with the executable inside.
set -euo pipefail
cd "$(dirname "$0")"
PY=../.venv/bin/python
[ -x "$PY" ] || PY=../.venv/Scripts/python.exe
$PY make_icon.py
$PY -m PyInstaller --noconfirm --clean --distpath ../dist --workpath ../build CleanSpeX.spec
if [ "$(uname)" = "Darwin" ]; then
  ../dist/CleanSpeX.app/Contents/MacOS/CleanSpeX --self-test
  rm -f ../dist/CleanSpeX.dmg
  STAGE=$(mktemp -d)
  cp -R ../dist/CleanSpeX.app "$STAGE/"
  ln -s /Applications "$STAGE/Applications"
  hdiutil create -volname CleanSpeX -srcfolder "$STAGE" -ov -format UDZO ../dist/CleanSpeX.dmg >/dev/null
  rm -rf "$STAGE"
  echo "Built: $(cd ../dist && pwd)/CleanSpeX.app and CleanSpeX.dmg"
else
  ../dist/CleanSpeX/CleanSpeX --self-test
  echo "Built: $(cd ../dist && pwd)/CleanSpeX/"
fi
