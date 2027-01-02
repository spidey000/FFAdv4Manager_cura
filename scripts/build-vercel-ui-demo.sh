#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

git submodule update --init --recursive
AD4_UI_DEMO=1 python3 scripts/prepare_mosaic.py

cd "$ROOT/frontend"
npm install --no-package-lock --no-audit --no-fund
bash scripts/bundle_resources.sh
npm run build:prod -- --devtool false --stats errors-warnings

if [[ ! -s dist/ad4-ui-demo.js || ! -s dist/index.html ]]; then
  echo "Vercel UI simulator assets were not generated" >&2
  exit 1
fi
if [[ -d dist/api ]]; then
  echo "Refusing to publish an API/backend directory in the UI-only preview" >&2
  exit 1
fi
find dist -type f -name '*.map' -delete
printf 'Static AD4 UI simulator built: %s files, %s bytes\n' \
  "$(find dist -type f | wc -l)" "$(du -sb dist | cut -f1)"
