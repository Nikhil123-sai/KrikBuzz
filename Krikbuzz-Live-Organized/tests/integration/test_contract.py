"""Runs a real ASGI server and real network sockets, not an in-memory mock."""
import asyncio
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest

import httpx
import websockets

def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1",0));return s.getsockname()[1]

class ContractTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.port=free_port()
        self.base=f"http://127.0.0.1:{self.port}"
        env={**os.environ,"DATA_DIR":self.tmp.name,"SIMULATOR_ENABLED":"false","ADMIN_EMAIL":"admin@example.com",
             "ADMIN_PASSWORD":"integration-long-password","JWT_SECRET":"integration-secret-not-for-production-123","AI_API_KEY":""}
        self.process=subprocess.Popen([sys.executable,"-m","uvicorn","backend.krikbuzz.main:app","--host","127.0.0.1","--port",str(self.port),"--log-level","warning"],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        self.client=httpx.AsyncClient(base_url=self.base,timeout=5,trust_env=False)
        for _ in range(100):
            try:
                if (await self.client.get("/api/health")).status_code==200:break
            except httpx.HTTPError: pass
            await asyncio.sleep(.05)
        else: self.fail("Server did not start")
        login=await self.client.post("/api/auth/login",json={"email":"admin@example.com","password":"integration-long-password"})
        self.assertEqual(login.status_code,200)
        self.admin={"Authorization":"Bearer "+login.json()["token"]}
        r=await self.client.post("/api/auth/signup",json={"email":"fan@example.com","name":"Fan","password":"long-password"})
        self.assertEqual(r.status_code,201)
        self.fan={"Authorization":"Bearer "+r.json()["token"]}

    async def asyncTearDown(self):
        await self.client.aclose()
        self.process.terminate()
        try:self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:self.process.kill();self.process.wait()
        self.tmp.cleanup()

    async def ball(self,result="1"):
        response=await self.client.post("/api/matches/demo/simulate",params={"result":result},headers=self.admin)
        self.assertEqual(response.status_code,200,response.text)
        return response.json()

    async def ws(self,since=0):
        return await websockets.connect(f"ws://127.0.0.1:{self.port}/ws?matchId=demo&since={since}",proxy=None)

    async def event(self,ws,kind="ball"):
        async def receive():
            while True:
                event=json.loads(await ws.recv())
                if event["type"]==kind:return event
        return await asyncio.wait_for(receive(),2)

    async def test_auth_and_contract(self):
        self.assertEqual((await self.client.get("/api/health")).json(),{"status":"ok"})
        for path in ("/","/assets/js/app.js","/assets/css/style.css","/sw.js","/manifest.webmanifest"):
            self.assertEqual((await self.client.get(path)).status_code,200)
        self.assertEqual((await self.client.post("/api/matches/demo/simulate",headers=self.fan)).status_code,403)
        self.assertEqual((await self.client.post("/api/matches/demo/simulate")).status_code,401)
        bad=await self.client.post("/api/auth/signup",json={"email":"bad@example.com","name":"Bad","password":"long-password","role":"admin"})
        self.assertEqual(bad.status_code,422)
        self.assertEqual((await self.client.get("/api/matches")).json()[0]["id"],"demo")
        await self.ball("WD");await self.ball("4")
        replay=(await self.client.get("/api/matches/demo/balls",params={"since":1})).json()["balls"]
        self.assertEqual([b["seq"] for b in replay],[2])
        self.assertEqual(replay[0]["state"]["overs"],"0.1")
        self.assertEqual(replay[0]["state"]["runs"],5)
        answer=await self.client.post("/api/matches/demo/ask",json={"question":"Who is the top scorer?"})
        self.assertIn("4 runs",answer.json()["answer"])

    async def test_predictions_lock_and_scoring(self):
        payload={"innings":1,"over":1,"bucket":"6-10"}
        first=await self.client.post("/api/matches/demo/predictions",json=payload,headers=self.fan)
        self.assertEqual(first.status_code,201)
        duplicate=await self.client.post("/api/matches/demo/predictions",json=payload,headers=self.fan)
        self.assertEqual(duplicate.status_code,409)
        await self.ball("WD")
        locked=await self.client.post("/api/matches/demo/predictions",json=payload,headers=self.admin)
        self.assertEqual(locked.status_code,409)
        for _ in range(6):await self.ball("1")
        board=(await self.client.get("/api/matches/demo/leaderboard")).json()["leaderboard"]
        self.assertEqual(board[0]["points"],10)
        stored=(await self.client.get("/api/matches/demo/predictions",headers=self.fan)).json()["predictions"]
        self.assertEqual(stored[0]["points"],10)
        self.assertEqual((await self.client.get("/api/matches/demo")).json()["next_prediction"],{"innings":1,"over":2})

    async def test_chat_moderation_rate_limit_and_broadcast(self):
        ws=await self.ws()
        try:
            blocked=await self.client.post("/api/matches/demo/chat",json={"text":"you are a fucking idiot"},headers=self.fan)
            self.assertEqual(blocked.status_code,422)
            for i in range(4):
                response=await self.client.post("/api/matches/demo/chat",json={"text":f"Great cricket {i}"},headers=self.fan)
                self.assertEqual(response.status_code,201)
                self.assertEqual((await self.event(ws,"chat"))["message"]["text"],f"Great cricket {i}")
            self.assertEqual((await self.client.post("/api/matches/demo/chat",json={"text":"Another message"},headers=self.fan)).status_code,429)
        finally:await ws.close()

    async def test_fifty_clients_latency_and_ordered_reconnect(self):
        clients=await asyncio.gather(*(self.ws() for _ in range(50)))
        try:
            latencies=[]
            for seq,result in enumerate(("4","WD","1","6","0"),1):
                start=time.perf_counter()
                await self.ball(result)
                received=await asyncio.gather(*(self.event(ws) for ws in clients))
                elapsed=time.perf_counter()-start
                latencies.append(elapsed*1000)
                self.assertLess(elapsed,1)
                self.assertEqual([b["seq"] for b in received],[seq]*50)
            print(f"50 clients x 5 deliveries: max {max(latencies):.1f} ms; avg {sum(latencies)/len(latencies):.1f} ms")
            await clients[0].close()
            await self.ball("WD");await self.ball("6")
            reconnected=await self.ws(since=5)
            try:
                await self.ball("0")
                replay=[(await self.event(reconnected))["seq"] for _ in range(3)]
                self.assertEqual(replay,[6,7,8])
                others=await asyncio.gather(*[self.event(ws) for ws in clients[1:]])
                self.assertTrue(all(b["seq"]==6 for b in others))
            finally:await reconnected.close()
        finally:await asyncio.gather(*(ws.close() for ws in clients),return_exceptions=True)

    async def test_paged_history_then_live(self):
        import sqlite3
        from pathlib import Path
        from backend.krikbuzz.match.engine import deliver
        state = None
        with sqlite3.connect(Path(self.tmp.name) / "krikbuzz.sqlite3") as conn:
            for seq in range(1, 270):
                ball = deliver(state, seq, "1")
                state = ball["state"]
                conn.execute("INSERT INTO balls VALUES('demo',?,?,?,?)",
                             (seq, ball["innings"], ball["over"], json.dumps(ball)))
        ws = await self.ws(5)
        try:
            await self.ball("WD")
            received = [(await self.event(ws))["seq"] for _ in range(265)]
            self.assertEqual(received, list(range(6, 271)))
        finally:
            await ws.close()

    async def test_simultaneous_duplicate_predictions(self):
        body = {"innings":1,"over":1,"bucket":"0-5"}
        attempts = await asyncio.gather(*[
            self.client.post("/api/matches/demo/predictions",json=body,headers=self.fan)
            for _ in range(8)])
        self.assertEqual(sorted(r.status_code for r in attempts), [201] + [409]*7)

class SimulatorTests(unittest.TestCase):
    def test_simulator_and_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            port=free_port()
            env={**os.environ,"DATA_DIR":tmp,"SIMULATOR_ENABLED":"true","BALL_INTERVAL":"0.15","AI_API_KEY":"","ADMIN_EMAIL":"","ADMIN_PASSWORD":""}
            def start():
                proc=subprocess.Popen([sys.executable,"-m","uvicorn","backend.krikbuzz.main:app","--host","127.0.0.1","--port",str(port),"--log-level","warning"],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                for _ in range(100):
                    try:
                        if httpx.get(f"http://127.0.0.1:{port}/api/health",trust_env=False).status_code==200:return proc
                    except httpx.HTTPError:pass
                    time.sleep(.05)
                proc.terminate();proc.wait();raise RuntimeError("Simulator failed to start")
            proc=start()
            try:
                time.sleep(.65)
                balls=httpx.get(f"http://127.0.0.1:{port}/api/matches/demo/balls",trust_env=False).json()["balls"]
                self.assertGreaterEqual(len(balls),3)
            finally:proc.terminate();proc.wait(timeout=5)
            proc=start()
            try:
                time.sleep(.25)
                replay=httpx.get(f"http://127.0.0.1:{port}/api/matches/demo/balls",trust_env=False).json()["balls"]
                self.assertEqual([b["seq"] for b in replay],list(range(1,len(replay)+1)))
                self.assertGreater(len(replay),len(balls))
            finally:proc.terminate();proc.wait(timeout=5)
