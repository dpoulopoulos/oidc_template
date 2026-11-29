#!/usr/bin/env bash
set -euxo pipefail

cd "$(dirname "$0")/.."

uv run coverage run -m pytest "$@"
uv run coverage report
