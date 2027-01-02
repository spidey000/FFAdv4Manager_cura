#!/usr/bin/env bash
set -euo pipefail

# The public sources and build tools do not need deployment credentials.
unset VERCEL_TOKEN VERCEL_OIDC_TOKEN ACTIONS_ID_TOKEN_REQUEST_TOKEN ACTIONS_ID_TOKEN_REQUEST_URL
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source_dir="$(mktemp -d)"
trap 'rm -rf -- "$source_dir"' EXIT
git clone --quiet --single-branch --depth=1 --no-tags --branch main \
  https://github.com/spidey000/FFAdv4Manager_cura.git "$source_dir"
cd "$source_dir"
GITHUB_SHA="$(git rev-parse HEAD)"
export GITHUB_SHA
printf 'Building AD4 Studio from main @ %s\n' "$GITHUB_SHA"

git submodule update --init --depth=1 --jobs=2 vendor/mosaic-slicer vendor/settings-guide
git -C vendor/mosaic-slicer submodule update --init --depth=1 --jobs=2 \
  third_party/Cura third_party/fdm_materials
python3 scripts/prepare_mosaic.py

cd frontend
python3 "$ROOT/publish/simulator.py"
npm install --no-package-lock --no-audit --no-fund
bash scripts/bundle_resources.sh > /dev/null
npm run build:prod -- --devtool false --stats errors-warnings

for asset in index.html js/app.mjs ad4-stl-worker.js ad4-ui-demo.js ad4-ui-demo.css; do
  test -s "dist/$asset" || { echo "Missing static asset: $asset" >&2; exit 1; }
done
test ! -e dist/api
grep -Fq "ad4-ui-demo.js?rev=${GITHUB_SHA:0:8}" dist/index.html
find dist -type f -name '*.map' -delete
rm -rf -- "$ROOT/dist"
mv dist "$ROOT/dist"
printf '%s\n' "$GITHUB_SHA" > "$ROOT/.main-revision"
