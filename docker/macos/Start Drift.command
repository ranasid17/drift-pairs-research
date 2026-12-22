#!/bin/bash
set -eu
cd "$(dirname "$0")"
if ! docker info >/dev/null 2>&1; then
    echo "Start Docker Desktop for Apple Silicon and try again." >&2
    exit 1
fi
docker image load --input drift-web.tar
docker compose -p drift-web -f compose.yaml up --no-build --pull never --wait --wait-timeout 120
echo "OpenMarketKit is ready at http://127.0.0.1:8765/"
open "http://127.0.0.1:8765/"
