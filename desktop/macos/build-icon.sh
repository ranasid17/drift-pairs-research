#!/bin/sh
set -eu
if [ "$#" -ne 1 ]; then
  echo "Usage: sh build-icon.sh OUTPUT.icns" >&2
  exit 2
fi
here=$(dirname "$0")
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/Mark.iconset"
xcrun swiftc "$here/Brand.swift" "$here/tools/MakeIcon.swift" -o "$tmp/render"
"$tmp/render" "$tmp/Mark.iconset"
/usr/bin/iconutil -c icns -o "$1" "$tmp/Mark.iconset"
