"""Verify the deployed URL using actual fan connections (no admin token needed).

Usage: python scripts/checks/verify_cloud.py https://your-app.vercel.app
"""
import asyncio
import json
import sys
import time
from urllib.parse import urlsplit
import httpx
import websockets

async def main(base):
    base = base.rstrip("/")
    split = urlsplit(base)
    ws_url = ("wss" if split.scheme == "https" else "ws") + "://" + split.netloc + "/ws?matchId=demo&since="
    async with httpx.AsyncClient(base_url=base,timeout=30) as http:
        for path in ("/","/assets/js/app.js","/assets/css/style.css","/api/health","/api/features"):
            r = await http.get(path)
            r.raise_for_status()
        assert (await http.get("/api/health")).json() == {"status":"ok"}
        features = (await http.get("/api/features")).json()
        print("Features:",features)
        seq = (await http.get("/api/matches/demo")).json()["last_seq"]
        async def connect(since):
            return await websockets.connect(ws_url+str(since),open_timeout=30,max_size=2**22)
        async def receive(ws):
            while True:
                msg = json.loads(await asyncio.wait_for(ws.recv(),15))
                if msg.get("type") == "ball":
                    return msg, time.time()
        sockets = await asyncio.gather(*(connect(seq) for _ in range(50)))
        try:
            for expected in range(seq+1,seq+4):
                data = await asyncio.gather(*(receive(ws) for ws in sockets))
                assert all(ball["seq"]==expected for ball,_ in data), "Sequence gap"
                spread = max(t for _,t in data)-min(t for _,t in data)
                assert spread < 1, f"Client delivery spread {spread:.3f}s"
                print(f"seq {expected}: 50/50 clients; arrival spread {spread*1000:.1f} ms")
            await sockets[0].close()
            missed = []
            for _ in range(2):
                missed.append((await receive(sockets[1]))[0]["seq"])
            replay = await connect(seq+3)
            try:
                assert [(await receive(replay))[0]["seq"] for _ in missed] == missed
                print("PASS reconnect replay:", missed)
            finally:
                await replay.close()
        finally:
            await asyncio.gather(*(ws.close() for ws in sockets),return_exceptions=True)

if __name__ == "__main__":
    if len(sys.argv)!=2:
        raise SystemExit("Usage: python scripts/checks/verify_cloud.py https://your-app.vercel.app")
    asyncio.run(main(sys.argv[1]))
