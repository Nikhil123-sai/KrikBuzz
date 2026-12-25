"""Match queries and atomic persistence."""
import json
import time
from backend.krikbuzz.storage.db import connect
from backend.krikbuzz.core.config import MAX_OVERS
from backend.krikbuzz.match.engine import prediction_points, initial_state, progression, TEAMS

def latest(conn):
    row=conn.execute("SELECT payload FROM balls WHERE match_id='demo' ORDER BY seq DESC LIMIT 1").fetchone()
    return json.loads(row[0]) if row else None

def balls_since(since, conn=None):
    if conn is None:
        with connect() as db:
            return balls_since(since, db)
    return [json.loads(r[0]) for r in conn.execute(
        "SELECT payload FROM balls WHERE match_id='demo' AND seq>? ORDER BY seq",(since,))]

def append_event(conn, event):
    event_id = conn.execute("INSERT INTO events(payload) VALUES(?) RETURNING id", (json.dumps(event),)).fetchone()[0]
    # Only relay records expire. Ball history remains replayable indefinitely.
    if event_id % 512 == 0:
        conn.execute("DELETE FROM events WHERE id<=?", (event_id-8192,))

def event_cursor(conn):
    return conn.execute("SELECT COALESCE(MAX(id),0) FROM events").fetchone()[0]

def events_after(cursor):
    with connect() as conn:
        return [(r["id"],json.loads(r["payload"])) for r in conn.execute(
            "SELECT id,payload FROM events WHERE id>? ORDER BY id LIMIT 500",(cursor,))]

def epoch(conn):
    return conn.execute("SELECT value FROM meta WHERE key='epoch'").fetchone()[0]

def claim_request(scope,subject,limit,window):
    # Transactional, durable limiter shared across every local API instance.
    now=time.time()
    with connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DELETE FROM request_limits WHERE created<?",(now-120,))
        count=conn.execute("SELECT COUNT(*) FROM request_limits WHERE scope=? AND subject=? AND created>?",
                           (scope,subject,now-window)).fetchone()[0]
        if count>=limit:
            return False
        conn.execute("INSERT INTO request_limits VALUES(?,?,?)",(scope,subject,now))
        return True

def leaderboard(conn):
    return [dict(r) for r in conn.execute("""
        SELECT u.id AS user_id,u.name,COALESCE(SUM(p.points),0) AS points,
               SUM(CASE WHEN p.points IS NOT NULL AND p.voided=0 THEN 1 ELSE 0 END) AS scored,COUNT(p.user_id) AS predictions
        FROM predictions p JOIN users u ON u.id=p.user_id
        WHERE p.match_id='demo' GROUP BY u.id,u.name
        ORDER BY points DESC,scored DESC,u.id ASC LIMIT 100
    """)]

def prediction_window(last):
    return progression(last["state"] if last else None,last)

def summaries(conn):
    rows=conn.execute("SELECT payload FROM balls WHERE match_id='demo' AND json_extract(payload,'$.state.ended')=1 ORDER BY seq DESC LIMIT 4")
    output=[]
    for row in rows:
        b=json.loads(row[0]); s=b["state"]
        top=max(s["batters"].items(),key=lambda item:item[1]["runs"])
        highlights=[f"{s['team']} finished at {s['runs']}/{s['wickets']} in {s['overs']} overs.",
                    f"Top batter: {top[0]} ({top[1]['runs']} runs).",
                    f"Final run rate: {s['run_rate']:.2f}."]
        stored=conn.execute("SELECT payload FROM innings_highlights WHERE innings=?",(s["innings"],)).fetchone()
        output.append(json.loads(stored[0]) if stored else {"innings":s["innings"],"highlights":highlights,"text":" ".join(highlights),"source":"facts"})
    return output

def match_details():
    with connect() as conn:
        conn.execute("BEGIN")
        last=latest(conn)
        return {"id":"demo","name":"Mumbai Mavericks vs Delhi Dynamos","status":"live",
          "teams":TEAMS,"max_overs":MAX_OVERS,"state":last["state"] if last else initial_state(),
          "epoch":epoch(conn),"last_seq":last["seq"] if last else 0,"next_prediction":prediction_window(last),
          "summaries":summaries(conn)}

def save_ball(conn, ball):
    conn.execute("INSERT INTO balls(match_id,seq,innings,over,payload) VALUES('demo',?,?,?,?)",
                 (ball["seq"],ball["innings"],ball["over"],json.dumps(ball)))
    if ball["over_complete"] or ball["state"]["ended"]:
        rows=conn.execute("SELECT user_id,bucket FROM predictions WHERE match_id='demo' AND innings=? AND over=? AND points IS NULL",
                          (ball["innings"],ball["over"])).fetchall()
        for row in rows:
            conn.execute("UPDATE predictions SET points=? WHERE match_id='demo' AND innings=? AND over=? AND user_id=?",
                (prediction_points(row["bucket"],ball["over_runs"]),ball["innings"],ball["over"],row["user_id"]))

    if ball["state"]["ended"]:
        # A chase or all-out can finish before a predicted future over starts.
        conn.execute("UPDATE predictions SET voided=1 WHERE match_id='demo' AND innings=? AND over>? AND points IS NULL",
                     (ball["innings"],ball["over"]))

def chat_history():
    with connect() as conn:
        rows=conn.execute("""SELECT c.id,c.text,c.created,u.name,u.id AS user_id
        FROM chat c JOIN users u ON u.id=c.user_id WHERE c.match_id='demo' ORDER BY c.id DESC LIMIT 100""").fetchall()
        return [dict(r) for r in reversed(rows)]

def chat_rate(conn,user_id):
    return conn.execute("SELECT COUNT(*) FROM chat WHERE user_id=? AND created>?",
                        (user_id,time.time()-10)).fetchone()[0]


def replay_page(after, through, size=128):
    """Freeze the sequence boundary, without retaining all history per socket."""
    with connect() as conn:
        return [row[0] for row in conn.execute(
            "SELECT payload FROM balls WHERE match_id='demo' AND seq>? AND seq<=? ORDER BY seq LIMIT ?",
            (after, through, size),
        )]
