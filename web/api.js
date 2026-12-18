// What the page asks of its server (strings_separator/server.py). The server keeps nothing in
// memory (a render or auto-arrange that carries a `job` name is held while it runs: GET
// /api/progress?job= says how far it is (progress), POST /api/stop {job} asks it to stop (stop,
// stopLeaving) and it is answered {stopped: true}): every request carries the MIDI file's bytes
// (base64) and the state; what it keeps on the disk is the work on a file (session). Every request
// says the page's language (X-Language), and the server answers in it; a refusal comes back as an
// Error whose message is the server's sentence, whose `status` is the answer's (409: a save of
// the work that would replace what the page did not build on) and whose `modelProblem` is why the
// model did not run when the refusal says it (auto-arrange's safe, after a render the model could not
// make), else null; a request that did not reach the server has no status.

import { getLanguage, t } from './i18n.js';

const posted = (body) => ({
  method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Language': getLanguage() },
  body: typeof body === 'string' ? body : JSON.stringify(body), // (a body may come as JSON already)
});

async function call(path, body) {
  const options = body === undefined ? { headers: { 'X-Language': getLanguage() } } : posted(body);
  let answer;
  try {
    answer = await fetch(path, options);
  } catch {
    throw new Error(t('net.down'));
  }
  const said = await answer.json().catch(() => null);
  if (api.answerDelay > 0) await new Promise((resolve) => setTimeout(resolve, api.answerDelay));
  if (!answer.ok) {
    throw Object.assign(new Error((said && said.error) || t('net.status', { status: answer.status })),
      { status: answer.status, modelProblem: said?.modelProblem ?? null });
  }
  if (said === null) throw new Error(t('net.unreadable')); // (never taken for an empty answer)
  return said;
}

export const api = {
  status: () => call('/api/status'), // -> {..., engine, modelProblem, engines: [{name, problem}]}
  open: (body) => call('/api/open', body), // {path} or {name, midi}, fresh? -> ..., key, session, sessionLost, kept
  session: (body) => call('/api/session', body), // {key, name, state, page, count} (or that as JSON) -> {saved, count}
  aside: (body) => call('/api/aside', body), // {midi, state} -> {aside}
  render: (body) => call('/api/render', body), // {midi, state, engine?, job?} -> {targets, placement, overflow, engine, modelProblem, aside}, or {stopped: true}
  auto: (body) => call('/api/auto', body), // {midi, state, engine?, safe, divisi_to, tracks_to, job?}: the same, with the targets chosen first (refused: why, and modelProblem)
  // How far the render or auto-arrange that carries the name `job` is (web/progress.js says what the answer
  // holds); the answer is held back progressDelay milliseconds more.
  progress: async (job) => {
    const said = await call(`/api/progress?job=${encodeURIComponent(job)}`);
    if (api.progressDelay > 0) await new Promise((resolve) => setTimeout(resolve, api.progressDelay));
    return said;
  },
  stop: (job) => call('/api/stop', { job }), // -> {asked}: whether a request held that job (it is asked to stop)
  save: (body) => call('/api/save', body), // {midi, state, folder, name, incremental, source} -> {path, name, next}
  // The work on a file kept as the page goes away (pagehide): sent once, as JSON, with keepalive, so
  // that the browser delivers it after the page is gone. Nothing is waited for, nor said.
  sessionLeaving: (text) => { fetch('/api/session', { ...posted(text), keepalive: true }).catch(() => {}); },
  // The request that carries the name `job` asked to stop as the page goes away (pagehide), as sessionLeaving
  // sends: so that a render nobody waits for any more does not run on in the server.
  stopLeaving: (job) => { fetch('/api/stop', { ...posted({ job }), keepalive: true }).catch(() => {}); },
  soundfont, // -> the SoundFont's bytes
  // Milliseconds every answer is held back before the page gets it: 0, but for the tools, which
  // need a request that is still running (a slow server).
  answerDelay: 0,
  // Milliseconds the answers of `progress` alone are held back besides: 0, but for the tools, which need an
  // answer of the progress that comes after the request it was asked for has ended.
  progressDelay: 0,
};

// The SoundFont that comes with the program (40 MB), its bytes as an ArrayBuffer. What fails is an
// Error with a `reason`, which the page says in its own words: 'network' (the server cannot be
// reached) or 'missing' (the server has no SoundFont).
async function soundfont() {
  const failed = (reason) => Object.assign(new Error(reason), { reason });
  let answer, bytes;
  try {
    answer = await fetch('/api/soundfont', { headers: { 'X-Language': getLanguage() } });
    bytes = answer.ok ? await answer.arrayBuffer() : null;
  } catch {
    throw failed('network');
  }
  if (api.answerDelay > 0) await new Promise((resolve) => setTimeout(resolve, api.answerDelay));
  if (!answer.ok) throw failed('missing');
  return bytes;
}

// The bytes of a file as base64 (in pieces: a long argument list overflows the stack).
export function toBase64(buffer) {
  const bytes = new Uint8Array(buffer);
  let text = '';
  for (let at = 0; at < bytes.length; at += 0x8000) {
    text += String.fromCharCode.apply(null, bytes.subarray(at, at + 0x8000));
  }
  return btoa(text);
}
