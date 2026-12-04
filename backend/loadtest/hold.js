import http from 'k6/http';
import { check } from 'k6';

export const options = {
  scenarios: {
    hold: {
      executor: 'ramping-vus',
      startVUs: 1,
      stages: [
        { duration: '10s', target: 20 },
        { duration: '20s', target: 50 },
        { duration: '10s', target: 50 },
        { duration: '5s',  target: 0 },
      ],
    },
  },
};

const BASE = __ENV.BASE_URL || 'http://host.docker.internal:8080';
const DROP_ID = __ENV.DROP_ID;
const TIER_ID = __ENV.TIER_ID;

export function setup() {
  const tokens = [];
  for (let i = 0; i < 60; i++) {
    const email = `k6-${Date.now()}-${i}@test.com`;
    http.post(`${BASE}/auth/register`, JSON.stringify({ email, password: 'Password123!' }), { headers: { 'Content-Type': 'application/json' } });
    const r = http.post(`${BASE}/auth/login`, JSON.stringify({ email, password: 'Password123!' }), { headers: { 'Content-Type': 'application/json' } });
    const token = r.json('access_token');
    // Join the queue first, otherwise hold returns 403 (not admitted).
    http.post(`${BASE}/drops/${DROP_ID}/queue/join`, null, { headers: { Authorization: `Bearer ${token}` } });
    tokens.push(token);
  }
  return { tokens };
}

export default function (data) {
  const token = data.tokens[__VU % data.tokens.length];
  const res = http.post(`${BASE}/drops/${DROP_ID}/hold`,
    JSON.stringify({ tier_id: Number(TIER_ID), qty: 1 }),
    { headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}`, 'Idempotency-Key': `k6-${__VU}-${__ITER}` } });
  check(res, { 'status is 201 or 409': (r) => r.status === 201 || r.status === 409 });
}