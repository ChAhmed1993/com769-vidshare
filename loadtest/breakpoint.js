// Breakpoint test: keep adding load until the SLOs break. "Where exactly is the limit?"
// Uses an arrival-rate executor so the request rate, not the user count, keeps rising.
import { browse, summary, setup } from './common.js';

export const options = {
  scenarios: {
    ramp: {
      executor: 'ramping-arrival-rate',
      startRate: 5, timeUnit: '1s', preAllocatedVUs: 50, maxVUs: 400,
      stages: [{ duration: '8m', target: 150 }],
    },
  },
  thresholds: {
    http_req_failed: [{ threshold: 'rate<0.05', abortOnFail: true, delayAbortEval: '30s' }],
    'http_req_duration{name:feed}': [{ threshold: 'p(95)<1500', abortOnFail: true, delayAbortEval: '30s' }],
  },
};
export default browse;
export { setup };
export function handleSummary(data) { return summary(data, 'breakpoint'); }
