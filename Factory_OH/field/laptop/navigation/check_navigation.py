"""Read-only SLAM/Nav2 health check; sends no navigation goals."""
import json,time
import rclpy
from rclpy.qos import qos_profile_sensor_data,QoSProfile,DurabilityPolicy
from sensor_msgs.msg import LaserScan
from nav_msgs.msg import Odometry,OccupancyGrid
from tf2_ros import Buffer,TransformListener
from lifecycle_msgs.srv import GetState
from nav2_msgs.action import NavigateToPose
from rclpy.action import ActionClient

rclpy.init();node=rclpy.create_node('factory_laptop_navigation_check')
counts={'scan':0,'odom':0,'map':0};details={}
def receive(key,msg):
    counts[key]+=1
    details[key+'_age_s']=round((node.get_clock().now().nanoseconds-msg.header.stamp.sec*10**9-msg.header.stamp.nanosec)/1e9,3)
    if key=='map':
        details['map_size']=[msg.info.width,msg.info.height]
        details['resolution']=msg.info.resolution
subs=[node.create_subscription(LaserScan,'scan',lambda m:receive('scan',m),qos_profile_sensor_data),
      node.create_subscription(Odometry,'odom',lambda m:receive('odom',m),qos_profile_sensor_data),
      node.create_subscription(OccupancyGrid,'map',lambda m:receive('map',m),QoSProfile(depth=1,durability=DurabilityPolicy.TRANSIENT_LOCAL))]
buffer=Buffer();listener=TransformListener(buffer,node)
clients={name:node.create_client(GetState,'/'+name+'/get_state') for name in ('map_server','amcl','controller_server','planner_server','bt_navigator','behavior_server','velocity_smoother')}
futures={}
end=time.monotonic()+12
while time.monotonic()<end:
    rclpy.spin_once(node,timeout_sec=.1)
    for name,client in clients.items():
        if name not in futures and client.service_is_ready():futures[name]=client.call_async(GetState.Request())
try:
    tf=buffer.lookup_transform('map','base_footprint',rclpy.time.Time())
    details['map_to_base']=[tf.transform.translation.x,tf.transform.translation.y]
except Exception as e:details['tf_error']=str(e)
states={name:(futures[name].result().current_state.label if name in futures and futures[name].done() else 'unavailable') for name in clients}
action=ActionClient(node,NavigateToPose,'navigate_to_pose')
result={'counts':counts,**details,'lifecycle':states,'navigate_to_pose_available':action.wait_for_server(timeout_sec=1.)}
print(json.dumps(result,ensure_ascii=False,indent=2))
node.destroy_node();rclpy.shutdown()
