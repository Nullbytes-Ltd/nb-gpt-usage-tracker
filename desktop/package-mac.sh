#!/bin/bash
# Build from either the repository root (CI) or desktop/ (local).
set -euo pipefail
arch="${1:?expected arm64 or x86_64}"
[[ "$arch" = "$(uname -m)" ]]
here="$(cd "$(dirname "$0")" && pwd)"
app="$PWD/dist/Token Cat.app"
out="$PWD/dist/token-cat-v0.7.3-macos-$arch.dmg"
stage="$(mktemp -d)"
mount="$(mktemp -d)"
ditto "$app" "$stage/Token Cat.app"
ln -s /Applications "$stage/Applications"
cp "$here/README.md" "$stage/Read Me.txt"
cp "$here/../LICENSE" "$stage/LICENSE.txt"
cp "$here/../docs/live.md" "$stage/Telemetry.txt"
cp "$here/../docs/sync.md" "$stage/Sync.txt"
ditto "$here/licenses" "$stage/licenses"
codesign --force --deep --sign - --timestamp=none "$stage/Token Cat.app"
hdiutil create -ov -volname "Token Cat 0.7.3" -srcfolder "$stage" -fs HFS+ -format UDZO "$out"
hdiutil verify "$out"
hdiutil attach -nobrowse -readonly -mountpoint "$mount" "$out"
trap 'hdiutil detach "$mount"' EXIT
bundle="$mount/Token Cat.app"
binary="$bundle/Contents/MacOS/Token Cat"
test -x "$binary"
test "$(readlink "$mount/Applications")" = /Applications
test "$(lipo -archs "$binary")" = "$arch"
codesign --verify --deep --strict --verbose=2 "$bundle"
test "$(plutil -extract CFBundleShortVersionString raw "$bundle/Contents/Info.plist")" = "0.7.3"
test "$(plutil -extract LSUIElement raw "$bundle/Contents/Info.plist")" = true
test "$(plutil -extract NSHighResolutionCapable raw "$bundle/Contents/Info.plist")" = true
QT_QPA_PLATFORM=offscreen "$binary" --smoke
shasum -a 256 "$out"
