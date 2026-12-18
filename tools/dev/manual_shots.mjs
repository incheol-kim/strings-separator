// Takes the pictures of the manual from the page itself, in a headless browser (Edge or Chrome): every picture
// docs/manual-source/shots.json names, and no other.
//
//   node tools/dev/manual_shots.mjs [--lang=ko|en|ja|all] [--out=temp/manual-shots] [--only=name,name] [--list]
//
//   --lang   the language the page speaks in the pictures; all (the default): the three, one after the other
//   --out    where the pictures go: <out>/<lang>/<name>.webp, and <out>/<lang>/index.json with the size of each
//            ({"name": [width, height]}); temp/manual-shots of the repository when not given
//   --only   only these pictures (the scenes they are taken in run whole; index.json keeps what else it had)
//   --list   the names of the pictures, in the order they are taken, and nothing else (nothing is started)
//
// It starts a server of the program of its own, as the page's smoke test does (smoke/machinery.mjs: a free port
// of 127.0.0.1, a user's folder in a temporary folder of its own, copies of the sample pieces: never the files of
// samples/), opens the page in a window of 1600 × 900 in the dark theme (one picture is in the light one), brings
// the page into each picture's state with its own controls and window.separator, draws the marks onto it (MARKS:
// numbered badges, frames, a pointer) and takes the picture, of the window or of a part of it. The pictures are
// taken scene by scene (SCENES); every scene begins as a first visit, with nothing kept in the user's folder.
// Every wait is for a condition, with a bound. A picture that cannot be taken is named, with why; its scene goes
// no further, the other scenes are taken, and the tool ends with status 1. A picture asked for and not taken
// leaves neither an earlier run's picture nor its size in index.json (stopped, indexAfter). The server is ended at
// the end (also after a failure or Ctrl+C), and its port is asked whether anything still answers there.
//
// No path of this computer is in a picture. What the page shows of a folder (the save folder's field, the path
// the message line says after a save) is written as SHOWN_FOLDER in the page just before a picture, after the
// real action has run (CONCEAL); a picture whose page still shows a path of the user's home, the system's
// temporary folder or the repository is not taken. Nor is the program's version in a picture: the label at the
// window's top right is blanked just before each picture, its words hidden and its place kept so that nothing else
// moves (UNVERSIONED, which the demo GIF's tool takes too), so that the pictures need not be taken again for a new
// version; a picture whose label could not be blanked is not taken.
//
// Two pictures need the neural network (engine, differs): where the program cannot use its model (no ONNX
// Runtime, no model file), they are named as failed with the page's reason, and the others are taken (kinds then
// with its seventh switch off, as the page shows it there).

import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { closeAll, openPage } from './browser.mjs';
import { ended, firstVisit, freePort, freshScratch, makeScratch, piece, root, scratch, spawnServer } from './smoke/machinery.mjs';
import { ownSelect, typed } from './smoke/helpers.mjs';
import { PRESSABLE, pressAt } from './smoke/helpers_roll.mjs';

// The window of the pictures, and the folder of a save as the pictures show it (not this computer's).
const SIZE = Object.freeze({ width: 1600, height: 900 });
const SHOWN_FOLDER = 'C:\\Music\\strings';
const LANGUAGES = ['ko', 'en', 'ja'];
const USAGE = 'usage: node tools/dev/manual_shots.mjs [--lang=ko|en|ja|all] [--out=temp/manual-shots] [--only=name,name] [--list]';

// What the page draws onto itself for a picture, as window.__m: elements above everything else that the
// pointer goes through, taken away again by clear().
//   badge(target, n, at, dx, dy)  a numbered mark at a place of the target: tl, t, tr, l, c, r, bl, b, br
//   frame(target, n, pad, at, dx, dy)  a frame around the target (pad: pixels outside it, less than 0 inside),
//                                 with a numbered mark at its place `at` when n is given
//   side(target, n)               a numbered mark in a margin at the window's left edge, beside the target
//   pointer(target, at, dx, dy)   the pointer's tip on the target, with a ring that says "pressed here": at its
//                                 middle (at 'c'), just outside its bottom right corner ('br': a button's words,
//                                 which end its padding before that corner, stay whole), or just below the middle
//                                 of its lower edge ('b': for a narrow field with words on both sides)
//   around(...targets)            the box around them, as [x, y, width, height]
//   room(css)                     a style of the page's for the picture (room for the marks), taken away by clear()
//   cut(pad, ...targets)          the part of the window a picture of them is cut to: the box around them, `pad`
//                                 pixels more on every side, within the window
//   top(pad)                      the top of the window: the bar and the message line, `pad` pixels below it
//   above(target, room)           the `room` pixels above the target, as [x, y, width, height]
//   inside(target, by)            the part of the target within `by`'s box (what of it is seen in a pane that scrolls)
// A target is a selector, an element, or [x, y, width, height] in the window.
const MARKS = `(() => {
  const boxOf = (target) => {
    if (Array.isArray(target)) return { left: target[0], top: target[1], width: target[2], height: target[3] };
    const element = typeof target === 'string' ? document.querySelector(target) : target;
    if (!element) throw new Error('nothing to mark: ' + target);
    const r = element.getBoundingClientRect();
    return { left: r.left, top: r.top, width: r.width, height: r.height };
  };
  const add = (css, text = '') => {
    const element = document.createElement('div');
    element.className = '__m';
    element.style.cssText = 'position:fixed;z-index:99999;pointer-events:none;box-sizing:border-box;' + css;
    element.textContent = text;
    document.body.appendChild(element);
    return element;
  };
  const AMBER = '#ffb300';
  const within = (x, y, w, h) => {
    const left = Math.max(0, Math.floor(x)), top = Math.max(0, Math.floor(y));
    return [left, top, Math.min(innerWidth, Math.ceil(x + w)) - left, Math.min(innerHeight, Math.ceil(y + h)) - top];
  };
  return {
    async clear() {
      document.querySelectorAll('.__m, .__m-room').forEach((element) => element.remove());
      await drawn();
    },
    badge(target, n, at = 'tl', dx = 0, dy = 0) {
      const b = boxOf(target);
      const x = at.includes('l') ? b.left - 8 : at.includes('r') ? b.left + b.width - 12 : b.left + b.width / 2 - 10;
      const y = at.includes('t') ? b.top - 9 : at.includes('b') ? b.top + b.height - 11 : b.top + b.height / 2 - 10;
      add('left:' + (x + dx) + 'px;top:' + (y + dy) + 'px;width:20px;height:20px;border-radius:50%;background:' + AMBER
        + ';color:#1d1300;font:700 12px/17px "Segoe UI",sans-serif;text-align:center;border:1.5px solid #1d1300;box-shadow:0 1px 5px #000a;', String(n));
    },
    frame(target, n = null, pad = 3, at = 'tl', dx = 0, dy = 0) {
      const b = boxOf(target);
      const framed = [b.left - pad, b.top - pad, b.width + 2 * pad, b.height + 2 * pad];
      add('left:' + framed[0] + 'px;top:' + framed[1] + 'px;width:' + framed[2] + 'px;height:' + framed[3]
        + 'px;border:2px solid ' + AMBER + ';border-radius:6px;box-shadow:0 0 0 1px #1d130088;');
      if (n !== null) this.badge(framed, n, at, dx, dy);
    },
    side(target, n) {
      const b = boxOf(target);
      this.badge([13, b.top, 0, b.height], n, 'l');
    },
    around(...targets) {
      const boxes = targets.map(boxOf);
      const left = Math.min(...boxes.map((b) => b.left)), top = Math.min(...boxes.map((b) => b.top));
      return [left, top, Math.max(...boxes.map((b) => b.left + b.width)) - left, Math.max(...boxes.map((b) => b.top + b.height)) - top];
    },
    pointer(target, at = 'c', dx = 0, dy = 0) {
      const b = boxOf(target);
      const x = (at === 'br' ? b.left + b.width + 2 : b.left + b.width / 2) + dx, y = (at === 'c' ? b.top + b.height / 2 : b.top + b.height + 2) + dy;
      add('left:' + (x - 9) + 'px;top:' + (y - 9) + 'px;width:18px;height:18px;border-radius:50%;border:3px solid ' + AMBER + ';box-shadow:0 0 0 1px #1d1300aa, 0 0 10px ' + AMBER + '88;');
      const arrow = add('left:' + (x - 2) + 'px;top:' + (y - 1) + 'px;width:22px;height:22px;');
      arrow.innerHTML = '<svg viewBox="0 0 22 22" width="22" height="22"><path d="M2 1 L2 17 L6.5 13 L9.5 20 L12.5 18.7 L9.6 12 L15.5 12 Z" fill="#fff" stroke="#111" stroke-width="1.4" stroke-linejoin="round"/></svg>';
    },
    async room(css) {
      const style = document.createElement('style');
      style.className = '__m-room';
      style.textContent = css;
      document.head.appendChild(style);
      await drawn();
    },
    cut(pad, ...targets) {
      const [x, y, w, h] = this.around(...targets);
      return within(x - pad, y - pad, w + 2 * pad, h + 2 * pad);
    },
    top(pad = 0) {
      return within(0, 0, innerWidth, document.getElementById('message-row').getBoundingClientRect().bottom + pad);
    },
    above(target, room) {
      const b = boxOf(target);
      return [b.left, b.top - room, b.width, room];
    },
    inside(target, by) {
      const b = boxOf(target), c = boxOf(by);
      const left = Math.max(b.left, c.left), top = Math.max(b.top, c.top);
      return [left, top, Math.max(0, Math.min(b.left + b.width, c.left + c.width) - left), Math.max(0, Math.min(b.top + b.height, c.top + c.height) - top)];
    },
  };
})()`;

