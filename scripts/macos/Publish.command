#!/bin/sh
# Explicit public prerelease entry point. Release.command never publishes by default.
set -eu
exec "$(dirname "$0")/Release.command" --publish
