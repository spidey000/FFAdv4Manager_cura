#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

target="${1:-preview}"
case "$target" in
  production) flags=(--prod) ;;
  preview) flags=() ;;
  *) echo 'Usage: bash publish/prepare.sh [preview|production]' >&2; exit 2 ;;
esac

test "$(git branch --show-current)" = ui-demo-mock
jq -e '.projectName == "ad4-ui-demo-preview"' .vercel/project.json > /dev/null
vercel pull --yes --environment "$target"
vercel build --yes "${flags[@]}"

out=.vercel/output
jq -e --arg target "$target" '.target == $target and (.builds | length == 1) and
  .builds[0].use == "@vercel/static-build"' "$out/builds.json" > /dev/null
jq -e '(.daemons | length == 0) and (.crons | length == 0) and
  all(.routes[]; .dest == null or .dest == "/404.html")' "$out/config.json" > /dev/null
for path in functions services static/api; do
  test ! -e "$out/$path" || { echo "Unexpected deployment path: $path" >&2; exit 1; }
done
diff -qr dist "$out/static"
python3 -m pytest -q publish/test_ui_demo.py

latest="$(git ls-remote --exit-code origin refs/heads/main | cut -f1)"
if [[ "$(<.main-revision)" != "$latest" ]]; then
  echo 'main changed during the build. Rebuild before deploying.' >&2
  exit 1
fi
printf 'Verified static %s build from main @ %s\n' "$target" "$latest"
