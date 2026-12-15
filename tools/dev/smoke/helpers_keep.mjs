// What several groups of the page's smoke test use to look at the work on a file kept between
// visits: by the page, and in the user's folder of the server.

import fs from 'node:fs';
import { scratch } from './machinery.mjs';

// Long enough for the page to have kept the last change (it does so half a second after it) and for
// the server to have written it.
export const KEPT = 'pause(1)';
// The page loaded anew (what it still had to keep goes as it leaves), then a file opened by its path.
export async function openedAnew(page, context, file) {
  await page.go(`${context.base}/`);
  await page.evaluate(`separator.openPath(${JSON.stringify(file)})`);
}
// The work on the open file as the steps compare it: the target tracks (with their own settings),
// the hand's records, the placement, divisi.
export const WORK = `(() => { const p = separator.S.project; return { targets: p.targets, manual: p.manual, placement: p.placement, divisi: p.divisi }; })()`;
// Whether two values are the same, whatever the order of their objects' keys (what the server gives
// back has its own order).
const ordered = (value) => (Array.isArray(value) ? value.map(ordered) : value && typeof value === 'object'
  ? Object.fromEntries(Object.keys(value).sort().map((key) => [key, ordered(value[key])])) : value);
export const alike = (a, b) => JSON.stringify(ordered(a)) === JSON.stringify(ordered(b));
// The work the server keeps for a file (its file in the user's folder, <scratch>/home/sessions), or null.
export const keptFile = (key) => `${scratch}/home/sessions/${key}.json`;
export const keptOf = (key) => (fs.existsSync(keptFile(key)) ? JSON.parse(fs.readFileSync(keptFile(key), 'utf8')) : null);
