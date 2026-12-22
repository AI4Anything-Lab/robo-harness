#!/bin/sh
# Produce a movable Apple Silicon app. All staging happens outside the checkout.
set -eu
cd "$(dirname "$0")/../.."
dest=${1:-"$HOME/Applications/Robo.app"}
identity=${ROBO_SIGN_IDENTITY:--}
if [ -e "$dest" ] || [ -L "$dest" ]; then
    echo "Choose a new output path. The existing app was left intact." >&2
    exit 2
fi
if [ "$(uname -s)-$(uname -m)" != "Darwin-arm64" ]; then
    echo "Robo.app requires an Apple Silicon Mac." >&2
    exit 2
fi
mkdir -p "$(dirname "$dest")"
tmp=$(mktemp -d "$(dirname "$dest")/.robo-stage.XXXXXX")
trap 'rm -rf "$tmp"' EXIT
app="$tmp/Robo.app"
res="$app/Contents/Resources"
mkdir -p "$app/Contents/MacOS" "$res"
cp scripts/macos/Info.plist "$app/Contents/"
cp scripts/macos/Smoke.js "$res/"
export UV_PROJECT_ENVIRONMENT="$tmp/packages"
version=3.12.14
if ! uv python find --managed-python "$version" >/dev/null 2>&1; then
    uv python install --no-bin "$version"
fi
uv sync --managed-python --locked --only-group robo-lab --python "$version"
uv run --no-sync --offline python scripts/macos/icon.py "$tmp/Robo.iconset"
iconutil -c icns "$tmp/Robo.iconset" -o "$res/Robo.icns"
uv run --no-sync --offline python scripts/macos/bundle.py "$res" --identity="$identity"
cp scripts/macos/Robo.swift "$tmp/main.swift"
swiftc -swift-version 5 -target arm64-apple-macosx14.0 -O -framework WebKit -framework AppKit -framework Speech -framework AVFoundation "$tmp/main.swift" scripts/macos/Dictation.swift scripts/macos/AstraStore.swift -o "$app/Contents/MacOS/Robo"
if [ "$identity" = "-" ]; then
    codesign --force --sign - "$app"
else
    codesign --force --options runtime --timestamp --entitlements scripts/macos/Robo.entitlements --sign "$identity" "$app"
fi
codesign --verify --strict --deep "$app"
mv "$app" "$dest"
printf '%s\n' "$dest"
