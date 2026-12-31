import asyncio, json, sys

async def main():
    device, host = sys.argv[1:3]
    reader, writer = await asyncio.open_connection(host, 9000)
    async def send(msg):
        writer.write((json.dumps(msg) + '\n').encode())
        await writer.drain()
    await send({'type':'register','device_id':device})
    async def heartbeat():
        while True:
            await asyncio.sleep(5)
            await send({'type':'heartbeat'})
    hb = asyncio.create_task(heartbeat())
    try:
        while raw := await reader.readline():
            msg = json.loads(raw)
            print(msg, flush=True)
            common = {k:msg[k] for k in ('request_id','task_id','step_id') if k in msg}
            if msg['type'] == 'parse_request' and device == 'JETSON':
                await send({**common,'type':'parse_result','status':'success','steps':[
                    {'step_id':1,'target':'RB1','action':'detect_object','params':{}},
                    {'step_id':2,'target':'RB1','action':'transfer_object','depends_on':[1]},
                    {'step_id':3,'target':'RB2','action':'pick_object','depends_on':[2]},
                    {'step_id':4,'target':'RB2','action':'navigate','depends_on':[3],'params':{'destination':'ZONE_A'}}]})
            elif msg['type'] == 'execute':
                await asyncio.sleep(1)
                await send({**common,'type':'execute_result','status':'success','result':{'mock':True}})
    finally:
        hb.cancel()
        writer.close()
        await writer.wait_closed()

asyncio.run(main())