// --- the run's state ---------------------------------------------------------------------------------

let page = null; // the page (browser.mjs)
let server = null; // the server the page works with ({ base, stop, said })
let lang = 'ko'; // the language of the pictures being taken
let folder = null; // where they go: <out>/<lang>
let wanted = new Set(); // the names to take
let sizes = {}; // name -> [width, height] of the pictures taken in this language
let taken = []; // the names the scene under way has come to, in order

// --- what the scenes use -----------------------------------------------------------------------------

const run = (expression) => page.evaluate(expression);
// Waits in the page until `condition` (an expression) holds, at most `seconds`; else throws, saying `what`.
async function waitFor(condition, seconds, what) {
  if (!(await run(`until(() => (${condition}), ${seconds})`))) throw new Error(`${what} (waited ${seconds} s)`);
}
// A sentence of the page in its language.
const sentence = (key, values = {}) => run(`(async () => (await import('/i18n.js')).t(${JSON.stringify(key)}, ${JSON.stringify(values)}))()`);
const message = () => run(`({ text: document.getElementById('message').textContent, kind: document.getElementById('message').className })`);
// The marks drawn (an expression that uses __m), and taken away.
const mark = (expression) => run(`(async () => { ${expression}; await drawn(); })()`);
const clear = () => run('__m.clear()');

