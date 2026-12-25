import asyncio
import contextlib
import json
import logging
import re
import time
from pathlib import Path
from fastapi import FastAPI, Depends, HTTPException, Header, Query, WebSocket, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict
from typing import Literal
from backend.krikbuzz.services import ai
from backend.krikbuzz.core import config
from backend.krikbuzz.storage import store
from backend.krikbuzz.storage.db import connect, init_db, close_db, IntegrityError
from backend.krikbuzz.match.engine import deliver, random_outcome
from backend.krikbuzz.realtime.hub import Hub
from backend.krikbuzz.realtime.relay import Relay
from backend.krikbuzz.services import push
from backend.krikbuzz.core.security import hash_password, verify_password, issue_token, decode_token, get_secret

log=logging.getLogger("krikbuzz")
hub=Hub()
relay=Relay(hub)
jobs=set()
ai_slots=asyncio.Semaphore(3)

def public_user(row):
    return {key:row[key] for key in ("id","email","name","role")}

def current_user(authorization: str | None=Header(default=None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401,"Bearer token required")
    user_id=decode_token(authorization[7:])
    with connect() as conn:
        row=conn.execute("SELECT * FROM users WHERE id=?",(user_id,)).fetchone()
    if not row: raise HTTPException(401,"Invalid or expired token")
    return public_user(row)

def require_admin(user=Depends(current_user)):
    if user["role"]!="admin": raise HTTPException(403,"Admin only")
    return user

def check_match(match_id):
    if match_id!="demo": raise HTTPException(404,"Match not found")

def task(coro):
    job=asyncio.create_task(coro)
    jobs.add(job)
    def done(t):
        jobs.discard(t)
        if not t.cancelled() and t.exception():
            log.error("Background task failed: %s",t.exception())
    job.add_done_callback(done)

async def refine_commentary(ball):
    if not config.AI_API_KEY:
        return
    async with ai_slots:
        line, source=await ai.commentary_with_source(ball)
    async with hub.lock:
        with connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            updated={**ball,"commentary":line,"commentary_source":source}
            conn.execute("UPDATE balls SET payload=? WHERE match_id='demo' AND seq=?",
                         (json.dumps(updated),ball["seq"]))
            store.append_event(conn,{"type":"commentary","seq":ball["seq"],"commentary":line,"source":source})
    relay.signal()

async def refine_summary(innings):
    if not config.AI_API_KEY:
        return
    with connect() as conn:
        summary=next((s for s in store.summaries(conn) if s["innings"]==innings),None)
    if not summary:return
    async with ai_slots:
        updated=await ai.innings_summary(summary)
    if updated["source"]!="llm":return
    async with hub.lock:
        with connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("INSERT INTO innings_highlights VALUES(?,?) ON CONFLICT(innings) DO UPDATE SET payload=excluded.payload",(innings,json.dumps(updated)))
            store.append_event(conn,{"type":"summaries","summaries":store.summaries(conn)})
    relay.signal()

def persist_ball(outcome, automatic):
    with connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if automatic:
            # One simulator across all workers sharing the database. Take the next tick
            # in the same write transaction that persists its delivery.
            row=conn.execute("SELECT value FROM meta WHERE key='sim_tick'").fetchone()
            now=time.time()
            if row and now-float(row[0])<config.BALL_INTERVAL*.95:
                return None
            conn.execute("INSERT INTO meta VALUES('sim_tick',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(str(now),))
        last=store.latest(conn)
        ball=deliver(last["state"] if last else None,(last["seq"] if last else 0)+1,outcome or random_outcome())
        ball["next_prediction"]=store.prediction_window(ball)
        ball["commentary_source"]="facts"
        ball["published_at"]=time.time()
        store.save_ball(conn,ball)
        store.append_event(conn,ball)
        if ball["over_complete"] or ball["state"]["ended"]:
            store.append_event(conn,{"type":"leaderboard","leaderboard":store.leaderboard(conn)})
        if ball["state"]["ended"]:
            store.append_event(conn,{"type":"summaries","summaries":store.summaries(conn)})
    return ball

async def create_ball(outcome=None, automatic=False):
    async with hub.lock:
        ball=await asyncio.to_thread(persist_ball,outcome,automatic)
    if ball is None:
        return None
    relay.signal()
    task(refine_commentary(ball))
    if ball["state"]["ended"]:task(refine_summary(ball["innings"]))
    if ball["wicket"]:task(push.send_wicket(ball))
    return ball

async def simulate_forever():
    while True:
        await asyncio.sleep(config.BALL_INTERVAL)
        try:
            if not config.ON_DEMAND or hub.clients:
                await create_ball(automatic=True)
        except Exception:
            log.exception("Simulator delivery failed; retrying on next tick")

@contextlib.asynccontextmanager
async def lifespan(app):
    init_db()
    # Serialize secret creation and admin bootstrap across shared workers.
    with connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        get_secret()
        if config.ADMIN_EMAIL and config.ADMIN_PASSWORD:
            if len(config.ADMIN_PASSWORD)<12:
                raise RuntimeError("ADMIN_PASSWORD must be at least 12 characters")
            existing=conn.execute("SELECT role FROM users WHERE email=?",(config.ADMIN_EMAIL,)).fetchone()
            if existing and existing["role"]!="admin":
                raise RuntimeError("Admin email already belongs to a fan; choose a different address")
            if not existing:
                conn.execute("INSERT INTO users(email,name,password_hash,role) VALUES(?,?,?,'admin')",
                    (config.ADMIN_EMAIL,config.ADMIN_NAME,hash_password(config.ADMIN_PASSWORD)))
    await relay.start()
    sim=asyncio.create_task(simulate_forever()) if config.SIMULATOR_ENABLED else None
    try:
        yield
    finally:
        if sim: sim.cancel()
        for job in list(jobs):job.cancel()
        await asyncio.gather(*list(jobs),*([sim] if sim else []),return_exceptions=True)
        await relay.close()
        close_db()

app=FastAPI(title="Krikbuzz Live",version="2.0.0",lifespan=lifespan)

@app.middleware("http")
async def security_headers(request, call_next):
    response=await call_next(request)
    response.headers["X-Content-Type-Options"]="nosniff"
    response.headers["Referrer-Policy"]="no-referrer"
    response.headers["X-Frame-Options"]="DENY"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"]="no-store"
    if request.url.path=="/":
        response.headers["Content-Security-Policy"]="default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self' ws: wss:; frame-ancestors 'none'"
    return response

class Input(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
class Signup(Input):
    email:str=Field(min_length=3,max_length=254)
    name:str=Field(min_length=1,max_length=60)
    password:str=Field(min_length=8,max_length=128)
class Login(Input):
    email:str=Field(min_length=3,max_length=254)
    password:str=Field(min_length=1,max_length=128)
class Prediction(Input):
    innings:int=Field(ge=1)
    over:int=Field(ge=1)
    bucket:Literal["0-5","6-10","11+"]
class Chat(Input):
    text:str=Field(min_length=1,max_length=400)
class Ask(Input):
    question:str=Field(min_length=1,max_length=300)

@app.get("/api/health")
def health(): return {"status":"ok"}

@app.post("/api/auth/signup",status_code=201)
def signup(body:Signup,request:Request):
    if not store.claim_request("signup",request.client.host,15,60):raise HTTPException(429,"Too many signup attempts")
    email=body.email.lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email):
        raise HTTPException(422,"Enter a valid email address")
    try:
        password_hash=hash_password(body.password)
        with connect() as conn:
            uid=conn.execute("INSERT INTO users(email,name,password_hash) VALUES(?,?,?) RETURNING id",
                (email,body.name,password_hash)).fetchone()[0]
            row=conn.execute("SELECT * FROM users WHERE id=?",(uid,)).fetchone()
    except IntegrityError:
        raise HTTPException(409,"Email already registered")
    return {"token":issue_token(uid),"user":public_user(row)}

@app.post("/api/auth/login")
def login(body:Login,request:Request):
    if not store.claim_request("login",request.client.host,30,60):raise HTTPException(429,"Too many login attempts")
    with connect() as conn:
        row=conn.execute("SELECT * FROM users WHERE email=?",(body.email.lower(),)).fetchone()
    if not row or not verify_password(body.password,row["password_hash"]):
        raise HTTPException(401,"Invalid email or password")
    return {"token":issue_token(row["id"]),"user":public_user(row)}

@app.get("/api/matches")
def matches(): return [store.match_details()]

@app.get("/api/matches/{match_id}")
def match(match_id:str):
    check_match(match_id)
    return store.match_details()

@app.get("/api/matches/{match_id}/balls")
def balls(match_id:str,since:int=Query(0,ge=0,le=2**63-1)):
    check_match(match_id)
    return {"balls":store.balls_since(since)}

@app.get("/api/matches/{match_id}/leaderboard")
def leaderboard(match_id:str):
    check_match(match_id)
    with connect() as conn: return {"leaderboard":store.leaderboard(conn)}

@app.get("/api/matches/{match_id}/predictions")
def predictions(match_id:str,user=Depends(current_user)):
    check_match(match_id)
    with connect() as conn:
        return {"predictions":[dict(r) for r in conn.execute(
            "SELECT innings,over,bucket,points,voided FROM predictions WHERE match_id=? AND user_id=? ORDER BY innings DESC,over DESC LIMIT 50",(match_id,user["id"]))]}

@app.post("/api/matches/{match_id}/predictions",status_code=201)
async def predict(match_id:str,body:Prediction,user=Depends(current_user)):
    check_match(match_id)
    if body.over>config.MAX_OVERS: raise HTTPException(422,"Invalid over")
    async with hub.lock:
        with connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            last=store.latest(conn)
            if {"innings":body.innings,"over":body.over}!=store.prediction_window(last):
                raise HTTPException(409,"Prediction window is locked or not yet open")
            try:
                conn.execute("INSERT INTO predictions(match_id,user_id,innings,over,bucket) VALUES(?,?,?,?,?)",
                         (match_id,user["id"],body.innings,body.over,body.bucket))
            except IntegrityError:
                raise HTTPException(409,"You already predicted this over")
            store.append_event(conn,{"type":"leaderboard","leaderboard":store.leaderboard(conn)})
    relay.signal()
    return {"innings":body.innings,"over":body.over,"bucket":body.bucket,"points":None}

@app.get("/api/matches/{match_id}/chat")
def chat_history(match_id:str):
    check_match(match_id)
    return {"messages":store.chat_history()}

@app.post("/api/matches/{match_id}/chat",status_code=201)
async def chat(match_id:str,body:Chat,user=Depends(current_user)):
    check_match(match_id)
    if not store.claim_request("chat",str(user["id"]),5,10):
        raise HTTPException(429,"Slow down: 5 messages per 10 seconds")
    if not await ai.moderate(body.text):
        if config.AI_API_KEY and ai.provider_status in ("unavailable", "invalid_output") and not ai.offensive(body.text):
            raise HTTPException(503,"Chat moderation unavailable. Please retry shortly.")
        raise HTTPException(422,"Message blocked by moderation")
    async with hub.lock:
        with connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if store.chat_rate(conn,user["id"])>=5: raise HTTPException(429,"Slow down: 5 messages per 10 seconds")
            created=time.time()
            cid=conn.execute("INSERT INTO chat(match_id,user_id,text,created) VALUES(?,?,?,?) RETURNING id",
                (match_id,user["id"],body.text,created)).fetchone()[0]
            message={"id":cid,"user_id":user["id"],"name":user["name"],"text":body.text,"created":created}
            store.append_event(conn,{"type":"chat","message":message})
    relay.signal()
    return message

@app.post("/api/matches/{match_id}/ask")
async def ask(match_id:str,body:Ask,request:Request):
    check_match(match_id)
    if not store.claim_request("ask",request.client.host,25,10):raise HTTPException(429,"Too many questions; try again shortly")
    with connect() as conn:
        last=store.latest(conn); summaries=store.summaries(conn)
    return {"answer":await ai.answer(body.question,last["state"] if last else None,last,summaries)}

@app.post("/api/matches/{match_id}/simulate")
async def simulate(match_id:str,user=Depends(require_admin),result:Literal["0","1","2","3","4","6","W","WD","NB"]|None=None):
    check_match(match_id)
    return await create_ball(result)

@app.websocket("/ws")
async def websocket(ws:WebSocket,matchId:str="demo",since:int=0):
    if matchId!="demo" or not 0 <= since <= 2**63-1:
        await ws.close(code=1008); return
    await ws.accept()
    async with hub.lock:
        with connect() as conn:
            conn.execute("BEGIN")
            cursor=store.event_cursor(conn)
            through=conn.execute("SELECT COALESCE(MAX(seq),0) FROM balls WHERE match_id='demo'").fetchone()[0]
        if config.ON_DEMAND and not hub.clients:
            relay.cursor=cursor  # no live consumers need the older outbox rows
        queue=hub.subscribe()
    async def writer():
        position = since
        while position < through:
            page = await asyncio.to_thread(store.replay_page, position, through)
            if not page:
                await ws.close(code=1013, reason="History unavailable")
                return
            for payload in page:
                await ws.send_text(payload)
            position = json.loads(page[-1])["seq"]
            await asyncio.sleep(0)
        while True:
            item=await queue.get()
            if item is None:
                await ws.close(code=1013,reason="Slow consumer; reconnect using last sequence")
                return
            event_id,event=item
            if event_id<=cursor:continue
            if event["type"]=="ball" and event["seq"]<=since:continue
            await ws.send_json(event)
    async def reader():
        while True:
            await ws.receive_text()
    tasks=[asyncio.create_task(writer()),asyncio.create_task(reader())]
    try:
        done, pending = await asyncio.wait(tasks, timeout=270 if config.VERCEL else None,
                                           return_when=asyncio.FIRST_COMPLETED)
        if not done:
            await ws.close(code=1012, reason="Reconnect to resume live match")
    finally:
        hub.unsubscribe(queue)
        for t in tasks:t.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)

@app.get("/api/features")
def features():
    return {"ai_configured":bool(config.AI_API_KEY),"ai_status":ai.provider_status,
            "push_public_key":config.PUSH_PUBLIC_KEY if push.available() else "",
            "redis_configured":bool(config.REDIS_URL),
            "database":"postgresql" if config.DATABASE_URL else "sqlite",
            "simulation_mode":"connected-fans" if config.ON_DEMAND else "continuous"}

class PushSubscription(Input):
    endpoint:str=Field(max_length=2048)
    keys:dict[str,str]
    expirationTime:float|None=None

@app.post("/api/push/subscribe",status_code=201)
def subscribe_push(body:PushSubscription,user=Depends(current_user)):
    if not push.available():raise HTTPException(503,"Background push is not configured")
    data=body.model_dump()
    if not push.valid_subscription(data):raise HTTPException(422,"Unsupported push subscription")
    with connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        count=conn.execute("SELECT COUNT(*) FROM push_subscriptions WHERE user_id=?",(user["id"],)).fetchone()[0]
        if count>=5 and not conn.execute("SELECT 1 FROM push_subscriptions WHERE endpoint=? AND user_id=?",(body.endpoint,user["id"])).fetchone():
            raise HTTPException(429,"Maximum 5 subscribed devices")
        conn.execute("INSERT INTO push_subscriptions VALUES(?,?,?) ON CONFLICT(endpoint) DO UPDATE SET user_id=excluded.user_id,payload=excluded.payload",(body.endpoint,user["id"],json.dumps(data)))
    return {"subscribed":True}

@app.post("/api/push/unsubscribe")
def unsubscribe_push(body:PushSubscription,user=Depends(current_user)):
    with connect() as conn:
        conn.execute("DELETE FROM push_subscriptions WHERE endpoint=? AND user_id=?",(body.endpoint,user["id"]))
    return {"subscribed":False}

@app.get("/")
def index(): return FileResponse(config.FRONTEND/"index.html")

@app.get("/sw.js")
def service_worker(): return FileResponse(config.FRONTEND/"sw.js",media_type="application/javascript")

@app.get("/manifest.webmanifest")
def manifest(): return FileResponse(config.FRONTEND/"manifest.webmanifest",media_type="application/manifest+json")

app.mount("/assets",StaticFiles(directory=config.FRONTEND/"assets"),name="assets")
