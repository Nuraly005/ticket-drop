# Ticket Drop

Distributed backend for selling limited concert and event tickets in "drops" (CSS4004 Distributed Systems final project).

## Quick start

Requirements: Docker Desktop and Git.

```
git clone https://github.com/Nuraly005/ticket-drop.git
cd ticket-drop
docker compose up --build
```

The `.env` file is optional: defaults are built into `docker-compose.yml`. To customize, copy `.env.example` to `.env`.

## Endpoints

| URL | Description |
|---|---|
| http://localhost:8080/health | Health check (shows which replica answered) |
| http://localhost:8080/docs | Swagger UI (OpenAPI) |

Check load balancing across replicas (PowerShell):

```
1..8 | ForEach-Object { curl.exe -s http://localhost:8080/health; "" }
```

## Run tests

```
pip install -r backend/requirements.txt -r backend/requirements-dev.txt
cd backend
pytest --cov=. --cov-report=term
```

## Stop and reset

```
docker compose down        # stop
docker compose down -v     # stop and delete database volume
```

## Architecture

nginx (load balancer, port 8080) -> 2 backend replicas (FastAPI) -> PostgreSQL + Redis.

## Team

| Member | Module |
|---|---|
| Nuraly | Infra, Auth, Gateway |
| TBD | Core domain (drops, queue) |
| TBD | Storage, concurrency, idempotency |
| TBD | Workers, admin, QA |