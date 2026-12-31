"""Read-only preflight. Does not open actuators or start nodes."""
import importlib.util
import json
import sys
from pathlib import Path
from mission import ROOT
from odom_nav import load

import field

def main(role):
    cfg = json.loads((ROOT / 'mission_site.json').read_text(encoding='utf-8-sig'))
    field.configure(cfg)
    errors = []

    def check(name, fn):
        try:
            if not fn():
                raise ValueError('missing')
            print('OK', name)
        except Exception as e:
            print('CHECK', name, e)
            errors.append(name)

    def hub():
        with field.connect(cfg) as c:
            rows = c.table()
            print(rows['fsm']['phase'], [(r['device'], r['state']) for r in rows['message']])
            return True
    check('RB1 TCP', hub)

    def config(name):
        return json.loads((ROOT / name).read_text(encoding='utf-8-sig'))
    modules = {'rb1': 'cv2 gpiozero', 'rb2': 'rclpy tf2_ros sensor_msgs cv2 scipy serial scservo_sdk', 'jetson': 'cv2 pyrealsense2 serial'}
    for mod in modules[role].split():
        check(mod, lambda: importlib.util.find_spec(mod))
    if role == 'rb2':
        check('stations', lambda: load(ROOT))
        check("IK files", lambda: all((ROOT/"ik_runtime"/f).is_file() for f in
             ("hardware.py","robot/kinematics.py","calibration/motor_matched/my_follower_arm.json")))
        check("IK plane", lambda: json.loads((ROOT/"ik_runtime/calibration/mount.json").read_text())["surface_z_m"] == -.07)
    return int(bool(errors))
if __name__ == "__main__":
    sys.exit(main("rb2"))
