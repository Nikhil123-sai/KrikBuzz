"""Exercise the Vercel entrypoint and traffic-driven simulation over real sockets."""
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import unittest

import httpx
import websockets
from .test_contract import free_port

class ServerlessTests(unittest.IsolatedAsyncioTestCase):
    async def test_connected_fan_simulator_and_replay(self):
        port = free_port()
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, "DATA_DIR": tmp, "DATABASE_URL": "", "VERCEL": "",
                   "MATCH_ON_DEMAND": "true", "SIMULATOR_ENABLED": "true",
                   "BALL_INTERVAL": "0.25", "AI_API_KEY": "", "REDIS_URL": "",
                   "ADMIN_EMAIL": "", "ADMIN_PASSWORD": "",
                   "JWT_SECRET": "serverless-local-test-secret-0123456789"}
            proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app:app",
                                     "--host", "127.0.0.1", "--port", str(port)],
                                    env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", trust_env=False) as client:
                    for _ in range(100):
                        try:
                            if (await client.get("/api/health")).status_code == 200:
                                break
                        except httpx.HTTPError:
                            pass
                        await asyncio.sleep(.05)
                    else:
                        self.fail("Vercel entrypoint failed to start")
                    await asyncio.sleep(.5)
                    self.assertEqual((await client.get("/api/matches/demo")).json()["last_seq"], 0)
                    self.assertEqual((await client.get("/api/features")).json()["simulation_mode"], "connected-fans")
                    url = f"ws://127.0.0.1:{port}/ws?matchId=demo&since="
                    async def next_ball(ws):
                        while True:
                            event = json.loads(await asyncio.wait_for(ws.recv(), 3))
                            if event["type"] == "ball":
                                return event
                    async with websockets.connect(url+"0",proxy=None) as a, websockets.connect(url+"0",proxy=None) as b:
                        x, y = await asyncio.gather(next_ball(a),next_ball(b))
                        self.assertEqual(x["seq"], y["seq"])
                        second = await next_ball(a)
                        self.assertEqual(second["seq"], x["seq"]+1)
                    await asyncio.sleep(.6)
                    paused = (await client.get("/api/matches/demo")).json()["last_seq"]
                    await asyncio.sleep(.5)
                    self.assertEqual((await client.get("/api/matches/demo")).json()["last_seq"],paused)
                    async with websockets.connect(url+"0",proxy=None) as replay:
                        self.assertEqual([(await next_ball(replay))["seq"] for _ in range(paused)], list(range(1,paused+1)))
                        self.assertEqual((await next_ball(replay))["seq"],paused+1)
            finally:
                proc.terminate()
                try: proc.wait(timeout=5)
                except subprocess.TimeoutExpired: proc.kill(); proc.wait()
