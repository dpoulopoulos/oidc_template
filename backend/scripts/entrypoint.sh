#!/usr/bin/env bash
set -euo pipefail

/app/scripts/prestart.sh

# Reload on code changes only in local development.
if [ "${ENVIRONMENT:-local}" = "local" ]; then
  exec fastapi run --reload src/app/main.py
fi
exec fastapi run src/app/main.py
