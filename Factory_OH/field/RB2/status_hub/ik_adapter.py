"""Existing IK functions exposed through the field-2 device protocol."""
import fcntl
import os
import sys
import threading
import time
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

class Driver:
    def __init__(self,root,factory=None,nav=None,handle=None):
        self.root=Path(root)
        self.runtime=self.root/"ik_runtime"
        self.lock=open(self.runtime/"device.lock","a")
        fcntl.flock(self.lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if factory is None:
            sys.path.insert(0,str(self.runtime))
            os.chdir(self.runtime)
            from hardware import Hardware
            factory=Hardware
        if handle is None:
            sys.path.insert(0,str(self.runtime))
            from worker import handle
        if nav is None:
            from odom_nav import Navigation
            nav=Navigation(self.root,observer=True)
        self.factory,self.nav,self.handle=factory,nav,handle
        self.pool=ThreadPoolExecutor(max_workers=1)
        self.future=None
        self.station="HOME"
        self.phase=None
        self._cancel=threading.Event()
        self.reference=None
        self._odom_lost_since=None

    def stationary(self):
        self.nav.station=self.station
        self.nav.drain()
        return bool(self.nav.arm_interlock(self.reference))

    def ready(self):
        if self.future is not None:
            return False
        self.station="HOME"
        self.reference=None
        with self.factory() as h:
            h.verify(False)
            from robot import park
            return park.near_park(h.a.read_deg(),h.t.park_q) and self.stationary()

    def begin(self,step):
        if self.future is not None or step["phase"] not in ("PICK","PLACE"):
            raise RuntimeError("unexpected IK step")
        ctx=step["context"]
        self.phase=step["phase"]
        self.station=ctx["source" if self.phase=="PICK" else "destination"]
        self.reference=None
        if not self.stationary():
            raise RuntimeError("base_not_aligned_or_stationary")
        self.reference=self.nav.arm_reference()
        self._odom_lost_since=None
        req=dict(job_id=step["job_id"],op="pick" if self.phase=="PICK" else "place")
        if self.phase=="PICK":
            req["color"]=ctx["color"]
        factory=self.factory
        if self.phase=="PICK" and self.station=="HOME" and ctx.get("intent")=="deliver":
            from hardware_belt import Hardware as BeltHardware
            factory=BeltHardware
        self._cancel.clear()
        # The arm task must enforce local base alignment even inside its own
        # worker thread and before each servo waypoint.
        @contextmanager
        def monitored_factory():
            with factory() as h:
                from robot.arm import ARM, ArmStop, LOAD_LIMIT, STATUS_PROTECT, RETRY
                def hold_arm():
                    pos=h.a.read_raw()
                    for motor in ARM:
                        h.a.bus.write("Goal_Position",motor,pos[motor],normalize=False,num_retry=RETRY)
                    goal=h.a._read("Goal_Position",ARM)
                    if any(goal[motor]!=pos[motor] for motor in ARM):
                        raise ArmStop("unable to confirm paused arm hold")
                def guard():
                    status=self.nav.arm_status(self.reference)
                    if self._cancel.is_set() or status not in ("ok","odom_stale"):
                        hold_arm()
                        raise ArmStop("local_base_interlock_or_stop:"+str(status))
                    if status=="ok":return 0.
                    # A temporary odom loss pauses the SAME waypoint, never
                    # a second pick or grip. Do not change gripper target.
                    hold_arm()
                    t=time.monotonic()
                    print("SOARM holding: waiting for local odometry",flush=True)
                    while time.monotonic()-t<5.:
                        status=self.nav.arm_status(self.reference)
                        load=h.a._read("Present_Load",ARM)
                        flags=h.a._read("Status",ARM)
                        if any(abs(v)>LOAD_LIMIT for v in load.values()) or any(v&STATUS_PROTECT for v in flags.values()):
                            raise ArmStop("motor protection during odom pause")
                        if self._cancel.is_set() or status not in ("ok","odom_stale"):
                            raise ArmStop("local_base_interlock_or_stop:"+str(status))
                        if status=="ok":
                            print("Odometry restored, resume same waypoint",flush=True)
                            return time.monotonic()-t
                        time.sleep(.05)
                    raise ArmStop("odom_pause_timeout")
                h.a.motion_guard=guard
                orig_check=h.t._check
                orig_move=h.a.move_deg
                def checked(stage=None):
                    guard();return orig_check(stage)
                def move(*args,**kwargs):
                    guard();return orig_move(*args,**kwargs)
                h.t._check=checked
                h.a.move_deg=move
                orig_grip=h.a.grip
                orig_open=h.a.gripper_open
                def grip(*a,**kw):guard();return orig_grip(*a,**kw)
                def gripper_open(*a,**kw):guard();return orig_open(*a,**kw)
                h.a.grip=grip;h.a.gripper_open=gripper_open
                yield h
        self.future=self.pool.submit(self.handle,req,self.runtime/"events.sqlite",monitored_factory)

    def poll(self):
        if self.future is None:
            raise RuntimeError("no_active_step")
        status=self.nav.arm_status(self.reference)
        if status=="odom_stale":
            if self._odom_lost_since is None:self._odom_lost_since=time.monotonic()
            if time.monotonic()-self._odom_lost_since<5.:return None
        else:self._odom_lost_since=None
        if status!="ok":
            self.request_stop()
            print("Base interlock failed:",status,"odom",self.nav.odom,"reference",self.reference,flush=True)
            raise RuntimeError("base_moved_or_odom_invalid_during_IK:"+str(status))
        if not self.future.done():
            return None
        result=self.future.result()
        self.future=None
        if not result.get("ok") or result.get("replayed"):
            raise RuntimeError("IK result unconfirmed: "+str(result))
        if self.phase=="PICK":
            if result.get("holding") is not True:
                raise RuntimeError("grip_unconfirmed")
            return dict(holding=True,verified=True)
        if result.get("released") is not True or result.get("torque") is not False or result.get("pose")!="park":
            raise RuntimeError("release_or_park_unconfirmed")
        return dict(released=True,arm_home=True)

    def request_stop(self):
        self._cancel.set()

    def stop(self):
        self.request_stop()
        # A running servo routine must retain its serial owner until it returns.
        # No automatic homing or release is issued on a network fault.
        self.pool.shutdown(wait=True,cancel_futures=True)
        self.lock.close()
