#!/bin/sh
# Installs the latest Tokenburn in /Applications, or updates it.
set -eu

fail() {
    echo "tokenburn: $1" >&2
    exit 1
}

cleanup() {
    if [ -d "$work/image/Tokenburn.app" ]; then
        diskutil eject "$work/image" >/dev/null 2>&1 || diskutil eject force "$work/image" >/dev/null 2>&1 || true
    fi
    rm -rf "$work/Tokenburn.dmg" "$copy"
    rmdir "$work/image" "$work" 2>/dev/null || true
}

# In a function, so a download that stops halfway runs nothing.
main() {
    [ "$(uname)" = Darwin ] || fail "this installs the Mac app. On other systems, run the dashboard from the source."
    [ "$(sw_vers -productVersion | cut -d. -f1)" -ge 14 ] || fail "needs macOS 14 or later."
    [ -w /Applications ] || fail "this user cannot write to /Applications. Use an administrator account."

    repo=https://github.com/Anshuman115/tokenburn
    app=/Applications/Tokenburn.app
    copy=/Applications/.Tokenburn-$$.app
    work=$(mktemp -d)
    trap cleanup EXIT
    trap 'exit 1' HUP INT TERM

    latest=$(curl -fsSLI -o /dev/null -w '%{url_effective}' "$repo/releases/latest") || fail "could not reach GitHub."
    version=${latest##*/v}
    echo "Downloading Tokenburn $version"
    curl -fL --progress-bar -o "$work/Tokenburn.dmg" "$repo/releases/download/v$version/Tokenburn-$version.dmg" ||
        fail "the download failed."

    mkdir "$work/image"
    hdiutil attach -quiet -nobrowse -readonly -mountpoint "$work/image" "$work/Tokenburn.dmg" ||
        fail "the download is damaged. Try again."
    cp -R "$work/image/Tokenburn.app" "$copy"
    codesign --verify --deep --strict "$copy" || fail "the download is damaged. Try again."

    if pgrep -f "^$app/" >/dev/null; then
        osascript -e 'tell application id "io.github.anshuman115.tokenburn" to quit' >/dev/null 2>&1 || true
        for _ in 1 2 3 4 5; do
            pgrep -f "^$app/" >/dev/null || break
            sleep 1
        done
        pkill -f "^$app/" || true
    fi
    rm -rf "$app"
    mv "$copy" "$app"
    open "$app"
    echo "Installed Tokenburn $version. It is in the menu bar."
}

main
