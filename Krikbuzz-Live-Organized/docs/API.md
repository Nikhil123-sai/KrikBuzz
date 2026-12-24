# API examples

Base URL: http://127.0.0.1:8000

Start the simulator and use the interactive Swagger UI at /docs, Postman or curl. The examples use bash quoting.

```bash
curl http://127.0.0.1:8000/api/health
curl -X POST http://127.0.0.1:8000/api/auth/signup \
  -H 'Content-Type: application/json' \
  -d '{"email":"fan@example.com","password":"example-long-password","name":"Fan"}'
```

Copy the returned token (not the user object) into your bearer header. Tokens expire after 24 hours.

```bash
curl http://127.0.0.1:8000/api/matches
curl 'http://127.0.0.1:8000/api/matches/demo/balls?since=2'
curl http://127.0.0.1:8000/api/matches/demo/leaderboard
```

Read the `next_prediction` object in the match response before submitting a prediction. Example only: the advertised window may advance before this example is executed.

```bash
curl -X POST http://127.0.0.1:8000/api/matches/demo/predictions \
  -H 'Authorization: Bearer YOUR_TOKEN' -H 'Content-Type: application/json' \
  -d '{"innings":1,"over":2,"bucket":"6-10"}'
curl -X POST http://127.0.0.1:8000/api/matches/demo/chat \
  -H 'Authorization: Bearer YOUR_TOKEN' -H 'Content-Type: application/json' \
  -d '{"text":"Great shot!"}'
curl -X POST http://127.0.0.1:8000/api/matches/demo/ask \
  -H 'Content-Type: application/json' \
  -d '{"question":"Who is the top scorer?"}'
```

WebSocket URL: `ws://127.0.0.1:8000/ws?matchId=demo&since=0` (use wss for HTTPS hosts).

Ball events include `type="ball"`, `seq` integer, `innings`, `over`, `result`, `runs`, `legal`, `wicket`, `batter`, `state`, `commentary`, `next_prediction`. Other event types: chat, leaderboard, commentary, summaries.

Errors: 401 missing/invalid auth, 403 non-admin simulate, 404 unknown match, 409 duplicate or locked prediction, 422 validation/moderation failure, 429 chat rate limit.

Additional endpoints:
- GET /api/features: AI configuration/status, push public key (if configured),
  Redis configuration flag. Never exposes private keys.
- POST /api/push/subscribe and /api/push/unsubscribe: bearer-protected standard
  browser subscription JSON with endpoint, keys and optional expirationTime.
- GET /api/matches/demo contains an epoch ID (database identity) to recover
  correctly if a replacement DB starts at sequence 1.
- Ball snapshots include published_at and commentary_source. Async commentary
  events may include source "llm" or "facts". Client applies them by seq.
