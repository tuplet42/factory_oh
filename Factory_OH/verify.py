"""Offline checks only. Use a temporary configuration and local mock devices."""
from pathlib import Path
import json, tempfile, shutil, subprocess, sys, secrets
root=Path(__file__).resolve().parent
for f in root.rglob('*.py'):
 if any(part.startswith('.') for part in f.relative_to(root).parts):continue
 compile(f.read_bytes(),str(f.relative_to(root)),'exec')
for f in root.rglob('*.json'):
 if any(part.startswith('.') for part in f.relative_to(root).parts):continue
 json.loads(f.read_text(encoding='utf-8-sig'))
print('Python syntax and JSON parse OK',flush=True)
failed=[]
with tempfile.TemporaryDirectory() as tmp:
 for role,tests in [('field/RB1','test_belt_worker test_dobot_belt_pipeline test_jetson_link test_stepper_belt test_transport_time'),('field/RB2','test_ik_adapter test_map_geometry test_odom_nav'),('simulation','test_dashboard test_drive_sim test_team_dispatch test_fsm')]:
  d=Path(tmp)/role/'status_hub'
  shutil.copytree(root/role/'status_hub',d)
  cfg=d/'mission_site.json'
  if cfg.exists():
   obj=json.loads(cfg.read_text());obj.update(key=secrets.token_hex(32),pi='127.0.0.1');cfg.write_text(json.dumps(obj))
  for cmd in [['-m','unittest','-v',*tests.split()]]+([['test_completion_tcp.py']] if role=='field/RB1' else []):
   print(role,*cmd,flush=True)
   if subprocess.run([sys.executable,'-B',*cmd],cwd=d,timeout=90).returncode:failed.append(role)
if failed:sys.exit(str(failed))
agent=root/'field/Jetson/vlm/agent'
for name in ['test_tools','test_approval_policy','test_authorization','test_dispatcher']:
 r=subprocess.run([sys.executable,'-B',name+'.py'],cwd=agent,capture_output=True,text=True,timeout=30)
 if r.returncode:sys.exit(r.stderr)
 print('Jetson agent offline check OK',name)
sys.path.insert(0,str(root/'field/RB2/status_hub/ik_runtime'))
from robot.kinematics import SO101Kinematics, ARM
import numpy as np
k=SO101Kinematics()
for x in [.15,.18,.21]:
 for z in [-.0575,-.0325,.01]:
  r=k.ik_topdown(x,0,z,yaw_deg=0)
  if not r.ok or np.linalg.norm(k.fk([r.q[j] for j in ARM])[0]-[x,0,z])>.0001:raise RuntimeError((x,z,r))
print('IK to FK numerical round trip OK, 9 points, tolerance 0.1 mm, no hardware')
assert (root/'simulation/digital_twin/Mobile/Delivery.rdk').stat().st_size>0
assert json.loads((root/'simulation/status_hub/maps/simulation.json').read_text())['simulation_only']
print('RoboDK station and simulation map present. RoboDK not launched.')
sys.path.insert(0,str(root/'field/RB1/status_hub'))
from mission import validate
for intent in ['deliver','retrieve']:
 p=json.loads((root/'examples'/(intent+'.json')).read_text())
 assert validate(p,p['task_id'])['intent']==intent
print('Both JSON examples accepted by RB1 mission.validate')
