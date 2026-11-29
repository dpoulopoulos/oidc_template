#!/usr/bin/env bash
set -euxo pipefail

cd "$(dirname "$0")/.."

uv run ruff check src tests --fix
uv run ruff format src tests
