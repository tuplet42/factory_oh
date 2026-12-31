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
    ap.add_argument('role', choices='server integrated status preview belt console'.split())
    ap.add_argument('--enable-motion', action='store_true')
    args = ap.parse_args()
    role = args.role
    cfg = json.loads((ROOT / 'mission_site.json').read_text(encoding='utf-8-sig'))
    if cfg['profile'] != 'field':
        ap.error('field profile required')
    field.configure(cfg)
    if role == 'integrated':
        if not args.enable_motion:
            ap.error('integrated runtime requires --enable-motion')
        from rb1_runtime import run
        return run(cfg)
    if role == 'server':
        return asyncio.run(mission.run(cfg))
    if role == 'status':
        with field.connect(cfg) as c:
            print(json.dumps(c.table(), indent=2))
        return
    if role == 'preview':
        while True:
            line = input('PLAN ONLY > ').strip()
            if line == 'q':
                return
            if line:
                mission.execute(cfg, line, lambda _: 'n')
    if not args.enable_motion:
        ap.error('physical operation requires --enable-motion')
    if role == 'console':
        return mission.console(cfg)
    field.wait_idle(cfg)
    if role == 'belt':
        from belt_worker import Driver
        field.device(cfg, "conveyor", Driver(ROOT))
if __name__ == '__main__':
    main()
