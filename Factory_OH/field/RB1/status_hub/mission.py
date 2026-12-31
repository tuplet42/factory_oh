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
    return dict(intent=intent,color=color,source="HOME" if delivery else STATIONS[dest],
                destination=STATIONS[dest] if delivery else "HOME",task_id=task)


class Mission(Process):
    def __init__(self):
        super().__init__(timeout=120,require_station=True)

    # During FEED the parked RB2 devices are standby, never current actors.
    # Explicit stopped/error reports still fault; only transient link loss is deferred.
    def advance(self, now):
        self.local_claim=None
        return super().advance(now)

    def check(self, rows, now):
        if getattr(self,"local_claim",None) and self.phase in ("DOCK","PICK","DELIVER","PLACE","RETURN"):
            # Claimed RB2 operations run locally; keep explicit error/stopped
            # and local sensor/actuator failure, defer transport loss only.
            rows=[r for r in rows if not (r["device"] in ("so101","turtlebot3") and r["connection"] in ("offline","stale"))]
        if self.phase in ("DOCK","PICK","DELIVER","PLACE","RETURN") and self.context.get("intent")=="deliver":
            rows=[r for r in rows if not (r["device"] in ("dobot","conveyor") and r["connection"] in ("offline","stale"))]
        if self.phase in ("FEED","TO_END") and self.context.get("intent")=="deliver":
            rows=[r for r in rows if not (r["device"] in ("so101","turtlebot3") and r["connection"] in ("offline","stale"))]
        return super().check(rows,now)

    def launch(self, plan, now):
        self.reason=None
        self.job_id = plan["task_id"]
        self.context = dict(plan,mode="select",requested_color=plan["color"],rejected=0,
                            max_blocks=1,belt_speed="slow",factory_mission=True)
        self.steps = BASIC[4:]
        if plan["intent"]=="deliver":
            self.steps = (("FEED","dobot"),("TO_END","conveyor")) + self.steps[:-1]  # Delivery ends at PLACE.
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
            if r.get("fed") is False and any(r.get("dobot_result")==dict(
                    type="dobot_result",task_id=self.job_id,status=status,reason=None,
                    physical_completion_verified=False) for status in ("motion_completed","completed")):
                self.phase="VERIFY_FEED"
                self.device=None
                self.deadline=now+90
                return
            if r.get("fed") is False and r.get("dobot_result")==dict(type="dobot_result",task_id=self.job_id,status="failed",reason="ambiguous"):
                self.phase="IDLE"
                self.device=self.step_id=None
                self.reason="FEED/ambiguous"
                return
            if r.get("dobot_result")!=dict(type="dobot_result",task_id=self.job_id,status="completed",reason=None) or r.get("fed") is not True:
                return self.fault("feed_unconfirmed")
            if getattr(self,"defer_verified_feed",False):
                self.phase="WAIT_FEED_READY"
                self.device=None
                self.deadline=now+30
                return
        elif phase=="CLASSIFY":
            if r.get("confirmed") is not True or r.get("color")!=self.context["color"]:
                return self.fault("color_mismatch")
        else:
            checks={"TO_END":["timed_transfer_complete","belt_stopped"],"KEEP":["retained","belt_stopped"],
                    "PICK":["holding","verified"],"PLACE":["released","arm_home"]}
            if any(r.get(k) is not True for k in checks[phase]):
                return self.fault("unconfirmed")
        if phase=="TO_END" and getattr(self,"defer_verified_feed",False) and self.context.get("intent")=="deliver":
            self.phase="WAIT_RB2_READY"
            self.device=None
            self.deadline=now+30
            return
        if getattr(self,"local_claim",None) and self.index+1<len(self.steps):
            self.phase="WAIT_LOCAL_READY"
            self.device=None
            self.deadline=now+30
            return
        self.advance(now)


