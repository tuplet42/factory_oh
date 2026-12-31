"""Local arm operation journal for the RB2 mission runner."""
import contextlib
import fcntl
import json
import os
from pathlib import Path
import re
import sqlite3
import sys

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT
sys.path.insert(0,str(RUNTIME))

def handle(req, db_path, factory):
    if not isinstance(req,dict):
        return dict(ok=False,error="invalid_request")
    job, op = req.get("job_id"), req.get("op")
    if not isinstance(job,str) or not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,96}",job):
        return dict(ok=False,error="invalid_job_id")
    if op not in ("pick","place") or set(req)-({"job_id","op","color"} if op=="pick" else {"job_id","op"}):
        return dict(ok=False,error="invalid_request")
    color=req.get("color","blue")
    if color not in ("blue","red","yellow","green","orange","purple"):
        return dict(ok=False,error="invalid_color")
    with open(str(db_path)+".lock","a") as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            return dict(ok=False,error="busy")
        with contextlib.closing(sqlite3.connect(db_path)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS events(job TEXT,op TEXT,color TEXT,state TEXT,answer TEXT,PRIMARY KEY(job,op))")
            last=db.execute("SELECT job,state FROM events ORDER BY rowid DESC LIMIT 1").fetchone()
            old=db.execute("SELECT color,state,answer FROM events WHERE job=? AND op=?",(job,op)).fetchone()
            if old:
                if old[0]!=color:
                    return dict(ok=False,error="job_conflict")
                if old[2] is None or last!=(job,old[1]):
                    return dict(ok=False,error="stale_or_interrupted")
                return dict(json.loads(old[2]),replayed=True)
            if last and last[1] in ("running","fault"):
                return dict(ok=False,error="inspection_required")
            if op=="place" and last!=(job,"holding"):
                return dict(ok=False,error="no_matching_pick")
            if op=="pick" and last and last[1]=="holding":
                return dict(ok=False,error="already_holding")
            db.execute("INSERT INTO events VALUES(?,?,?,'running',NULL)",(job,op,color))
            db.commit()
            try:
                with factory() as arm:
                    result=arm.pick(color) if op=="pick" else arm.place()
                state="holding" if op=="pick" else "idle"
                key="holding" if op=="pick" else "released"
                if result.get(key) is not True:
                    raise RuntimeError("unconfirmed")
                answer=dict(result,ok=True,job_id=job,op=op)
                encoded=json.dumps(answer,allow_nan=False)
            except Exception as exc:
                state="fault"
                answer=dict(ok=False,job_id=job,op=op,error=str(exc),inspection_required=True)
                encoded=json.dumps(answer)
            db.execute("UPDATE events SET state=?,answer=? WHERE job=? AND op=?",(state,encoded,job,op))
            db.commit()
            return answer
