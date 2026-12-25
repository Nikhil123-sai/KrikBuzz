# Krikbuzz Live — Vercel edition

An always-live, simulated cricket match centre with persistent balls, users,
predictions, chat and scored innings. The fictional Mumbai Mavericks and
Delhi Dynamos play six-over innings in a continuous loop.

## Deploy on Vercel (frontend + backend together)

This edition has a root `app.py` and `vercel.json` using the FastAPI
framework integration and native WebSockets. No frontend build is needed.

1. Extract the archive into a clean folder, open the folder containing
   `app.py`, `vercel.json`, `requirements.txt` and `run.cmd`, and push its
   **contents** to GitHub (not the ZIP). Do not commit `.env` or local data.
2. In the Vercel dashboard, Add New → Project, import the repository.
   Select FastAPI as the framework, project root `./`, and leave build and
   install commands at their framework defaults.
3. In Marketplace / Storage, provision a PostgreSQL database (e.g. Neon)
   and connect it to the project and its Production environment.
   Use its pooled PostgreSQL connection string as `DATABASE_URL`.
4. Configure the following environment variables in Vercel Project Settings.
   Use a different database and secret for Preview deployments.

| Name | Value |
|---|---|
| DATABASE_URL | Connection string injected by Neon or provided by your Postgres host |
| JWT_SECRET | New random secret, at least 32 characters |
| AI_API_KEY | Fresh private Groq API key |
| AI_BASE_URL | https://api.groq.com/openai/v1 |
| AI_MODEL | llama-3.1-8b-instant (or another supported model) |
| BALL_INTERVAL | 2.5 |
| MATCH_ON_DEMAND | true |
| ADMIN_EMAIL | Your administrator email (optional) |
| ADMIN_PASSWORD | Long unique admin password, at least 12 characters (optional) |

Generate JWT_SECRET locally: `python -c "import secrets; print(secrets.token_hex(32))"`.
5. Deploy or redeploy after setting environment variables. Open the Vercel URL.
   Check `/api/health`, `/api/features` (database should be postgresql),
   `/docs`, and the home page. Watch the delivery number change every ~2.5s.
   Native WebSocket endpoint is `wss://YOUR-DOMAIN/ws?matchId=demo&since=0`.
6. Use your production URL to repeat the 50-client load test and check replay.
   Disable Vercel deployment protection on the public evaluation URL if applicable.

### Vercel simulation and persistence

The PostgreSQL database is the source of truth. A transaction-scoped advisory
lock serializes simulator ticks and prediction windows across instances.
The durable outbox permits fan-out across separate functions, with Redis
optional. On Vercel, automatic deliveries run while at least one socket is
connected. The WebSocket is closed gracefully at 270s (under the configured
300s function limit) and the client reconnects with the last seen sequence.
When no fans remain connected the match pauses. **This is not a true
always-running deployment**. For the company's strict always-live criterion,
run an independent Uvicorn instance on an always-on worker/server with the
same DATABASE_URL, JWT_SECRET, BALL_INTERVAL, MAX_OVERS and AI credentials,
and MATCH_ON_DEMAND=false. It can share the same database with Vercel. The
transactional tick lock prevents double delivery generation. Configure
SIMULATOR_ENABLED=false on Vercel if only the independent worker should
produce balls. Without a dedicated worker, deliveries are not generated
during periods with no connected fan.

SQLite remains available for local development; a Vercel environment without
DATABASE_URL or a secure JWT_SECRET fails explicitly instead of using
temporary storage. The production PostgreSQL CI job is defined in
.github/workflows/postgres.yml and needs to run on GitHub. The remote
PostgreSQL path and actual Vercel deployment require a live verification.

See also:
- https://vercel.com/docs/frameworks/backend/fastapi
- https://vercel.com/docs/functions/websockets
- https://vercel.com/docs/storage

## Run locally on Windows

1. Extract this ZIP. Open the **Krikbuzz-Live-Vercel** folder (the folder containing
   `run.cmd`) in VS Code.
2. Open a Command Prompt terminal. Run `configure.cmd` to safely enter a **new**
   Groq key (optional for deterministic demo) and generate a private signing
   secret. It writes the correct local `.env`. Never share or commit that file.
3. Run:

```cmd
run.cmd
```

Visit **http://127.0.0.1:8000**. Swagger is at **http://127.0.0.1:8000/docs**.

On macOS/Linux: `python3 scripts/setup/configure.py`, then `sh scripts/launch/run.sh`.
Python 3.12 recommended. No frontend build is required. The server bowls
automatically every 2.5 seconds.

## AI setup

Get a fresh Groq API key at https://console.groq.com/keys. **Revoke any keys
previously shared or included in an archive.** After the first run:

```cmd
.venv\Scripts\python.exe scripts\checks\check_ai.py
```

The health check makes one real request and never prints your credential. If
the provider fails, check the model, quota, access and network. `/api/features`
reports whether AI is configured and its latest status without returning secrets.
The app displays AI status and labels AI-refined commentary/highlights.

The default model is configurable through `AI_MODEL`; use one that your provider
currently supports. The LLM combines an opening and finish from verified delivery facts.
Only valid combinations reach the feed. The model ranks three innings highlights. Q&A uses deterministic intent recognition or
model-classified intent and formats the numbers from the stored match. It never
asks the model to invent a score. Chat is moderated by the model plus a lexical
filter; configured moderation fails closed on provider failure. Without a key,
factual commentary and grounded answers still work, and the lexical filter is a
limited fallback, not full AI moderation.

## Core features

- Legal-ball overs, extras, wickets, strike, scoring/rate, persistent sequenced
  history and continuous innings.
