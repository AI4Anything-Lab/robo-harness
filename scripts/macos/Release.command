#!/bin/sh
# Double-click for a local candidate, or pass --signed / --publish explicitly.
set -eu
cd "$(dirname "$0")/../.."
export PATH="$PATH:$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin"
unset VIRTUAL_ENV
exec uv run --no-project --python 3.12 scripts/macos/release.py "$@"
