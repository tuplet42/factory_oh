"""HOME-relative map-free driver; motion only through approved field steps.
Offline config checks never operate hardware."""
import argparse,json,math,os,time,threading
from functools import wraps
from pathlib import Path
from teach_repeat import relative,absolute,yaw,wrap
ROOT=Path(__file__).resolve().parent
NAMES=("HOME","STATION_1","STATION_2")
def read_json(p): return json.loads(p.read_text())
def write_json(p,d):
    tmp=p.with_suffix(".tmp");tmp.write_text(json.dumps(d,indent=2)+"\n");os.replace(tmp,p)
def load(root):
    c=read_json(root/"stations_odom.json")
    if c["frame"]!="HOME_relative" or c["units"]!=["m","m","rad"] or set(c["stations"])!=set(NAMES): raise ValueError("invalid stations")
    for station,v in c["stations"].items():
        p=v["pose"]
        if len(p)!=3 or not all(isinstance(n,(float,int)) and math.isfinite(n) for n in p) or abs(p[2])>math.pi: raise ValueError(station)
    if c["stations"]["HOME"]["pose"]!=[0,0,0]: raise ValueError("HOME must be zero")
    return c
def plan(c,start,end):
    if start not in NAMES or end not in NAMES: raise ValueError("unsupported station")
    if start==end: return []
    route=c["routes"].get(start+"->"+end)
    if not route or route.get("verified") is not True: raise RuntimeError("Route not physically verified: "+start+"->"+end)
    if not all(c["stations"][k]["measured"] for k in (start,end)): raise RuntimeError("Station candidate not physically verified")
    points=[c["stations"][start]["pose"]]+route.get("via",[])+[c["stations"][end]["pose"]]
    out=[]
    for a,b in zip(points,points[1:]):
        if len(a)!=3 or len(b)!=3 or not all(math.isfinite(x) for x in a+b): raise ValueError("invalid via")
        d=math.hypot(b[0]-a[0],b[1]-a[1]);heading=math.atan2(b[1]-a[1],b[0]-a[0])
        n=max(1,math.ceil(d/.45))
        for i in range(1,n+1):
            out.append([a[0]+(b[0]-a[0])*i/n,a[1]+(b[1]-a[1])*i/n,b[2] if i==n else heading])
    return out

def boot_id(): return Path("/proc/sys/kernel/random/boot_id").read_text().strip()

def sensor_locked(fn):
    @wraps(fn)
    def locked(self,*args,**kwargs):
        with self._sensor_lock:
            return fn(self,*args,**kwargs)
    return locked

