// Shared request mix for all VidShare load tests (k6, Week 10 practical).
// Realistic traffic: mostly browsing the feed, opening videos and reading
// comments, with think time between actions. Read-only, so it is safe to run
// against staging or production without creating data.
import http from 'k6/http';
import { check, group, sleep } from 'k6';

export const BASE = (__ENV.BASE_URL || 'http://localhost:7071').replace(/\/$/, '');

// Service level objectives (SLOs) agreed for the public API.
export const thresholds = {
  http_req_failed: ['rate<0.01'],                         // < 1% errors
  'http_req_duration{name:feed}': ['p(95)<500'],          // feed p95 < 500 ms
  'http_req_duration{name:video}': ['p(95)<500'],
  'http_req_duration{name:comments}': ['p(95)<600'],
  checks: ['rate>0.99'],
};

export function browse() {
  let ids = [];
  group('feed', () => {
    // A varied page size avoids measuring only the cache (lecture: "caches hide problems").
    const limit = [6, 8, 12][Math.floor(Math.random() * 3)];
    const res = http.get(`${BASE}/api/videos?limit=${limit}`, { tags: { name: 'feed' } });
    check(res, { 'feed 200': (r) => r.status === 200 });
    try { ids = res.json('items').map((v) => v.id); } catch (e) { ids = []; }
  });
  sleep(Math.random() * 1.5 + 0.5);

  if (ids.length) {
    const id = ids[Math.floor(Math.random() * ids.length)];
    group('watch', () => {
      const v = http.get(`${BASE}/api/videos/${id}`, { tags: { name: 'video' } });
      check(v, { 'video 200': (r) => r.status === 200 });
      const c = http.get(`${BASE}/api/videos/${id}/comments`, { tags: { name: 'comments' } });
      check(c, { 'comments 200': (r) => r.status === 200 });
    });
  }
  sleep(Math.random() * 2 + 1);
}

export function summary(data, name) {
  const out = {};
  out[`loadtest/results/${name}-summary.json`] = JSON.stringify(data, null, 2);
  const m = data.metrics;
  const line = (k) => (m[k] ? `${k}: p95=${Math.round(m[k].values['p(95)'])}ms avg=${Math.round(m[k].values.avg)}ms` : '');
  out.stdout = [
    `\n=== ${name} ===`,
    `requests: ${m.http_reqs.values.count} (${m.http_reqs.values.rate.toFixed(1)}/s)`,
    `errors: ${(m.http_req_failed.values.rate * 100).toFixed(2)}%`,
    line('http_req_duration{name:feed}'),
    line('http_req_duration{name:video}'),
    line('http_req_duration{name:comments}'),
    '',
  ].join('\n');
  return out;
}
