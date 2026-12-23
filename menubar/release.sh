#!/bin/sh
# Builds menubar/build/Tokenburn-<version>.dmg.
# With IDENTITY set, Apple also checks it, so it opens without a warning. Save the Apple login for that once:
#   xcrun notarytool store-credentials tokenburn --apple-id <email> --team-id <team>
set -eu
cd "$(dirname "$0")"
./build.sh
version=$(plutil -extract CFBundleShortVersionString raw Info.plist)
image=build/Tokenburn-$version.dmg
rm -rf build/image "$image"
mkdir build/image
cp -R build/Tokenburn.app build/image/
ln -s /Applications build/image/Applications
hdiutil create -quiet -volname Tokenburn -srcfolder build/image -format ULMO "$image"
rm -rf build/image
if [ -n "${IDENTITY:-}" ]; then
    codesign --timestamp --sign "$IDENTITY" "$image"
    xcrun notarytool submit "$image" --keychain-profile tokenburn --wait
    xcrun stapler staple "$image"
fi
echo "Built menubar/$image"
