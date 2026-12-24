"""Mock provider over actual localhost HTTP; verifies asynchronous end-to-end integration."""
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from .test_contract import free_port
import httpx
import websockets

class Provider(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_POST(self):
        body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        system=body["messages"][0]["content"]
        data=json.loads(body["messages"][1]["content"])
        if self.headers.get("Authorization")!="Bearer integration-fake-key":
            self.send_error(401);return
        if "commentary" in system:
            time.sleep(.5)
            choice=data["opening"][1]+" | "+data["finish"][0]
        elif "completed innings" in system:choice="batter"
        elif "fan chat" in system:choice="block" if "go away forever" in data.get("chat","") else "allow"
        else:choice="rate"
        result=json.dumps({"choices":[{"message":{"content":choice}}]}).encode()
        self.send_response(200);self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(result)));self.end_headers()
        try:self.wfile.write(result)
        except BrokenPipeError:pass

class AINetworkTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_http_provider_nonblocking_and_grounded(self):
        provider=ThreadingHTTPServer(("127.0.0.1",0),Provider)
        thread=threading.Thread(target=provider.serve_forever,daemon=True);thread.start()
        with tempfile.TemporaryDirectory() as tmp:
            port=free_port()
            env={**os.environ,"DATA_DIR":tmp,"MAX_OVERS":"1","SIMULATOR_ENABLED":"false",
                 "AI_API_KEY":"integration-fake-key","AI_BASE_URL":f"http://127.0.0.1:{provider.server_port}/v1",
                 "ADMIN_EMAIL":"admin@example.com","ADMIN_PASSWORD":"integration-password",
                 "JWT_SECRET":"mock-provider-test-not-for-production-123","REDIS_URL":""}
            proc=subprocess.Popen([sys.executable,"-m","uvicorn","backend.krikbuzz.main:app","--host","127.0.0.1","--port",str(port),"--log-level","warning"],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            try:
                async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}",trust_env=False) as client:
                    for _ in range(100):
                        try:
                            if (await client.get("/api/health")).status_code==200:break
                        except httpx.HTTPError:pass
                        await asyncio.sleep(.05)
                    login=await client.post("/api/auth/login",json={"email":"admin@example.com","password":"integration-password"})
                    self.assertEqual(login.status_code,200)
                    hdr={"Authorization":"Bearer "+login.json()["token"]}
                    async with websockets.connect(f"ws://127.0.0.1:{port}/ws?matchId=demo&since=0",proxy=None) as ws:
                        start=time.perf_counter()
                        r=await client.post("/api/matches/demo/simulate?result=4",headers=hdr)
                        self.assertEqual(r.status_code,200)
                        ball=json.loads(await asyncio.wait_for(ws.recv(),1))
                        self.assertEqual(ball["type"],"ball")
                        self.assertLess(time.perf_counter()-start,.45)
                        self.assertEqual(ball["state"]["runs"],4)
                        update=json.loads(await asyncio.wait_for(ws.recv(),2))
                        self.assertEqual(update["type"],"commentary");self.assertEqual(update["source"],"llm")
                        # Delayed model output is stored, and the legal-ball score remains untouched.
                        stored=(await client.get("/api/matches/demo/balls?since=0")).json()["balls"]
                        self.assertEqual(stored[0]["commentary_source"],"llm")
                        self.assertEqual(stored[0]["state"]["runs"],4)
                        question=await client.post("/api/matches/demo/ask",json={"question":"How quickly are they scoring?"})
                        self.assertIn("24.00",question.json()["answer"])
                        chat=await client.post("/api/matches/demo/chat",headers=hdr,json={"text":"go away forever"})
                        self.assertEqual(chat.status_code,422)
                        for i in range(5):
                            await client.post("/api/matches/demo/simulate?result=1",headers=hdr)
                        for _ in range(50):
                            summaries=(await client.get("/api/matches/demo")).json()["summaries"]
                            if summaries and summaries[0]["source"]=="llm":break
                            await asyncio.sleep(.1)
                        self.assertEqual(summaries[0]["source"],"llm")
                        self.assertEqual(len(summaries[0]["highlights"]),3)
                        self.assertEqual((await client.get("/api/features")).json()["ai_status"],"ready")
            finally:
                proc.terminate()
                try:proc.wait(timeout=5)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
                provider.shutdown();provider.server_close()
