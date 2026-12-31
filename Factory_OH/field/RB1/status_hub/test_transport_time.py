import unittest
from unittest.mock import Mock,patch
from end_sorter import Sorter
class Tests(unittest.TestCase):
 def setup_sorter(self):
  s=Sorter.__new__(Sorter)
  s.io=Mock();s.eye=Mock();s.camera=Mock();s.duration=11.;s.travel=11.
  s.ready=Mock();s.wait=Mock()
  return s
 def test_11_seconds(self):
  s=self.setup_sorter();now=[0.]
  def advance(dt):now[0]+=dt
  with patch("end_sorter.Timer") as timer,patch("end_sorter.time.monotonic",side_effect=lambda:now[0]),patch("end_sorter.time.sleep",side_effect=advance):
   r=s.transport(Mock())
   timer.assert_called_once_with(11.,s.io.stop)
  self.assertAlmostEqual(now[0],11.)
  s.io.run.assert_called_once()
  s.io.stop.assert_called_once()
  self.assertEqual(r,dict(arrived=True,belt_stopped=True))
  s.wait.assert_called_once()
 def test_error_stops(self):
  s=self.setup_sorter();s.io.check.side_effect=RuntimeError("gpio")
  with patch("end_sorter.Timer"),self.assertRaises(RuntimeError):s.transport(Mock())
  s.io.stop.assert_called_once()
  s.wait.assert_not_called()
