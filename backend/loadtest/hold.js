import http from 'k6/http';
import { check } from 'k6';

// 201 = seat reserved, 409 = sold out / per-user limit, 403 = not admitted
// (a user leaves the queue after a successful hold). These are correct
// business answers; only 5xx or network errors are real failures.
http.setResponseCallback(http.expectedStatuses(200, 201, 403, 409));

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
  check(res, {
    'no server error (status < 500)': (r) => r.status > 0 && r.status < 500,
    'reserved (201)': (r) => r.status === 201,
    'sold out or limit (409)': (r) => r.status === 409,
    'not admitted (403)': (r) => r.status === 403,
  });
}