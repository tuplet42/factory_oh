"""Read-only pose recorder. Does not initialize localization or send goals."""
import json,math,time
from pathlib import Path
import rclpy
from geometry_msgs.msg import PoseWithCovarianceStamped
ROOT=Path(__file__).resolve().parent
rclpy.init();node=rclpy.create_node('factory_pose_recorder')
last=0.
def receive(msg,source):
    global last
    p=msg.pose.pose;q=p.orientation
    data={'received_unix':time.time(),'stamp_sec':msg.header.stamp.sec,'stamp_nanosec':msg.header.stamp.nanosec,
          'topic':source,'frame_id':msg.header.frame_id,'x':p.position.x,'y':p.position.y,
          'yaw':math.atan2(2*(q.w*q.z+q.x*q.y),1-2*(q.y*q.y+q.z*q.z)),
          'covariance':list(msg.pose.covariance)}
    if source=='initialpose':
        with (ROOT/'pose_events.jsonl').open('a') as f:f.write(json.dumps(data)+'\n')
        (ROOT/'last_initialpose.json').write_text(json.dumps(data,indent=2)+'\n')
        print(json.dumps(data),flush=True)
    elif time.monotonic()-last>=1:
        (ROOT/'last_amcl_pose.json').write_text(json.dumps(data,indent=2)+'\n');last=time.monotonic()
subs=[node.create_subscription(PoseWithCovarianceStamped,'initialpose',lambda m:receive(m,'initialpose'),10),
      node.create_subscription(PoseWithCovarianceStamped,'amcl_pose',lambda m:receive(m,'amcl_pose'),10)]
try:rclpy.spin(node)
except KeyboardInterrupt:pass
finally:node.destroy_node();rclpy.shutdown()
