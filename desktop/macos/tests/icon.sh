#!/bin/sh
set -eu
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
sh "$(dirname "$0")/../build-icon.sh" "$tmp/Market Kit.icns"
/usr/bin/iconutil -c iconset -o "$tmp/Preview.iconset" "$tmp/Market Kit.icns"
for size in 16 32 128 256 512; do
  for scale in 1 2; do
    suffix=""
    if [ "$scale" = 2 ]; then suffix="@2x"; fi
    png="$tmp/Preview.iconset/icon_${size}x${size}$suffix.png"
    details=$(/usr/bin/sips -g pixelWidth -g pixelHeight -g hasAlpha "$png")
    for attribute in pixelWidth pixelHeight; do
      echo "$details" | grep -q "$attribute: $((size * scale))$"
    done
    echo "$details" | grep -q 'hasAlpha: yes'
  done
done
echo 'Verified all ten Mac icon representations.'
