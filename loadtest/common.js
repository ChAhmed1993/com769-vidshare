// Shared request mix for all VidShare load tests (k6, Week 10 practical).
// Realistic traffic: mostly browsing the feed, opening videos and reading
// comments, with think time between actions. Read-only, so it is safe to run
// against staging or production without creating data.
import http from 'k6/http';
import { check, group, sleep } from 'k6';
import { Counter } from 'k6/metrics';

// Counts responses per serving instance (X-Served-By header), so the timeline
// report (tools/k6_timeline.py) can show how many instances were active.
const servedBy = new Counter('served_by');

export const BASE = (__ENV.BASE_URL || 'http://localhost:7071').replace(/\/$/, '');

// Service level objectives (SLOs) agreed for the public API.
export const thresholds = {
  http_req_failed: ['rate<0.01'],                         // < 1% errors
  'http_req_duration{name:feed}': ['p(95)<500'],          // feed p95 < 500 ms
  'http_req_duration{name:video}': ['p(95)<500'],
  'http_req_duration{name:comments}': ['p(95)<600'],
  checks: ['rate>0.99'],
  // Always passes; only makes k6 report cold-start (warm-up) latency separately.
  'http_req_duration{name:warmup}': ['max>=0'],
};

// Runs once before the virtual users start. A freshly deployed (or scaled-in)
// Functions instance pays a one-off cold start: Python start-up plus the first
// Cosmos DB connection. These requests are tagged "warmup", so the SLO
// thresholds measure steady-state behaviour; the cold start itself is printed
// separately in the summary and discussed as a limitation.
export function setup() {
  const t0 = Date.now();
  http.get(`${BASE}/api/health`, { tags: { name: 'warmup' } });
  for (let i = 0; i < 3; i++) {
    for (const limit of [6, 8, 12]) {
      http.get(`${BASE}/api/videos?limit=${limit}`, { tags: { name: 'warmup' } });
    }
  }
  return { warmupMs: Date.now() - t0 };
}

// think = false removes the pauses (used by the breakpoint test, which controls
// the request rate itself).
export function browse(think = true) {
  let ids = [];
  group('feed', () => {
    // A varied page size avoids measuring only the cache (lecture: "caches hide problems").
    const limit = [6, 8, 12][Math.floor(Math.random() * 3)];
    const res = http.get(`${BASE}/api/videos?limit=${limit}`, { tags: { name: 'feed' } });
    check(res, { 'feed 200': (r) => r.status === 200 });
    servedBy.add(1, { inst: res.headers['X-Served-By'] || 'none' });
    try { ids = res.json('items').map((v) => v.id); } catch (e) { ids = []; }
  });
  if (think) sleep(Math.random() * 1.5 + 0.5);

  if (ids.length) {
    const id = ids[Math.floor(Math.random() * ids.length)];
    group('watch', () => {
      const v = http.get(`${BASE}/api/videos/${id}`, { tags: { name: 'video' } });
      check(v, { 'video 200': (r) => r.status === 200 });
      const c = http.get(`${BASE}/api/videos/${id}/comments`, { tags: { name: 'comments' } });
      check(c, { 'comments 200': (r) => r.status === 200 });
    });
  }
  if (think) sleep(Math.random() * 2 + 1);
}

export function summary(data, name) {
  const out = {};
  out[`loadtest/results/${name}-summary.json`] = JSON.stringify(data, null, 2);
  const m = data.metrics;
  const line = (k) => (m[k] ? `${k}: p95=${Math.round(m[k].values['p(95)'])}ms med=${Math.round(m[k].values.med)}ms avg=${Math.round(m[k].values.avg)}ms max=${Math.round(m[k].values.max)}ms` : '');
  out.stdout = [
    `\n=== ${name} ===`,
    `requests: ${m.http_reqs.values.count} (${m.http_reqs.values.rate.toFixed(1)}/s)`,
    `errors: ${(m.http_req_failed.values.rate * 100).toFixed(2)}%`,
    m.dropped_iterations ? `dropped iterations: ${m.dropped_iterations.values.count}` : '',
    `max VUs: ${m.vus_max ? m.vus_max.values.max : '?'}`,
    line('http_req_duration{name:feed}'),
    line('http_req_duration{name:video}'),
    line('http_req_duration{name:comments}'),
    line('http_req_duration{name:warmup}'),
    '',
  ].join('\n');
  return out;
}
