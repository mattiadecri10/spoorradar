#!/bin/sh
# Start Spoorradar op deze Mac: bouwt de kaart-app als die ontbreekt en houdt de Mac wakker zolang de server draait.
# Gebruik: ./scripts/start.sh
set -eu
cd "$(dirname "$0")/.."

if [ ! -f src/spoorradar/web/static/dist/manifest.json ]; then
  pnpm install --frozen-lockfile
  pnpm build
fi
if [ ! -f data/geometry/segments.json ]; then
  uv run spoorradar build-geometry
fi

echo "Spoorradar draait op http://127.0.0.1:${SPOORRADAR_PORT:-8010} (stoppen met Ctrl+C)"
if command -v caffeinate >/dev/null 2>&1; then
  exec caffeinate -i uv run spoorradar serve
fi
exec uv run spoorradar serve
