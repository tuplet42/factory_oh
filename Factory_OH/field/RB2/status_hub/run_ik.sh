#!/bin/bash
set -e
cd "$(dirname "$0")"
source "$HOME/soarm_ctrl/navigation/env.sh"
prefix="$HOME/soarm_ctrl/factory_oh/vendor/opt/ros/humble"
export AMENT_PREFIX_PATH="$prefix:${AMENT_PREFIX_PATH:-}"
export PYTHONPATH="$prefix/local/lib/python3.10/dist-packages:${PYTHONPATH:-}"
export LD_LIBRARY_PATH="$prefix/lib:${LD_LIBRARY_PATH:-}"
exec "$HOME/mobiarm/.venv-arm/bin/python" -B factory.py "$@"
