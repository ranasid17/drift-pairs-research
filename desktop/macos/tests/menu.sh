#!/bin/sh
set -eu
here=$(dirname "$0")/..
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
xcrun swiftc "$here/Brand.swift" "$here/WorkspaceMenu.swift" "$here/tests/MenuPreview.swift" -o "$tmp/Preview"
"$tmp/Preview" "${1:---test}"
