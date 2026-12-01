// Breakpoint test: keep adding load until the SLOs break. "Where exactly is the limit?"
// Uses an arrival-rate executor so the request rate, not the user count, keeps rising.
// Each iteration = feed + video + comments (3 requests) with no think time.
// First run (with think time, max 150 iterations/s) only reached the load
// generator's 400-VU cap at ~209 requests/s with 0 % errors, so the app never broke.
import { browse, summary, setup } from './common.js';

export const options = {
  scenarios: {
    ramp: {
      executor: 'ramping-arrival-rate',
      startRate: 10, timeUnit: '1s', preAllocatedVUs: 100, maxVUs: 800,
      stages: [{ duration: '10m', target: 400 }],
    },
  },
  thresholds: {
    http_req_failed: [{ threshold: 'rate<0.05', abortOnFail: true, delayAbortEval: '30s' }],
    'http_req_duration{name:feed}': [{ threshold: 'p(95)<1500', abortOnFail: true, delayAbortEval: '30s' }],
    'http_req_duration{name:video}': ['p(95)<1500'],
    'http_req_duration{name:comments}': ['p(95)<1500'],
  },
};
export default function () { browse(false); }
export { setup };
export function handleSummary(data) { return summary(data, 'breakpoint'); }
