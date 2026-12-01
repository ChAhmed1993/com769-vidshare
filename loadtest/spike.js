// Spike test: a sudden rush (e.g. a video goes viral), then calm.
// Shows how fast the Flex Consumption plan adds instances and how cold starts affect latency.
import { browse, thresholds, summary, setup } from './common.js';

export const options = {
  stages: [
    { duration: '30s', target: 5 },
    { duration: '20s', target: 150 },
    { duration: '1m', target: 150 },
    { duration: '20s', target: 5 },
    { duration: '30s', target: 5 },
  ],
  thresholds,
};
export default browse;
export { setup };
export function handleSummary(data) { return summary(data, 'spike'); }
