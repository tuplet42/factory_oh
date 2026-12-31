"""RB1 field hub and interactive console. Uses existing field-2 device sessions."""
import asyncio
import json
import time
import uuid
from pathlib import Path

import field
from fsm import Process, BASIC, COLORS
from server import start

ROOT = Path(__file__).resolve().parent
STATIONS = {"P1":"STATION_1", "P2":"STATION_2"}


def validate(plan, task):
    if not isinstance(plan, dict) or plan.get("type") != "plan_response" or plan.get("task_id") != task:
        raise ValueError("wrong_plan_id")
    if plan.get("status") != "ready":
        raise ValueError(str(plan.get("reason","rejected")))
    intent = plan.get("intent")
    if intent == "query" and plan.get("requires_approval") is False and plan.get("steps")==[]:
        return {"answer":plan.get("answer")}
    if intent not in ("deliver","retrieve") or plan.get("requires_approval") is not True:
        raise ValueError("unsupported_plan")
    delivery = intent == "deliver"
    steps = plan.get("steps")
    if not isinstance(steps,list) or len(steps)!=(3 if delivery else 4):
        raise ValueError("step_count")
    try:
        color = steps[0 if delivery else 1]["arguments"]["color"]
        dest = steps[1 if delivery else 0]["arguments"]["destination"]
        if color not in COLORS or not isinstance(dest,str) or dest not in STATIONS:
            raise ValueError("지원 위치 P1/P2, 색상 red/blue/green/yellow")
        route = [("pick_object",dict(color=color)),("navigate",dict(destination=dest if delivery else "HOME")),("place_object",{})]
        if not delivery:
            if (plan.get("source"),plan.get("destination"),plan.get("verification"))!=(dest,"HOME","deferred_to_rb2"):
                raise ValueError("retrieve_plan_mismatch")
            route.insert(0,("navigate",dict(destination=dest)))
        elif plan.get("destination",dest)!=dest or plan.get("source","HOME")!="HOME":
            raise ValueError("deliver_plan_mismatch")
        if set(plan)-set("type task_id status intent requires_approval steps source destination verification".split()):
            raise ValueError("unexpected_plan_fields")
        for i,(tool,args) in enumerate(route,1):
            if steps[i-1]!=dict(step=i,tool=tool,arguments=args) or type(steps[i-1]["step"]) is not int:
                raise ValueError("invalid_step")
    except (KeyError,TypeError) as exc:
        raise ValueError("invalid_plan") from exc
    return dict(intent=intent,color=color,source="STATION_0" if delivery else STATIONS[dest],
                destination=STATIONS[dest] if delivery else "HOME",task_id=task)


class Mission(Process):
    def __init__(self):
        super().__init__(timeout=120,require_station=True)

    def launch(self, plan, now):
        self.job_id = plan["task_id"]
        self.context = dict(plan,mode="select",requested_color=plan["color"],rejected=0,
                            max_blocks=1,belt_speed="slow",factory_mission=True)
        self.steps = BASIC[4:]
        if plan["intent"]=="deliver":
            self.steps = (("FEED","dobot"),("TO_END","conveyor"),("CLASSIFY","jetson"),("KEEP","conveyor")) + self.steps
            self.context["dobot_request"]=dict(type="dobot_request",task_id=self.job_id,color=plan["color"])
        self.index = -1
        self.advance(now)

    def complete(self,msg,now):
        if not self.active or (msg.get("job_id"),msg.get("step_id"),msg.get("device"))!=(self.job_id,self.step_id,self.device):
            raise ValueError("unexpected_completion")
        r=msg.get("result")
        if now>=self.deadline or not isinstance(r,dict) or r.get("success") is not True:
            return self.fault("timeout_or_action_failed")
        phase=self.phase
        expected={"DOCK":self.context["source"],"DELIVER":self.context["destination"],"RETURN":"HOME"}
        if phase in expected:
            if r.get("station")!=expected[phase] or any(r.get(k) is not True for k in ("stationary","aligned","arrived")):
                return self.fault("position_unconfirmed")
        elif phase=="FEED":
            if r.get("dobot_result")!=dict(type="dobot_result",task_id=self.job_id,status="completed",reason=None) or r.get("fed") is not True:
                return self.fault("feed_unconfirmed")
        elif phase=="CLASSIFY":
            if r.get("confirmed") is not True or r.get("color")!=self.context["color"]:
                return self.fault("color_mismatch")
        else:
            checks={"TO_END":["arrived","belt_stopped"],"KEEP":["retained","belt_stopped"],
                    "PICK":["holding","verified"],"PLACE":["released","arm_home"]}
            if any(r.get(k) is not True for k in checks[phase]):
                return self.fault("unconfirmed")
        self.advance(now)


