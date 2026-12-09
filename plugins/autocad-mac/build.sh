#!/bin/bash
# Builds ApexAutoCAD.bundle, the APEX plugin for AutoCAD 2027 for Mac (Apple silicon), against the installed
# AutoCAD and the ObjectARX 2027 for Mac SDK. Load it in AutoCAD with APPLOAD.
#   bash plugins/autocad-mac/build.sh          the plugin, in plugins/autocad-mac/build/
#   bash plugins/autocad-mac/build.sh test     the unit tests of the parts that need no AutoCAD (Format.mm)
# OBJECTARX_SDK, AUTOCAD_APP and DEVELOPER_DIR override where the SDK, AutoCAD and Xcode are.
set -euo pipefail
cd "$(dirname "$0")"
if [[ "$(uname -s)" != Darwin ]]; then
  echo 'Build this plugin on macOS with AutoCAD 2027 and Xcode installed.' >&2; exit 1
fi
if [[ -z "${DEVELOPER_DIR:-}" && ! -x /Applications/Xcode.app/Contents/Developer/usr/bin/xcodebuild \
      && -d "$HOME/Downloads/Xcode.app/Contents/Developer" ]]; then
  export DEVELOPER_DIR="$HOME/Downloads/Xcode.app/Contents/Developer"
fi
SDK="${OBJECTARX_SDK:-/Library/Developer/Autodesk/ObjectARX 2027}"
APP="${AUTOCAD_APP:-/Applications/Autodesk/AutoCAD 2027/AutoCAD 2027.app}"
COMMON=(-std=c++17 -arch arm64 -mmacosx-version-min=14.0 -fobjc-arc -Wall -Wno-unused-function)
mkdir -p build

if [[ "${1:-}" == test ]]; then
  xcrun clang++ "${COMMON[@]}" -framework Foundation -framework Carbon Format.mm tests/FormatTests.mm -o build/format-tests
  RESOURCES="$APP/Contents/Resources" ./build/format-tests
  exit
fi

[[ -f "$SDK/inc/aced.h" ]] || { echo "ObjectARX 2027 for Mac headers missing: $SDK (set OBJECTARX_SDK)" >&2; exit 1; }
[[ -d "$APP/Contents/Frameworks" ]] || { echo "AutoCAD missing: $APP (set AUTOCAD_APP to its .app)" >&2; exit 1; }
OUT="$PWD/build/ApexAutoCAD.bundle"
rm -rf "$OUT"
mkdir -p "$OUT/Contents/MacOS"
xcrun clang++ "${COMMON[@]}" -bundle -D_ADESK_MAC_ -DOSX_SYSTEM -D_NATIVE_WCHAR_T_DEFINED -DUNICODE -DACDB_EXT -DNDEBUG \
  -isystem "$SDK/inc" -L"$APP/Contents/Frameworks" -F"$APP/Contents/Frameworks" -Wl,-rpath,"$APP/Contents/Frameworks" \
  -framework Cocoa -framework WebKit -framework Carbon -lacfirst -lwinapi -lacdb -laccore -lgelib -lAcPal \
  Format.mm Link.mm State.mm Hud.mm Dock.mm Voice.mm Plugin.mm -o "$OUT/Contents/MacOS/ApexAutoCAD"
cat > "$OUT/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>ApexAutoCAD</string>
<key>CFBundleIdentifier</key><string>com.apex.autocad-mac</string>
<key>CFBundleName</key><string>ApexAutoCAD</string>
<key>CFBundlePackageType</key><string>BNDL</string>
<key>CFBundleShortVersionString</key><string>1.0</string>
<key>CFBundleVersion</key><string>1</string>
</dict></plist>
PLIST
# apex-record (push-to-talk) is found next to the bundle; copy it there when APEX_RECORDER names one.
if [[ -n "${APEX_RECORDER:-}" && -x "$APEX_RECORDER" ]]; then cp "$APEX_RECORDER" build/apex-record; fi
codesign --force --sign - "$OUT"
printf '\nBuilt: %s\nIn AutoCAD: APPLOAD, choose this bundle, then type APEX.\n' "$OUT"
