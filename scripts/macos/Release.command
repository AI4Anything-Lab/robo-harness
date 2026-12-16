#!/bin/sh
# Double-click for a local candidate, or pass --signed / --publish explicitly.
set -eu
cd "$(dirname "$0")/../.."
export PATH="$PATH:$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin"
unset VIRTUAL_ENV
# An existing .venv can contain an older uv whose Python catalog predates
# the pinned interpreter. Keep the selected launcher on PATH for all stages.
exec uv run --isolated --no-project --managed-python --python 3.12.14 scripts/macos/release.py "$@"
