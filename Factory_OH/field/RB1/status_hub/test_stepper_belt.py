import unittest,time,threading
from stepper_belt import Belt,validate

CFG=dict(chip_label="pinctrl-rp1",dir_pin=17,step_pin=27,enable_pin=22,
         direction=0,half_period_s=.002,direction_setup_s=.002)
class IO:
 def __init__(self):self.values={};self.edges=[];self.closed=False;self.fail=False
 def set(self,p,v):
  if self.fail and p==27 and v:raise OSError("gpio fault")
  self.values[p]=v;self.edges.append((p,v,threading.current_thread().name))
 def close(self):self.closed=True

class Tests(unittest.TestCase):
 def setUp(self):
  self.io=IO();self.b=Belt(CFG,self.io);self.addCleanup(self.b.close)
 def test_starts_disabled(self):
  self.assertEqual(self.io.values,{27:0,22:1})
  self.assertFalse(any(p==22 and v==0 for p,v,_ in self.io.edges))
 def test_single_worker_stop_restart(self):
  self.b.run();thread=self.b.thread
  self.b.run();self.assertIs(self.b.thread,thread)
  time.sleep(.02);self.b.stop()
  self.assertFalse(thread.is_alive())
  self.assertTrue(any(p==27 and v==1 for p,v,_ in self.io.edges))
  self.assertEqual(self.io.values[22],1)
  self.assertEqual(self.io.values[27],0)
  n=len(self.io.edges);time.sleep(.01)
  self.assertEqual(n,len(self.io.edges))
  self.b.run();self.assertIsNot(self.b.thread,thread);self.b.stop()
 def test_direction_before_enable(self):
  self.b.run();self.b.stop()
  seq=[(p,v) for p,v,_ in self.io.edges]
  self.assertLess(seq.index((17,0)),seq.index((22,0)))
 def test_fault_disables(self):
  self.io.fail=True;self.b.run();time.sleep(.02)
  with self.assertRaises(RuntimeError):self.b.check()
  self.assertEqual(self.io.values[22],1)
 def test_invalid(self):
  for patch in [dict(step_pin=17),dict(direction=True),dict(half_period_s=0),dict(half_period_s=float("nan"))]:
   with self.assertRaises(ValueError):validate(dict(CFG,**patch))
 def test_close(self):
  self.b.close();self.b.close()
  self.assertTrue(self.io.closed)
  with self.assertRaises(RuntimeError):self.b.run()
