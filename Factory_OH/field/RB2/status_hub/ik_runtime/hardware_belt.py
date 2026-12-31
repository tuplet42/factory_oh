from pathlib import Path
import subprocess
from robot import park
from robot.arm import ALL, ARM
from robot.tasks import ArmTasks, load_pose
from robot import mount

PORT="/dev/serial/by-id/usb-1a86_USB_Single_Serial_5B14030035-if00"
CAM="/dev/v4l/by-id/usb-Innomaker_Innomaker-U20CAM-720P_SN0001-video-index0"

class Hardware:
    def __enter__(self):
        if not Path(PORT).exists():
            raise RuntimeError("arm_disconnected")
        if subprocess.run(["fuser","-s",PORT]).returncode!=1:
            raise RuntimeError("serial_busy")
        self.t=ArmTasks(PORT,CAM)
        self.a=self.t.arm
        return self

    def __exit__(self,*args):
        # Never drop torque on an interrupted motion or while holding.
        try:
            if self.t.cam is not None:
                self.t.cam.stop()
        finally:
            self.a.bus.disconnect(disable_torque=False)

    def verify(self,enabled,expected_z=-.07):
        if any(x!=int(enabled) for x in self.a._read("Torque_Enable",ALL).values()):
            raise RuntimeError("unexpected_torque")
        if mount.surface_z(0,0)!=expected_z:
            raise RuntimeError("wrong_plane")

    def grip(self):
        pct=self.a.gripper_open_pct()
        if not 8<=pct<=18:
            raise RuntimeError("grip_unconfirmed")
        return round(pct,1)

    def pick(self,color):
        self.verify(False)
        # Only the HOME belt uses the higher surface. Restore bench calibration on exit.
        import json
        original=mount.MOUNT_FILE
        try:
            mount.MOUNT_FILE=original.with_name("belt_mount.json")
            self.verify(False,expected_z=-.045)
            if json.loads(mount.MOUNT_FILE.read_text())["floor_plane_coef"]!=[-.045,0,0]:
                raise RuntimeError("invalid_belt_plane")
            return self._belt_pick(color)
        finally:
            mount.MOUNT_FILE=original

    def _belt_pick(self,color):
        if not Path(CAM).exists() or subprocess.run(["fuser","-s",CAM]).returncode!=1:
            raise RuntimeError("camera_missing_or_busy")
        now=self.a.read_deg()
        if not park.near_park(now,self.t.park_q):
            raise RuntimeError("start_from_park")
        park.plan(self.t.kin,now,self.t.look_q)
        out=self.t.pick(color)
        if out["result"]!="picked":
            raise RuntimeError(out["result"])
        self.verify(True,expected_z=-.045)
        return dict(out,holding=True,pose="carry",gripper_pct=self.grip())

    def place(self):
        self.verify(True)
        now=self.a.read_deg()
        carry=load_pose("carry")
        if any(abs(now[m]-carry[m])>4 for m in ARM):
            raise RuntimeError("carry_pose_changed")
        self.grip()
        self.t.holding=True
        self.t.pose="carry"
        self.t.place()
        if not park.near_park(self.a.read_deg(),self.t.park_q):
            raise RuntimeError("park_unconfirmed")
        self.a.bus.disable_torque(ALL,num_retry=2)
        self.verify(False)
        return dict(result="placed",holding=False,released=True,pose="park",torque=False)
