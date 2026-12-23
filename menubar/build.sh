#!/bin/sh
# Builds menubar/build/Tokenburn.app for Apple silicon and Intel. It holds its own Python and a copy of the scripts,
# so it runs on a Mac that has neither. Set IDENTITY to a "Developer ID Application" certificate to sign it for others.
set -eu
cd "$(dirname "$0")"
release=20261215
python=3.15
patch=3
app=build/Tokenburn.app
inside=$app/Contents/Resources
rm -rf "$app"
mkdir -p "$app/Contents/MacOS" "$inside/tokenburn" build/cache

# Python, from the standalone builds that uv also uses. The two processors differ only in compiled files, which are joined.
fetch() {
    name=cpython-$python.$patch+$release-$1-apple-darwin-install_only_stripped.tar.gz
    [ -f "build/cache/$name" ] ||
        curl -fsSL -o "build/cache/$name" "https://github.com/astral-sh/python-build-standalone/releases/download/$release/$name"
    echo "$2  build/cache/$name" | shasum -a 256 -c - >/dev/null
    rm -rf "build/cache/$1"
    mkdir "build/cache/$1"
    tar xzf "build/cache/$name" -C "build/cache/$1"
}
fetch aarch64 84b278fa787bc1df60ca98b94e717170ac663718e63e0babaa5777d152578646
fetch x86_64 db6b7cd50c3ef04829f2d188d1ca78c4c3a5779f3dc9818229d83d08686ad198
from=build/cache/aarch64/python
to=$inside/python
mkdir -p "$to/bin" "$to/lib"
cp "$from/bin/python$python" "$to/bin/"
rsync -a --exclude __pycache__ --exclude 'config-*' --exclude /test --exclude /idlelib --exclude /tkinter --exclude /turtledemo \
    --exclude /ensurepip --exclude /pydoc_data --exclude '/site-packages/*' --exclude '_tkinter*' --exclude '_test*' --exclude 'xx*' \
    "$from/lib/python$python/" "$to/lib/python$python/"
compiled() { find "$to" -type f \( -name '*.so' -o -path '*/bin/*' \); }
compiled | while read -r file; do
    lipo -create "$file" "build/cache/x86_64/python/${file#"$to"/}" -output "$file.both"
    mv "$file.both" "$file"
done

# The scripts, compiled ahead: a signed app must not change after it is signed.
rsync -a --exclude __pycache__ ../*.py ../prices.json ../readers ../limits ../web ../LICENSE ../CREDITS.md "$inside/tokenburn/"
"$to/bin/python$python" -m compileall -q -j 0 --invalidation-mode unchecked-hash "$to/lib" "$inside/tokenburn"

cp Info.plist "$app/Contents/Info.plist"
cp AppIcon.icns "$inside/"
for processor in arm64 x86_64; do
    xcrun swiftc -parse-as-library -swift-version 6 -O -target "$processor-apple-macos14.0" Sources/*.swift -o "build/cache/app-$processor"
done
lipo -create build/cache/app-arm64 build/cache/app-x86_64 -output "$app/Contents/MacOS/Tokenburn"

if [ -n "${IDENTITY:-}" ]; then
    set -- --force --options runtime --timestamp --sign "$IDENTITY"
else
    set -- --force --sign -
fi
compiled | while read -r file; do codesign "$@" "$file" 2>/dev/null; done
codesign "$@" "$app"
codesign --verify --strict --deep "$app"
echo "Built menubar/$app"
