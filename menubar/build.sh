#!/bin/sh
# Builds menubar/build/Tokenburn.app. It runs this repo's status.py, so rebuild it if you move the repo.
set -eu
cd "$(dirname "$0")"
python=$(python3 -c 'import sys; assert sys.version_info >= (3, 11); print(sys.executable)' 2>/dev/null) || {
    echo "Needs Python 3.11 or later as python3" >&2
    exit 1
}
app=build/Tokenburn.app
rm -rf "$app"
mkdir -p "$app/Contents/MacOS"
cp Info.plist "$app/Contents/Info.plist"
plutil -insert TBRepo -string "$(cd .. && pwd)" "$app/Contents/Info.plist"
plutil -insert TBPython -string "$python" "$app/Contents/Info.plist"
xcrun swiftc -parse-as-library -swift-version 6 -O -target "$(uname -m)-apple-macos14.0" \
    Sources/*.swift -o "$app/Contents/MacOS/Tokenburn"
codesign --force --sign - "$app"
echo "Built menubar/$app"
