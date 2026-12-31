"""Read-only preflight. Does not open actuators or start nodes."""
import importlib.util
import json
import sys
from pathlib import Path
from mission import ROOT
from dobot_driver import validate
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
    modules = {'rb1': 'cv2 gpiozero', 'rb2': 'rclpy nav2_msgs tf2_ros sensor_msgs cv2 lerobot torch', 'jetson': 'cv2 pyrealsense2 serial'}
    for mod in modules[role].split():
        check(mod, lambda: importlib.util.find_spec(mod))
    if role == 'jetson':
        check('RobotAgent', lambda: any(((Path(cfg['vlm_ws']).expanduser() / d / 'agent_main.py').is_file() for d in ('agent', '.'))))

        def dobot():
            c = config('magician.json')
            validate(c)
            return c.get('pick_roi')
        check('Dobot', dobot)
    return int(bool(errors))
if __name__ == '__main__':
    if sys.argv[1:] != ['jetson']:
        sys.exit('mission_check.py jetson')
    sys.exit(main(sys.argv[1]))
