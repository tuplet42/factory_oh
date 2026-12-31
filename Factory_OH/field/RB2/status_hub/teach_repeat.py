#!/usr/bin/env python3
"""Map-free supervised teach & repeat. Record never sends velocity."""
import argparse, json, math, os, sys, time
from pathlib import Path

def wrap(a): return math.atan2(math.sin(a), math.cos(a))
def relative(home, pose):
    x,y,a=home; u,v,b=pose; c,s=math.cos(a),math.sin(a)
    return [c*(u-x)+s*(v-y),-s*(u-x)+c*(v-y),wrap(b-a)]
def absolute(home, pose):
    x,y,a=home; u,v,b=pose; c,s=math.cos(a),math.sin(a)
    return [x+c*u-s*v,y+s*u+c*v,wrap(a+b)]
def yaw(q):
    return math.atan2(2*(q.w*q.z+q.x*q.y),1-2*(q.y*q.y+q.z*q.z))

def self_test():
    h=[1.2,-.7,math.pi/2]; p=[1.4,-.3,-2.5]
    assert max(abs(a-b) for a,b in zip(p,absolute(h,relative(h,p))))<1e-9
    assert relative(h,h)==[0,0,0]
    assert abs(wrap(math.pi*3)-math.pi)<1e-9
    print('PASS: HOME transform / angle normalization')

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('mode',choices=['status','record','replay','self-test'])
    ap.add_argument('route',nargs='?',default='taught_route.json')
    ap.add_argument('--execute',action='store_true',help='Enable physical motion in replay only')
    args=ap.parse_args()
    if args.mode=='self-test': self_test(); return
    import rclpy
    from rclpy.node import Node
    from rclpy.qos import qos_profile_sensor_data, QoSProfile, ReliabilityPolicy
    from rclpy.time import Time
    from geometry_msgs.msg import Twist
    from nav_msgs.msg import Odometry
    from sensor_msgs.msg import LaserScan
    from tf2_ros import Buffer, TransformListener
    from rclpy.signals import SignalHandlerOptions
    rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
    node=Node('supervised_teach_repeat')
    class State:
        odom=None; scan=None; odom_t=0.; scan_t=0.
        def on_odom(self,msg): self.odom=msg; self.odom_t=time.monotonic()
        def on_scan(self,msg): self.scan=msg; self.scan_t=time.monotonic()
    st=State()
    node.create_subscription(Odometry,'/odom',st.on_odom,qos_profile_sensor_data)
    node.create_subscription(LaserScan,'/scan',st.on_scan,qos_profile_sensor_data)
    # Read-only subscription lets DDS discover any other velocity publishers.
    node.create_subscription(Twist,'/cmd_vel',lambda msg: None,qos_profile_sensor_data)
    buf=Buffer(); listener=TransformListener(buf,node)
    pub=None
    def spin(seconds):
        end=time.monotonic()+seconds
        while time.monotonic()<end and rclpy.ok():
            rclpy.spin_once(node,timeout_sec=min(.05,max(0,end-time.monotonic())))
    def age(header):
        sec=header.stamp.sec+header.stamp.nanosec*1e-9
        return node.get_clock().now().nanoseconds*1e-9-sec
    def pose():
        if st.odom is None or time.monotonic()-st.odom_t>.65 or not (-.3<=age(st.odom.header)<=.8):
            raise RuntimeError('Fresh /odom unavailable / timestamp stale')
        if st.odom.header.frame_id.lstrip('/')!='odom' or st.odom.child_frame_id.lstrip('/')!='base_footprint':
            raise RuntimeError('Unexpected odom frame')
        m=st.odom.pose.pose
        return [m.position.x,m.position.y,yaw(m.orientation)]
    def capture_fresh():
        # DDS discovery can take several seconds. Never relax freshness limits.
        deadline=time.monotonic()+8
        while time.monotonic()<deadline:
            spin(.3)
            try: return pose()
            except RuntimeError: pass
        raise RuntimeError('No fresh odom after waiting. Check RB2 bringup, DDS, clocks.')
    def stationary():
        p=capture_fresh(); spin(.25); p=pose(); t=st.odom.twist.twist
        if abs(t.linear.x)>.025 or abs(t.angular.z)>.08: raise RuntimeError('Stop robot before capturing')
        return p
    def save(path,data):
        tmp=path.with_suffix(path.suffix+'.tmp')
        with tmp.open('w') as f: json.dump(data,f,indent=2)
        os.replace(tmp,path)
    def send(v=0.,w=0.):
        if pub:
            msg=Twist(); msg.linear.x=float(v); msg.angular.z=float(w); pub.publish(msg)
    def check_scan(v):
        if st.scan is None or time.monotonic()-st.scan_t>.65 or not (-.3<=age(st.scan.header)<=.8):
            raise RuntimeError('Fresh /scan unavailable / timestamp stale')
        sc=st.scan
        tf=buf.lookup_transform('base_footprint',sc.header.frame_id.lstrip('/'),Time()).transform
        a=yaw(tf.rotation); c,s=math.cos(a),math.sin(a)
        vals=0
        # Radius 19cm + 5cm stop margin; forward swept corridor adds 10cm.
        minimum=.24
        for i,r in enumerate(sc.ranges):
            if math.isnan(r): continue
            if math.isinf(r):
                if r>0: vals+=1
                continue
            if not sc.range_min<=r<=sc.range_max: continue
            vals+=1
            th=sc.angle_min+i*sc.angle_increment
            px=r*math.cos(th); py=r*math.sin(th)
            x=tf.translation.x+c*px-s*py; y=tf.translation.y+s*px+c*py
            if math.hypot(x,y)<minimum or (v>0 and 0<x<minimum+.10 and abs(y)<minimum):
                raise RuntimeError('LiDAR obstacle inside stopping envelope; stopped, no automatic retry')
        if vals<len(sc.ranges)*.5 or abs(sc.angle_increment)*len(sc.ranges)<5.5:
            raise RuntimeError('Insufficient LiDAR coverage')
    def other_publishers():
        names=[e.node_name for e in node.get_publishers_info_by_topic('/cmd_vel')
               if e.node_name!=node.get_name()]
        if node.count_publishers('/cmd_vel')>(1 if pub is not None else 0) and not names: names=['unidentified publisher']
        return names
    try:
        spin(2.)
        path=Path(args.route)
        if args.mode=='status':
            print('odom:',capture_fresh(), 'scan:', 'receiving' if st.scan else 'missing')
            print('cmd_vel publishers:',other_publishers())
            print('cmd_vel subscribers:',[e.node_name for e in node.get_subscriptions_info_by_topic('/cmd_vel')])
            return
        if args.mode=='record':
            if path.exists(): raise RuntimeError('Route exists; choose a new filename')
            print('Robot must be stopped at physical HOME, facing your reference direction.')
            input('Press Enter at HOME: ')
            home=stationary()
            data={'version':1,'frame':'HOME_relative','home_recorded_odom':home,'waypoints':[{'name':'HOME','pose':[0.,0.,0.]}]}
            save(path,data)
            print('HOME saved. Manually drive using teleop, add a point at each corner and station.')
            while True:
                label=input('Stop robot; enter waypoint name (q=finish): ').strip()
                if label.lower()=='q': break
                if not label: continue
                p=relative(home,stationary())
                data['waypoints'].append({'name':label,'pose':p}); save(path,data)
                print(f'{label}: x={p[0]:.3f}, y={p[1]:.3f}, yaw={p[2]:.3f} rad')
            print('Saved:',path.resolve()); return
        data=json.loads(path.read_text())
        points=data['waypoints']
        if data.get('frame')!='HOME_relative' or len(points)<2 or points[0]['name']!='HOME':
            raise RuntimeError('Invalid or incomplete route')
        for item in points:
            pp=item['pose']
            if len(pp)!=3 or not all(math.isfinite(x) for x in pp): raise RuntimeError('Invalid waypoint')
        if any(math.hypot(b['pose'][0]-a['pose'][0],b['pose'][1]-a['pose'][1])>0.55 for a,b in zip(points,points[1:])):
            raise RuntimeError('Route contains segment >55cm. Teach intermediate points to avoid cutting corners.')
        if not args.execute:
            print('Preview only (no velocity):')
            for item in points: print(item)
            return
        if other_publishers(): raise RuntimeError('Stop Nav2 and teleop first: another /cmd_vel publisher is present')
        print('SUPERVISED MOTION: place robot at HOME facing same direction; arm folded; clear path; ready to stop.')
        if input('Type START to run one taught route: ').strip()!='START': return
        spin(1.)
        if other_publishers(): raise RuntimeError('Other /cmd_vel publisher present')
        origin=stationary(); check_scan(0.)
        pub=node.create_publisher(Twist,'/cmd_vel',QoSProfile(depth=1,reliability=ReliabilityPolicy.RELIABLE))
        # Discovery Server may hide subscribers before a compatible publisher exists.
        # Create the publisher without sending commands, then wait for matches.
        spin(3.)
        if pub.get_subscription_count()<2: # our own monitoring subscription + real robot
            raise RuntimeError('No compatible real /cmd_vel subscriber discovered')
        if other_publishers(): raise RuntimeError('Conflicting velocity publisher discovered')
        origin=stationary(); check_scan(0.)
        for item in points[1:]:
            gx,gy,ga=absolute(origin,item['pose']); deadline=time.monotonic()+35
            while rclpy.ok() and time.monotonic()<deadline:
                spin(.05)
                if other_publishers(): raise RuntimeError('Conflicting cmd_vel publisher; stopped')
                x,y,a=pose(); dx,dy=gx-x,gy-y; distance=math.hypot(dx,dy)
                if distance<=.025:
                    er=wrap(ga-a)
                    if abs(er)<.07:
                        send(); spin(.20); print('Reached',item['name']); break
                    v=0.; w=max(-.35,min(.35,1.3*er))
                else:
                    er=wrap(math.atan2(dy,dx)-a)
                    v=0. if abs(er)>.20 else min(.07, .7*distance)
                    w=max(-.35,min(.35,1.4*er))
                check_scan(v); send(v,w)
            else: raise RuntimeError('Waypoint timeout / stopped')
        print('Route completed. Re-anchor at physical HOME before another replay.')
    except (KeyboardInterrupt,RuntimeError,ValueError,FileNotFoundError) as exc:
        print('STOP:',exc,file=sys.stderr); sys.exit(1)
    finally:
        if pub is not None and rclpy.ok():
            for _ in range(5): send(); rclpy.spin_once(node,timeout_sec=.03)
        node.destroy_node()
        if rclpy.ok(): rclpy.shutdown()

if __name__=='__main__': main()
