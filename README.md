# Ticket Drop

Distributed backend for selling limited concert and event tickets in "drops" (CSS4004 Distributed Systems final project).

Users wait in a fair Redis queue, then reserve a seat for 5 minutes, pay or cancel. The key guarantee: **a seat is never sold twice**, even under concurrent requests, client retries or node failures (CP: we return 503 rather than oversell).

## Quick start

Requirements: Docker Desktop and Git.

```
git clone https://github.com/Nuraly005/ticket-drop.git
cd ticket-drop
docker compose up --build
```

Migrations and seed data run automatically (one-shot `migrate` service) before the backend replicas start.

The `.env` file is optional: defaults are built into `docker-compose.yml`. To customize, copy `.env.example` to `.env`.

## Endpoints

| Method | URL | Description | Access |
|---|---|---|---|
| GET | /health | Health check (shows which replica answered) | public |
| POST | /auth/register | Register a new user | public |
| POST | /auth/login | Log in, returns JWT access token | public |
| GET | /me | Current user profile | user |
| GET | /admin/ping | Admin-only check | admin |
| POST | /drops | Create a drop with ticket tiers | admin |
| GET | /drops | List drops (filters: status, city, date) | public |
| POST | /drops/{id}/queue/join | Join the FIFO queue of a drop | user |
| GET | /drops/{id}/queue/position | Current queue position | user |
| POST | /drops/{id}/hold | Reserve seats for 5 minutes (requires `Idempotency-Key` header) | user |
| POST | /orders/{id}/pay | Pay for a pending order (idempotent) | user |
| DELETE | /orders/{id} | Cancel an order (refund rules apply) | user |
| GET | /me/tickets | My orders and tickets | user |
| GET | /admin/stats | Sales statistics | admin |
| POST | /admin/drops/{id}/close | Close a drop manually | admin |

Swagger UI: http://localhost:8080/docs · OpenAPI spec: `docs/openapi.json`

## Test accounts

| Role | Email | Password |
|---|---|---|
| admin | admin@example.com | Admin12345! |
| user | register via POST /auth/register | min 8 characters |

In Swagger: log in via `POST /auth/login`, click **Authorize**, paste the token (without the word `Bearer`).

## Demo flow

1. Log in as admin, `GET /drops` → seeded drop "Winter Rave" (id 1, tier id 1).
2. `POST /drops/1/hold` without joining the queue → **403** (not admitted).
3. `POST /drops/1/queue/join` → then `POST /drops/1/hold` with header `Idempotency-Key: demo1` and body `{"tier_id": 1, "qty": 1}` → **201**.
4. Repeat the same hold with the same key → same response, no duplicate.
5. `POST /orders/{order_id}/pay` → **200** paid.

## Check load balancing

Run several requests and watch the `instance` value change between replicas (PowerShell):

```
1..8 | ForEach-Object { curl.exe -s http://localhost:8080/health; "" }
```

## Run tests

Storage tests need a separate PostgreSQL test database (they are skipped without it):

```
docker run -d --name ticket-test-db -e POSTGRES_USER=ticket -e POSTGRES_PASSWORD=ticket -e POSTGRES_DB=ticketdrop_test -p 5433:5432 postgres:16
pip install -r backend/requirements.txt -r backend/requirements-dev.txt
cd backend
pytest --cov=. --cov-report=term
```

CI (GitHub Actions) runs the same tests against real PostgreSQL and Redis.

## Fault injection and benchmarks

- Fault injection (restart the DB in the middle of a purchase, retry with the same Idempotency-Key): `backend/tests/fault_injection.sh` (run in Git Bash). Logs: `reports/fault_injection_*.log`
- Load test (k6): `backend/loadtest/hold.js`. Results: `reports/benchmark_*.txt`

## Stop and reset

```
docker compose down        # stop
docker compose down -v     # stop and delete database volume
```

## Architecture

nginx (load balancer, port 8080) -> 2 backend replicas (FastAPI) -> PostgreSQL + Redis. A background `worker` releases expired holds.

| Document | File |
|---|---|
| High-level design | `docs/HLD.md` |
| Low-level design (class + sequence) | `docs/LLD.md` |
| ERD, normalization, indexes | `docs/erd.md` |
| CAP / PACELC, concurrency, idempotency | `docs/cap-pacelc.md` |
| Requirements and load estimation | `docs/requirements.md` |
| AI-use statement | `AI_USE.md` |

## Team

| Member | Module |
|---|---|
| Nuraly | Infra, Auth, Gateway |
| Kymbat | Core domain (drops, queue) |
| Azamat | Storage, concurrency, idempotency |
| Aruzhan | Workers, admin, QA |