// How far a render or auto-arrange is, the time that remains, and cancelling it: the rules (no document,
// so that node --test tests them: web-tests/progress.test.js). The page sends each render and auto-arrange
// with a name of its own (`job`), asks the server how far that job is while it runs (GET /api/progress?job=)
// and may ask it to stop (POST /api/stop). The server's answer while the job runs:
//   { running: true, part, step, steps, phase, done, total }
// `part` is 'render' (a render, and auto-arrange's last render), 'choice' (auto-arrange choosing the
// ensemble: `step` the trial that runs, 0 while it prepares, of at most `steps`; some candidates are
// skipped, so the last is not always reached) or 'extend' (auto-arrange extending: `step` 0 for the first
// render, then each step tried, of at most `steps`). Inside a part, `phase` is '' (nothing counted yet),
// 'scores' (the neural network reads `done` of `total` windows), 'search' (`done` of `total` chords) or
// 'hint' (a search for the divisi to suggest, chords again). Else, and before the server has taken the
// request in, { running: false }. Neither that nor `done` reaching `total` means the work is over: only the
// answer of the request itself ends it.

// The 64 signs of a name: those of base64 for addresses (RFC 4648, section 5).
const SIGNS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_';

// A job's name: 16 random bytes (the page draws them) as 22 signs of A-Z, a-z, 0-9, '-' and '_', which the
// server takes (8 to 64 of them).
export function jobName(bytes) {
  let name = '';
  for (let at = 0; at < bytes.length; at += 3) {
    const bits = (bytes[at] << 16) | ((bytes[at + 1] ?? 0) << 8) | (bytes[at + 2] ?? 0);
    const signs = Math.ceil((Math.min(3, bytes.length - at) * 8) / 6); // (4 for three bytes; 2 for the one left at the end)
    for (let sign = 0; sign < signs; sign++) name += SIGNS[(bits >> (18 - 6 * sign)) & 63];
  }
  return name;
}

// The phases of a render the page names.
const PHASES = ['search', 'scores', 'hint'];

// What the page says of an answer of the progress: { name, values, fraction }, the sentence being the
// key progress.<name> of i18n.js with those values, and the bar filled to `fraction` (done ÷ total, never
// below 0 nor beyond 1; null when nothing is counted: the bar stands empty). auto-arrange's choice and
// extend are named by their part, whatever their phase (values: step, steps); a render by its phase
// (values: done, total). null when there is nothing to say: the job is not running (yet, or any more), or
// a render has not begun to count.
export function progressView(said) {
  if (said?.running !== true) return null;
  const { part, step, steps, phase, done, total } = said;
  const fraction = total > 0 ? Math.min(1, Math.max(0, done / total)) : null;
  if (part === 'choice' || part === 'extend') return { name: part, values: { step, steps }, fraction };
  if (part === 'render' && PHASES.includes(phase)) return { name: phase, values: { done, total }, fraction };
  return null;
}

// Whether an answer is a render's search (auto-arrange's last render included): the only work whose time is
// said, as the samples of `remaining` (the time each chord takes varies, so the time is a guess; where the
// number of steps is not known beforehand, a time would be no guess at all).
export const timed = (said) => said?.running === true && said.part === 'render' && said.phase === 'search';

// The seconds that remain of a search, from the samples of it taken so far ([{ at, done, total }], `at` in
// milliseconds, the last the newest): of those of the same search only (the last ones with the total of the
// newest, their count never going back), once two seconds have gone since the first of them and a
// twentieth is done, the time gone since the first × the chords to go ÷ the chords done since the first
// (the first sample comes some way into the search: what was done before it took a time not measured).
// Rounded to a second under 20 s, to 5 s under two minutes, to 30 s above; never under one second while
// the work runs. null before.
export function remaining(samples, now) {
  if (samples.length === 0) return null;
  const last = samples[samples.length - 1];
  let first = samples.length - 1;
  while (first > 0 && samples[first - 1].total === last.total && samples[first - 1].done <= samples[first].done) first -= 1;
  const gone = now - samples[first].at, done = last.done - samples[first].done;
  if (gone < 2000 || !(last.total > 0) || last.done / last.total < 0.05 || done <= 0) return null;
  const seconds = (gone * (last.total - last.done)) / done / 1000;
  const unit = seconds < 20 ? 1 : seconds < 120 ? 5 : 30;
  return Math.max(1, Math.round(seconds / unit) * unit);
}

// Whether the page is busy with a request that is watched (S.busy: a render or auto-arrange): the bar is
// there meanwhile.
export const watched = (busy) => busy === 'render' || busy === 'auto';

// Whether Cancel is on: while a render or auto-arrange runs, until it is pressed for that job.
export const cancelOn = (busy, pressed) => watched(busy) && !pressed;

// Whether the job is to be asked to stop now: Cancel was pressed for it, the server has not taken a stop of it
// yet (it answers {asked: false} while it is still reading the request in; a stop that fails is not taken
// either) and no stop waits for its answer. A press is kept until the server takes it.
export const stopDue = (pressed, taken, waiting) => pressed && !taken && !waiting;

// Whether an answer of the progress, asked for the job `asked`, still applies: only while that job is the one
// that runs now (`running`: its name, null when none runs). An answer that comes after its request has ended,
// or one asked for a job before, changes nothing.
export const answerApplies = (asked, running) => running !== null && asked === running;
