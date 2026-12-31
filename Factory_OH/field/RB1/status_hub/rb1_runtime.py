"""Run the hub and its three RB1 workers together. No boot-time service."""
import json
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
import field

ROOT=Path(__file__).resolve().parent


def stop_all(children):
    for name,p in reversed(children):
        if p.poll() is None:
            p.send_signal(signal.SIGINT)
    for name,p in reversed(children):
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            p.terminate()
            try:
                p.wait(timeout=3)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()


def run(cfg):
    field.configure(cfg)
    try:
        with socket.create_connection((cfg['pi'],cfg['port']),timeout=2):
            raise RuntimeError('RB1 port already in use; stop the existing idle hub first')
    except ConnectionRefusedError:
        pass
    logs=ROOT/'runtime'
    logs.mkdir(exist_ok=True)
    children=[]
    handles=[]
    previous=signal.signal(signal.SIGTERM,lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    def launch(name,args):
        log=(logs/(name+'.log')).open('ab',buffering=0)
        handles.append(log)
        p=subprocess.Popen([sys.executable,'-Bu',*args],cwd=ROOT,
                           stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        children.append((name,p))
        (logs/'rb1_processes.json').write_text(json.dumps({n:c.pid for n,c in children},indent=2)+'\n')
        print(name,'started',p.pid,flush=True)
        return p
    try:
        hub=launch('hub',['factory.py','server'])
        end=time.monotonic()+10
        while True:
            if hub.poll() is not None:
                raise RuntimeError('hub startup failed; see runtime/hub.log')
            try:
                with field.connect(cfg) as c:
                    if c.request(op='status')['fsm']['phase']!='IDLE':
                        raise RuntimeError('hub is not idle')
                break
            except OSError:
                if time.monotonic()>=end:
                    raise RuntimeError('hub startup timed out')
                time.sleep(.1)
        launch('planner',['jetson_link.py','planner'])
        launch('dobot',['jetson_link.py','dobot','--enable-motion'])
        launch('conveyor',['factory.py','belt','--enable-motion'])
        print('RB1 integrated runtime ready; awaiting an approved mission. FEED completed -> TO_END.',flush=True)
        while True:
            for name,p in children:
                if p.poll() is not None:
                    raise RuntimeError(name+' worker exited; see runtime/'+name+'.log')
            time.sleep(.2)
    except KeyboardInterrupt:
        print('Stopping RB1 runtime',flush=True)
    finally:
        stop_all(children)
        signal.signal(signal.SIGTERM,previous)
        for log in handles:
            log.close()