- Expiring signed bearer tokens, scrypt password hashing, server-side roles,
  durable auth/chat/ask rate limits. Configure an admin in your private .env
  with a unique `ADMIN_EMAIL` and `ADMIN_PASSWORD` (minimum 12 characters).
- Every delivery and its live events committed atomically; replay and live
  handoff from a shared durable event outbox. Slow sockets reconnect.
- One prediction per fan/over; the first ball, including an illegal one, locks
  the over; correct +10 points, adjacent +3, unplayed overs voided.
- Live chat, leaderboard, offline cached scorecard, install icons, keyboard
  tabs, supported-browser voice input and optional background wicket push.
- Automated tests, CI, Docker, Render blueprint and public smoke checker.

## Tests

```cmd
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Tests run isolated temporary DBs, real localhost HTTP/WS servers, 50 clients,
two API processes, replay, moderation, prediction settlement, persistence,
and a local mock HTTP LLM. The mock test verifies actual integration without
requiring a secret or making external calls. See docs/VERIFICATION.md.

To run the actual browser check:

```cmd
.venv\Scripts\python.exe -m pip install playwright
.venv\Scripts\python.exe -m playwright install chromium
.venv\Scripts\python.exe scripts\checks\check_ui.py
```

This checks rendered mobile/desktop widths, signup, prediction, chat, ask,
keyboard tabs, offline cache and reconnect. CI also runs it. See docs/VERIFICATION.md for test coverage.

## Deployment

**Render blueprint:** push the source folder contents (not a parent directory
or ZIP) to GitHub. In Render choose New → Blueprint and select the repo. The
included blueprint uses a single non-sleeping paid service with persistent
disk. Before accepting a plan review the cost. Configure a new API key and
admin credentials via environment variables, never through the repository.
Once healthy, take the service URL for the submission.

```cmd
.venv\Scripts\python.exe scripts\checks\check_live.py https://YOUR-SERVICE.onrender.com --clients 50
```

Run the public website smoke test against a deployment you own. Local timings
are not proof of internet latency. Keep SQLite on its persistent volume;
ephemeral hosting cannot guarantee restart durability.

**Docker single service:** `docker compose -f deployment/docker/compose.yaml up --build`.
**Docker two API instances plus Redis:** `docker compose -f deployment/docker/compose.scale.yaml up --build`.
Then open http://127.0.0.1:8000 and http://127.0.0.1:8001. Both instances
share the same **local host** persistent volume, and Redis pub/sub wakes the
durable outbox relay on each node. A transaction-backed simulator lease
prevents duplicate automatic ticks. The polling fallback works if Redis
messages are lost. Multi-instance network tests passed in polling mode;
actual Redis/container operation still needs to be checked (CI supplies a Redis
service). The local shared SQLite file is not suitable for multiple hosts.
For multi-host production set DATABASE_URL to shared Postgres and optionally use Redis as the wake-up broker.

## Bonus features

- PWA shell and cached last-known scoreboard: online/offline label, no stale
  authenticated API cache, PNG app icons; browser smoke test included.
- Voice Ask the Match: opt-in Web Speech API on supported browsers; unsupported
  browsers keep text input available.
- Background Web Push: run `enable-extras.cmd` then
  `.venv\Scripts\python.exe scripts\setup\create_push_keys.py`. Follow its printed
  local configuration instructions. The private VAPID key file is generated
  in ignored data/. Use the configured service over HTTPS (localhost is also
  a secure context). Sign in and enable alerts from the footer. The server
  validates push gateway destinations, stores subscriptions and sends wickets
  independently of live feed. Without Web Push config only an open/hidden
  tab can show alerts. Real Web Push has not been tested with a browser gateway.
- AI innings highlights: three verified highlights ordered by the configured
  model after innings ends, deterministic fallback, persistent and broadcast.

## File organization

```
Krikbuzz-Live-Vercel/
├── backend/
│   └── krikbuzz/
│       ├── main.py           # FastAPI entry point and API routes
│       ├── core/             # configuration, passwords, tokens
│       ├── match/            # cricket rules, scoring, predictions
│       ├── storage/          # SQLite/PostgreSQL schema and queries
│       ├── realtime/         # WebSocket hub and event relay
│       └── services/         # AI commentary, moderation and push
├── frontend/
│   ├── index.html            # match centre
│   ├── assets/
│   │   ├── css/              # styles
│   │   ├── js/               # client behavior
│   │   └── icons/            # app icons
│   ├── sw.js                 # offline cache and push handling
│   └── manifest.webmanifest
├── tests/
│   ├── unit/                 # scoring, security, AI rules
│   └── integration/          # live HTTP, sockets and model integration
├── scripts/
│   ├── setup/                # private config and VAPID key generation
│   ├── checks/               # AI, browser and deployed service checks
│   └── launch/               # Linux/macOS launcher
├── deployment/
│   └── docker/               # Dockerfile and compose configurations
├── docs/                     # API, architecture and test evidence
├── .github/workflows/       # CI
├── .env.example
├── requirements.txt
├── requirements-scale.txt
├── app.py                   # Vercel FastAPI entrypoint
├── vercel.json              # Vercel function configuration
├── render.yaml              # optional Render Blueprint
├── configure.cmd
├── run.cmd
├── check-ai.cmd
├── enable-extras.cmd
└── verify.cmd
```

The root-level Windows launchers are convenience entry points. Python
implementation lives in the folders above. Start at backend/krikbuzz/main.py
to follow an API request, then follow its imports into the related package.
For the UI, start at frontend/index.html and frontend/assets/js/app.js.
The generated data/ directory and private .env appear only on your machine.

The required HTTP and WebSocket contract is documented in docs/API.md.
Deliver the GitHub link, public demonstration URL and README to the company.
The source archive excludes .env, signing secrets,
VAPID keys, personal DB, virtual environment, caches and generated runtime data.
