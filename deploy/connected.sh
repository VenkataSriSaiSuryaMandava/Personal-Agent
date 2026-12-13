#!/bin/sh
# Select only the provider variables for the independent gateway via Compose.
# Never print the interpolated configuration or service environments.
set -eu
cd "$(dirname "$0")/.."
exec docker compose --env-file "$HOME/Library/Application Support/AegisAI/runtime.env" \
  -f compose.private.yaml -f compose.inference.yaml "$@"
