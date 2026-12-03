# Entity-Relationship Diagram

```mermaid
erDiagram
    users ||--o{ drops : "creates (admin)"
    users ||--o{ holds : places
    users ||--o{ idempotency_keys : owns
    drops ||--|{ ticket_tiers : has
    ticket_tiers ||--o{ holds : "reserved in"
    holds ||--o| orders : "becomes"
    orders ||--o{ payments : "paid by"

    users {
        int id PK
        text email UK
        text password_hash
        text role "user | admin"
        timestamptz created_at
    }
    drops {
        int id PK
        text title
        text city
        timestamptz starts_at
        timestamptz ends_at
        text status "scheduled | open | closed"
        int max_per_user
        int created_by FK
        timestamptz created_at
    }
    ticket_tiers {
        int id PK
        int drop_id FK
        text name "UK with drop_id"
        int price_cents
        int total_qty
        int available_qty "CHECK 0..total_qty"
    }
    holds {
        int id PK
        int user_id FK
        int tier_id FK
        int qty
        text status "active | converted | expired | released"
        timestamptz expires_at
        timestamptz created_at
    }
    orders {
        int id PK
        int hold_id FK,UK
        text status "pending | paid | cancelled | refunded"
        int total_cents "price snapshot"
        timestamptz created_at
        timestamptz updated_at
    }
    payments {
        int id PK
        int order_id FK
        int amount_cents
        text status "succeeded | failed | refunded"
        text provider_ref UK
        timestamptz created_at
    }
    idempotency_keys {
        bigint id PK
        int user_id FK
        text key "UK with user_id"
        text endpoint
        text request_hash
        int status_code
        jsonb response_body
        timestamptz created_at
    }
```

## Normalization (3NF)

- Every non-key column depends only on its table's key. Price lives in `ticket_tiers`, the owner of an order is reached via `orders.hold_id → holds.user_id` (not duplicated).
- **Deliberate exceptions:**
  - `ticket_tiers.available_qty` could be computed from holds, but we store it so one atomic `UPDATE` can lock and check stock. Correctness is protected by `CHECK (available_qty BETWEEN 0 AND total_qty)`.
  - `orders.total_cents` is a **snapshot** of the price at purchase time, so changing a tier price later does not change old orders.

## Indexes (each one serves a query)

| Index | Query |
|---|---|
| `drops (status, starts_at)`, `drops (city)` | `GET /drops` filters |
| `ticket_tiers (drop_id)` | tiers of a drop |
| `holds (expires_at) WHERE status = 'active'` | worker: find expired holds |
| `holds (user_id)`, `holds (tier_id)` | per-user limit, "my tickets" |
| `orders (status, created_at)`, `payments (status, created_at)` | admin stats |
| `UNIQUE payments (order_id) WHERE status = 'succeeded'` | one successful payment per order |
| `UNIQUE idempotency_keys (user_id, key)` | idempotency |

## Migrations

Schema is created by Alembic (`backend/migrations/versions/0001_initial_schema.py`). In `docker-compose.yml` a one-shot `migrate` service runs `alembic upgrade head && python seed.py` after the database is healthy; backend replicas start only after it completes successfully, so replicas never race on migrations.