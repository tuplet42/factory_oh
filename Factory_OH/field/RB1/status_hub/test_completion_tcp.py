"""Wire-level completion test. Ephemeral loopback server, no actuator imports."""
import asyncio,json,time
from contextlib import ExitStack
import field
from mission import Hub
from server import start
from client import Client

async def main():
    from pathlib import Path
    cfg=json.loads((Path(__file__).parent/"mission_site.json").read_text())
    field.configure(cfg)
    hub=Hub(cfg)

    async with await start("127.0.0.1",0,hub) as srv:
        port=srv.sockets[0].getsockname()[1]
        def send():
            with ExitStack() as stack:
                clients={name:stack.enter_context(Client("127.0.0.1",port)) for name in hub.devices}
                for name,c in clients.items():
                    c.report(name,"ready")
                c=clients["dobot"]
                hub.process.launch(dict(task_id="test-dobot-done",intent="deliver",color="blue",
                                        source="HOME",destination="STATION_1"),time.monotonic())
                step=hub.process.view()
                c.report("dobot","busy",step["job_id"])
                after=c.finish(step,success=True,fed=True,dobot_result=dict(
                    type="dobot_result",task_id=step["job_id"],status="completed",reason=None))
                def wait_ready(name, result, waiting, expected):
                    assert result["phase"] in (waiting, expected), result
                    clients[name].report(name,"done",step["job_id"])
                    deadline=time.monotonic()+2
                    while time.monotonic()<deadline:
                        state=clients[name].request(op="status")["fsm"]
                        if state["phase"]==expected:return state
                        assert state["phase"]==waiting,state
                        time.sleep(.01)
                    raise AssertionError(state)
                after=wait_ready("dobot",after,"WAIT_FEED_READY","TO_END")
                transitions=[after["phase"]]
                for device,result in [
                    ("conveyor",dict(timed_transfer_complete=True,belt_stopped=True))]:
                    step=hub.process.view()
                    assert step["device"]==device
                    clients[device].report(device,"busy",step["job_id"])
                    after=clients[device].finish(step,success=True,**result)
                    after=wait_ready(device,after,"WAIT_RB2_READY","DOCK")
                    transitions.append(after["phase"])
                assert transitions==["TO_END","DOCK"]
                assert after["device"]=="turtlebot3"
                return after,transitions
        after,transitions=await asyncio.to_thread(send)
        assert after["phase"]=="DOCK" and after["device"]=="turtlebot3",after
        rows=hub.table([])
        conveyor=next(r for r in rows if r["device"]=="conveyor")
        print(json.dumps(dict(test=True,transport="TCP",before="FEED",
              after=after["phase"],transitions=transitions,next_device=after["device"],
              conveyor_connection=conveyor["connection"],physical_motion=False),ensure_ascii=False))
asyncio.run(main())
