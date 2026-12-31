#!/bin/bash
set -e
RUN_DIR="$(cd "$(dirname "$0")" && pwd)"
source /opt/ros/humble/setup.bash
export ROS_DOMAIN_ID=32 ROS_LOCALHOST_ONLY=0 RMW_IMPLEMENTATION=rmw_fastrtps_cpp
export ROS_DISCOVERY_SERVER=192.168.110.113:11811
export FASTRTPS_DEFAULT_PROFILES_FILE="$RUN_DIR/fastdds.xml"
export ROS_LOG_DIR="$RUN_DIR/logs"
mkdir -p "$ROS_LOG_DIR"
exec ros2 launch nav2_bringup bringup_launch.py map:="$RUN_DIR/../../RB2/status_hub/maps/map.yaml" slam:=False use_sim_time:=False autostart:=True use_composition:=False params_file:="$RUN_DIR/nav2_saved_map.yaml"
