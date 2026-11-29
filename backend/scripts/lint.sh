#!/usr/bin/env bash
set -euxo pipefail

cd "$(dirname "$0")/.."

uv run mypy src
uv run ruff check src tests
