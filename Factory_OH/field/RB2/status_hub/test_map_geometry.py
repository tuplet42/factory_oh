"""Offline checks only: no ROS initialization, GPIO or motor connections."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from mission_nav import load, map_matches, ROOT


class GeometryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        shutil.copytree(ROOT/'maps',self.root/'maps')
        self.path=self.root/'maps/stations.json'
        self.data=json.loads(self.path.read_text())

    def write(self):
        self.path.write_text(json.dumps(self.data))

    def test_unmeasured_blocks_live_use(self):
        with self.assertRaisesRegex(ValueError,'measured'):
            load(self.path)

    def test_shared_center_opposite_directions(self):
        self.data['measured']=True
        self.write()
        p=load(self.path)
        self.assertEqual(p['STATION_0'][:2],p['STATION_2'][:2])
        self.assertNotEqual(p['STATION_0'][2],p['STATION_2'][2])

    def test_duplicate_pose_rejected(self):
        self.data['measured']=True
        self.data['stations']['STATION_0']=self.data['stations']['STATION_2'][:]
        self.write()
        with self.assertRaisesRegex(ValueError,'duplicate'):
            load(self.path)

    def test_wall_clearance(self):
        self.data['measured']=True
        self.data['stations']['HOME'][0]=.70
        self.write()
        with self.assertRaisesRegex(ValueError,'workspace'):
            load(self.path)

    def test_obstacle_clearance(self):
        self.data['measured']=True
        self.data['stations']['STATION_0'][1]=-.40
        self.write()
        with self.assertRaisesRegex(ValueError,'clearance'):
            load(self.path)

    def test_nav2_merge_uses_new_radius_and_home(self):
        from prepare_nav import merge
        base={name:{name:{"ros__parameters":{"robot_radius":.25,"plugins":[]}}}
              for name in ("global_costmap","local_costmap")}
        base["planner_server"]={"ros__parameters":{}}
        base["controller_server"]={"ros__parameters":{
            "FollowPath":{"plugin":"dwb_core::DWBLocalPlanner"},
            "general_goal_checker":{}}}
        result=merge(base,"humble")
        for name in ("global_costmap","local_costmap"):
            params=result[name][name]["ros__parameters"]
            geometry=json.loads((self.root/'maps/geometry.json').read_text())
            self.assertEqual(geometry["robot_radius"],.18)
            self.assertEqual(params["robot_radius"],.19)
            self.assertGreaterEqual(params["robot_radius"],geometry["robot_radius"])
            self.assertEqual(params["footprint_padding"],0.0)
        self.assertEqual(result["amcl"]["ros__parameters"],{
            "set_initial_pose":True,"initial_pose":{"x":0.,"y":0.,"z":0.,"yaw":0.}})

    def message(self):
        g=json.loads((self.root/'maps/geometry.json').read_text())
        w,h=g['width'],g['height']
        p=(self.root/'maps/map.pgm').read_bytes().split(b'\n',3)[3]
        return NS(header=NS(frame_id='map'),info=NS(width=w,height=h,resolution=g['resolution'],
            origin=NS(position=NS(x=g['origin'][0],y=g['origin'][1],z=0),
                      orientation=NS(x=0,y=0,z=0,w=1))),
            data=[100 if p[(h-1-j)*w+i]==0 else 0 for j in range(h) for i in range(w)])

    def test_map_exact_match_and_stale_grid(self):
        msg=self.message()
        self.assertTrue(map_matches(self.root,msg))
        msg.info.width=254
        self.assertFalse(map_matches(self.root,msg))

    def test_map_pixel_and_origin_mismatch(self):
        msg=self.message()
        msg.data[0]=0 if msg.data[0] else 100
        self.assertFalse(map_matches(self.root,msg))
        msg=self.message()
        msg.info.origin.position.x+=.01
        self.assertFalse(map_matches(self.root,msg))

    def test_confirmed_dimensions(self):
        g=json.loads((self.root/'maps/geometry.json').read_text())
        magic,size,maximum,pixels=(self.root/'maps/map.pgm').read_bytes().split(b'\n',3)
        self.assertEqual(size,b'184 164')
        self.assertAlmostEqual(g['room_bounds'][2]-g['room_bounds'][0],1.8)
        self.assertAlmostEqual(g['room_bounds'][3]-g['room_bounds'][1],1.6)
        self.assertEqual(pixels[(163-(2+10))*184+2+10],0)
        self.assertEqual(pixels[(163-(2+75))*184+2+90],254)


if __name__=='__main__':
    unittest.main()
