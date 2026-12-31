"""DIR/STEP/active-low ENABLE belt. GPIO offsets, gpiod 2.x."""
import math
import threading
import time

def validate(cfg):
    pins=[cfg.get(k) for k in ("dir_pin","step_pin","enable_pin")]
    if any(type(p)!=int or not 0<=p<54 for p in pins) or len(set(pins))!=3:
        raise ValueError("invalid_stepper_pins")
    if type(cfg.get("direction"))!=int or cfg["direction"] not in (0,1):
        raise ValueError("invalid_direction")
    for k in ("half_period_s","direction_setup_s"):
        t=cfg.get(k)
        if type(t) not in (int,float) or not math.isfinite(t) or not .00005<=t<=.1:
            raise ValueError("invalid_"+k)
    if not isinstance(cfg.get("chip_label"),str):
        raise ValueError("missing_chip_label")
    return cfg

class GPIO:
    def __init__(self,cfg):
        import gpiod
        from gpiod.line import Direction,Value
        from pathlib import Path
        self.Value=Value
        chips=[]
        for p in Path("/dev").glob("gpiochip*"):
            try:
                with gpiod.Chip(str(p)) as chip:
                    if chip.get_info().label==cfg["chip_label"]:
                        chips.append(str(p.resolve()))
            except OSError:
                continue
        chips=set(chips)
        if len(chips)!=1:
            raise RuntimeError("ambiguous_or_missing_gpio_chip")
        self.dir,self.step,self.enable=(cfg[k] for k in ("dir_pin","step_pin","enable_pin"))
        self.req=gpiod.request_lines(chips.pop(),consumer="factory-stepper-belt",
          config={
           self.dir:gpiod.LineSettings(direction=Direction.OUTPUT,output_value=Value.ACTIVE if cfg["direction"] else Value.INACTIVE),
           self.step:gpiod.LineSettings(direction=Direction.OUTPUT,output_value=Value.INACTIVE),
           self.enable:gpiod.LineSettings(direction=Direction.OUTPUT,output_value=Value.ACTIVE)})
    def set(self,pin,value):
        self.req.set_value(pin,self.Value.ACTIVE if value else self.Value.INACTIVE)
    def close(self):
        self.req.release()

class Belt:
    def __init__(self,cfg,backend=None):
        self.cfg=validate(dict(cfg))
        self.io=backend if backend is not None else GPIO(self.cfg)
        self.dir,self.step,self.enable=(self.cfg[k] for k in ("dir_pin","step_pin","enable_pin"))
        self.lock=threading.Lock()
        self.halt=threading.Event()
        self.thread=None
        self.error=None
        self.closed=False
        self.stop()
    def _pulse(self):
        try:
            while not self.halt.is_set():
                self.io.set(self.step,1)
                if self.halt.wait(self.cfg["half_period_s"]):break
                self.io.set(self.step,0)
                self.halt.wait(self.cfg["half_period_s"])
        except Exception as exc:
            self.error=exc
            self.halt.set()
        finally:
            try:self.io.set(self.step,0)
            finally:self.io.set(self.enable,1)
    def run(self):
        with self.lock:
            if self.closed:raise RuntimeError("belt_closed")
            if self.error:raise RuntimeError("pulse_failed") from self.error
            if self.thread is not None and self.thread.is_alive():return
            self.halt.clear()
            self.io.set(self.step,0)
            self.io.set(self.dir,self.cfg["direction"])
            time.sleep(self.cfg["direction_setup_s"])
            self.io.set(self.enable,0)
            self.thread=threading.Thread(target=self._pulse,name="belt-step",daemon=True)
            self.thread.start()
    def check(self):
        if self.error:raise RuntimeError("pulse_failed") from self.error
    def stop(self):
        with self.lock:
            if self.closed:return
            self.halt.set()
            if self.thread is not None:
                self.thread.join(1)
                if self.thread.is_alive():
                    self.io.set(self.enable,1)
                    raise RuntimeError("pulse_stop_timeout")
                self.thread=None
            self.io.set(self.step,0)
            self.io.set(self.enable,1)
    def close(self):
        self.stop()
        with self.lock:
            if not self.closed:
                self.io.close()
                self.closed=True

if __name__=="__main__":
    import argparse,json
    from pathlib import Path
    ap=argparse.ArgumentParser()
    ap.add_argument("--seconds",type=float,default=11)
    ap.add_argument("--enable-motion",action="store_true")
    args=ap.parse_args()
    cfg=json.loads((Path(__file__).parent/"belt.json").read_text())["stepper"]
    validate(cfg)
    if not args.enable_motion:
        print("Configuration valid; GPIO untouched")
    elif not math.isfinite(args.seconds) or not 0<args.seconds<=11:
        ap.error("seconds must be in (0,11]")
    else:
        belt=Belt(cfg)
        try:
            belt.run()
            end=time.monotonic()+args.seconds
            while time.monotonic()<end:
                belt.check()
                time.sleep(.01)
        finally:
            belt.close()
