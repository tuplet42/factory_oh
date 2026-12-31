import tempfile,unittest
from pathlib import Path
from unittest.mock import Mock
from ik_adapter import Driver

class Tests(unittest.TestCase):
 def run_case(self,phase,result):
  tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
  root=Path(tmp.name);(root/"ik_runtime").mkdir()
  nav=Mock();nav.stationary.return_value=True;nav.aligned.return_value=True;nav.arm_interlock.return_value=True;nav.arm_status.return_value="ok"
  fn=Mock(return_value=result)
  d=Driver(root,factory=Mock(),nav=nav,handle=fn)
  self.addCleanup(d.stop)
  d.begin(dict(phase=phase,job_id="test",context=dict(source="STATION_0",destination="STATION_1",color="blue")))
  d.future.result(timeout=2)
  return d,fn
 def test_pick(self):
  d,fn=self.run_case("PICK",dict(ok=True,holding=True))
  self.assertEqual(d.poll(),dict(holding=True,verified=True))
  self.assertEqual(fn.call_args.args[0],dict(job_id="test",op="pick",color="blue"))
 def test_place(self):
  d,_=self.run_case("PLACE",dict(ok=True,released=True,pose="park",torque=False))
  self.assertEqual(d.poll(),dict(released=True,arm_home=True))
 def test_failure(self):
  for r in [dict(ok=False),dict(ok=True,holding=True,replayed=True),dict(ok=True,holding=False)]:
   d,_=self.run_case("PICK",r)
   with self.assertRaises(RuntimeError):d.poll()
 def test_base_moves(self):
  d,_=self.run_case("PICK",dict(ok=True,holding=True))
  d.nav.arm_status.return_value="base_moved"
  with self.assertRaises(RuntimeError):d.poll()

 def test_mission_results(self):
  from mission import Mission
  m=Mission()
  m.launch(dict(task_id="retrieve-test",intent="retrieve",color="blue",source="STATION_1",destination="HOME"),0)
  seen=[]
  while m.active:
   phase=m.phase;seen.append(phase)
   if phase in ("DOCK","DELIVER","RETURN"):
    r=dict(arrived=True,aligned=True,stationary=True,station="STATION_1" if phase=="DOCK" else "HOME")
   elif phase=="PICK":r=dict(holding=True,verified=True)
   else:r=dict(released=True,arm_home=True)
   m.complete(dict(job_id=m.job_id,step_id=m.step_id,device=m.device,result=dict(r,success=True)),1)
  self.assertEqual(seen,["DOCK","PICK","DELIVER","PLACE","RETURN"])
  self.assertEqual(m.phase,"COMPLETE")