class Hub(field.FieldRegistry):
    def __init__(self,cfg):
        super().__init__(cfg)
        self.process=Mission()
        self.pending=self.planner=self.plan=None
        self.expiry=0

    def disconnect(self,session):
        super().disconnect(session)
        if self.planner is session and self.pending and self.plan is None:
            self.plan=dict(error="planner_disconnected")

    def tick(self):
        super().tick()
        if self.pending and time.monotonic()>self.expiry:
            self.pending=self.planner=self.plan=None

    def dispatch(self,session,msg):
        op=msg.get("op")
        if op in ("start","reset","clear_end"):
            raise ValueError("use_mission_console")
        if op not in ("submit","take","response","review","approve","discard","ack"):
            return super().dispatch(session,msg)
        super().dispatch(session,dict(msg,op="field_hello"))
        self.tick()
        p=self.process
        if op=="ack":
            if p.phase!="COMPLETE" or msg.get("task_id")!=p.job_id:
                raise ValueError("completion_mismatch")
            if not self.ready():
                return dict(wait=True)
            self.process=Mission()
            return dict(wait=False)
        if op=="submit":
            cmd=msg.get("command")
            if p.phase!="IDLE" or self.pending or not isinstance(cmd,str) or not 0<len(cmd.strip())<=500:
                raise ValueError("busy_or_invalid_command")
            self.pending=dict(type="plan_request",task_id=uuid.uuid4().hex,command=cmd)
            self.expiry=time.monotonic()+300
            return dict(task_id=self.pending["task_id"])
        if op=="take":
            if not self.pending or self.planner is not None:
                return dict(plan_request=None)
            self.planner=session
            return dict(plan_request=self.pending)
        if not self.pending or self.pending["task_id"]!=msg.get("task_id"):
            raise ValueError("expired_or_stale")
        if op=="response":
            if self.planner is not session or self.plan is not None:
                raise ValueError("wrong_planner")
            try:
                self.plan=validate(msg.get("plan"),msg["task_id"])
            except ValueError as exc:
                self.plan=dict(error=str(exc))
            self.expiry=time.monotonic()+90
            return {}
        if op=="review":
            return dict(plan=self.plan)
        if op=="approve":
            if not self.plan or "intent" not in self.plan or msg.get("approved") is not True or not self.ready():
                raise ValueError("plan_or_devices_not_ready")
            self.process.launch(self.plan,time.monotonic())
        self.pending=self.planner=self.plan=None
        return dict(fsm=self.process.view())

    def ready(self):
        return all(r["state"]=="ready" and r["age_ms"]<1500 for r in self.table([]))


async def run(cfg):
    hub=Hub(cfg)
    async with await start(cfg["pi"],cfg["port"],hub):
        print("RB1",cfg["pi"],cfg["port"],flush=True)
        while True:
            hub.tick()
            await asyncio.sleep(.1)


def execute(cfg,command,approve=input):
    with field.connect(cfg) as c:
        task=c.request(op="submit",command=command)["task_id"]
        while True:
            plan=c.request(op="review",task_id=task)["plan"]
            if plan is not None:
                break
            time.sleep(.2)
    print(task,plan,flush=True)
    yes="intent" in plan and approve("실행 승인 [y/N] > ").strip().lower()=="y"
    with field.connect(cfg) as c:
        if not yes:
            c.request(op="discard",task_id=task)
            return []
        try:
            c.request(op="approve",task_id=task,approved=True)
        except ValueError:
            c.request(op="discard",task_id=task)
            raise
        trace=[]
        while True:
            state=c.request(op="status")["fsm"]
            phase=state["phase"]
            if state["job_id"]!=task or phase=="FAULT":
                raise RuntimeError(state)
            if not trace or phase!=trace[-1]:
                trace.append(phase)
                print(phase,flush=True)
            if phase=="COMPLETE":
                if not c.request(op="ack",task_id=task)["wait"]:
                    print("mission_done",task,"IDLE",flush=True)
                    return trace
            time.sleep(.05)


def console(cfg):
    while True:
        with field.connect(cfg) as c:
            state=c.table()["fsm"]
            if state["phase"]=="COMPLETE" and not c.request(op="ack",task_id=state["job_id"])["wait"]:
                continue
            if state["phase"]!="IDLE":
                print(state,flush=True)
                if state["phase"]=="FAULT":
                    return
                time.sleep(1)
                continue
        cmd=input("IDLE > ").strip()
        if cmd=="q":
            return
        if cmd:
            try:
                execute(cfg,cmd)
            except ValueError as e:
                print("거부",e)