class Navigation:
    def __init__(self,root,observer=False,anchor_required=True):
        import rclpy
        from nav_msgs.msg import Odometry
        from sensor_msgs.msg import LaserScan
        from geometry_msgs.msg import Twist
        from tf2_ros import Buffer,TransformListener
        from rclpy.qos import qos_profile_sensor_data
        from rclpy.executors import SingleThreadedExecutor
        self.root=Path(root);self.config=load(self.root);self.cfg={k:v["pose"] for k,v in self.config["stations"].items()}
        if not rclpy.ok(): rclpy.init()
        self.ros=rclpy;self.nav=rclpy.create_node("factory_odom_observer" if observer else "factory_odom_navigation")
        self.Twist=Twist;self.observer=observer;self.station="HOME";self.last=0.;self.last_scan=0.
        self.odom=None;self.scan=None;self.still=None;self.pub=None;self.active=False
        self._sensor_lock=threading.RLock()
        self.moving_since=None
        self.last_motion=0.;self.fault=None
        self.tf=Buffer();self.listener=TransformListener(self.tf,self.nav)
        self.nav.create_subscription(Odometry,"/odom",self.on_odom,qos_profile_sensor_data)
        self.nav.create_subscription(LaserScan,"/scan",self.on_scan,qos_profile_sensor_data)
        if not observer:
            self.nav.create_subscription(Twist,"/cmd_vel",lambda m:None,qos_profile_sensor_data)
        self.anchor=None
        if anchor_required:
            a=read_json(self.root/"odom_home.json")
            if a["boot_id"]!=boot_id():raise RuntimeError("Re-anchor physical HOME after RB2 reboot")
            self.anchor=a["odom"]
        # Service /odom, /scan and TF independently of synchronous RB1 requests.
        self._executor=SingleThreadedExecutor()
        self._executor.add_node(self.nav)
        self._sensor_thread=threading.Thread(target=self._spin_sensors,daemon=True)
        self._sensor_thread.start()
        if not observer:threading.Thread(target=self.watchdog,daemon=True).start()
    def _spin_sensors(self):
        try:
            while self.ros.ok():
                self._executor.spin_once(timeout_sec=.05)
        except Exception as exc:
            with self._sensor_lock:
                self.last=self.last_scan=0.
                self.still=None
                self.fault="ROS sensor executor stopped: "+str(exc)
            print(self.fault,flush=True)
    def watchdog(self):
        # Stop independently of the RB1 TCP poll when commands or sensors stall.
        while self.ros.ok():
            time.sleep(.05)
            if self.active and self.last_motion and (time.monotonic()-self.last_motion>.45 or not self.sensing()):
                self.fault="Local velocity watchdog: command/sensor timeout"
                try:self.send()
                except Exception:pass
    def age(self,m):
        return self.nav.get_clock().now().nanoseconds*1e-9-(m.header.stamp.sec+m.header.stamp.nanosec*1e-9)
    @sensor_locked
    def on_odom(self,m):
        if m.header.frame_id.lstrip("/")!="odom" or m.child_frame_id.lstrip("/")!="base_footprint" or not -.25<=self.age(m)<=.6:
            return
        now=time.monotonic()
        p=m.pose.pose;new=[p.position.x,p.position.y,yaw(p.orientation)]
        if not all(math.isfinite(v) for v in new):return
        if self.odom is not None and now-self.last<.5 and math.hypot(new[0]-self.odom[0],new[1]-self.odom[1])>.18:
            self.anchor=None;self.still=None
        self.odom=new
        if now-self.last>.6:self.still=None
        self.last=now;v=m.twist.twist
        if math.hypot(v.linear.x,v.linear.y)<.012 and abs(v.angular.z)<.035:
            if self.still is None:self.still=now
            self.moving_since=None
        else:
            self.still=None
            if self.moving_since is None:self.moving_since=now
    @sensor_locked
    def on_scan(self,m):
        if -.25<=self.age(m)<=.6:self.scan=m;self.last_scan=time.monotonic()
    def drain(self):
        # Compatibility with the arm observer; never spin a node concurrently.
        # Sensor callbacks are continuously consumed by _spin_sensors.
        return None
    @sensor_locked
    def stationary(self):
        n=time.monotonic();return self.still is not None and n-self.last<.6 and n-self.still>.45
    @sensor_locked
    def sensing(self):
        n=time.monotonic();return self.anchor is not None and n-self.last<.6 and n-self.last_scan<.6
    @sensor_locked
    def aligned(self):
        if not self.sensing() or self.station not in self.cfg:return False
        x,y,a=relative(self.anchor,self.odom);u,v,b=self.cfg[self.station]
        return math.hypot(x-u,y-v)<=.035 and abs(wrap(a-b))<=.08
    @sensor_locked
    def arm_status(self,reference=None):
        now=time.monotonic()
        if self.anchor is None or self.station not in self.cfg:return "anchor_invalid"
        if self.odom is None or now-self.last>=.6:return "odom_stale"
        x,y,a=relative(self.anchor,self.odom);u,v,b=self.cfg[self.station]
        if math.hypot(x-u,y-v)>.035 or abs(wrap(a-b))>.08:return "base_moved"
        if reference is None:return "ok" if self.stationary() else "not_still"
        if math.hypot(self.odom[0]-reference[0],self.odom[1]-reference[1])>.012 or abs(wrap(self.odom[2]-reference[2]))>.04:
            return "base_moved"
        moving=getattr(self,"moving_since",None)
        return "ok" if moving is None or now-moving<.20 else "base_moved"
    @sensor_locked
    def arm_interlock(self,reference=None):
        return self.arm_status(reference)=="ok"
    @sensor_locked
    def arm_reference(self):
        if not self.arm_interlock():raise RuntimeError("base_not_stationary_for_arm")
        return tuple(self.odom)
    @sensor_locked
    def ready(self):
        self.drain()
        return self.station=="HOME" and self.stationary() and self.aligned()
    @sensor_locked
    def check_stationary(self):
        self.drain()
        if self.active or not self.stationary() or not self.aligned():raise RuntimeError("Base position/stationary check failed")
    def verified_routes(self):
        valid=[]
        for key in self.config["routes"]:
            try:
                plan(self.config,*key.split("->"))
            except (ValueError,RuntimeError):
                continue
            valid.append(key)
        return valid

    def other_publishers(self):
        own=1 if self.pub is not None else 0
        return self.nav.count_publishers("/cmd_vel")>own or any(e.node_name!=self.nav.get_name() for e in self.nav.get_publishers_info_by_topic("/cmd_vel"))
    def ensure_connection(self):
        if self.other_publishers():raise RuntimeError("Stop teleop/Nav2 before automatic motion")
        if self.pub is None:self.pub=self.nav.create_publisher(self.Twist,"/cmd_vel",1)
        # Reject discovery ambiguity. Matching count includes our monitor.
        if self.pub.get_subscription_count()<2:raise RuntimeError("No real robot Twist subscriber")
    @sensor_locked
    def send(self,v=0.,w=0.):
        if (v or w) and (self.fault or not self.sensing()):
            raise RuntimeError("Motion blocked: stale sensors or local watchdog fault")
        if self.pub is not None:
            m=self.Twist();m.linear.x=float(v);m.angular.z=float(w);self.pub.publish(m)
            self.last_motion=time.monotonic() if v or w else 0.
    @sensor_locked
    def clear(self,v):
        from rclpy.time import Time
        if not self.sensing():raise RuntimeError("Odom/LiDAR stopped or HOME anchor invalid")
        sc=self.scan;t=self.tf.lookup_transform("base_footprint",sc.header.frame_id.lstrip("/"),Time()).transform
        a=yaw(t.rotation);c,s=math.cos(a),math.sin(a);valid=0
        for i,r in enumerate(sc.ranges):
            if math.isnan(r):continue
            if math.isinf(r):
                if r>0:valid+=1
                continue
            if not sc.range_min<=r<=sc.range_max:continue
            valid+=1;th=sc.angle_min+i*sc.angle_increment
            u,w=r*math.cos(th),r*math.sin(th)
            x=t.translation.x+c*u-s*w;y=t.translation.y+s*u+c*w
            if math.hypot(x,y)<.24 or (v>0 and 0<x<.34 and abs(y)<.24):
                raise RuntimeError("Obstacle inside stop envelope")
        if valid<len(sc.ranges)*.5 or abs(sc.angle_increment)*len(sc.ranges)<5.5:raise RuntimeError("Insufficient scan coverage")
    def begin(self,step):
        if self.observer:raise RuntimeError("Observer cannot move")
        self.check_stationary()
        phase=step["phase"];ctx=step["context"]
        target={"DOCK":ctx["source"],"DELIVER":ctx["destination"],"RETURN":"HOME"}[phase]
        self.queue=plan(self.config,self.station,target)
        self.target=target;self.fault=None;self.last_motion=0.;self.active=True;self.starting=time.monotonic();self.deadline=self.starting+100;self.done=False
        if self.queue:
            if self.other_publishers(): self.active=False;raise RuntimeError("Other cmd_vel publisher present")
            if self.pub is None:self.pub=self.nav.create_publisher(self.Twist,"/cmd_vel",1)
    def poll(self):
        self.drain()
        try:
            if self.fault:raise RuntimeError(self.fault)
            if not self.active:raise RuntimeError("No active navigation step")
            if not self.sensing() or time.monotonic()>self.deadline:raise RuntimeError("Navigation timeout or stale sensors")
            if not self.queue:
                self.send();self.station=self.target
                if self.stationary() and self.aligned():
                    self.active=False
                    return dict(arrived=True,stationary=True,aligned=True,station=self.station)
                return None
            if time.monotonic()-self.starting<2.5:return None
            self.ensure_connection()
            with self._sensor_lock:
                if not self.sensing():raise RuntimeError("Odom/LiDAR stopped or HOME anchor invalid")
                gx,gy,ga=absolute(self.anchor,self.queue[0]);x,y,a=self.odom
            d=math.hypot(gx-x,gy-y)
            if d<=.025:
                err=wrap(ga-a)
                if abs(err)<.06:
                    self.send();self.queue.pop(0);return None
                v=0.;w=max(-.35,min(.35,1.3*err))
            else:
                err=wrap(math.atan2(gy-y,gx-x)-a)
                v=0. if abs(err)>.20 else min(.07,.7*d);w=max(-.35,min(.35,1.4*err))
            self.clear(v);self.send(v,w)
        except BaseException:
            self.stop();raise
    def stop(self):
        self.active=False
        if self.pub is not None:
            for _ in range(4):self.send();time.sleep(.02)
            self.nav.destroy_publisher(self.pub);self.pub=None
        self.active=False

