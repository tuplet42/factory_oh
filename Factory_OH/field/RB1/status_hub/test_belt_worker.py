import unittest
from unittest.mock import Mock,patch
from pathlib import Path
from belt_worker import Driver
from mission import Mission
class Tests(unittest.TestCase):
 def test_duration_and_result(self):
  now=[0];io=Mock()
  d=Driver(Path(__file__).parent,belt_factory=lambda _:io,clock=lambda:now[0])
  self.addCleanup(d.stop)
  d.begin(dict(phase="TO_END",job_id="test"))
  self.assertIsNone(d.poll())
  now[0]=11
  r=d.poll()
  self.assertEqual(r,dict(timed_transfer_complete=True,belt_stopped=True,duration_s=11))
  io.stop.assert_called()
  self.assertNotIn("arrived",r)
 def test_no_camera_pipeline(self):
  m=Mission();m.launch(dict(task_id="t",intent="deliver",color="blue",source="HOME",destination="STATION_1"),0)
  self.assertEqual([a for a,_ in m.steps],["FEED","TO_END","DOCK","PICK","DELIVER","PLACE"])
 def test_one_way_delivery(self):
  from mission import Hub
  import time
  h=Hub(dict(key='test',profile='field'))
  h.table=lambda _: [dict(device=d,state='ready',age_ms=10,connection='online') for d in h.devices]
  h.routes={'HOME->STATION_1'}
  h.plan=dict(intent='retrieve',source='STATION_1')
  self.assertEqual(h.blockers(),['경로 미확인 STATION_1->HOME'])
  h.plan=dict(task_id='job',intent='deliver',source='HOME',destination='STATION_1',color='blue')
  self.assertEqual(h.blockers(),[])
  m=h.process
  m.launch(h.plan,time.monotonic())
  for phase,result in [
   ('FEED',dict(fed=True,dobot_result=dict(type='dobot_result',task_id='job',status='completed',reason=None))),
   ('TO_END',dict(timed_transfer_complete=True,belt_stopped=True)),
   ('DOCK',dict(arrived=True,aligned=True,stationary=True,station='HOME')),
   ('PICK',dict(holding=True,verified=True)),
   ('DELIVER',dict(arrived=True,aligned=True,stationary=True,station='STATION_1')),
   ('PLACE',dict(released=True,arm_home=True))]:
   self.assertEqual(m.phase,phase)
   m.complete(dict(job_id='job',step_id=m.step_id,device=m.device,result=dict(success=True,**result)),time.monotonic())
   if phase=='FEED':
    self.assertEqual(m.phase,'WAIT_FEED_READY')
    h.table=lambda _: [dict(device=d,state='done' if d=='dobot' else 'ready',job_id='job' if d=='dobot' else None,age_ms=10,connection='online') for d in h.devices]
    h.tick()
   elif phase=='TO_END':
    self.assertEqual(m.phase,'WAIT_RB2_READY')
    h.table=lambda _: [dict(device=d,state='done' if d in ('dobot','conveyor') else 'ready',job_id='job' if d in ('dobot','conveyor') else None,age_ms=10,connection='online') for d in h.devices]
    h.tick()
  self.assertEqual(m.phase,'COMPLETE')
  h.table=lambda _: [dict(device=d,state='done',job_id='job',connection='online',age_ms=10) for d in h.devices]
  self.assertFalse(h.dispatch(object(),dict(op='ack',task_id='job',field_key='test',profile='field'))['wait'])
  self.assertEqual(h.process.phase,'IDLE')
  self.assertTrue(h.blockers())
