// Keeping the work on a file between visits. The server stores it in the user's folder
// (POST /api/session) under the file's key, and gives it back when the file opens again (app.js
// takes it up). What is kept is the state as state.sessionOf has it (without the result tracks of an
// earlier save, so that what is kept on a result file still fits the piece) and the page's own part:
// the rows' mix, the clefs of the targets (a viola's staff in treble and bass), the listen toggles,
// the roll's view toggles, the key of the last render (with the engine that made it) and the engine
// chosen for the piece. Not the undo history, what is chosen, each engine's
// last result (remembered for this visit only), where the roll is scrolled or zoomed, nor the save fields.
//
// What the server keeps carries a count, one more at every save. A save names the count it builds on
// (S.session.count: what the open answered, then what the last save answered), and the server keeps
// it only while that is still the count of what it has: so a page never replaces work that another
// window kept on the same piece since this page opened it. Such a save is refused (409): the message
// line says the server's sentence once, and nothing more is kept for the file until it is opened
// again (S.session is null; nothing is sent, also not as the page goes away). The work on the page
// goes on, and a result file is saved as ever. The first save after an open that found what was kept
// unfit for the file (S.session.lost) says so, with the file's bytes, and the server sets the unfit
// work aside as this takes its place. Work kept by a newer version of the program is left alone:
// nothing is kept for that file from its open on (S.session is null, state.keptSession).
//
// It is sent half a second after the last change (changes meanwhile go as one), one request at a
// time: a change made while one is under way waits for it, and then only the newest is sent. Whether
// anything changed is told by the JSON of what would be kept, against what is under way and what the
// server last took (or what the file opened with). Nothing is sent while a request of the page runs
// (its answer is about to change the state: what waits goes once it is over), nor for a file that is
// no longer the open one (an answer about such a file is not heard). Before another file opens, what
// the server does not have yet goes at once. A save that fails otherwise is said once on the message
// line (again only after one has worked, or for another file); the work goes on, and what failed is
// sent again at the next change, before another file opens, or as the page goes away. As the page
// goes away, what the server does not have yet goes in one request the browser delivers by itself,
// when it is small enough for that. It carries the count like any other: when it lands after a save
// that was under way, one of the two is refused, and kept work is never replaced by an older state.
//
//   initKeeping(S, page)   the page's state S, and what this needs of the page:
//                            page.say(text, kind): a sentence on the message line
//   remember()             the work may have changed: kept half a second after the last change
//   taken(known)           a file was opened, or started over (S holds it, S.session what the open
//                          answered of what is kept for it). known: whether what the page shows is what
//                          the server has (a file just opened: what it opened with, unless what was
//                          kept for it did not fit), so that nothing is sent until it changes; else
//                          it is kept at the next change (after a start over; and when what was kept
//                          did not fit, what the file opened with is stored in its place, so that
//                          this is said once)
//   sendNow()              what the server does not have yet is sent at once, while a request runs
//                          too; resolves once nothing is under way (before another file opens)
//   quiet()                for the tools, before they empty the user's folder: what waits is dropped;
//                          once nothing is under way, what the page shows counts as what the server
//                          has, on the count of nothing kept (0)

import { api } from './api.js';
import { t } from './i18n.js';
import { sessionOf } from './state.js';

const WAIT = 500; // the milliseconds from the last change to the request
const LEAVING_MOST = 60000; // the largest body (bytes) sent as the page goes away (a browser takes 64 KiB)

let S = null;
let page = null;
let sent = null; // the JSON the server last took for the open file, or the one it opened with; null: none
let sending = null; // the JSON under way, or null
let waiting = null; // the JSON to send, newest; null while nothing waits
let timer = null; // the half second running, or null
let flying = null; // the request under way: a promise that resolves once it is over (it never rejects)
let failedSaid = false; // whether a failure was said and no save has worked since

// What would be kept now, as JSON (without the count: it tells whether the work changed).
function bodyNow() {
  return JSON.stringify({
    key: S.session.key, name: S.file.name, state: sessionOf(S.doc, S.project),
    page: { mix: S.mix, clefs: S.clefs, listen: S.listen, rollView: S.rollView, rendered: S.rendered, engine: S.engine },
  });
}

// The request that keeps `text` (JSON of bodyNow) for the file `file` (an S.session): the count it
// builds on put in front (as text: the state of a long piece is not made into JSON twice), and after an
// open that found what was kept unfit, `lost` with the file's bytes (the server judges what it has as
// the open did).
function request(text, file) {
  const lost = file.lost ? `,"lost":true,"midi":${JSON.stringify(S.file.midi)}` : '';
  return `{"count":${file.count}${lost},${text.slice(1)}`;
}

function stopTimer() {
  clearTimeout(timer);
  timer = null;
}

export function remember() {
  if (!S?.session) return;
  const body = bodyNow();
  if (body !== (waiting ?? sending ?? sent)) { // a change: the half second begins again (none when it is back to what the server has or gets)
    stopTimer();
    waiting = body === (sending ?? sent) ? null : body;
    if (waiting !== null) timer = setTimeout(due, WAIT);
  } else if (waiting !== null && timer === null) {
    due(); // (its half second went by while a request ran)
  }
}

// The half second is over: what waits is sent, unless a request runs (then once it is over: the
// page calls remember() as it ends) or one of these is under way (then when it returns).
function due() {
  timer = null;
  if (waiting === null || flying || S.busy || !S.session) return;
  send(waiting);
}

// What the server takes is what it has, on the count it answers. What it refuses as not built on what
// it has (409) ends the keeping of this file; what else it refuses, or a request that fails, it does
// not have.
function send(text) {
  const file = S.session;
  sending = text;
  waiting = null;
  flying = api.session(request(text, file)).then((answer) => {
    if (file !== S.session) return;
    sent = text;
    file.count = answer.count;
    file.lost = false;
    failedSaid = false;
  }, (error) => {
    if (file !== S.session) return;
    if (error.status === 409) {
      stopTimer();
      waiting = null;
      S.session = null;
      page.say(error.message, 'bad');
      return;
    }
    if (failedSaid) return;
    failedSaid = true;
    page.say(() => t('session.failed'), 'bad');
  }).finally(() => {
    flying = null;
    sending = null;
    if (file === S.session && waiting !== null && timer === null) due();
  });
}

export function taken(known = true) {
  stopTimer();
  waiting = null;
  failedSaid = false;
  sent = S.session && known && !S.session.lost ? bodyNow() : null;
}

export async function sendNow() {
  if (!S?.session) return;
  stopTimer();
  waiting = null;
  while (flying) await flying;
  if (!S.session) return; // (the save under way was refused: nothing more is kept for this file)
  const body = bodyNow();
  if (body === sent) return;
  send(body);
  await flying;
}

export async function quiet() {
  stopTimer();
  waiting = null;
  while (flying) await flying;
  if (!S?.session) return;
  sent = bodyNow();
  S.session.count = 0;
  S.session.lost = false;
}

export function initKeeping(state, answers) {
  S = state;
  page = answers;
  window.addEventListener('pagehide', () => {
    if (!S.session) return;
    stopTimer();
    const body = bodyNow();
    if (body === (sending ?? sent)) return;
    const asked = request(body, S.session);
    if (new TextEncoder().encode(asked).length >= LEAVING_MOST) return;
    sent = body;
    waiting = null;
    api.sessionLeaving(asked);
  });
}
