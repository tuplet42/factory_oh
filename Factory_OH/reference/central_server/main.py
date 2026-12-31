import asyncio
import json
import os
import uuid
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

DEVICES = {'RB1', 'RB2', 'JETSON'}
# Example action names; agree on these with device developers.
ACTIONS = {'RB1': {'detect_object', 'transfer_object'},
           'RB2': {'pick_object', 'navigate'}, 'JETSON': {'analyze_image'}}
clients = {}
pending = {}
tasks = {}
queue = asyncio.Queue(maxsize=100)

async def send(writer, msg):
    writer.write((json.dumps(msg, ensure_ascii=False) + '\n').encode())
    await asyncio.wait_for(writer.drain(), 5)

async def rpc(device, message, expected, timeout):
    writer = clients.get(device)
    if writer is None:
        raise ConnectionError(f'{device} offline')
    rid = uuid.uuid4().hex
    future = asyncio.get_running_loop().create_future()
    pending[rid] = (writer, expected, message['task_id'], message.get('step_id'), future)
    try:
        await send(writer, {**message, 'request_id': rid, 'target': device})
        return await asyncio.wait_for(future, timeout)
    finally:
        pending.pop(rid, None)

async def handle(reader, writer):
    device = None
    try:
        first = json.loads(await asyncio.wait_for(reader.readline(), 10))
        candidate = first.get('device_id')
        if first.get('type') != 'register' or candidate not in DEVICES or candidate in clients:
            return
        device = candidate
        clients[device] = writer
        await send(writer, {'type': 'register_ack', 'status': 'success'})
        while True:
            raw = await asyncio.wait_for(reader.readline(), 30)
            if not raw:
                break
            msg = json.loads(raw)
            if msg.get('type') == 'heartbeat':
                await send(writer, {'type': 'heartbeat_ack'})
                continue
            entry = pending.get(msg.get('request_id'))
            if entry:
                owner, expected, tid, sid, future = entry
                if (owner is writer and msg.get('type') == expected and msg.get('task_id') == tid
                    and msg.get('step_id') == sid and not future.done()):
                    future.set_result(msg)
    except (Exception, asyncio.CancelledError):
        pass
    finally:
        if device and clients.get(device) is writer:
            clients.pop(device, None)
        for owner, _, _, _, future in list(pending.values()):
            if owner is writer and not future.done():
                future.set_exception(ConnectionError(f'{device} disconnected'))
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass

def validate(steps):
    if not isinstance(steps, list) or not 1 <= len(steps) <= 30:
        raise ValueError('invalid steps')
    seen = set()
    for s in steps:
        sid = s['step_id']
        if type(sid) is not int or sid in seen or sid < 1:
            raise ValueError('invalid step_id')
        if s['action'] not in ACTIONS.get(s['target'], set()):
            raise ValueError('action not allowed')
        deps = s.get('depends_on', [])
        if not isinstance(deps, list) or not set(deps) <= seen:
            raise ValueError('dependencies must refer to earlier steps')
        if not isinstance(s.get('params', {}), dict):
            raise ValueError('invalid params')
        seen.add(sid)
    return steps

async def worker():
    while True:
        tid = await queue.get()
        t = tasks[tid]
        try:
            t['status'] = 'parsing'
            response = await rpc('JETSON', {'type': 'parse_request', 'task_id': tid,
                                 'command': t['command']}, 'parse_result', 120)
            if response.get('status') != 'success':
                raise ValueError('parse failed')
            t['steps'] = validate(response['steps'])
            t['status'] = 'awaiting_approval'
        except Exception as e:
            t.update(status='failed', error=str(e))
        finally:
            queue.task_done()

execution_lock = asyncio.Lock()
async def execute(t):
    async with execution_lock:
        t['status'] = 'running'
        try:
            for s in t['steps']:
                t['current_step'] = s['step_id']
                result = await rpc(s['target'], {'type': 'execute', 'task_id': t['task_id'],
                    'step_id': s['step_id'], 'action': s['action'], 'params': s.get('params', {})},
                    'execute_result', 180)
                t['results'].append(result)
                if result.get('status') != 'success':
                    raise RuntimeError('device reported failure')
            t['status'] = 'completed'
        except Exception as e:
            t.update(status='failed_unknown', error=str(e))
            # Never retry physical movement automatically.
            # Local controllers must implement watchdogs and safe stopping.

running = set()
@asynccontextmanager
async def lifespan(app):
    server = await asyncio.start_server(handle, '0.0.0.0', 9000, limit=262144)
    w = asyncio.create_task(worker())
    try:
        yield
    finally:
        server.close()
        await server.wait_closed()
        w.cancel()
        for job in list(running):
            job.cancel()
        await asyncio.gather(w, *running, return_exceptions=True)
        for writer in list(clients.values()):
            writer.close()

app = FastAPI(lifespan=lifespan)
class Command(BaseModel):
    command: str = Field(min_length=1, max_length=2000)

@app.post('/commands', status_code=202)
async def command(body: Command):
    if queue.full():
        raise HTTPException(503, 'queue full')
    tid = uuid.uuid4().hex
    tasks[tid] = {'task_id': tid, 'command': body.command, 'status': 'queued', 'steps': [], 'results': []}
    queue.put_nowait(tid)
    return tasks[tid]

@app.get('/state')
async def state():
    return {'devices': {d: {'connected': d in clients} for d in sorted(DEVICES)}, 'tasks': tasks}

@app.get('/tasks/{tid}')
async def task(tid: str):
    if tid not in tasks:
        raise HTTPException(404)
    return tasks[tid]

@app.post('/tasks/{tid}/approve', status_code=202)
async def approve(tid: str):
    t = tasks.get(tid)
    if not t or t['status'] != 'awaiting_approval':
        raise HTTPException(409, 'task not awaiting approval')
    if running or any(x['status'] == 'failed_unknown' for x in tasks.values()):
        raise HTTPException(409, 'execution busy or unresolved failure')
    if os.getenv('ENABLE_EXECUTION') != '1':
        raise HTTPException(403, 'execution disabled')
    t['status'] = 'scheduled'
    job = asyncio.create_task(execute(t))
    running.add(job)
    job.add_done_callback(running.discard)
    return t

@app.websocket('/ws')
async def ws(socket: WebSocket):
    await socket.accept()
    try:
        while True:
            await socket.send_json(await state())
            await asyncio.sleep(0.5)
    except (WebSocketDisconnect, RuntimeError):
        pass
