#!/usr/bin/env bash
set -euo pipefail

python /opt/ofmia/validate_assets.py
exec /start.sh

