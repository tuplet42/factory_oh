"""Exercise real TCP worker dispatch using a fake Jetson result and fake GPIO."""
import asyncio
import json
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock

import field
from belt_worker import Driver
from client import Client
from jetson_link import Feeder
from mission import Hub
from server import start


class PipelineTests(unittest.IsolatedAsyncioTestCase):
    async def test_completed_dispatches_once_then_waits_for_belt_stop(self):
        root=Path(__file__).parent
        cfg=json.loads((root/'mission_site.json').read_text())
        cfg['pi']='127.0.0.1'
        field.configure(cfg)
        hub=Hub(cfg)
        server=await start('127.0.0.1',0,hub)
        cfg['port']=server.sockets[0].getsockname()[1]
        gate=threading.Event();stop=threading.Event();io=Mock();clock=[0]
        def rpc(req):
            if not gate.wait(3):raise RuntimeError('test gate timed out')
            return dict(type='dobot_result',task_id=req['task_id'],status='completed',reason=None)
        feeder=Feeder(rpc)
        belt=Driver(root,belt_factory=lambda _:io,clock=lambda:clock[0])
        workers=[];clients=[]
        async def until(condition):
            end=time.monotonic()+3
            while not condition():
                if time.monotonic()>end:raise AssertionError(hub.process.view())
                await asyncio.sleep(.01)
        async with server:
            try:
                def other_devices():
                    for name in ('so101','turtlebot3'):
                        c=Client(cfg['pi'],cfg['port']);clients.append(c);c.report(name,'ready')
                await asyncio.to_thread(other_devices)
                workers=[asyncio.create_task(asyncio.to_thread(field.device,cfg,'dobot',feeder,stop)),
                         asyncio.create_task(asyncio.to_thread(field.device,cfg,'conveyor',belt,stop))]
                await until(hub.ready)
                hub.process.launch(dict(task_id='pipeline-test',intent='deliver',color='blue',
                                        source='HOME',destination='STATION_1'),time.monotonic())
                await until(lambda:feeder.future is not None)
                before=hub.process.view()
                io.run.assert_not_called()
                gate.set()
                await until(lambda:hub.process.phase=='TO_END' and belt.deadline is not None)
                io.run.assert_called_once()
                # A duplicate/stale FEED result must not advance or restart the belt.
                with self.assertRaisesRegex(ValueError,'unexpected_completion'):
                    hub.process.complete(dict(job_id=before['job_id'],step_id=before['step_id'],device='dobot',
                        result=dict(success=True,fed=True,dobot_result=dict(type='dobot_result',
                        task_id='pipeline-test',status='completed',reason=None))),time.monotonic())
                self.assertEqual(hub.process.phase,'TO_END')
                clock[0]=10.99
                await asyncio.sleep(.10)
                self.assertEqual(hub.process.phase,'TO_END')
                clock[0]=11
                await until(lambda:hub.process.phase=='DOCK')
                self.assertEqual(hub.process.device,'turtlebot3')
                io.run.assert_called_once();io.stop.assert_called()
            finally:
                gate.set();stop.set()
                if workers:await asyncio.gather(*workers)
                for c in clients:c.__exit__(None,None,None)
                server.close();await server.wait_closed()


if __name__=='__main__':unittest.main()
