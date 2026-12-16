#!/bin/sh
# Build a signed local application and provision its dedicated simulator runtime.
set -eu
cd "$(dirname "$0")/../.."
repo=$(pwd -P)
dest=${1:-"$HOME/Applications/Robo.app"}
envdir="$HOME/Library/Application Support/Robo/Runtime"
if [ -e "$dest" ]; then
    echo "Choose an unused output path or move the previous Robo.app to the Trash." >&2
    exit 2
fi
mkdir -p "$(dirname "$dest")" "$(dirname "$envdir")"
if [ ! -d "$envdir" ] && [ -d "$repo/.venv-robo" ]; then
    /bin/cp -cR "$repo/.venv-robo" "$envdir" || /usr/bin/rsync -a "$repo/.venv-robo/" "$envdir/"
fi
UV_PROJECT_ENVIRONMENT="$envdir" uv sync --locked --only-group robo-lab --python 3.12
UV_PROJECT_ENVIRONMENT="$envdir" uv run --offline --no-sync python -c 'import robosuite, cv2, websockets'
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
app="$tmp/Robo.app"
res="$app/Contents/Resources"
mkdir -p "$app/Contents/MacOS" "$res/runtime"
cp scripts/macos/Info.plist "$app/Contents/"
cp pyproject.toml uv.lock LICENSE NOTICE.md "$res/runtime/"
rsync -a --exclude __pycache__ --exclude '*.pyc' vibe "$res/runtime/"
command -v uv > "$res/uv-path"
printf '%s\n' "$envdir" > "$res/environment-path"
UV_PROJECT_ENVIRONMENT="$envdir" uv run --no-sync --offline python scripts/macos/icon.py "$tmp/Robo.iconset"
iconutil -c icns "$tmp/Robo.iconset" -o "$res/Robo.icns"
cp scripts/macos/Robo.swift "$tmp/main.swift"
swiftc -swift-version 5 -O -framework WebKit -framework AppKit -framework Speech -framework AVFoundation "$tmp/main.swift" scripts/macos/Dictation.swift -o "$app/Contents/MacOS/Robo"
codesign --force --sign - "$app"
codesign --verify --strict "$app"
mv "$app" "$dest"
printf '%s\n' "$dest"