// A sample piece opened by the copy's path (as `run.bat piece.mid` opens one), its sentence said.
async function open(name) {
  await run(`separator.openPath(${JSON.stringify(piece(name))})`);
  const file = await run('separator.S.file?.name ?? null');
  if (file !== path.basename(piece(name))) throw new Error(`${name} did not open: ${JSON.stringify(await message())}`);
  await run('drawn()');
}
// A button that asks the server pressed (auto-arrange, Render, Save), waited for until the page is no longer
// busy; what the message line says then is of the kind given ('good', 'bad', '' plain), or this throws.
async function press(selector, kind = 'good', seconds = 240) {
  await page.click(selector);
  await waitFor('separator.S.busy === null', seconds, `${selector} did not end`);
  const said = await message();
  if (kind !== null && said.kind !== kind) throw new Error(`after ${selector} the message line says "${said.text}" (${said.kind || 'plain'}), not a ${kind || 'plain'} sentence`);
  await run('drawn()');
}
// The ids of the target tracks, in order, and their instruments.
const targets = () => run('separator.S.project.targets.map((target) => ({ id: target.id, instrument: target.instrument }))');
// A target's row, as a selector.
const rowOf = (id) => `#tracks .row[data-key="t:${id}"]`;
// Zoomed in with + until the score reads (it draws its staves, not the sentence to zoom in), then the view
// taken back to the beginning of the piece.
async function readable() {
  await waitFor("separator.score.said() !== 'score.loading'", 20, 'the music font did not come');
  for (let presses = 0; presses < 12 && (await run('separator.score.said()')) === 'score.zoom'; presses++) {
    await page.click('#zoom-in');
    await run('(async () => { await drawn(); await drawn(); })()');
  }
  await run("(async () => { document.getElementById('hscroll').scrollLeft = 0; await drawn(); await drawn(); })()");
  if (!(await run('until(() => separator.score.said() === null, 5)'))) throw new Error(`the score does not read: it says ${await run('separator.score.said()')}`);
}
// The roll set to show `span` ticks from `from` across, the pitches low .. high up and down, drawn.
const showRoll = ({ from, span, low, high }) => run(`(async () => {
  const { fitPitch } = await import('/geometry.js'), { scrollToTick } = await import('/app.js');
  const S = separator.S, roll = document.getElementById('roll');
  S.view.pxPerTick = roll.clientWidth / ${span};
  S.roll = fitPitch(${low}, ${high}, roll.clientHeight);
  scrollToTick(Math.max(0, ${from}));
  await drawn();
  separator.roll.draw();
  await drawn();
})()`);
// The four bars of the roll that hold the most of the result notes `which` (an expression of a note), half a bar's
// room on either side, and the pitches of those notes there, two octaves at least: what showRoll takes. null:
// there is no such note.
const mostOf = (which) => run(`(() => {
  const S = separator.S, bar = S.doc.ppq * 4, span = bar * 4;
  const notes = separator.roll.shown().results.filter((note) => ${which});
  let best = null;
  for (const start of new Set(notes.map((note) => Math.floor(note.tick / bar) * bar))) {
    const within = notes.filter((note) => note.tick >= start && note.tick + note.dur <= start + span);
    if (within.length && (!best || within.length > best.within.length)) best = { start, within };
  }
  if (!best) return null;
  const pitches = best.within.map((note) => note.pitch), low = Math.min(...pitches), high = Math.max(...pitches);
  const middle = (low + high) / 2, half = Math.max((high - low) / 2 + 2, 12);
  return { from: best.start - bar / 2, span: span + bar, low: Math.round(middle - half), high: Math.round(middle + half) };
})()`);
// The first of the result notes `which` (an expression of a note) that the roll shows away from its edges (its id;
// null: none).
const firstInView = (which) => run(`(() => {
  const roll = document.getElementById('roll').getBoundingClientRect();
  return separator.roll.shown().results.filter((note) => ${which}).map((note) => ({ id: note.id, at: separator.roll.placeOf(note.id) }))
    .find((one) => one.at && one.at.x > roll.left + 40 && one.at.x < roll.right - 40 && one.at.y > roll.top + 10 && one.at.y < roll.bottom - 10)?.id ?? null;
})()`);
// Where a staff of the score lies (its key: 'source', 't:<id>'), as the score lays its bands out
// (geometry.scoreBands, scrolled as the score is): [top, height] in the window.
const staffBand = (key) => run(`(async () => {
  const { scoreBands } = await import('/geometry.js');
  const staves = separator.score.staves(), at = staves.findIndex((staff) => staff.key === ${JSON.stringify(key)});
  if (at < 0) throw new Error('the score has no staff ' + ${JSON.stringify(key)});
  const band = scoreBands(staves.map((staff) => staff.staves), separator.score.scroll())[at];
  return [document.getElementById('score').getBoundingClientRect().top + band.y, band.h];
})()`);
// A row of the rows scrolled to the top of their pane, `room` pixels below it.
const rowsTo = (row, room = 0) => run(`(async () => {
  const rows = document.getElementById('tracks'), at = document.querySelector(${JSON.stringify(row)}).getBoundingClientRect();
  rows.scrollTop += at.top - rows.getBoundingClientRect().top - ${room};
  await drawn();
})()`);
// A panel open under its button, cut to the panel itself: nothing of the page behind it shows at its sides, and
// nothing of the bar above it (cut to the panel's width, the bar's row would be cut off mid-word).
const panelCut = (panel) => `(() => {
  const at = document.querySelector(${JSON.stringify(panel)}).getBoundingClientRect();
  return __m.cut(0, [at.left, at.top, at.width, at.height]);
})()`;
// A row with the room around it that its marks are given: cut from the window's left, 820 pixels wide.
const rowCut = (row) => `(() => { const at = document.querySelector(${JSON.stringify(row)}).getBoundingClientRect(); return [0, at.top - 26, 820, at.height + 52]; })()`;
// A result note's box in the window, as [x, y, width, height] (for a frame).
const noteBox = (id) => run(`(async () => {
  const { noteBox } = await import('/geometry.js');
  const S = separator.S, note = separator.roll.shown().results.find((one) => one.id === ${JSON.stringify(id)});
  if (!note) throw new Error('the roll does not show ' + ${JSON.stringify(id)});
  const at = document.getElementById('roll').getBoundingClientRect(), box = noteBox(note, S.view, S.roll);
  return [at.left + box.x, at.top + box.y, box.w, box.h];
})()`);
// Saved for real into the temporary folder (the folder's field set to it just before), the message line saying so.
async function save() {
  const into = `${scratch}/saved`;
  fs.mkdirSync(into, { recursive: true });
  await run(typed('#save-folder', into));
  await press('#save');
}
// The theme set by the page's own button, drawn.
async function theme(name) {
  if ((await run('document.documentElement.dataset.theme')) !== name) await page.click('#theme');
  await waitFor(`document.documentElement.dataset.theme === ${JSON.stringify(name)}`, 2, `the theme did not become ${name}`);
  await run('(async () => { await drawn(); await drawn(); })()');
}
// An engine chosen in #engine as a person does: the select set, then its change.
const chooseEngine = (name) => run(`(() => {
  const select = document.getElementById('engine');
  select.value = ${JSON.stringify(name)};
  select.dispatchEvent(new Event('change', { bubbles: true }));
})()`);
// Room above the groups of the bar, for the badges over them; a group of the bar cut with that room.
const BAR_ROOM = '#controls .group { margin-top: 24px !important; }';
const groupCut = (selector) => `__m.cut(4, ${JSON.stringify(selector)}, __m.above(${JSON.stringify(selector)}, 22))`;
// The message line framed with its number at its left, where its words are moved over to make room for it.
const markMessage = async (n) => {
  await run("__m.room('#message { padding-left: 36px !important; }')");
  await mark(`__m.frame('#message', ${n}, -1, 'l', 15)`);
};
// The roll's row, cut to the window's width.
const ROLL_CUT = '__m.cut(0, "#roll-row")';

// A border between the panes dragged by the mouse as a hand drags it, in five moves, until the pane it sizes is
// `height` pixels high as far as the page lets it be: #split sizes the rows (down: higher), #split-score the
// score (up: higher; 0 folds it).
async function paneTo(border, height) {
  const pane = border === 'split' ? 'tracks' : 'score-row', sign = border === 'split' ? 1 : -1;
  const at = await run(`(() => { const split = document.getElementById(${JSON.stringify(border)}).getBoundingClientRect(), pane = document.getElementById(${JSON.stringify(pane)});
    return { x: split.left + split.width / 2, y: split.top + split.height / 2, height: pane.hidden ? 0 : pane.getBoundingClientRect().height }; })()`);
  const toY = Math.max(1, Math.min(SIZE.height - 1, at.y + sign * (height - at.height)));
  await page.mouse('down', at.x, at.y);
  for (let move = 1; move <= 5; move++) await page.mouse('move', at.x, at.y + ((toY - at.y) * move) / 5);
  await page.mouse('up', at.x, toY);
  await run('(async () => { await drawn(); await drawn(); })()');
}

