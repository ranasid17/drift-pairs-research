#!/bin/bash
set -eu
cd "$(dirname "$0")"
docker compose -p drift-web -f compose.yaml down
