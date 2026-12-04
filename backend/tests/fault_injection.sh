#!/usr/bin/env bash
set -euo pipefail
BASE="http://localhost:8080"
KEY="fault-$(date +%s)"
EMAIL="fi-$(date +%s)@test.com"
PASS="Password123!"
REPORT="reports/fault_injection_$(date +%F_%H-%M-%S).log"
mkdir -p reports
exec > >(tee -a "$REPORT") 2>&1

echo "=== Fault-injection run $(date -Iseconds) ==="

echo "--- setting up drop in database ---"
DROP_ID=$(docker compose exec -T db psql -q -U ticket -d ticketdrop -tAc "INSERT INTO drops (title, city, starts_at, ends_at, status, max_per_user, created_by) VALUES ('Fault Drop', 'Almaty', now() - interval '1 hour', now() + interval '1 hour', 'open', 4, 1) RETURNING id;" | tr -d '[:space:]')
TIER_ID=$(docker compose exec -T db psql -q -U ticket -d ticketdrop -tAc "INSERT INTO ticket_tiers (drop_id, name, price_cents, total_qty, available_qty) VALUES ($DROP_ID, 'GA', 1000, 10, 10) RETURNING id;" | tr -d '[:space:]')
echo "Using drop=$DROP_ID tier=$TIER_ID"

curl -sS -X POST "$BASE/auth/register" -H 'Content-Type: application/json' -d "{\"email\":\"$EMAIL\",\"password\":\"$PASS\"}" >/dev/null
TOKEN=$(curl -sS -X POST "$BASE/auth/login" -H 'Content-Type: application/json' -d "{\"email\":\"$EMAIL\",\"password\":\"$PASS\"}" | jq -r .access_token)
AUTH="Authorization: Bearer $TOKEN"
USER_ID=$(curl -sS "$BASE/me" -H "$AUTH" | jq -r .id)

echo "--- adding user to queue in Redis ---"
# Добавляем пользователя в Sorted Set (ZADD), чтобы его rank был 0 (позиция 1)
docker compose exec -T redis redis-cli ZADD "drop:{$DROP_ID}:queue" 1 "$USER_ID" > /dev/null

echo "--- sending first purchase, will restart db in 0.2s ---"
( sleep 0.2; docker compose restart db ) &
BG_PID=$!

FIRST_CODE=$(curl -sS -o /tmp/fi_first.json -w '%{http_code}' -X POST "$BASE/drops/$DROP_ID/hold" -H "$AUTH" -H "Idempotency-Key: $KEY" -H 'Content-Type: application/json' -d "{\"tier_id\":$TIER_ID,\"qty\":1}" || echo "000")
wait $BG_PID
echo "First attempt HTTP: $FIRST_CODE"

echo "--- waiting for db to be healthy ---"
for i in $(seq 1 60); do
  if docker compose exec -T db pg_isready -U ticket -d ticketdrop >/dev/null 2>&1; then
    echo "db is healthy after ${i}s"; break
  fi
  sleep 1
done

SECOND_CODE=$(curl -sS -o /tmp/fi_second.json -w '%{http_code}' -X POST "$BASE/drops/$DROP_ID/hold" -H "$AUTH" -H "Idempotency-Key: $KEY" -H 'Content-Type: application/json' -d "{\"tier_id\":$TIER_ID,\"qty\":1}" || echo "000")
echo "Second attempt HTTP: $SECOND_CODE"
cat /tmp/fi_second.json; echo

COUNT=$(docker compose exec -T db psql -q -U ticket -d ticketdrop -tAc "SELECT count(*) FROM idempotency_keys WHERE key = '$KEY';" | tr -d '[:space:]')
echo "idempotency_keys rows for this key: $COUNT"

if [ "$COUNT" = "1" ]; then
  echo "PASS: exactly one idempotency record after db restart + retry"
  exit 0
else
  echo "FAIL: expected 1 idempotency record, got $COUNT"
  exit 1
fi
