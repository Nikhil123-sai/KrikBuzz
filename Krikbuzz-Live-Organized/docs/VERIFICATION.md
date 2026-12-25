# Vercel edition — verification

Python 3.12, actual local Uvicorn processes with network WebSockets.
The final suite completed 25/25 tests in 18.629 seconds.

| Check | Observed result |
|---|---|
| 50 clients, five deliveries, one process | 58.2 ms maximum; 37.7 ms mean |
| 50 clients, five deliveries, two processes | 38.6 ms maximum; 33.4 ms mean |
| Vercel app.py entrypoint, fan-driven simulation | Passed with local SQLite |
| Reconnection / ordered history | Passed |
| Authentication, admin authorization, prediction locking/scoring | Passed |
| Chat and rate limits | Passed |
| Grounded mock HTTP AI / non-blocking commentary | Passed |
| Frontend, asset URLs, JS syntax | Passed |
| PostgreSQL driver and remote DB | Not run; dependency unavailable in workspace; CI workflow included |
| Public Vercel URL and Redis pub/sub | Not run |
| Browser interactive checks | Blocked: installed Chromium launcher has no executable |
| Real Groq, push delivery, production load | Not verified |

The database and transport measurements above are local SQLite measurements,
not a guarantee of performance on the public internet. The cloud PostgreSQL
path must pass the dedicated PostgreSQL CI job and then be verified on Vercel.

To check a deployed project from your own computer:
```cmd
.venv\Scripts\python.exe scripts\checks\verify_cloud.py https://YOUR-APP.vercel.app
```

That checker opens 50 real WebSocket connections, checks equal ordered
delivery sequences and measures client arrival spread (not absolute server-to-client
latency), then deliberately reconnects one client and verifies missed balls.

## Captured local runtime output

```text
HEALTH: {"status": "ok"}
FRONTEND HTTP: 200
CSS HTTP: 200
FEATURES: {"ai_configured": false, "ai_status": "not_configured", "push_public_key": "", "redis_configured": false, "database": "sqlite", "simulation_mode": "connected-fans"}
BALL: {"seq": 1, "result": "1", "team": "MUM", "score": "1/0", "overs": "0.1", "run_rate": 6.0, "commentary": "A. Mehta adds a single."}
BALL: {"seq": 2, "result": "1", "team": "MUM", "score": "2/0", "overs": "0.2", "run_rate": 6.0, "commentary": "R. Patel adds a single."}
BALL: {"seq": 3, "result": "0", "team": "MUM", "score": "2/0", "overs": "0.3", "run_rate": 4.0, "commentary": "Dot ball for A. Mehta."}
BALL: {"seq": 4, "result": "1", "team": "MUM", "score": "3/0", "overs": "0.4", "run_rate": 4.5, "commentary": "A. Mehta adds a single."}
ASK: {"answer": "Current innings top scorer: A. Mehta with 2 runs."}
REPLAY after 1: [2, 3, 4]
```
