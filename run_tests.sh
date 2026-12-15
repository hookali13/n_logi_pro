#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"
exec env \
  -u AMENT_PREFIX_PATH \
  -u CMAKE_PREFIX_PATH \
  -u COLCON_PREFIX_PATH \
  -u ROS_DISTRO \
  -u ROS_VERSION \
  -u ROS_PYTHON_VERSION \
  -u AMENT_TRACE_SETUP_FILES \
  -u AMENT_PYTHON_EXECUTABLE \
  -u PYTHONPATH \
  PYTHONPATH="$PWD/src" \
  "$PWD/.venv/bin/python" -m pytest -v -o addopts="" "$@"
