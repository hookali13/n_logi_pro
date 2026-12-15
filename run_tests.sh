#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"
exec env -i \
  PATH="$PWD/.venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin" \
  HOME="$HOME" \
  TERM="${TERM:-xterm-256color}" \
  PYTHONPATH="$PWD/src" \
  PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
  python -m pytest -v "$@"
