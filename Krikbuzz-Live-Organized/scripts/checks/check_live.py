"""Read-only smoke/load check for your own deployed instance.

Usage: python scripts/checks/check_live.py https://your-deployment.example --clients 50
This checks natural simulator deliveries, not an admin-triggered ball.
"""
import argparse
import asyncio
import json
import time
from urllib.parse import urlsplit
import httpx
import websockets

async def check(url, clients, deliveries):
    base=url.rstrip("/")
    parts=urlsplit(base)
    ws_base=("wss" if parts.scheme=="https" else "ws")+"://"+parts.netloc+parts.path
    async with httpx.AsyncClient(timeout=15,trust_env=False) as http:
        response=await http.get(base+"/api/health")
        response.raise_for_status()
        assert response.json()=={"status":"ok"}
        match=(await http.get(base+"/api/matches/demo")).json()
        since=match["last_seq"]
    sockets=await asyncio.gather(*(websockets.connect(
        f"{ws_base}/ws?matchId=demo&since={since}",proxy=None) for _ in range(clients)))
    async def receive(ws):
        while True:
            event=json.loads(await asyncio.wait_for(ws.recv(),15))
            if event["type"]=="ball":
                return event["seq"],time.perf_counter()
    try:
        for expected in range(since+1,since+deliveries+1):
            arrivals=await asyncio.gather(*(receive(ws) for ws in sockets))
            assert all(seq==expected for seq,_ in arrivals),arrivals
            times=[t for _,t in arrivals]
            spread=(max(times)-min(times))*1000
            print(f"Delivery {expected}: {len(arrivals)} clients, arrival spread {spread:.1f} ms")
            assert spread<1000,"Fan-out arrival spread exceeded 1 second"
        print("PASS: all clients received every requested sequence in order.")
        print("Arrival spread is not server-to-client latency; synchronize clocks for that measurement.")
    finally:
        await asyncio.gather(*(ws.close() for ws in sockets),return_exceptions=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("--clients",type=int,default=50)
    parser.add_argument("--deliveries",type=int,default=5)
    args=parser.parse_args()
    if not 1<=args.clients<=50 or args.deliveries<1:
        parser.error("Use 1–50 clients and at least 1 delivery")
    asyncio.run(check(args.url,args.clients,args.deliveries))
