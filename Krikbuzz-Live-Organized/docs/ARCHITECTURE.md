
## Cloud Deployment Architecture

```mermaid
flowchart TD
    U[Fans] <-->|HTTPS and WebSocket| V[Vercel FastAPI and Frontend]
    V <--> D[(Neon PostgreSQL)]
    V --> AI[Groq LLM]
    W[Optional Always-On Simulator Worker] --> D
    V <--> R[Optional Redis Pub/Sub]
```

## Database ER Diagram

```mermaid
erDiagram
    USERS ||--o{ PREDICTIONS : submits
    USERS ||--o{ CHAT : posts
    USERS ||--o{ PUSH_SUBSCRIPTIONS : registers

    USERS {
        int id PK
        string email
        string name
        string password_hash
        string role
    }

    BALLS {
        string match_id PK
        int seq PK
        int innings
        int over
        string payload
    }

    PREDICTIONS {
        string match_id PK
        int user_id PK
        int innings PK
        int over PK
        string bucket
        int points
        int voided
    }

    CHAT {
        int id PK
        int user_id FK
        string match_id
        string text
        float created
    }

    EVENTS {
        int id PK
        string payload
    }

    PUSH_SUBSCRIPTIONS {
        string endpoint PK
        int user_id FK
        string payload
    }
```

## Deployment Trade-offs

Vercel provides serverless application hosting while
Neon PostgreSQL maintains persistent match data.
WebSocket clients reconnect and replay missed deliveries.
Continuous simulation without connected fans requires
an independent always-running worker.
