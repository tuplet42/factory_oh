"""Camera-free RB1 timed conveyor worker, using the verified STEP/DIR pins."""
import json
import time
from pathlib import Path
from stepper_belt import Belt

class Driver:
    def __init__(self,root,belt_factory=Belt,clock=time.monotonic):
        cfg=json.loads((Path(root)/"belt.json").read_text())
        self.seconds=cfg["travel_duration_s"]
        if type(self.seconds) not in (int,float) or self.seconds!=11:
            raise ValueError("expected_11_second_transfer")
        self.belt=belt_factory(cfg["stepper"])
        self.clock=clock
        self.deadline=None
        self.job=None
    def ready(self):
        return self.deadline is None
    def begin(self,step):
        if self.deadline is not None or step["phase"]!="TO_END":
            raise RuntimeError("unexpected_transfer")
        self.job=step["job_id"]
        self.belt.run()
        self.deadline=self.clock()+self.seconds
        from threading import Timer
        self.watchdog=Timer(self.seconds,self.belt.stop)
        self.watchdog.daemon=True
        self.watchdog.start()
    def poll(self):
        if self.deadline is None:
            raise RuntimeError("not_running")
        self.belt.check()
        if self.clock()<self.deadline:
            return None
        self.belt.stop()
        self.watchdog.cancel()
        self.watchdog.join()
        self.deadline=None
        return dict(timed_transfer_complete=True,belt_stopped=True,duration_s=self.seconds)
    def stop(self):
        try:
            self.belt.stop()
            if hasattr(self,"watchdog"):
                self.watchdog.cancel()
                self.watchdog.join()
        finally:
            self.belt.close()
