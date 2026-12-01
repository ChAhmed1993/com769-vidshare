// Smoke test: a few users for one minute. "Does the app work at all?"
import { browse, thresholds, summary, setup } from './common.js';

export const options = { vus: 2, duration: '1m', thresholds };
export default browse;
export { setup };
export function handleSummary(data) { return summary(data, 'smoke'); }
