#!/bin/sh
set -eu
script_dir=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
app_dir=$(CDPATH= cd -- "$script_dir/.." && pwd)
work=$(mktemp -d /tmp/makersvault-feedback.XXXXXXXX)
trap 'rm -rf "$work"' EXIT HUP INT TERM
browser_image=mcr.microsoft.com/playwright:v1.62.1-noble@sha256:dcc5531e97840b9b5e794f2814476b21571c5124a3fca2267d73041f56e7580e
docker build --target test -t makersvault-web-gate0-test "$app_dir/web"
docker run --rm --network none --user "$(id -u):$(id -g)" \
  -v "$work:/evidence" makersvault-web-gate0-test sh -ec '
    ./node_modules/.bin/vite build --configLoader native --config tests/preview-feedback-fixture/vite.config.mjs --outDir /evidence/preview
    ./node_modules/.bin/vite build --configLoader native --config tests/project-feedback-fixture/vite.config.mjs --outDir /evidence/project
    mkdir -p /evidence/web/node_modules
    cp package.json /evidence/web/
    cp -R node_modules/fflate node_modules/occt-import-js /evidence/web/node_modules/
  '
# Install only the locked browser driver, then run with no external networking.
docker run --rm --user "$(id -u):$(id -g)" -e npm_config_cache=/tmp/npm-cache \
  -v "$work:/evidence" -v "$app_dir/benchmarks/organization:/source:ro" \
  -w /evidence "$browser_image" sh -c 'cp /source/package*.json . && npm ci --ignore-scripts --no-audit --no-fund'
for fixture in preview project library folder mesh fabrication; do
  site=$fixture
  if [ "$fixture" != preview ]; then site=project; fi
  docker run --rm --network none --ipc private \
    -v "$work/$site:/fixtures/site:ro" -v "$work:/deps:ro" -v "$work/web:/web:ro" \
    -v "$script_dir/tests/$fixture-feedback-browser.cjs:/test.cjs:ro" \
    "$browser_image" node /test.cjs
done
