# Architecture and walkthrough decisions

## One host, multiple processes

```mermaid
flowchart LR
  A[Mobile web clients] <-->|HTTP / WS| W1[FastAPI process A]
  B[Mobile web clients] <-->|HTTP / WS| W2[FastAPI process B]
  W1 --> DB[(Shared SQLite WAL)]
  W2 --> DB
  W1 <--> R[Redis pub/sub optional]
  W2 <--> R
  W1 --> L[LLM provider]
  W2 --> L
  W1 --> P[Web Push gateways optional]
  W2 --> P
```

The process that wins the transactional simulator tick produces a ball.
Every ball has an increasing integer sequence, a snapshot of the score, and
an outbox event. Ball persistence, prediction settlement and live events are
committed in the **same transaction**. The event relay on every process
reads committed outbox events in ID order. Redis only accelerates wake-ups;
polling catches missed broker signals, temporary Redis outages and committed
events from other processes. Each local socket has a bounded queue.

## How a reconnect works

A socket sends its last applied sequence in the URL. While holding the local
subscription lock, the API reads the latest event ID and ball sequence in one SQLite transaction,
then registers its queue. The writer reads up to 128 deliveries at a time
through that sequence. Events above
that mark are delivered after the replay. Any event at or below the mark is
ignored for this connection. This closes the catch-up/live race even when a
different process commits a ball during subscription. The frontend checks
sequence gaps and retries, and compares DB instance identity to avoid resuming
an old cursor against a replaced database. Slow clients reconnect rather than
silently losing balls.

## Constrained AI

The scoring engine produces factual commentary candidates, based only on
the delivery. The model combines a verified opening and finish asynchronously. the
validated line is stored with its source and a separate commentary event.
Completed innings use three stored facts (score, top batter, run rate). The
model selects the lead, never emits new numbers, and the verified highlights
are persisted and broadcast. Known Q&A intents are answered deterministically;
other requests use an allowlisted model classification. The actual answer is
always formatted from stored facts. Provider failure never blocks a ball.
AI moderation classifies allow/block with exact output validation; configured
moderation fails closed. Live integration requires a private provider key.

## Security and data

Passwords are scrypt-hashed. Signed tokens expire; role checks read the DB,
not untrusted request fields. Fresh signing secrets are private, not shipped.
Signup/login/chat/ask requests have transactionally shared rate limits.
A composite prediction key prevents duplication and a write transaction
serializes every first-ball lock. User chat is rendered as text. Push destinations
are restricted to supported browser HTTPS gateways; subscriptions are user-bound.
The PWA caches its public shell and browser score state only, not private API
responses. For production, review TLS, reverse proxy trust, stricter quotas,
secret rotation, database backup, privacy/deletion policies and monitoring.

## 100,000 fans

The first bottleneck is per-fan connection memory and network bandwidth, then
fan-out scheduling and replay. At 100,000 fans, a 1 KB payload every 2.5 seconds
is approximately 40 MB/s of data before TLS, chat, leaderboard and larger
score snapshots. A single shared SQLite host does not scale horizontally across
machines. A larger system requires:

- PostgreSQL with a transaction-backed per-match sequence, durable event log
  and outbox, indexed replay/checkpoints, backup and archiving.
- One simulator/ingestion leader per match with failure recovery.
- Multiple API and WS servers behind a load balancer, each receiving match
  events via Redis Streams or another durable broker; Redis pub/sub can notify.
- Small live score deltas, backpressure, heartbeat, per-match subscription,
  coalesced chat/leaderboard broadcasts and cached snapshots.
- A shared distributed rate limiter, pooled LLM connections, background jobs,
  observability for connection count, queue lag, p99 latency and errors.

The implementation does not claim 100,000-fan capacity. Delivery history grows over time. The relay retains approximately 8,192 recent events.
A process that falls behind this window forces a reconnect and durable replay. Two-instance polling was
tested on one host; actual Redis and public multi-region latency are unverified.
