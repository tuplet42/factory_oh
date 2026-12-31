#!/bin/bash
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
source /opt/ros/humble/setup.bash
export ROS_DOMAIN_ID=32 ROS_LOCALHOST_ONLY=0 RMW_IMPLEMENTATION=rmw_fastrtps_cpp
export ROS_DISCOVERY_SERVER=192.168.110.113:11811
export FASTRTPS_DEFAULT_PROFILES_FILE="$DIR/fastdds.xml"
export ROS_LOG_DIR="$DIR/logs"
cd "$DIR"
exec python3 "$DIR/teach_repeat.py" "$@"