def command():
    ap=argparse.ArgumentParser()
    ap.add_argument("action",choices=["status","anchor","confirm-route","confirm-station"])
    ap.add_argument("names",nargs="*")
    args=ap.parse_args();c=load(ROOT)
    if args.action=="status":print(json.dumps(c,indent=2));return
    if args.action=="confirm-route":
        if len(args.names)!=2:ap.error("confirm-route HOME STATION_1")
        a,b=args.names;key=a+"->"+b
        if key not in c["routes"]:ap.error("Only HOME/workbench routes supported")
        if not all(c["stations"][k]["measured"] for k in (a,b)):ap.error("Verify candidate station first")
        print("Confirm the entire intended straight corridor AND rotation clearance, with robot arm folded, for",key)
        if input("Type CLEAR only after physically inspecting the route: ")!="CLEAR":return
        c["routes"][key]["verified"]=True;write_json(ROOT/"stations_odom.json",c);return
    if args.action=="confirm-station":
        if args.names!=["STATION_2"]:ap.error("Only the mirrored candidate requires confirmation")
        if input("Physically checked STATION_2 position and orientation? Type CONFIRMED: ")!="CONFIRMED":return
        c["stations"]["STATION_2"]["measured"]=True;write_json(ROOT/"stations_odom.json",c);return
    print("Place robot at physical HOME, facing the taught reference direction, stopped. Re-anchor after every bringup restart.")
    if input("Type HOME when physically ready: ")!="HOME":return
    nav=Navigation(ROOT,observer=True,anchor_required=False)
    end=time.monotonic()+10
    while time.monotonic()<end:
        nav.drain()
        if nav.stationary():
            write_json(ROOT/"odom_home.json",{"boot_id":boot_id(),"odom":nav.odom})
            print("Saved HOME anchor",nav.odom);return
        time.sleep(.05)
    raise RuntimeError("No fresh stationary odometry")
if __name__=="__main__":command()
