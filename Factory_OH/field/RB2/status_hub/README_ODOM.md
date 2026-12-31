# Map-free RB2 navigation
HOME is the pickup/return point. STATION_0 is retired. STATION_1 uses the recorded full-precision coordinates; STATION_2 is a mirror candidate. The existing RB1 console, job phases and IK safety checks are kept. Only the navigation backend has changed.
Deploy RB2's changed Python files and stations_odom.json to the existing status_hub; deploy updated RB1 mission.py to its status_hub. Keep backups. Stop old Nav2/teleop. Start the robot bringup with the same local ROS settings that were used for teaching.
From RB2 status_hub (same ROS env as bringup):
1. At physical HOME, facing the taught direction, stationary: python3 odom_nav.py anchor
2. Physically inspect HOME to STATION_1 and the reverse corridor, including rotation/arm clearance. If clear, run python3 odom_nav.py confirm-route HOME STATION_1 and python3 odom_nav.py confirm-route STATION_1 HOME, each with CLEAR.
3. STATION_2 is only a calculation. Verify actual coordinates and direction, then python3 odom_nav.py confirm-station STATION_2; separately check and confirm both routes. Do not confirm if the candidate differs from the measured location.
4. python3 odom_nav.py status shows registered stations/routes. Unverified routes are blocked. If a corridor turns, edit 'via' with physically taught HOME-relative xyz/yaw waypoints instead of approving a straight line.
5. Start factory.py nav --enable-motion and existing arm role only when the HOME anchor is set, old Nav2/teleop stopped, emergency stop available, arm folded and space clear. Existing RB1 approval remains necessary. Re-anchor after every base bringup restart. ROS_LOCALHOST_ONLY=1 for ROS does not prevent independent RB1 TCP communication.
No hardware run was performed. Software tests are not physical certification. Supervise at low speed.
