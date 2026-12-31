#!/usr/bin/env python3
"""Read a complete local sentence, then delegate to the existing RB1 mission."""
import shlex
import subprocess
import sys
try:
    import readline
except ImportError:
    pass

HOST = "ssafy@192.168.110.143"
SOCKET = "/tmp/foh_rb1_ready.sock"
REMOTE = r"""
import json,sys,time
from pathlib import Path
import field
cfg=json.loads(Path("mission_site.json").read_text())
field.configure(cfg)
devices={"so101","turtlebot3","dobot","conveyor"}
def device_only(blocked):
    return bool(blocked) and all(x.split("=",1)[0] in devices and "=" in x for x in blocked)
def get_review(c,task,plan):
    r=c.request(op="review",task_id=task)
    if r.get("plan")!=plan:raise RuntimeError("계획이 변경되었거나 만료되었습니다")
    return r.get("blocked",[])
def cancel(c,task,why):
    c.request(op="discard",task_id=task)
    print(why,flush=True)
def run():
    with field.connect(cfg) as c:
        if c.table()["fsm"]["phase"]!="IDLE":
            raise RuntimeError("서버가 IDLE 상태가 아닙니다")
        task=c.request(op="submit",command=sys.argv[1])["task_id"]
        deadline=time.monotonic()+120
        while time.monotonic()<deadline:
            r=c.request(op="review",task_id=task)
            if r["plan"] is not None:break
            time.sleep(.25)
        else:
            cancel(c,task,"계획 생성 시간 초과");return
        plan=r["plan"];print(task,plan,flush=True)
        if "intent" not in plan:
            cancel(c,task,"실행할 계획 없음");return
        deadline=time.monotonic()+20
        while True:
            blocked=get_review(c,task,plan)
            if not blocked:break
            if not device_only(blocked):
                cancel(c,task,"실행 거부: "+", ".join(blocked));return
            if time.monotonic()>=deadline:
                cancel(c,task,"준비 시간 초과: "+", ".join(blocked));return
            print("준비 대기",", ".join(blocked),flush=True)
            time.sleep(.4)
        # This approval is for this exact task only, with a bounded fresh-ready wait.
        if input("실행 승인 (10초 안에 장비 상태가 모두 최신이면 시작) [y/N] > ").strip().lower()!="y":
            cancel(c,task,"실행 취소");return
        deadline=time.monotonic()+10
        last=None;approved=False
        while time.monotonic()<deadline:
            blocked=get_review(c,task,plan)
            if blocked:
                if not device_only(blocked):
                    cancel(c,task,"실행 거부: "+", ".join(blocked));return
                msg=", ".join(blocked)
                if msg!=last:print("승인 후 최신 상태 대기:",msg,flush=True);last=msg
                time.sleep(.15);continue
            if time.monotonic()>=deadline:break
            try:
                c.request(op="approve",task_id=task,approved=True)
                approved=True;break
            except ValueError as e:
                # Explicit rejection from the server proves it did not accept
                # this approve call. Never retry ambiguous TCP/response errors.
                parts=[x.strip() for x in str(e).split(",")]
                if not device_only(parts):
                    cancel(c,task,"실행 거부: "+str(e));return
                if c.table()["fsm"]["phase"]!="IDLE":raise RuntimeError("실행 상태 변경; 재시도 금지")
                time.sleep(.15)
        if not approved:
            cancel(c,task,"실행 거부: 10초 이내 최신 상태 확인 실패");return
        last=None
        while True:
            state=c.request(op="status")["fsm"];phase=state["phase"]
            if phase!=last:
                print(phase,state.get("reason") or "",flush=True);last=phase
            if phase=="FAULT" or (state["job_id"] not in (None,task)):
                raise RuntimeError(state)
            if phase=="IDLE":
                return
            if phase=="VERIFY_FEED":
                ok=input("블록이 벨트에 안착하고 두봇과 손이 빠졌나요? 11초 이송 [y/N] > ").strip().lower()=="y"
                c.request(op="verify_feed",task_id=task,step_id=state["step_id"],confirmed=ok)
                if not ok:print("이송 취소",flush=True);return
            if phase=="COMPLETE":
                ack=c.request(op="ack",task_id=task)
                print("배송 완료",task,flush=True)
                if ack.get("wait"):print("다음 작업 전 장비 상태를 확인하세요.",flush=True)
                return
            time.sleep(.1)
try:
    run()
except (OSError,ValueError,RuntimeError) as e:
    raise SystemExit("실행 중단 (상태 확인 전 재시도 금지): "+str(e))
"""
def main():
    print("RB1 자연어 입력 (로컬 입력 보호 모드)")
    print("문장을 완성한 뒤 Enter, 전송 확인 후 RB1에서 계획 승인. 종료: q")
    while True:
        try:
            text=input("\n자연어 > ").strip()
            if text.lower() in {"q","exit","quit"}:
                break
            if not text or len(text)<4 or any(ord(c)<32 or ord(c)==127 for c in text):
                print("완성된 문장을 입력해 주세요.")
                continue
            print("전송할 문장:",text)
            if input("이 문장을 RB1로 전송? [y/N] > ").strip().lower()!="y":
                print("전송 취소")
                continue
            cmd="stty sane; export TERM=dumb; cd ~/factory_oh_field_20261223/status_hub && python3 -Bu -c "+shlex.quote(REMOTE)+" "+shlex.quote(text)
            ret=subprocess.run(["ssh","-tt","-S",SOCKET,"-o","BatchMode=yes","-o","StrictHostKeyChecking=yes","-o","ConnectTimeout=8",HOST,cmd]).returncode
            print("RB1 응답 종료:",ret)
            if ret!=0:
                print("장비 상태를 확인하기 전에는 재전송하지 않습니다.")
                break
        except (KeyboardInterrupt,EOFError):
            print("\n입력 종료. 작업이 시작되었다면 현장 상태를 확인하세요.")
            break
if __name__=="__main__":
    main()
