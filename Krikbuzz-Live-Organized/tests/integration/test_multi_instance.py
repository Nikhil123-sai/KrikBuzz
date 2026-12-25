"""Network tests against two API processes sharing one durable database."""
import asyncio
import os
import sys
import tempfile
import subprocess
import unittest
import json
import time
from .test_contract import free_port
import httpx
import websockets

class MultiInstanceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.processes=[]
        self.clients=[]
        self.ports=[free_port(),free_port()]
        env={**os.environ,"DATA_DIR":self.tmp.name,"SIMULATOR_ENABLED":"false","AI_API_KEY":"",
             "ADMIN_EMAIL":"operator@example.com","ADMIN_PASSWORD":"long-test-password",
             "JWT_SECRET":"multi-instance-test-secret-not-for-production","REDIS_URL":os.getenv("REDIS_TEST_URL","")}
        for port in self.ports:
            proc=subprocess.Popen([sys.executable,"-m","uvicorn","backend.krikbuzz.main:app","--host","127.0.0.1","--port",str(port),"--log-level","warning"],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            self.processes.append(proc)
            http=httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}",trust_env=False)
            self.clients.append(http)
            for _ in range(100):
                try:
                    if (await http.get("/api/health")).status_code==200:break
                except httpx.HTTPError:pass
                await asyncio.sleep(.05)
            else:self.fail("Instance did not start")
        result=await self.clients[0].post("/api/auth/login",json={"email":"operator@example.com","password":"long-test-password"})
        self.assertEqual(result.status_code,200)
        self.admin={"Authorization":"Bearer "+result.json()["token"]}
        result=await self.clients[0].post("/api/auth/signup",json={"email":"viewer@example.com","password":"long-test-password","name":"Viewer"})
        self.fan={"Authorization":"Bearer "+result.json()["token"]}

    async def asyncTearDown(self):
        for client in self.clients:await client.aclose()
        for process in self.processes:process.terminate()
        for process in self.processes:
            try:process.wait(timeout=5)
            except subprocess.TimeoutExpired:process.kill();process.wait()
        self.tmp.cleanup()

    async def ws(self,node,since=0):
        return await websockets.connect(f"ws://127.0.0.1:{self.ports[node]}/ws?matchId=demo&since={since}",proxy=None)

    async def recv(self,ws,kind):
        async def read():
            while True:
                event=json.loads(await ws.recv())
                if event["type"]==kind:return event
        return await asyncio.wait_for(read(),2)

    async def test_fanout_replay_and_shared_limits(self):
        sockets=await asyncio.gather(*(self.ws(i%2) for i in range(50)))
        times=[]
        try:
            for seq,result in enumerate(("4","WD","1","6","W"),1):
                start=time.perf_counter()
                response=await self.clients[seq%2].post("/api/matches/demo/simulate",params={"result":result},headers=self.admin)
                self.assertEqual(response.status_code,200)
                balls=await asyncio.gather(*(self.recv(ws,"ball") for ws in sockets))
                elapsed=time.perf_counter()-start
                times.append(elapsed*1000)
                self.assertLess(elapsed,1.0)
                self.assertEqual([b["seq"] for b in balls],[seq]*50)
            await sockets[0].close()
            for node in (0,1):
                await self.clients[node].post("/api/matches/demo/simulate",params={"result":"1"},headers=self.admin)
            reconnect=await self.ws(1,5)
            try:
                self.assertEqual([(await self.recv(reconnect,"ball"))["seq"] for _ in range(2)],[6,7])
                # Rate limit must count requests across both instances, not per process.
                for i in range(5):
                    r=await self.clients[i%2].post("/api/matches/demo/chat",json={"text":f"Good game {i}"},headers=self.fan)
                    self.assertEqual(r.status_code,201)
                self.assertEqual((await self.clients[1].post("/api/matches/demo/chat",json={"text":"another"},headers=self.fan)).status_code,429)
                self.assertEqual((await self.recv(reconnect,"chat"))["message"]["text"],"Good game 0")
            finally:await reconnect.close()
            # Exercise cross-instance over locking and scoring with the same DB.
            window=(await self.clients[0].get("/api/matches/demo")).json()["next_prediction"]
            payload={**window,"bucket":"6-10"}
            self.assertEqual((await self.clients[0].post("/api/matches/demo/predictions",json=payload,headers=self.fan)).status_code,201)
            self.assertEqual((await self.clients[1].post("/api/matches/demo/predictions",json=payload,headers=self.fan)).status_code,409)
            for i in range(6):
                response=await self.clients[i%2].post("/api/matches/demo/simulate",params={"result":"1"},headers=self.admin)
                self.assertEqual(response.status_code,200)
            board=(await self.clients[1].get("/api/matches/demo/leaderboard")).json()["leaderboard"]
            self.assertEqual(board[0]["points"],10)
            print(f"Two real processes / 50 clients / 5 balls: max {max(times):.1f} ms, avg {sum(times)/len(times):.1f} ms; Redis configured: {bool(os.getenv('REDIS_TEST_URL'))}")
        finally:await asyncio.gather(*(ws.close() for ws in sockets),return_exceptions=True)
