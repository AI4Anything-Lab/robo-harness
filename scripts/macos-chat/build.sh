#!/bin/zsh
# Local development bundle; its Python environment remains on this machine.
set -euo pipefail
native_root="${0:A:h}"
source_root="${native_root:h:h}"
app_path="${ROBO_APP_OUTPUT:-$source_root/dist/robo.app}"
uv_path="${ROBO_UV_BIN:-$(command -v uv)}"
if [[ -e "$app_path" ]]; then
  print -u2 "Output already exists: $app_path. Choose a new ROBO_APP_OUTPUT path."
  exit 1
fi
if [[ -n "${ROBO_PYTHON:-}" ]]; then
  python_path="$ROBO_PYTHON"
else
  "$uv_path" sync --project "$source_root" --locked --group robo-lab
  python_path="$source_root/.venv/bin/python"
fi
[[ -x "$uv_path" && -x "$python_path" ]] || { print -u2 "uv or Python runtime is missing"; exit 1; }
mkdir -p "$app_path/Contents/MacOS" "$app_path/Contents/Resources/runtime"
rsync -a --exclude '__pycache__' "$source_root/vibe" "$app_path/Contents/Resources/runtime/"
cp "$native_root/robo.icns" "$app_path/Contents/Resources/"
cp "$source_root/LICENSE" "$app_path/Contents/Resources/"
cat > "$app_path/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?><!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd"><plist version="1.0"><dict><key>CFBundleExecutable</key><string>robo</string><key>CFBundleIdentifier</key><string>org.robo.desktop</string><key>CFBundleName</key><string>robo</string><key>CFBundleDisplayName</key><string>robo</string><key>CFBundleShortVersionString</key><string>0.1.0</string><key>CFBundleIconFile</key><string>robo</string><key>CFBundleVersion</key><string>1</string><key>CFBundlePackageType</key><string>APPL</string><key>NSHighResolutionCapable</key><true/><key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict></dict></plist>
PLIST
"$uv_path" run --no-project --python "$python_path" python - "$app_path/Contents/Resources/runtime.json" "$uv_path" "$python_path" <<'PY'
import json
from pathlib import Path
import sys
Path(sys.argv[1]).write_text(json.dumps({"uv": str(Path(sys.argv[2]).resolve()), "python": str(Path(sys.argv[3]).absolute())}))
PY
swiftc -O -framework AppKit -framework WebKit "$native_root/Robo.swift" -o "$app_path/Contents/MacOS/robo"
codesign --force --deep --sign - "$app_path"
codesign --verify --deep --strict "$app_path"
print "Built $app_path"