class Hub(field.FieldRegistry):
    def __init__(self,cfg):
        super().__init__(cfg)
        self.process=self.new_mission()
        self.devices=("so101","dobot","conveyor","turtlebot3")
        self.pending=self.planner=self.plan=None
        self.expiry=0
        self.routes=set()
        self.claims={}

    def new_mission(self):
        p=Mission()
        p.defer_verified_feed=True
        return p

    def disconnect(self,session):
        # Only previously READY standby RB2 devices may lose a session during FEED.
        # Active motion actors and all other steps retain the original fault rule.
        if self.process.phase in ("FEED","TO_END") and self.process.context.get("intent")=="deliver":
            for device in ("so101","turtlebot3"):
                record=self.records.get(device)
                if record and record[0] is session and record[2].get("state")=="ready":
                    self.records[device]=(None,record[1],record[2])
                    print(device,"standby link lost; reconnect before RB2 motion",flush=True)
        if getattr(self.process,"local_claim",None) and self.process.active:
            for device in ("so101","turtlebot3"):
                rec=self.records.get(device)
                if rec and rec[0] is session and rec[2].get("state") in ("ready","busy","holding","done"):
                    self.records[device]=(None,rec[1],rec[2])
        if self.process.phase in ("DOCK","PICK","DELIVER","PLACE","RETURN") and self.process.context.get("intent")=="deliver":
            for device in ("dobot","conveyor"):
                rec=self.records.get(device)
                if rec and rec[0] is session and rec[2].get("state")=="done":
                    self.records[device]=(None,rec[1],rec[2])
        super().disconnect(session)
        if self.planner is session and self.pending and self.plan is None:
            self.plan=dict(error="planner_disconnected")

    def tick(self):
        super().tick()
        p=self.process
        if p.phase=="WAIT_FEED_READY":
            now=time.monotonic()
            if now>=p.deadline:
                p.fault("standby_reconnect_timeout")
            else:
                rows=[r for r in self.table([]) if r["device"] in ("dobot","conveyor")]
                good=lambda r: (r["connection"]=="online" and r["age_ms"] is not None and r["age_ms"]<1500
                    and ((r["state"]=="done" and r["job_id"]==p.job_id) if r["device"]=="dobot" else r["state"]=="ready"))
                if len(rows)==2 and all(good(r) for r in rows):
                    p.advance(now)
                    print("Dobot complete and conveyor fresh; FEED -> TO_END",flush=True)
        if p.phase=="WAIT_RB2_READY":
            now=time.monotonic()
            if now>=p.deadline:
                p.fault("rb2_reconnect_timeout")
            else:
                rows=self.table([])
                good=lambda r: (r["connection"]=="online" and r["age_ms"] is not None and r["age_ms"]<1500
                    and ((r["state"]=="done" and r["job_id"]==p.job_id) if r["device"] in ("dobot","conveyor") else r["state"]=="ready"))
                if len(rows)==4 and all(good(r) for r in rows):
                    p.advance(now)
                    print("Belt stopped and RB2 fresh; TO_END -> DOCK",flush=True)
        if p.phase=="WAIT_LOCAL_READY":
            now=time.monotonic()
            if now>=p.deadline:
                p.fault("local_step_reconnect_timeout")
            else:
                next_phase=p.steps[p.index+1][0]
                expected={"DOCK":("ready","ready"),"PICK":("ready","done"),"DELIVER":("holding","done"),"PLACE":("holding","done"),"RETURN":("done","done")}[next_phase]
                rows={r["device"]:r for r in self.table([])}
                def ok(name,state):
                    r=rows[name]
                    return r["connection"]=="online" and r["age_ms"] is not None and r["age_ms"]<1500 and r["state"]==state and (state=="ready" or r["job_id"]==p.job_id)
                if ok("so101",expected[0]) and ok("turtlebot3",expected[1]):
                    p.advance(now)
        if self.process.phase=="VERIFY_FEED" and time.monotonic()>=self.process.deadline:
            self.process=self.new_mission()
        if self.pending and time.monotonic()>self.expiry:
            self.pending=self.planner=self.plan=None

    def dispatch(self,session,msg):
        op=msg.get("op")
        if op in ("local_claim","local_resume","local_finish"):
            super().dispatch(session,dict(msg,op="field_hello"))
            self.tick()
            p=self.process
            d,j,step,token=(msg.get(k) for k in ("device","job_id","step_id","run_id"))
            if d not in ("so101","turtlebot3") or not isinstance(token,str) or len(token)!=32 or not all(ch in "0123456789abcdef" for ch in token):
                raise ValueError("invalid_local_claim")
            key=(j,step,d)
            record=self.claims.get(key)
            if op=="local_claim":
                if record or not p.active or (p.job_id,p.step_id,p.device)!=key or p.phase not in ("DOCK","PICK","DELIVER","PLACE","RETURN"):
                    raise ValueError("local_claim_unavailable")
                row=self.records.get(d)
                if not row or row[0] is not session or row[2]!={"state":"busy","job_id":j}:
                    raise ValueError("busy_report_required")
                self.claims[key]={"token":token,"receipt":None}
                p.local_claim=token
                return {"fsm":p.view()}
            if not record or record["token"]!=token:
                raise ValueError("unknown_local_claim")
            if record["receipt"] is not None:
                return {"fsm":record["receipt"],"received":True}
            if not p.active or (p.job_id,p.step_id,p.device)!=key or p.local_claim!=token:
                raise ValueError("local_step_no_longer_active")
            # Same run token transfers ownership, not a new motion authorization.
            self.records[d]=(session,time.monotonic(),{"state":"busy","job_id":j})
            if op=="local_resume":
                return {"fsm":p.view(),"received":False}
            result=super().dispatch(session,dict(msg,op="finish"))
            record["receipt"]=result["fsm"]
            return {"fsm":record["receipt"],"received":True}
        if op in ("start","reset","clear_end"):
            raise ValueError("use_mission_console")
        if op not in ("verify_feed","submit","take","response","review","approve","discard","ack"):
            reply=super().dispatch(session,msg)
            if op=="report" and msg.get("device")=="turtlebot3" and msg.get("state")=="ready":
                routes=msg.get("routes",[])
                self.routes={r for r in routes if isinstance(r,str)} if isinstance(routes,list) else set()
            return reply
        super().dispatch(session,dict(msg,op="field_hello"))
        self.tick()
        p=self.process
        if op=="verify_feed":
            if (p.phase!="VERIFY_FEED" or p.job_id!=msg.get("task_id") or p.step_id!=msg.get("step_id")):
                raise ValueError("expired_or_stale_confirmation")
            if msg.get("confirmed") is not True:
                self.process=self.new_mission()
                return dict(fsm=self.process.view())
            for row in self.table([]):
                ready=(row["state"]=="done" and row["job_id"]==p.job_id) if row["device"]=="dobot" else row["state"]=="ready"
                if not ready or row["connection"]!="online" or row["age_ms"] is None or row["age_ms"]>=1500:
                    if row["device"] in ("so101","turtlebot3") and row["state"] in (None,"ready"):
                        # Operator verified Dobot finished and belt is clear.
                        # These parked devices are not actuated by the belt stage.
                        continue
                    raise ValueError("not_ready "+row["device"])
            p.context["feed_verified_by"]="operator"
            p.advance(time.monotonic())
            print("Operator confirmed feed",p.job_id,flush=True)
            return dict(fsm=p.view())
        if op=="ack":
            if p.phase!="COMPLETE" or msg.get("task_id")!=p.job_id:
                raise ValueError("completion_mismatch")
            if p.context["intent"]=="deliver":
                # PLACE already verified release and arm park. HOME readiness
                # belongs to the next approval, not this delivery receipt.
                for row in self.table([]):
                    done=row["state"]=="done" and row["job_id"]==p.job_id
                    if row["connection"]!="online" or row["age_ms"]>=1500 or not (done or row["state"]=="ready"):
                        return dict(wait=True)
            elif not self.ready():
                return dict(wait=True)
            self.process=self.new_mission()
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
            return dict(plan=self.plan,blocked=self.blockers())
        if op=="approve":
            if not self.plan or "intent" not in self.plan or msg.get("approved") is not True :
                raise ValueError("plan_or_approval_invalid")
            blocked=self.blockers()
            if blocked:
                raise ValueError(", ".join(blocked))
            self.process.launch(self.plan,time.monotonic())
        self.pending=self.planner=self.plan=None
        return dict(fsm=self.process.view())

    def blockers(self):
        if not self.plan or "intent" not in self.plan:
            return []
        blocks=[r["device"]+"="+str(r["state"] or r["connection"]) for r in self.table([])
                if r["state"]!="ready" or r["age_ms"]>=1500]
        station=self.plan["destination" if self.plan["intent"]=="deliver" else "source"]
        if not any(b.startswith("turtlebot3=") for b in blocks):
            keys=["HOME->"+station]
            if self.plan["intent"]=="retrieve":
                keys.append(station+"->HOME")
            for key in keys:
                if key not in self.routes:
                    blocks.append("경로 미확인 "+key)
        return blocks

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
            review=c.request(op="review",task_id=task)
            plan=review["plan"]
            if plan is not None:
                break
            time.sleep(.2)
    print(task,plan,flush=True)
    if review.get("blocked"):
        print("준비 대기",", ".join(review["blocked"]),flush=True)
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
            if phase=="IDLE" and state["job_id"] is None:
                return trace
            if state["job_id"]!=task or phase=="FAULT":
                raise RuntimeError(state)
            if phase=="IDLE" and state["reason"]=="FEED/ambiguous":
                print("두봇이 대상 블록을 하나로 특정하지 못했습니다. 벨트는 시작하지 않았습니다. 다른 색을 입력하거나 같은 색 블록을 하나만 놓아 주세요.",flush=True)
                return trace
            if not trace or phase!=trace[-1]:
                trace.append(phase)
                print(phase,flush=True)
            if phase=="VERIFY_FEED":
                confirmed=input("블록이 벨트에 안착하고 두봇과 손이 빠졌나요? 11초 이송 [y/N] > ").strip().lower()=="y"
                with field.connect(cfg) as confirm:
                    confirm.request(op="verify_feed",task_id=task,step_id=state["step_id"],confirmed=confirmed)
                if not confirmed:
                    print("이송 취소",flush=True)
                return trace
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

