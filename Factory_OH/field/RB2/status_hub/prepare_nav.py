"""Generate a new parameter file; never replace the robot's current file."""
import argparse
import os
from pathlib import Path

ROOT=Path(__file__).resolve().parent


def merge(base,distro):
    import yaml
    patch=yaml.safe_load((ROOT/"maps/nav2_merge.yaml").read_text())
    if distro not in ("humble","iron","jazzy","kilted","rolling"):
        raise ValueError("check ROS_DISTRO")
    if distro in ("humble","iron"):
        patch["planner_server"]["ros__parameters"]["GridBased"]["plugin"]="nav2_theta_star_planner/ThetaStarPlanner"
    for name in ("global_costmap","local_costmap"):
        cur=base[name][name]["ros__parameters"]
        updates=patch[name][name]["ros__parameters"]
        if cur.get("footprint") not in (None,"","[]",[]) or cur.get("robot_radius",0)>.25:
            raise ValueError("review existing footprint before replacing it")
        if set(cur.get("plugins",[]))-set(updates["plugins"])-{"voxel_layer"}:
            raise ValueError("review additional costmap layers")
        # The reviewed patch specifies the physical footprint and padding.
        if "voxel_layer" in cur.get("plugins",[]):
            updates["plugins"].insert(-1,"voxel_layer")
        cur.update(updates)
    base.setdefault("amcl",{}).setdefault("ros__parameters",{}).update(patch["amcl"]["ros__parameters"])
    planner=base["planner_server"]["ros__parameters"]
    planner.update(patch["planner_server"]["ros__parameters"])
    ctrl=base["controller_server"]["ros__parameters"]
    if "DWBLocalPlanner" not in ctrl.get("FollowPath",{}).get("plugin",""):
        raise ValueError("check DWB FollowPath configuration")
    for name in ctrl.get("goal_checker_plugins",["general_goal_checker"]):
        checker=ctrl[name]
        checker["xy_goal_tolerance"]=min(checker.get("xy_goal_tolerance",.02),.02)
        checker["yaw_goal_tolerance"]=min(checker.get("yaw_goal_tolerance",.04),.04)
    base.setdefault("map_server",{}).setdefault("ros__parameters",{})["yaml_filename"]=str(ROOT/"maps/map.yaml")
    return base


if __name__=="__main__":
    import yaml
    p=argparse.ArgumentParser()
    p.add_argument("original",type=Path)
    p.add_argument("--out",type=Path,default=ROOT/"mission_nav2.yaml")
    args=p.parse_args()
    cfg=merge(yaml.safe_load(args.original.read_text()),os.getenv("ROS_DISTRO"))
    with args.out.open("x") as f:
        yaml.safe_dump(cfg,f,sort_keys=False)
    print(args.out.resolve())

