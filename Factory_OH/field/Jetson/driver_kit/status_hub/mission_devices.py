"""Jetson and RB2 adapters for the field-2 hub."""
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import field
from dobot_driver import Driver

ROOT=Path(__file__).resolve().parent


def verify(bgr, roi, color):
    from vision import candidates
    if not isinstance(roi,list) or len(roi)!=4 or any(type(v)!=int for v in roi):
        raise ValueError("calibrate pick_roi [left,top,width,height]")
    found=candidates(bgr,roi)
    if len(found)!=1 or found[0]["color"]!=color:
        raise ValueError("missing, ambiguous or wrong color")
    x,y,w,h=roi
    u,v=found[0]["center_px"]
    if abs(u-x-w/2)>w*.15 or abs(v-y-h/2)>h*.15:
        raise ValueError("block not centered in calibrated pickup area")


def snapshot():
    import pyrealsense2 as rs
    import numpy as np
    pipe=rs.pipeline()
    config=rs.config()
    config.enable_stream(rs.stream.color,640,480,rs.format.bgr8,30)
    pipe.start(config)
    try:
        for _ in range(10):
            image=pipe.wait_for_frames(1500).get_color_frame()
        return np.asanyarray(image.get_data()).copy()
    finally:
        pipe.stop()


def parse(req):
    import cv2
    from agent_main import RobotAgent
    with TemporaryDirectory() as tmp:
        path=Path(tmp)/"frame.jpg"
        if not cv2.imwrite(str(path),snapshot()):
            raise RuntimeError("camera_capture_failed")
        plan=RobotAgent(str(path)).process(req["command"])
    if isinstance(plan,str):
        plan=json.loads(plan)
    if not isinstance(plan,dict) or plan.get("task_id",req["task_id"])!=req["task_id"] or plan.get("type","plan_response")!="plan_response":
        raise ValueError("invalid_agent_output")
    return dict(plan,type="plan_response",task_id=req["task_id"])


def planner(cfg,parse_fn=parse,stop=None):
    if parse_fn is parse:
        folder=Path(cfg["vlm_ws"]).expanduser().resolve()
        os.chdir(folder)
        sys.path[:0]=[str(folder/"agent"),str(folder)]
    with field.connect(cfg) as c, ThreadPoolExecutor(max_workers=1) as pool:
        while not stop or not stop.is_set():
            req=c.request(op="take")["plan_request"]
            if not req:
                time.sleep(.15)
                continue
            future=pool.submit(parse_fn,req)
            while not future.done():
                time.sleep(.25)
                c.request(op="status")
            try:
                reply=future.result()
                if len(json.dumps(reply))>3400:
                    raise ValueError("plan_too_large")
            except Exception as e:
                print("Jetson:",repr(e),flush=True)
                reply=dict(type="plan_response",task_id=req["task_id"],status="rejected",reason="agent_error")
            try:
                c.request(op="response",task_id=req["task_id"],plan=reply)
            except ValueError as exc:
                print("discarded",exc,flush=True)


class Feeder(Driver):
    def __init__(self,root):
        super().__init__(root)
        self.pool=ThreadPoolExecutor(max_workers=1)
        self.capture=None

    def begin(self,step):
        ctx=step["context"]
        task=step["job_id"]
        if step["phase"]!="FEED" or ctx.get("dobot_request")!=dict(type="dobot_request",task_id=task,color=ctx["color"]):
            raise ValueError("wrong_dobot_request")
        self.step=step
        self.capture=self.pool.submit(snapshot)

    def poll(self):
        if self.capture:
            if not self.capture.done():
                return
            frame=self.capture.result()
            self.capture=None
            verify(frame,self.cfg.get("pick_roi"),self.step["context"]["color"])
            super().begin(self.step)
            return
        result=super().poll()
        if result:
            if not self.ready():
                raise RuntimeError("Dobot not parked")
            result["dobot_result"]=dict(type="dobot_result",task_id=self.step["job_id"],status="completed",reason=None)
            return result


def arm(cfg):
    from contextlib import ExitStack
    from so101 import Follower,Controller,load_pair,serve
    a=json.loads((ROOT/"so101.json").read_text(encoding="utf-8-sig"))
    if any(a.get(k) is None for k in "port id front wrist use_degrees low high delta home hold drop tolerance grip alpha confirm pick_roi".split()):
        raise ValueError("complete so101.json calibration")
    if not cfg["pick"] or not cfg["place"]:
        raise ValueError("set pick and place checkpoint paths")
    models=load_pair(Path(cfg["pick"]).expanduser(),Path(cfg["place"]).expanduser(),cfg["device"])
    ctl=Controller(models,a)
    with ExitStack() as stack:
        serve(Follower(a,stack),ctl,cfg["pi"],cfg["port"])

