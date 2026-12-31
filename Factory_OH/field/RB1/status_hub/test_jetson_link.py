import unittest
from mission import Mission,validate
from jetson_link import Feeder
class Tests(unittest.TestCase):
 def feed(self,result):
  f=Feeder(lambda _:result)
  self.addCleanup(f.stop)
  f.begin(dict(phase="FEED",job_id="test",context=dict(color="blue",dobot_request=dict(type="dobot_request",task_id="test",color="blue"))))
  f.future.result(timeout=1)
  return f.poll()
 def test_completed_advances_belt(self):
  m=Mission()
  m.launch(dict(task_id="test",intent="deliver",color="blue",source="HOME",destination="STATION_1"),0)
  self.assertEqual(m.phase,"FEED")
  r=self.feed(dict(type="dobot_result",task_id="test",status="completed",reason=None))
  m.complete(dict(job_id=m.job_id,step_id=m.step_id,device=m.device,result=dict(r,success=True)),1)
  self.assertEqual(m.phase,"TO_END")
  self.assertEqual(m.device,"conveyor")
  m.complete(dict(job_id=m.job_id,step_id=m.step_id,device=m.device,result=dict(success=True,timed_transfer_complete=True,belt_stopped=True)),2)
  self.assertEqual(m.phase,"DOCK")
 def test_bad_results(self):
  for status in ["failed","mock","prepared"]:
   with self.assertRaises(RuntimeError):
    self.feed(dict(type="dobot_result",task_id="test",status=status,reason=None))
  with self.assertRaises(RuntimeError):
   self.feed(dict(type="dobot_result",task_id="wrong",status="completed",reason=None))

 def test_delivery_docks_at_home(self):
  plan=dict(type="plan_response",task_id="route",status="ready",intent="deliver",requires_approval=True,
            steps=[dict(step=1,tool="pick_object",arguments=dict(color="blue")),
                   dict(step=2,tool="navigate",arguments=dict(destination="P1")),
                   dict(step=3,tool="place_object",arguments={})])
  route=validate(plan,"route")
  self.assertEqual(route["source"],"HOME")
  self.assertEqual(route["destination"],"STATION_1")

 def test_ambiguous_then_fresh_task(self):
  m=Mission()
  plan=dict(task_id="test",intent="deliver",color="blue",source="HOME",destination="STATION_1")
  m.launch(plan,0)
  result=self.feed(dict(type="dobot_result",task_id="test",color="blue",status="failed",reason="ambiguous"))
  m.complete(dict(job_id=m.job_id,step_id=m.step_id,device=m.device,result=dict(result,success=True)),1)
  self.assertEqual((m.phase,m.device,m.reason),("IDLE",None,"FEED/ambiguous"))
  m.launch(dict(plan,task_id="fresh"),2)
  self.assertEqual((m.phase,m.reason),("FEED",None))
 def test_jetson_color(self):
  r=dict(type="dobot_result",task_id="test",color="blue",status="completed",reason=None)
  self.assertTrue(self.feed(r)["fed"])
  with self.assertRaises(RuntimeError):self.feed(dict(r,color="yellow"))
 def test_motion_only_needs_operator(self):
  from mission import Hub
  import time
  h=Hub(dict(key='test',profile='field'))
  m=h.process
  m.launch(dict(task_id='test',intent='deliver',source='HOME',destination='STATION_1',color='blue'),time.monotonic())
  r=self.feed(dict(type='dobot_result',task_id='test',status='motion_completed',reason=None,color='blue',pixel={},robot_xy={},physical_completion_verified=False))
  m.complete(dict(job_id=m.job_id,step_id=m.step_id,device=m.device,result=dict(r,success=True)),time.monotonic())
  self.assertEqual(m.phase,'VERIFY_FEED')
  h.table=lambda _: [dict(device=d,job_id='test',state='done' if d=='dobot' else 'ready',connection='online',age_ms=10) for d in h.devices]
  msg=dict(op='verify_feed',task_id='test',step_id=m.step_id,field_key='test',profile='field',confirmed=True)
  h.dispatch(object(),msg)
  self.assertEqual(m.phase,'TO_END')
  with self.assertRaises(ValueError):h.dispatch(object(),msg)
