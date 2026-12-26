#!/bin/sh
set -eu
if [ "$#" -ne 1 ]; then
  echo "Usage: sh build-launcher.sh OUTPUT" >&2
  exit 2
fi
here=$(dirname "$0")
xcrun swiftc -O "$here/Brand.swift" "$here/WorkspaceMenu.swift" \
    "$here/Worker.swift" "$here/Launcher.swift" -o "$1"
