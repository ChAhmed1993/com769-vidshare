// Average-load test: ramp to typical traffic and hold it. "Is it fine on a normal day?"
import { browse, thresholds, summary, setup } from './common.js';

export const options = {
  stages: [
    { duration: '1m', target: 25 },
    { duration: '4m', target: 25 },
    { duration: '1m', target: 0 },
  ],
  thresholds,
};
export default browse;
export { setup };
export function handleSummary(data) { return summary(data, 'average'); }
