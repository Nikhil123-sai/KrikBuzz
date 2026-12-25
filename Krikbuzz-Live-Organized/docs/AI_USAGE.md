\# AI Usage Log



\## Development Assistance

\- Used ChatGPT to assist with application architecture,

&#x20; code generation, implementation and debugging.

\- Used AI assistance for automated tests, documentation

&#x20; and deployment configuration.



\## Application AI Integration

\- Provider: Groq

\- Model: llama-3.1-8b-instant

\- Features: Ball commentary, match question answering,

&#x20; chat moderation and innings highlights.



\## Guardrails

\- Commentary is generated from recorded delivery data.

\- Statistics are calculated from the database.

\- Unsupported questions are refused.

\- Deterministic fallback is available during AI failures.



\## Verification

\- Local automated tests: 25 passed.

\- AI integration tested using a mock HTTP provider.

\- Live Groq connection requires separate verification.

