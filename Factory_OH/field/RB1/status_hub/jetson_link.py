"""RB1 bridge from the factory FSM to Jetson's actual 9200 service."""
import json
import socket
import time
import sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import field

def exchange(request,timeout=110):
    expected={"plan_request":"plan_response","dobot_request":"dobot_result"}[request["type"]]
    with socket.create_connection(("192.168.55.1",9200),timeout=5) as sock:
        sock.settimeout(timeout)
        sock.sendall((json.dumps(request,ensure_ascii=False)+"\n").encode())
        with sock.makefile("rb") as f:
            raw=f.readline(1048577)
    if not raw or len(raw)>1048576 or not raw.endswith(b"\n"):
        raise RuntimeError("invalid Jetson frame")
    r=json.loads(raw)
    if not isinstance(r,dict) or r.get("type")!=expected or r.get("task_id")!=request["task_id"]:
        raise RuntimeError("Jetson response mismatch")
    return r

class Feeder:
    def __init__(self,rpc=exchange):
        self.rpc=rpc
        self.pool=ThreadPoolExecutor(max_workers=1)
        self.future=None
        self.request=None
    def ready(self):
        return self.future is None
    def begin(self,step):
        req=dict(type="dobot_request",task_id=step["job_id"],color=step["context"]["color"])
        if step["phase"]!="FEED" or self.future is not None or step["context"].get("dobot_request")!=req:
            raise RuntimeError("invalid FEED")
        self.request=req
        self.future=self.pool.submit(self.rpc,req)
    def poll(self):
        if self.future is None or not self.future.done():
            return None
        r=self.future.result()
        self.future=None
        expected=dict(type="dobot_result",task_id=self.request["task_id"],status="completed",reason=None)
        if isinstance(r,dict) and r.get("color")==self.request["color"]:
            r={k:v for k,v in r.items() if k!="color"}
        if (isinstance(r,dict) and r.get("type")=="dobot_result"
                and r.get("task_id")==self.request["task_id"] and "color" not in r
                and "reason" in r and r["reason"] is None
                and not set(r)-{"type","task_id","status","reason","pixel","robot_xy","physical_completion_verified"}
                and r.get("status") in ("motion_completed","completed")):
            if r.get("physical_completion_verified") is False:
                return dict(fed=False,dobot_result=dict(expected,status=r["status"],physical_completion_verified=False))
            if r.get("physical_completion_verified") is True:
                return dict(fed=True,dobot_result=expected)
        if r==dict(expected,status="failed",reason="ambiguous"):
            print("Dobot target ambiguous",self.request,flush=True)
            return dict(fed=False,dobot_result=r)
        if r!=expected:
            raise RuntimeError("Dobot physical completion unconfirmed: "+str(r))
        return dict(fed=True,dobot_result=r)
    def stop(self):
        self.pool.shutdown(wait=True,cancel_futures=True)

def planner(cfg):
    with field.connect(cfg) as c,ThreadPoolExecutor(max_workers=1) as pool:
        while True:
            req=c.request(op="take")["plan_request"]
            if req is None:
                time.sleep(.15)
                continue
            future=pool.submit(exchange,req)
            while not future.done():
                c.request(op="status")
                time.sleep(.25)
            try:
                result=future.result()
            except Exception as exc:
                print("Jetson plan failed",repr(exc),flush=True)
                result=dict(type="plan_response",task_id=req["task_id"],status="rejected",reason="agent_error",steps=[])
            c.request(op="response",task_id=req["task_id"],plan=result)

if __name__=="__main__":
    cfg=json.loads((Path(__file__).parent/"mission_site.json").read_text())
    field.configure(cfg)
    if sys.argv[1:]==["planner"]:
        planner(cfg)
    elif sys.argv[1:]==["dobot","--enable-motion"]:
        field.wait_idle(cfg)
        field.device(cfg,"dobot",Feeder())
    else:
        raise SystemExit("planner | dobot --enable-motion")
