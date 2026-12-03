# High-Level Design (HLD)

## Architecture diagram

```mermaid
flowchart LR
    C["Client / Swagger UI"] -->|"HTTP :8080"| N["nginx<br/>load balancer"]
    N --> B1["Backend replica 1<br/>FastAPI"]
    N --> B2["Backend replica 2<br/>FastAPI"]
    B1 --> DB[("PostgreSQL")]
    B2 --> DB
    B1 --> R[("Redis")]
    B2 --> R
    W["Worker<br/>releases expired holds"] --> DB
    W --> R
```

All containers run in one private Docker network (`internal`). Only nginx publishes a port (8080) to the host.

## Components

| Component | Technology | Responsibility |
|---|---|---|
| nginx | nginx 1.27 | Single entry point, load balancing across backend replicas |
| Backend (x2) | Python, FastAPI | REST API, JWT auth, RBAC, business logic |
| PostgreSQL | postgres:16 | Persistent storage (users, drops, tickets, orders) |
| Redis | redis:7 | Waiting queue, hold timers |
| Worker | Python | Background job: releases holds that were not paid in 5 minutes |

## Startup order

`db` and `redis` start first. The backend starts only when both report healthy (`depends_on` with `service_healthy`). nginx starts only when the backend is healthy.

## Authentication flow

```mermaid
sequenceDiagram
    participant U as Client
    participant N as nginx
    participant B as Backend replica
    participant D as PostgreSQL
    U->>N: POST /auth/login (email, password)
    N->>B: forward to one replica
    B->>D: SELECT user by email
    D-->>B: user row (bcrypt hash)
    B-->>U: JWT access token (1 hour)
    U->>N: GET /me (Authorization: Bearer token)
    N->>B: forward to any replica
    B->>B: verify JWT signature and expiry
    B-->>U: user data
```

Tokens are stateless, so any replica can verify them without a shared session store.

## Design decisions

- **CP system (CAP):** if the database is unavailable, the API refuses requests (503) instead of risking a ticket being sold twice.
- **Stateless backend:** replicas can be added or restarted without losing sessions.
- **Health checks:** every service has one, so the stack boots in the correct order with a single command.