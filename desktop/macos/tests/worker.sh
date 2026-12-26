#!/bin/sh
set -eu
here=$(dirname "$0")/..
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
xcrun swiftc "$here/Worker.swift" "$here/tests/WorkerChecks.swift" -o "$tmp/checks"
"$tmp/checks" "$tmp/Fake Worker"
