#!/usr/bin/env bash
set -euxo pipefail

python -m app.scripts.backend_pre_start
alembic upgrade head
