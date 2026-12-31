import json
import math
import time
from pathlib import Path
from field_nav import Driver

ROOT=Path(__file__).resolve().parent
NAMES=("HOME","STATION_0","STATION_1","STATION_2")


def geometry(root):
    return json.loads((root/"maps/geometry.json").read_text(encoding="utf-8"))


def load(path):
    data=json.loads(path.read_text(encoding="utf-8-sig"))
    if data.get("measured") is not True or data.get("frame_id")!="map" or data.get("units")!=["m","m","rad"]:
        raise ValueError("measured map poses required")
    g=geometry(path.parent.parent)
    left,bottom,right,top=g["room_bounds"]
    clearance=g["minimum_center_clearance"]
    poses=data["stations"]
    for key in NAMES:
        a=poses[key]
        if len(a)!=3 or not all(type(v) in (int,float) and math.isfinite(v) for v in a):
            raise ValueError(key)
        x,y,yaw=a
        if abs(yaw)>math.pi or min(x-left,right-x,y-bottom,top-y)<clearance-1e-9:
            raise ValueError("outside workspace clearance "+key)
        for l,b,r,t in g["obstacles"]:
            if math.hypot(max(l-x,0,x-r),max(b-y,0,y-t))<clearance-1e-9:
                raise ValueError("insufficient clearance "+key)
    # STATION_0 and STATION_2 may face opposite ways at the same corridor center.
    for i,key in enumerate(NAMES):
        for other in NAMES[:i]:
            x,y,a=poses[key]; ox,oy,oa=poses[other]
            if math.hypot(x-ox,y-oy)<1e-6 and abs(math.remainder(a-oa,2*math.pi))<1e-6:
                raise ValueError("duplicate station pose")
    return poses


def map_matches(root,msg):
    g=geometry(root)
    m=msg.info
    o=m.origin
    width,height=g["width"],g["height"]
    if (msg.header.frame_id!="map" or (m.width,m.height)!=(width,height)
        or abs(m.resolution-g["resolution"])>1e-7
        or abs(o.position.x-g["origin"][0])>1e-5
        or abs(o.position.y-g["origin"][1])>1e-5
        or abs(o.position.z)>1e-6
        or max(abs(o.orientation.x),abs(o.orientation.y),abs(o.orientation.z))>1e-6
        or abs(abs(o.orientation.w)-1)>1e-6):
        return False
    magic,size,maximum,pixels=(root/"maps/map.pgm").read_bytes().split(b"\n",3)
    if (magic!=b"P5" or size!=f"{width} {height}".encode()
        or maximum!=b"255" or len(pixels)!=width*height):
        return False
    expected=[100 if pixels[(height-1-j)*width+i]==0 else 0
              for j in range(height) for i in range(width)]
    return list(msg.data)==expected


class Navigation(Driver):
    def __init__(self,root):
        from tf2_ros import Buffer, TransformListener
        from nav_msgs.msg import OccupancyGrid
        from rclpy.qos import QoSProfile, DurabilityPolicy
        super().__init__(root,mission_poses=load(root/"maps/stations.json"))
        self.tf=Buffer()
        self.listener=TransformListener(self.tf,self.nav)
        self.correct_map=False
        self.map_sub=self.nav.create_subscription(OccupancyGrid,"map",self.on_map,
            QoSProfile(depth=1,durability=DurabilityPolicy.TRANSIENT_LOCAL))
        from sensor_msgs.msg import LaserScan
        from rclpy.qos import qos_profile_sensor_data
        self.scan_time=0
        self.scan_sub=self.nav.create_subscription(LaserScan,"scan",self.on_scan,qos_profile_sensor_data)
        self.station="HOME"

    def on_scan(self,msg):
        stamp=msg.header.stamp
        age=self.nav.get_clock().now().nanoseconds-(stamp.sec*10**9+stamp.nanosec)
        if -50000000<=age<500000000 and any(math.isfinite(v) and msg.range_min<=v<=msg.range_max for v in msg.ranges):
            self.scan_time=time.monotonic()

    def sensing(self):
        return self.correct_map and time.monotonic()-self.scan_time<.6

    def on_map(self,msg):
        self.correct_map=False
        self.correct_map=map_matches(ROOT,msg)

    def aligned(self):
        from tf2_ros import TransformException
        from rclpy.time import Time
        try:
            t=self.tf.lookup_transform("map","base_footprint",Time())
        except TransformException:
            return False
        stamp=t.header.stamp
        age=self.nav.get_clock().now().nanoseconds-(stamp.sec*10**9+stamp.nanosec)
        if not self.sensing() or not -1100000000<age<500000000:
            return False
        p=t.transform.translation
        q=t.transform.rotation
        yaw=math.atan2(2*(q.w*q.z+q.x*q.y),1-2*(q.y*q.y+q.z*q.z))
        x,y,a=self.cfg[self.station]
        return math.hypot(p.x-x,p.y-y)<=.03 and abs(math.remainder(yaw-a,2*math.pi))<=.05236

    def drain(self):
        # Read odometry and TF at their publisher rates even when the hub polls at 20 Hz.
        for _ in range(12):
            self.ros.spin_once(self.nav,timeout_sec=0.)

    def ready(self):
        self.drain()
        return super().ready() and self.aligned()

    def begin(self,step):
        self.check_stationary()
        if step["phase"]=="RETURN" and step["context"]["intent"]=="retrieve":
            if self.station!="HOME":
                raise ValueError("expected HOME")
            self.arrived=True
            self.still=None
            return
        super().begin(step)

    def poll(self):
        self.drain()
        if not self.sensing():
            raise RuntimeError("map mismatch or scan timeout")
        r=super().poll()
        if r and self.aligned():
            return dict(r,aligned=True)

