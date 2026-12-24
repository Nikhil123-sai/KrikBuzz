# Local verification

Run `verify.cmd` after installing dependencies or use
`python -m unittest discover -s tests -v` from the project root.

All 24 tests passed on Python 3.12 in 15.118 seconds after folder reorganization.

| Local test | Result |
|---|---|
| 50 real sockets, five deliveries, one server | 73.7 ms maximum, 47.7 ms mean |
| 50 real sockets, five deliveries, two servers | 51.6 ms maximum, 48.8 ms mean |
| Replay across three pages | Sequences 6 through 269 followed by live sequence 270 |
| Eight concurrent predictions from one fan | One accepted, seven conflicts |
| Mock HTTP LLM | Live score delivered before delayed commentary, moderation and highlights checked |
| Scoring and answers | Extras, strike, completed chase, unsupported questions, invalid model output checked |

Latency measures local HTTP trigger to the final client receiving a delivery.
The two-server run used a shared SQLite volume and polling. Public internet timing,
Redis delivery, live Groq requests, browser rendering, voice, offline installation
and push delivery require separate checks. See README for those commands.

After the move, all HTML, manifest and service worker asset URLs returned HTTP 200. JavaScript syntax checks passed. Docker and Render configurations were updated for the new paths but actual container/deployment builds were not run locally.