// The folders of this computer the page may show, as patterns (either slash, any case), the longest first; and
// what of this computer no picture may show.
const folderPattern = (folder) => folder.replaceAll('\\', '/').split('/').map((part) => part.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('[\\\\/]');
const concealed = () => [`${scratch}/saved`, `${scratch}/pieces`, scratch].map(folderPattern).join('|');
const privatePaths = () => [os.homedir(), os.tmpdir(), root, scratch].map((one) => one.replaceAll('\\', '/').toLowerCase());

// What the page shows of a folder of this computer written as SHOWN_FOLDER: in its fields (the save folder), on
// the message line and in the sound's status (the path of a save). Then whether a path of this computer still
// shows anywhere in the page's text or fields: the first found, or null. (The demo GIF's tool takes its plates
// with it too.)
export const CONCEAL = () => `(() => {
  const pattern = new RegExp('(?:' + ${JSON.stringify(concealed())} + ')([\\\\\\\\/]?)', 'gi');
  const shown = (text) => text.replace(pattern, (whole, slash) => ${JSON.stringify(SHOWN_FOLDER)} + (slash ? '\\\\' : ''));
  for (const field of document.querySelectorAll('input[type="text"]')) {
    const after = shown(field.value);
    if (after !== field.value) field.value = after;
  }
  for (const id of ['message', 'sound-status']) {
    const element = document.getElementById(id);
    if (pattern.test(element.textContent)) element.textContent = shown(element.textContent);
    pattern.lastIndex = 0;
  }
  const seen = [document.body.innerText, ...[...document.querySelectorAll('input, textarea')].map((field) => field.value)].join('\\n').replaceAll('\\\\', '/').toLowerCase();
  return ${JSON.stringify(privatePaths())}.find((one) => seen.includes(one)) ?? null;
})()`;

// The program's version label (top right of the window) blanked for the picture: its words hidden, its place kept,
// so that nothing else of the window moves. Whether it is hidden now. (The demo GIF's tool takes its plates with it
// too.)
export const UNVERSIONED = `(() => {
  const label = document.getElementById('version');
  label.style.visibility = 'hidden';
  return getComputedStyle(label).visibility === 'hidden';
})()`;

// The picture `name` taken, if it is wanted, of the window or of the part `cut` (an expression that gives
// [x, y, width, height], such as __m.cut(…)); the marks are taken away after it. The pointer is first put where
// it shows nothing (and a help balloon goes), unless `stay`: a picture of what the pointer does; then the folders
// are written as SHOWN_FOLDER (CONCEAL) and the version label is blanked (UNVERSIONED). The scene is done
// with the name (`taken`) once its picture is written, or at once when it was not asked for: what fails before
// that fails at this picture.
async function shot(name, cut = null, { stay = false } = {}) {
  if (!wanted.has(name)) {
    taken.push(name);
    await clear();
    return;
  }
  if (!stay) {
    await page.move(SIZE.width - 5, SIZE.height - 5);
    await waitFor("document.getElementById('balloon').hidden", 3, 'a help balloon stays');
  }
  const leaked = await run(CONCEAL());
  if (leaked) throw new Error(`the page shows a path of this computer (${leaked})`);
  if (!(await run(UNVERSIONED))) throw new Error(`the version label could not be blanked for the picture ${name}`);
  const clip = cut === null ? null : await run(cut);
  sizes[name] = await page.shot(path.join(folder, `${name}.webp`), clip ? { clip } : {});
  taken.push(name);
  console.log(`${lang}/${name}: ${sizes[name].join(' x ')}`);
  await clear();
}

// What a scene that stopped leaves (no page needed: a Node test holds it). `shots`: its pictures in order;
// `taken`: the names it was done with (shot); `wanted`: the names asked for. The picture under way when it stopped
// (null: it stopped after its last), those after it, and of these the ones asked for: named as not taken, and
// neither their old pictures nor their old sizes kept.
export function stopped(shots, taken, wanted) {
  const at = shots[taken.length] ?? null;
  const after = at === null ? [] : shots.slice(taken.length + 1);
  return { at, after, missing: [...(at === null ? [] : [at]), ...after].filter((name) => wanted.has(name)) };
}

// What a language's index.json holds after a run (no page needed: a Node test holds it): of `shots`, in their
// order, the pictures taken now (`sizes`: name -> [width, height]) and, of those not asked for (`wanted`), what it
// held (`had`); `gone`: the names asked for and not taken, whose pictures are removed. -> { index: [[name, size]], gone }
export function indexAfter(shots, had, sizes, wanted) {
  const index = shots.filter((name) => sizes[name] || (!wanted.has(name) && had[name])).map((name) => [name, sizes[name] ?? had[name]]);
  return { index, gone: shots.filter((name) => wanted.has(name) && !sizes[name]) };
}

// --- the scenes --------------------------------------------------------------------------------------
//
// Each is the names of its pictures, in the order it takes them, and what it does: it begins as a first visit
// (begin), and shot() takes each picture where it stands.

// The quick start, the window as a whole, the bar, saving. (A button of the bar that a step presses is framed: a
// pointer beside it would lie over the words of the control next to it, in one language or another.)
async function firstSteps() {
  await open('sketch');
  await mark("__m.frame('#open', null, 3); __m.frame('#tracks .row.source', null, -1)");
  await shot('qs-1');

  await press('#auto');
  // (the target rows framed as far as their pane shows them: the last ones lie below its end)
  await mark(`__m.frame('#auto', null, 3);
    const rows = [...document.querySelectorAll('#tracks .row.target')];
    __m.frame(__m.inside(__m.around(rows[0], rows[rows.length - 1]), '#tracks'), null, -1)`);
  await shot('qs-2');

  // the parts of the window framed, numbered in a margin at its left edge
  await readable();
  await run("__m.room('body { padding-left: 26px !important; }')");
  await mark(`const parts = ['#controls', '#message-row', __m.around('#ruler-row', '#tracks'), '#roll-row', '#score-row'];
    parts.forEach((part, place) => { __m.frame(part, null, -2); __m.side(part, place + 1); })`);
  await shot('window');
  await theme('light');
  await shot('light');
  await theme('dark');

  await run(`__m.room(${JSON.stringify(BAR_ROOM)})`);
  await mark(`const groups = [...document.querySelectorAll('#controls-main .group'), document.getElementById('g-brand')];
    groups.forEach((group, place) => __m.frame(group, place + 1, 5, 'tl', 10, -5))`);
  await shot('menu', '__m.cut(0, "#controls")');

  // listening: played until the clock is past six seconds (the SoundFont loads first)
  await page.click('#play');
  await waitFor('separator.player.playing && separator.player.seconds() > 6', 120, 'the piece did not play');
  await mark("__m.frame('#play', null, 3); __m.frame('#g-play .listen', null, 3)");
  await shot('qs-3');
  await page.click('#play');
  await waitFor('!separator.player.playing', 5, 'the playing did not pause');

  // a note on T1 alone in the first bars, chosen, its menu's second line (fix to T2) pressed
  const notes = await run(PRESSABLE);
  const [first, second] = await targets();
  const ppq = await run('separator.S.doc.ppq');
  const note = notes.find((one) => one.targets.length === 1 && one.targets[0] === first.id && one.tick >= ppq * 2);
  if (!note) throw new Error('no note on T1 alone in the first bars');
  await pressAt(page, note);
  await waitFor("!document.getElementById('menu').hidden", 5, 'the menu of the chosen note did not come');
  await mark("__m.pointer('#menu button:nth-child(2)', 'br')");
  await shot('qs-4');
  await page.click('#menu button:nth-child(2)');
  await waitFor(`(separator.S.project.manual[${JSON.stringify(note.id)}] ?? []).join() === ${JSON.stringify(second.id)}`, 5, 'the note was not fixed to T2');
  await page.key('Escape');

  await save();
  await mark("__m.frame('#save', null, 3); __m.frame('#message', null, -1)");
  await shot('qs-5', '__m.top(4)');

  await run(`__m.room(${JSON.stringify(BAR_ROOM)})`);
  await mark(`__m.badge('#save-name', 1, 't', 0, -12);
    __m.badge('#save-folder', 2, 't', 0, -12);
    __m.badge('label:has(#incremental)', 3, 't', 0, -12);
    __m.badge('label:has(#include-deleted)', 4, 't', 0, -12);
    __m.badge('#save', 5, 't', 0, -12)`);
  await shot('saving', groupCut('#g-save'));

  // (a short name typed, so that the next one, k525_sep_002.mid, is whole in its field from its start: a field
  // moved to its end cuts its first letter)
  await run(typed('#save-name', 'k525_sep.mid'));
  await page.click('#incremental');
  await save();
  const next = await run("document.getElementById('save-name').value");
  if (next !== 'k525_sep_002.mid') throw new Error(`incremental: the name field holds ${JSON.stringify(next)}, not k525_sep_002.mid`);
  if (await run("(() => { const field = document.getElementById('save-name'); return field.scrollWidth > field.clientWidth; })()")) {
    throw new Error('incremental: the name k525_sep_002.mid does not fit its field');
  }
  await markMessage(3);
  await mark("__m.frame('#save-name', 1, 2); __m.frame('label:has(#incremental)', 2, 4)");
  await shot('incremental', '__m.top(4)');
}

// What a file brings: its tracks as source rows, the panel of source tracks, the ranges (the whole Coriolan,
// whose strings are named).
async function sources() {
  await open('coriolan');
  await page.click('#manage');
  await waitFor("!document.getElementById('manage-panel').hidden", 3, 'the panel of source tracks did not open');
  await shot('sources', panelCut('#manage-panel'));
  await page.key('Escape');
  await waitFor("document.getElementById('manage-panel').hidden", 3, 'the panel of source tracks did not close');

  // the first row whose instrument was read from its track's name, with room around it for the marks
  const key = await run("document.querySelector('#tracks .row.source .tag')?.closest('.row').dataset.key ?? null");
  if (!key) throw new Error('no source row says its instrument was read from its name');
  const row = `#tracks .row[data-key="${key}"]`;
  await run(`__m.room(${JSON.stringify(`${row} { margin: 26px 0 26px; }`)})`);
  await rowsTo(row, 26);
  await mark(`const at = (selector) => document.querySelector(${JSON.stringify(row)} + ' ' + selector);
    __m.badge(at('.number'), 1, 't', 0, -12);
    __m.badge(at('.tag'), 2, 't', 0, -12);
    __m.badge(at('select.instrument'), 3, 't', 0, -12);
    __m.badge(at('.use'), 4, 'b', 0, 12);
    __m.badge(at('.remove'), 5, 'b', 0, 12);
    __m.badge(at('.mute'), 6, 'b', 0, 12);
    __m.badge(at('.solo'), 7, 'b', 0, 12);
    __m.badge(at('.volume'), 8, 'b', 0, 12);
    __m.badge(at('.view'), 9, 'b', 0, 12)`);
  await shot('row-source', rowCut(row));

  await page.click('#ranges');
  await waitFor("!document.getElementById('ranges-panel').hidden", 3, 'the panel of ranges did not open');
  await shot('ranges', panelCut('#ranges-panel'));
  await page.key('Escape');
}

// Auto-arrange: what it says, a target's row and its own settings, safe and the two extends.
async function arranging() {
  await open('sketch');
  await press('#auto');
  // (the render's sentence holds the hint: a divisi, a small number, said as the hint's sentence says it)
  const hint = await run('separator.S.rendered?.overflow?.divisiHint ?? null');
  const hinted = hint === null ? null : await sentence('render.hint', { divisi: hint });
  if (hinted === null || !(await message()).text.includes(hinted)) throw new Error(`after auto-arrange the message line says "${(await message()).text}", and no divisi would seat the notes on other (the hint: ${hint})`);
  await markMessage(1);
  await shot('divisi-hint', '__m.top(4)');

  const [first] = await targets();
  const row = rowOf(first.id);
  await run(`__m.room(${JSON.stringify(`${row} { margin: 26px 0 26px; }`)})`);
  // (its title numbered above it; the line of the controls framed and numbered at its left, where the line leaves
  // room; the line of its own settings framed and numbered below it)
  await mark(`const at = (selector) => document.querySelector(${JSON.stringify(row)} + ' ' + selector);
    __m.badge(at('.number'), 1, 't', 0, -12);
    __m.badge(at('select.instrument'), 2, 't', 0, -12);
    __m.frame(__m.around(at('.remove'), at('.view')), 3, 2, 'l', -14);
    __m.frame(at('.settings'), 4, 2, 'b', 0, 12)`);
  await shot('row-target', rowCut(row));

  // its own divisi set to 2: used from the next render on (Render comes on)
  await run(`__m.room(${JSON.stringify(`${row} { margin: 26px 0 26px; }`)})`);
  await run(typed(ownSelect(first.id, 'divisi'), '2'));
  await mark(`__m.frame(${JSON.stringify(`${row} .settings`)}, null, 2); __m.pointer(${JSON.stringify(`${row} select[data-setting="divisi"]`)}, 'b')`);
  await shot('row-own', rowCut(row));

  // safe on, the two extends at 0: the usual choice would send notes to other, so nothing is arranged
  await page.click('#auto-safe');
  await press('#auto', 'bad');
  await markMessage(1);
  await mark("__m.frame('label:has(#auto-safe)', 2, 2, 'r', 18)");
  await shot('safe', '__m.top(4)');

  await run(typed('#auto-divisi-to', 2));
  await run(typed('#auto-tracks-to', 5));
  await run(`__m.room(${JSON.stringify(BAR_ROOM)})`);
  await mark(`__m.badge('#auto', 1, 't', 0, -12);
    __m.badge('label:has(#auto-divisi-to)', 2, 't', 0, -12);
    __m.badge('label:has(#auto-tracks-to)', 3, 't', 0, -12);
    __m.badge('label:has(#auto-safe)', 4, 't', 0, -12)`);
  await shot('auto-settings', groupCut('#g-auto'));
}

// A long render: the bar of how far it is with Cancel, then Cancel (the long sample, the five strings at divisi 3).
async function progress() {
  await open('coriolanSketch');
  for (let added = 0; added < 5; added++) await page.click('#add-target');
  const made = await targets();
  for (const [place, instrument] of [[1, 'vn2'], [2, 'va'], [3, 'vc'], [4, 'cb']]) await run(typed(`${rowOf(made[place].id)} select.instrument`, instrument));
  await run(typed('#divisi', 3));
  const instruments = (await targets()).map((one) => one.instrument).join();
  if (instruments !== 'vn1,vn2,va,vc,cb') throw new Error(`the targets are ${instruments}`);
  await page.click('#render');
  await waitFor("document.getElementById('progress-time').textContent !== ''", 60, 'the bar of the render did not say the time that remains');
  await markMessage(2);
  await mark("__m.frame('#progress', 1, 2)");
  await shot('progress', '__m.top(4)');

  await page.click('#cancel');
  await waitFor('separator.S.busy === null', 15, 'Cancel did not end the render');
  const said = await message(), cancelled = await sentence('render.cancelled');
  if (said.text !== cancelled) throw new Error(`after Cancel the message line says "${said.text}", not "${cancelled}"`);
  await markMessage(1);
  await shot('cancelled', '__m.top(4)');
}

// The two engines: the choice beside Render, the notes they place differently, the kinds of notes the roll draws.
// (Where the program cannot use its model, the kinds are taken with the seventh off, as the page then shows
// them, and the two pictures of the engines fail, saying why.)
async function engines() {
  await open('sketch');
  await press('#auto');
  const usable = await run("(() => { const option = document.querySelector('#engine option[value=\"model\"]'); return option ? !option.disabled : null; })()");
  if (usable) {
    await chooseEngine('model');
    await press('#render');
    const both = await run('Boolean(separator.S.results.rules && separator.S.results.model)');
    if (!both) throw new Error('the two engines have not both rendered the piece');
  }
  // the roll made higher (the rows lower, the score folded)
  await paneTo('split', 340);
  await paneTo('split-score', 0);
  // (what the left column of the roll holds: its first line and the kinds' three)
  await shot('kinds', "__m.cut(8, '#roll-view .label', 'label:has(#roll-target)', 'label:has(#roll-kind-doubled)', 'label:has(#roll-kind-deleted)', 'label:has(#roll-kind-differs)')");

  if (!usable) {
    const why = await run("document.getElementById('engine').dataset.tipText ?? ''");
    throw new Error(`the neural network cannot be used here${why ? `: ${why}` : ' (the server does not offer it)'}`);
  }
  await run(`__m.room(${JSON.stringify(BAR_ROOM)})`);
  await mark("__m.badge('label:has(#engine)', 1, 't', 0, -12); __m.badge('#render', 2, 't', 0, -12)");
  await shot('engine', groupCut('#g-render'));

  // the four bars where the most notes differ
  const view = await mostOf('note.differs && note.targets[0] !== "deleted"');
  if (!view) throw new Error('the two engines place no note differently');
  await showRoll(view);
  const marked = await firstInView('note.differs');
  if (!marked) throw new Error('no note the engines place differently is in view');
  const box = await noteBox(marked);
  await mark(`__m.frame('label:has(#roll-kind-differs)', 1, 2, 'r', 18); __m.frame(${JSON.stringify(box)}, 2, 4)`);
  await shot('differs', ROLL_CUT);
}

// The hand on the notes: choosing them, their menu, a note fixed, out of range, deleted; doubling; undo.
async function hand() {
  await open('sketch');
  await press('#auto');
  // the roll made higher (the rows lower, the score folded), its first four bars across
  await paneTo('split', 340);
  await paneTo('split-score', 0);
  const notes = await run(PRESSABLE);
  const list = await targets(), ppq = await run('separator.S.doc.ppq');
  const on = (note, target) => note.targets.length === 1 && note.targets[0] === target.id;
  await mark(`__m.badge('label:has(#roll-target)', 1, 'r', 18);
    __m.badge('label:has(#roll-kind-doubled)', 2, 'r', 18);
    __m.badge('#keys', 3, 'c');
    __m.badge('#roll', 4, 'tl', 24, 20)`);
  await shot('roll', ROLL_CUT);

  // a box drawn over the notes of the second bar's upper part, the button held while the picture is taken
  const boxed = notes.filter((note) => note.tick >= ppq * 4 && note.tick < ppq * 6);
  if (boxed.length < 3) throw new Error('too few notes in the second bar to choose with a box');
  const xs = boxed.map((note) => note.x), ys = boxed.map((note) => note.y);
  const from = { x: Math.min(...xs) - 14, y: Math.min(...ys) - 12 }, to = { x: Math.max(...xs) + 14, y: Math.round((Math.min(...ys) + Math.max(...ys)) / 2) };
  await page.mouse('down', from.x, from.y);
  for (const step of [0.3, 0.6, 1]) await page.mouse('move', Math.round(from.x + (to.x - from.x) * step), Math.round(from.y + (to.y - from.y) * step));
  await waitFor('separator.S.box !== null && separator.S.chosen.length > 0', 3, 'the box chose nothing');
  await mark(`__m.pointer([${to.x}, ${to.y}, 0, 0])`);
  await shot('choose', ROLL_CUT, { stay: true });
  await page.mouse('up', to.x, to.y);
  await waitFor("separator.S.box === null && !document.getElementById('menu').hidden", 3, 'the menu of the chosen notes did not come');
  await mark("__m.frame('#menu', 1, 3)");
  await shot('hand-menu', ROLL_CUT);

  // a note on T1 alone fixed to T2 by its menu
  await page.key('Escape');
  const fixed = notes.find((note) => on(note, list[0]) && note.tick >= ppq * 2 && !boxed.includes(note));
  if (!fixed) throw new Error('no note on T1 alone to fix');
  await pressAt(page, fixed);
  await waitFor("!document.getElementById('menu').hidden", 5, 'the menu of the chosen note did not come');
  await page.click('#menu button:nth-child(2)');
  await waitFor(`(separator.S.project.manual[${JSON.stringify(fixed.id)}] ?? []).join() === ${JSON.stringify(list[1].id)}`, 5, 'the note was not fixed to T2');
  await page.key('Escape');
  await mark(`__m.frame(${JSON.stringify(await noteBox(fixed.id))}, 1, 5)`);
  await shot('fixed', ROLL_CUT);

  // a note below the first violin's range fixed to it by its key
  const low = (await run('separator.S.project.ranges.vn1'))[0];
  const below = notes.find((note) => note.targets.length === 1 && !on(note, list[0]) && note.pitch < low && note.id !== fixed.id && note.tick >= ppq * 2);
  if (!below) throw new Error('no note below the first violin in the first bars');
  await pressAt(page, below);
  await page.key('Digit1');
  await waitFor(`(separator.S.project.manual[${JSON.stringify(below.id)}] ?? []).join() === ${JSON.stringify(list[0].id)}`, 5, 'the low note was not fixed to T1');
  await page.key('Escape');
  await mark(`__m.frame(${JSON.stringify(await noteBox(below.id))}, 1, 5)`);
  await shot('out', ROLL_CUT);

  // a note deleted with the key Delete: the deleted row comes, at the bottom of the rows
  const gone = notes.find((note) => note.targets.length === 1 && ![fixed.id, below.id].includes(note.id) && note.tick >= ppq * 2 && !boxed.includes(note));
  if (!gone) throw new Error('no other note on one track in the first bars to delete');
  await pressAt(page, gone);
  await page.key('Delete');
  await waitFor(`(separator.S.project.manual[${JSON.stringify(gone.id)}] ?? null)?.length === 0 && document.querySelector('[data-key="deleted"]') !== null`, 5, 'the note was not deleted');
  await page.key('Escape');
  await run("(async () => { const rows = document.getElementById('tracks'); rows.scrollTop = rows.scrollHeight; await drawn(); })()");
  await mark(`__m.frame(${JSON.stringify(await noteBox(gone.id))}, 1, 5); __m.frame('[data-key="deleted"]', 2, -2, 'l', 120)`);
  await shot('deleted', '__m.cut(0, "[data-key=\\"deleted\\"]", "#roll-row")');

  // doubling on, rendered: a phrase played along on a track that rests
  await page.click('#doubling');
  await press('#render');
  const doubled = await mostOf('note.doubled');
  if (!doubled) throw new Error('with doubling on no note is doubled');
  await showRoll(doubled);
  const one = await firstInView('note.doubled');
  if (!one) throw new Error('no doubled note is in view');
  await mark(`__m.frame(${JSON.stringify(await noteBox(one))}, 1, 5)`);
  await shot('doubled', ROLL_CUT);

  // a step taken back: undo and redo both on
  await page.key('KeyZ', { ctrl: true });
  await waitFor("!document.getElementById('undo').disabled && !document.getElementById('redo').disabled", 5, 'undo and redo are not both on');
  await run(`__m.room(${JSON.stringify(BAR_ROOM)})`);
  await mark(`__m.badge('#reset-fixed', 1, 't', 0, -12);
    __m.badge('#reset-deleted', 2, 't', 0, -12);
    __m.badge('#undo', 3, 't', 0, -12);
    __m.badge('#redo', 4, 't', 0, -12)`);
  await shot('undo', groupCut('#g-hand'));
}

// The score: a grand staff, the staves of the targets, a chosen note in it, zoomed out, a viola's clef.
async function score() {
  await open('sketch');
  await readable();
  await shot('score-grand', '__m.cut(0, "#score-row")');

  // the score made as high as it can be (the rows at one row's height, the roll at its least)
  await press('#auto');
  await paneTo('split', 90);
  await paneTo('split-score', SIZE.height);
  await readable();
  await shot('score', '__m.cut(0, "#score-row")');

  // a note on T1 chosen in the roll: drawn as chosen in the score too, on its staff (the roll higher again)
  await paneTo('split-score', 380);
  const notes = await run(PRESSABLE);
  const [first] = await targets(), ppq = await run('separator.S.doc.ppq');
  const note = notes.find((one) => one.targets.length === 1 && one.targets[0] === first.id && one.tick >= ppq * 4);
  if (!note) throw new Error('no note on T1 alone in the first bars');
  await pressAt(page, note);
  await waitFor(`separator.S.chosen.join() === ${JSON.stringify(note.id)} && separator.score.said() === null`, 5, 'the note was not chosen, or the score does not read');
  const [top, height] = await staffBand(`t:${first.id}`);
  await mark(`__m.frame(${JSON.stringify(await noteBox(note.id))}, 1, 5); __m.frame(${JSON.stringify([note.x - 40, top, 80, height])}, 2, 0)`);
  await shot('score-chosen', '__m.cut(0, "#roll-row", "#score-row")');
  await page.key('Escape');

  // the whole piece across: too narrow to read, the score says to zoom in
  await page.click('#zoom-fit');
  await waitFor("separator.score.said() === 'score.zoom'", 5, 'the score zoomed out does not say to zoom in');
  await shot('score-far', '__m.cut(0, "#score-row")');

  // the viola's clef button pressed: its staff in treble and bass. (The roll and the score without the sources,
  // so that the targets' staves stand at the score's top; the rows scrolled to the viola's.)
  await readable();
  const viola = (await targets()).find((one) => one.instrument === 'va');
  if (!viola) throw new Error('auto-arrange made no viola');
  const violaRow = rowOf(viola.id), violaStaff = `t:${viola.id}`;
  await page.click('#roll-source');
  await waitFor("separator.score.staves()[0]?.key !== 'source'", 5, 'the sources are still in the score');
  await rowsTo(violaRow);
  await page.click(`${violaRow} button.clef`);
  await waitFor(`separator.score.staves().find((staff) => staff.key === ${JSON.stringify(violaStaff)})?.clef === null && separator.score.said() === null`, 5, "the viola's staff is not in treble and bass");
  // (the viola's band framed across the whole score pane, its gutter included)
  const [staffTop, staffHeight] = await staffBand(violaStaff);
  const [paneLeft, paneWidth] = await run("(() => { const at = document.getElementById('score-row').getBoundingClientRect(); return [at.left, at.width]; })()");
  await mark(`__m.frame(${JSON.stringify(`${violaRow} button.clef`)}, 1, 3, 'r', 18); __m.frame(${JSON.stringify([paneLeft + 4, staffTop, paneWidth - 8, staffHeight])}, 2, 0, 'l', 90)`);
  await shot('viola-clef');
}

// The sound and the message line: the SoundFont held back while play waits for it, mute and solo, the settings
// at the right, a help balloon.
async function listening() {
  await run(`(() => {
    const fetching = separator.api.soundfont;
    const held = new Promise((resolve) => { window.__letFontGo = resolve; });
    separator.api.soundfont = async () => { await held; return fetching(); };
  })()`);
  await open('sketch');
  await press('#auto');
  await page.click('#play');
  await waitFor("document.getElementById('sound-status').textContent !== ''", 5, 'the sound says nothing while play waits for the SoundFont');
  await markMessage(1);
  await mark("__m.frame('#sound-status', 2, 3, 'r', 18)");
  await shot('message', '__m.top(4)');
  await run(`__m.room(${JSON.stringify(BAR_ROOM)})`);
  await mark("__m.badge('label:has(#sound)', 1, 't', 0, -12); __m.badge('#sound-status', 2, 't', 0, -12)");
  await shot('sound', groupCut('#g-play'));
  await run('window.__letFontGo()');
  await waitFor('separator.player.playing', 120, 'the piece did not play once the SoundFont came');
  await page.click('#play');
  await waitFor('!separator.player.playing', 5, 'the playing did not pause');

  const [first, second] = await targets();
  await page.click(`${rowOf(second.id)} .mute`);
  const row = rowOf(first.id);
  await mark(`__m.frame('#g-play .listen', 1, 3);
    __m.frame(${JSON.stringify(`${row} .mute`)}, 2, 2);
    __m.frame(${JSON.stringify(`${row} .solo`)}, 3, 2, 'tr');
    __m.frame(${JSON.stringify(`${row} .volume`)}, 4, 2, 'tr')`);
  await shot('listen', `__m.cut(0, '#controls', ${JSON.stringify(rowOf(second.id))})`);

  await run(`__m.room('#g-right { padding-top: 24px !important; }')`);
  await mark(`__m.badge('#language', 1, 't', 0, -12);
    __m.badge('label:has(#tips)', 2, 't', 0, -12);
    __m.badge('#theme', 3, 't', 0, -12);
    __m.badge(__m.around('#zoom-out', '#zoom-in'), 4, 't', 0, -12)`);
  await shot('settings', '__m.cut(4, "#g-right")');

  // (the pointer drawn where the mouse rests)
  await page.hover('#auto');
  await waitFor("!document.getElementById('balloon').hidden", 5, 'no help balloon came');
  await mark("__m.pointer('#auto', 'br')");
  await shot('balloon', '__m.cut(12, "#auto", "#balloon")', { stay: true });
}

// A file opened again: the work on it is there again.
async function resumed() {
  await open('sketch');
  await press('#auto');
  await open('sketch');
  const back = await sentence('opened.resumed');
  if (!(await message()).text.includes(back)) throw new Error(`the file opened again says "${(await message()).text}"`);
  await markMessage(1);
  await shot('resumed');
}

const SCENES = [
  { shots: ['qs-1', 'qs-2', 'window', 'light', 'menu', 'qs-3', 'qs-4', 'qs-5', 'saving', 'incremental'], take: firstSteps },
  { shots: ['message', 'sound', 'listen', 'settings', 'balloon'], take: listening },
  { shots: ['sources', 'row-source', 'ranges'], take: sources },
  { shots: ['divisi-hint', 'row-target', 'row-own', 'safe', 'auto-settings'], take: arranging },
  { shots: ['progress', 'cancelled'], take: progress },
  { shots: ['kinds', 'engine', 'differs'], take: engines },
  { shots: ['roll', 'choose', 'hand-menu', 'fixed', 'out', 'deleted', 'doubled', 'undo'], take: hand },
  { shots: ['score-grand', 'score', 'score-chosen', 'score-far', 'viola-clef'], take: score },
  { shots: ['resumed'], take: resumed },
];

// The names of the pictures, in the order they are taken.
export const SHOTS = Object.freeze(SCENES.flatMap((scene) => scene.shots));

// --- the run -----------------------------------------------------------------------------------------

// A scene begins as a first visit: what the page had still to keep dropped, the temporary folder holding the
// copies of the pieces and nothing else (no kept work, nothing saved), the page loaded anew at the pictures'
// size, dark, in the language, the marks at hand; and the server has said what it offers.
async function begin() {
  await run('window.separator?.keeping?.quiet()').catch(() => {});
  freshScratch();
  await firstVisit(page, server.base, { language: lang, ...SIZE });
  await run(`(window.__m = ${MARKS}, true)`);
  await waitFor("document.getElementById('engine').options.length > 0 && document.documentElement.dataset.musicFont !== undefined", 30, 'the page did not hear from its server, or the music font did not come');
}

// A language's folder after the run (`into`; `taken`: the sizes of the pictures taken now): index.json as indexAfter
// has it, and the pictures asked for and not taken removed, so that an earlier run's never pass for this one's.
// Gives back their names.
function settle(into, taken) {
  const file = path.join(into, 'index.json');
  let had = {};
  try {
    had = JSON.parse(fs.readFileSync(file, 'utf8'));
  } catch { /* none yet */ }
  const { index, gone } = indexAfter(SHOTS, had, taken, wanted);
  fs.mkdirSync(into, { recursive: true });
  for (const name of gone) fs.rmSync(path.join(into, `${name}.webp`), { force: true });
  fs.writeFileSync(file, `{\n${index.map(([name, size]) => ` ${JSON.stringify(name)}: ${JSON.stringify(size)}`).join(',\n')}\n}\n`);
  return gone;
}

async function main() {
  const words = process.argv.slice(2);
  const valueOf = (name) => words.find((word) => word.startsWith(`--${name}=`))?.slice(name.length + 3) ?? null;
  const unknown = words.filter((word) => word !== '--list' && !/^--(lang|out|only)=./.test(word));
  const language = valueOf('lang') ?? 'all';
  const only = valueOf('only')?.split(',') ?? null;
  const strange = only?.filter((name) => !SHOTS.includes(name)) ?? [];
  if (unknown.length || ![...LANGUAGES, 'all'].includes(language) || strange.length) {
    console.log(unknown.length ? `unknown: ${unknown.join(' ')}` : strange.length ? `no picture ${strange.join(', ')}: the pictures are ${SHOTS.join(', ')}` : `no language ${language}`);
    console.log(USAGE);
    process.exit(1);
  }
  if (words.includes('--list')) {
    for (const name of SHOTS) console.log(name);
    process.exit(0);
  }
  wanted = new Set(only ?? SHOTS);
  const out = path.resolve(valueOf('out') ?? `${root}/temp/manual-shots`);
  const languages = language === 'all' ? LANGUAGES : [language];

  let status = 0;
  const servers = new Set();
  let finishing = null;
  // The browser and the server ended, once; nothing may answer on the server's port afterwards.
  const finish = () => finishing ??= (async () => {
    await closeAll().catch(() => {});
    for (const started of servers) {
      if (await ended(started)) console.log(`the server on ${started.base} is ended: nothing answers there`);
      else {
        console.log(`! something still answers on ${started.base}`);
        status = 1;
      }
    }
    if (scratch) fs.rmSync(scratch, { recursive: true, force: true });
  })();
  for (const signal of ['SIGINT', 'SIGTERM']) {
    process.on(signal, () => {
      console.log(`${signal}: ending the server and the browser`);
      finish().finally(() => process.exit(1));
    });
  }

  const began = Date.now();
  const failed = []; // the pictures asked for and not taken, as <lang>/<name>
  const settled = new Set(); // the languages whose folder is settled
  try {
    makeScratch('separator-shots-');
    freshScratch();
    server = await spawnServer(await freePort(), {}, (started) => servers.add(started));
    page = await openPage(`${server.base}/`, SIZE);
    for (lang of languages) {
      folder = path.join(out, lang);
      fs.mkdirSync(folder, { recursive: true });
      sizes = {};
      const from = Date.now();
      for (const scene of SCENES) {
        if (!scene.shots.some((name) => wanted.has(name))) continue;
        taken = [];
        try {
          await begin();
          await scene.take();
          if (taken.join() !== scene.shots.join()) throw new Error(`the scene took ${taken.join(', ')}, not ${scene.shots.join(', ')}`);
        } catch (error) {
          // (named by the picture under way: when it was not asked for, as the place on the way to those that were)
          const { at, after } = stopped(scene.shots, taken, wanted);
          status = 1;
          if (at === null) console.log(`${lang}: FAILED after ${scene.shots[scene.shots.length - 1]}: ${error.message}`);
          else if (wanted.has(at)) console.log(`${lang}/${at}: FAILED: ${error.message}`);
          else console.log(`${lang}: FAILED at ${at} (not asked for), on the way: ${error.message}`);
          const rest = after.filter((name) => wanted.has(name));
          if (rest.length) console.log(`  (so not taken either: ${rest.join(', ')})`);
          console.log(`  (the server then: ${JSON.stringify(server.said().slice(-400))})`);
        }
      }
      failed.push(...settle(folder, sizes).map((name) => `${lang}/${name}`));
      settled.add(lang);
      console.log(`${lang}: ${Object.keys(sizes).length} pictures in ${folder}, ${Math.round((Date.now() - from) / 1000)} s`);
    }
    // (what the page complained of; a refusal of auto-arrange with safe on is an answer 400, and no fault)
    for (const complaint of page.complaints.filter((one) => !/status of 400 .*\/api\/auto\b/.test(one))) console.log(`! the page: ${complaint}`);
  } catch (error) {
    console.log(`FAILED: ${error.message}`);
    status = 1;
    // (the languages not reached take nothing: what was asked for in them goes as not taken)
    for (const language of languages.filter((one) => !settled.has(one))) {
      try {
        failed.push(...settle(path.join(out, language), language === lang ? sizes : {}).map((name) => `${language}/${name}`));
      } catch (unwritten) {
        console.log(`! the folder of ${language} could not be settled: ${unwritten.message}`);
      }
    }
  }
  await finish();
  if (failed.length) {
    console.log(`not taken: ${failed.join(', ')}`);
    status = 1;
  }
  console.log(`${status === 0 ? 'ok' : 'FAILED'} (${Math.round((Date.now() - began) / 1000)} s)`);
  process.exit(status);
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) await main();
