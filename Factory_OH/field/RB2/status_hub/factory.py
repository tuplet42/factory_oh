"""One shared site configuration, separate long-running roles."""
import argparse
import asyncio
import json
import subprocess
import sys
from pathlib import Path
import field
import mission
ROOT = Path(__file__).resolve().parent

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('role', choices='status nav arm'.split())
    ap.add_argument('--enable-motion', action='store_true')
    args = ap.parse_args()
    role = args.role
    cfg = json.loads((ROOT / 'mission_site.json').read_text(encoding='utf-8-sig'))
    if cfg['profile'] != 'field':
        ap.error('field profile required')
    field.configure(cfg)
    if role == 'status':
        with field.connect(cfg) as c:
            print(json.dumps(c.table(), indent=2))
        return
    if not args.enable_motion:
        ap.error('physical operation requires --enable-motion')
    field.wait_idle(cfg)
    if role == 'nav':
        from odom_nav import Navigation
        field.device(cfg, 'turtlebot3', Navigation(ROOT))
    if role == 'arm':
        from mission_devices import arm
        arm(cfg)
if __name__ == '__main__':
    main()
