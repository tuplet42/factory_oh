import copy,math,unittest
from pathlib import Path
from odom_nav import load,plan
from teach_repeat import relative,absolute
class Tests(unittest.TestCase):
    def setUp(self):self.c=load(Path(__file__).parent)
    def test_no_station_zero(self):
        self.assertEqual(set(self.c["stations"]),{"HOME","STATION_1","STATION_2"})
        with self.assertRaises(ValueError):plan(self.c,"HOME","STATION_0")
    def test_measured_and_unverified(self):
        self.c["routes"]["HOME->STATION_1"]["verified"]=False
        self.assertTrue(self.c["stations"]["STATION_1"]["measured"])
        self.assertFalse(self.c["stations"]["STATION_2"]["measured"])
        with self.assertRaises(RuntimeError):plan(self.c,"HOME","STATION_1")
    def test_mirror(self):
        p=self.c["stations"]["STATION_1"]["pose"];q=self.c["stations"]["STATION_2"]["pose"]
        self.assertEqual(q,[-p[0],p[1],p[2]])
    def test_confirmed_route(self):
        self.c["routes"]["HOME->STATION_1"]["verified"]=True
        path=plan(self.c,"HOME","STATION_1");self.assertEqual(len(path),3)
        for a,b in zip([[0,0,0]]+path,path):self.assertLessEqual(math.hypot(b[0]-a[0],b[1]-a[1]),.450001)
        self.assertAlmostEqual(path[-1][2],self.c["stations"]["STATION_1"]["pose"][2])
    def test_relative_roundtrip(self):
        h=self.c["recorded_home_odom"];p=self.c["stations"]["STATION_1"]["pose"]
        actual=relative(h,absolute(h,p))
        for a,b in zip(actual,p):self.assertAlmostEqual(a,b)
if __name__=="__main__":unittest.main()
