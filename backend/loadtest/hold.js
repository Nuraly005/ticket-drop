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

export function setup() {
  const tokens = [];
  for (let i = 0; i < 60; i++) {
    const email = `k6-${Date.now()}-${i}@test.com`;
    http.post(`${BASE}/auth/register`, JSON.stringify({ email, password: 'Password123!' }), { headers: { 'Content-Type': 'application/json' } });
    const r = http.post(`${BASE}/auth/login`, JSON.stringify({ email, password: 'Password123!' }), { headers: { 'Content-Type': 'application/json' } });
    tokens.push(r.json('access_token'));
  }
  const drop = http.get(`${BASE}/drops`, { headers: { Authorization: `Bearer ${tokens[0]}` } }).json('0');
  return { tokens, dropId: drop.id, tierId: drop.tiers[0].id };
}

export default function (data) {
  const token = data.tokens[__VU % data.tokens.length];
  const res = http.post(`${BASE}/drops/${data.dropId}/hold`,
    JSON.stringify({ tier_id: data.tierId, qty: 1 }),
    { headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}`, 'Idempotency-Key': `k6-${__VU}-${__ITER}` } });
  check(res, { 'status is 201 or 409': (r) => r.status === 201 || r.status === 409 });
}
