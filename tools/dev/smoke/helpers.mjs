// What the groups of the page's smoke test share: expressions to evaluate in the page, and functions
// of the page (tools/dev/browser.mjs) that look or act; the choosing of notes and the menu are in
// helpers_roll.mjs, the work kept between visits in helpers_keep.mjs.

import fs from 'node:fs';
import { WINDOW } from '../browser.mjs';
import { scratch } from './machinery.mjs';

// The bottom right corner of a first visit's window (WINDOW), 5 pixels in: where the pointer is put out of the way of
// what a step looks at or takes a picture of (`page.move(...CORNER)`).
export const CORNER = [WINDOW.width - 5, WINDOW.height - 5];

// Waits until the page is no longer busy (opening a file is begun by a drop, not awaited).
export const settled = 'for (let tries = 0; separator.S.busy && tries < 100; tries++) await pause(0.1)';

// What is wrong with the look of the page as it stands: a group of controls outside the bar of
// controls or over another, the name group not at the right end of the bar's first row, a control
// whose text is cut off, a row's canvas or the roll that does
// not line up with the ruler, a control of a row (or a word of a target's own settings) outside its
// row's left side or over another, the keys and the roll not side by side, a roll less than 120 pixels high, a control of the roll's
// view outside its left side or over the keys, a message line that does not show all it says, the bar
// of how far a render is outside its row, over the message line or with its words cut off, the group of
// the language, help, theme and zoom outside the message row or over the message or the progress, an
// open panel that leaves the window. Nothing: [].
export const LOOK = `(() => {
  const wrong = [];
  const box = (element) => element.getBoundingClientRect();
  const controls = document.getElementById('controls'), bar = box(controls);
  const groups = [...document.querySelectorAll('#controls .group')];
  for (const group of groups) {
    const at = box(group);
    if (at.left < bar.left - 0.5 || at.right > bar.right + 0.5 || at.bottom > bar.bottom + 0.5) wrong.push('#' + group.id + ' leaves the bar');
  }
  groups.forEach((one, place) => groups.slice(place + 1).forEach((other) => {
    const a = box(one), b = box(other);
    if (a.left < b.right - 0.5 && b.left < a.right - 0.5 && a.top < b.bottom - 0.5 && b.top < a.bottom - 0.5) wrong.push('#' + one.id + ' lies over #' + other.id);
  }));
  // the name group: on the first row (its top that of the first group after it), its right end at the bar's inner right edge
  const brand = document.getElementById('g-brand'), first = groups.find((group) => group !== brand);
  if (!brand || !first) wrong.push('no #g-brand');
  else {
    const at = box(brand), inner = bar.right - parseFloat(getComputedStyle(controls).borderRightWidth) - parseFloat(getComputedStyle(controls).paddingRight);
    if (Math.abs(at.top - box(first).top) > 0.5 || Math.abs(at.right - inner) > 2) wrong.push('#g-brand (' + at.left + '..' + at.right + ', top ' + at.top + ') is not at the right end of the first row (' + inner + ', top ' + box(first).top + ')');
  }
  for (const element of document.querySelectorAll('#controls button, #controls label, #controls select, #g-right button, #g-right label, #g-right select, #tracks .left .number, #add-target')) {
    if (element.offsetParent && element.scrollWidth > element.clientWidth + 1) wrong.push((element.id || element.textContent) + ' is cut off');
  }
  const ruler = box(document.getElementById('ruler'));
  for (const canvas of [...document.querySelectorAll('#tracks .row canvas, #roll, #hscroll, #score')].filter((canvas) => canvas.id !== 'score' || canvas.offsetParent)) {
    const at = box(canvas);
    if (Math.abs(at.left - ruler.left) > 0.5 || Math.abs(at.right - ruler.right) > 0.5) wrong.push((canvas.closest('[data-key]')?.dataset.key ?? '#' + canvas.id) + ' does not line up with the ruler');
  }
  // the score's gutter: beside its staves, as high, and from the left edge of the left column to the staves
  const gutter = document.getElementById('score-gutter');
  if (gutter?.offsetParent) {
    const at = box(gutter), score = box(document.getElementById('score')), column = box(document.querySelector('#ruler-row > .left'));
    if (Math.abs(at.top - score.top) > 0.5 || Math.abs(at.bottom - score.bottom) > 0.5) wrong.push('#score-gutter (' + at.top + '..' + at.bottom + ') and #score (' + score.top + '..' + score.bottom + ') do not line up');
    if (Math.abs(at.left - column.left) > 0.5 || at.right > score.left + 0.5 || score.left - at.right > 1.5) wrong.push('#score-gutter (' + at.left + '..' + at.right + ') does not fill the left column beside #score (' + score.left + ')');
  }
  const missing = ['roll', 'keys', 'roll-row', 'roll-view', 'split'].filter((id) => !document.getElementById(id));
  if (missing.length) wrong.push('no #' + missing.join(', #'));
  else {
    const keys = box(document.getElementById('keys')), roll = box(document.getElementById('roll')), row = box(document.getElementById('roll-row'));
    if (Math.abs(keys.top - roll.top) > 0.5 || Math.abs(keys.bottom - roll.bottom) > 0.5) wrong.push('#keys (' + keys.top + '..' + keys.bottom + ') and #roll (' + roll.top + '..' + roll.bottom + ') do not line up');
    if (row.height < 119.5) wrong.push('#roll-row is ' + row.height + ' px high');
    const room = box(document.getElementById('roll-view').closest('.left'));
    for (const control of document.querySelectorAll('#roll-view label, #roll-view input, #roll-view span')) {
      const at = box(control), name = '#roll-view ' + (control.id || control.textContent.trim() || control.tagName);
      if (at.left < room.left - 0.5 || at.right > room.right + 0.5 || at.top < room.top - 0.5 || at.bottom > room.bottom + 0.5) wrong.push(name + ' leaves the left side');
      if (at.left < keys.right - 0.5 && keys.left < at.right - 0.5 && at.top < keys.bottom - 0.5 && keys.top < at.bottom - 0.5) wrong.push(name + ' lies over the keys');
    }
  }
  for (const left of document.querySelectorAll('#tracks .row[data-key] > .left')) {
    const key = left.parentElement.dataset.key, room = box(left);
    const controls = [...left.querySelectorAll('button, select, input, .tag, .settings .word')];
    for (const control of controls) {
      const at = box(control), name = key + ' ' + (control.className || control.tagName);
      if (at.left < room.left - 0.5 || at.right > room.right + 0.5 || at.top < room.top - 0.5 || at.bottom > room.bottom + 0.5) wrong.push(name + ' leaves its row');
      if (control.tagName !== 'INPUT' && control.scrollWidth > control.clientWidth + 1) wrong.push(name + ' is cut off');
    }
    controls.forEach((one, place) => controls.slice(place + 1).forEach((other) => {
      const a = box(one), b = box(other);
      if (a.left < b.right - 0.5 && b.left < a.right - 0.5 && a.top < b.bottom - 0.5 && b.top < a.bottom - 0.5) wrong.push(key + ' ' + one.className + ' lies over ' + other.className);
    }));
  }
  const message = document.getElementById('message');
  if (message.scrollHeight > message.clientHeight + 1 || message.scrollWidth > message.clientWidth + 1) wrong.push('#message does not show all it says');
  // the bar beside the message line, while a render runs: within its row, after the message and not over it, its words whole
  const row = box(document.getElementById('message-row')), said = box(message);
  const progress = document.getElementById('progress');
  if (progress?.offsetParent) {
    const at = box(progress);
    if (at.left < said.right - 0.5 || at.right > row.right + 0.5 || at.top < row.top - 0.5 || at.bottom > row.bottom + 0.5) wrong.push('#progress leaves its row or lies over #message');
    for (const part of progress.querySelectorAll('#progress-bar, #progress-time, #cancel')) {
      const inner = box(part);
      if (inner.left < at.left - 0.5 || inner.right > at.right + 0.5 || inner.top < at.top - 0.5 || inner.bottom > at.bottom + 0.5) wrong.push('#' + part.id + ' leaves #progress');
      if (part.scrollWidth > part.clientWidth + 1) wrong.push('#' + part.id + ' is cut off');
    }
  }
  // the language, help, theme and zoom: within the message row, after the message and the progress and over neither
  const right = document.getElementById('g-right');
  if (right?.parentElement?.id !== 'message-row') wrong.push('#g-right is not in #message-row');
  else {
    const at = box(right);
    if (at.left < row.left - 0.5 || at.right > row.right + 0.5 || at.top < row.top - 0.5 || at.bottom > row.bottom + 0.5) wrong.push('#g-right leaves #message-row');
    if (at.left < said.right - 0.5) wrong.push('#g-right lies over #message');
    if (progress?.offsetParent && at.left < box(progress).right - 0.5) wrong.push('#g-right lies over #progress');
  }
  for (const panel of document.querySelectorAll('#manage-panel:not([hidden]), #ranges-panel:not([hidden])')) {
    const at = box(panel);
    if (at.left < 0 || at.top < 0 || at.right > innerWidth || at.bottom > innerHeight) wrong.push('#' + panel.id + ' leaves the window');
    if (panel.scrollWidth > panel.clientWidth + 1) wrong.push('#' + panel.id + ' is too narrow for what it holds');
    for (const button of panel.querySelectorAll('button')) if (button.scrollWidth > button.clientWidth + 1) wrong.push('#' + panel.id + ' ' + button.textContent + ' is cut off');
  }
  return wrong;
})()`;

// Whether a control is switched on, and the state of the page in a word or two.
export const on = (id) => `!document.getElementById(${JSON.stringify(id)}).disabled`;
export const renderIs = async (page) => ((await page.evaluate(on('render'))) ? 'on' : 'off');
// A field changed as by a person: its value set, then `change`.
export const typed = (selector, value) => `(() => {
  const field = document.querySelector(${JSON.stringify(selector)});
  field.value = ${JSON.stringify(String(value))};
  field.dispatchEvent(new Event('change', { bubbles: true }));
})()`;
// Counts the page's requests from now on (window.asked: their paths).
export const COUNT_REQUESTS = `(() => {
  if (!window.asked) {
    window.asked = [];
    const fetched = window.fetch;
    window.fetch = (address, ...rest) => { window.asked.push(String(address)); return fetched(address, ...rest); };
  }
  window.asked.length = 0;
})()`;
export const asked = (page, path) => page.evaluate(`window.asked.filter((one) => one === ${JSON.stringify(path)}).length`);
// The requests counted but those that keep the work on the file (/api/session), which the page sends
// half a second after any change of it: a render, a save, an aside.
export const UNKEPT = "window.asked.filter((one) => one !== '/api/session')";
export const sentence = (page, key) => page.evaluate(`(async () => (await import('/i18n.js')).t(${JSON.stringify(key)}))()`);

// A MIDI file (format 1, 480 ticks a quarter, three bars of 4/4) of two tracks: a piano's three notes
// held by the sustain pedal, and a result track this program saved earlier (it carries the program's mark).
export function pedalledMidi() {
  const piano = [
    0x00, 0xff, 0x03, 5, ...Buffer.from('Piano'),
    0x00, 0xb0, 64, 127, // pedal down
    0x00, 0x90, 60, 80, 0x83, 0x60, 0x80, 60, 0, // a quarter of C4 at bar 1
    0x8b, 0x20, 0x90, 64, 80, 0x83, 0x60, 0x80, 64, 0, // a quarter of E4 at bar 2
    0x8b, 0x20, 0x90, 67, 80, 0x87, 0x40, 0x80, 67, 0, // a half note of G4 at bar 3
    0x87, 0x40, 0xb0, 64, 0, // pedal up at the end of bar 3
    0x00, 0xff, 0x2f, 0x00,
  ];
  const mark = Buffer.from('strings-separator:result instrument=vn1');
  const result = [
    0x00, 0xff, 0x03, 8, ...Buffer.from('Violin 1'),
    0x00, 0xff, 0x01, mark.length, ...mark,
    0x00, 0x91, 67, 80, 0x87, 0x40, 0x81, 67, 0, // a half note of G4
    0x00, 0xff, 0x2f, 0x00,
  ];
  return midiFile(piano, result);
}

// A MIDI file of format 1, 480 ticks a quarter, of these tracks (each the bytes of its events, the end of track included).
export function midiFile(...tracks) {
  const chunk = (events) => {
    const length = Buffer.alloc(4);
    length.writeUInt32BE(events.length);
    return Buffer.concat([Buffer.from('MTrk'), length, Buffer.from(events)]);
  };
  return Buffer.concat([Buffer.from('MThd'), Buffer.from([0, 0, 0, 6, 0, 1, 0, tracks.length, 0x01, 0xe0]), ...tracks.map(chunk)]);
}

// A MIDI file of one track that plays on the drum channel (10) only: a bar of quarters, kick and snare.
export function drumMidi() {
  const hit = (pitch) => [0x00, 0x99, pitch, 100, 0x83, 0x60, 0x89, pitch, 0];
  return midiFile([0x00, 0xff, 0x03, 5, ...Buffer.from('Drums'), ...hit(36), ...hit(38), ...hit(36), ...hit(38), 0x00, 0xff, 0x2f, 0x00]);
}

// Drops a file onto the window (as a person drags it from the desktop) and waits until it is open.
export const dropped = (name, bytes) => `(async () => {
  const bytes = Uint8Array.from(atob(${JSON.stringify(bytes.toString('base64'))}), (letter) => letter.charCodeAt(0));
  const data = new DataTransfer();
  data.items.add(new File([bytes], ${JSON.stringify(name)}, { type: 'audio/midi' }));
  window.dispatchEvent(new DragEvent('drop', { dataTransfer: data, bubbles: true, cancelable: true }));
  await pause(0.05);
  ${settled};
})()`;

// The listen toggles and the state's listening, in one word: #listen-source, #listen-target,
// S.listen.source, S.listen.target, joined with commas.
export const listening = (page) => page.evaluate(`[document.getElementById('listen-source').checked, document.getElementById('listen-target').checked,
                                             separator.S.listen.source, separator.S.listen.target].join()`);

// A sentence of the page in its language (with its fields filled in).
export const said = (page, key, values = {}) => page.evaluate(`(async () => (await import('/i18n.js')).t(${JSON.stringify(key)}, ${JSON.stringify(values)}))()`);
// What the message line says, and its kind (its class: 'bad' for a problem).
export const message = (page) => page.evaluate(`({ text: document.getElementById('message').textContent, kind: document.getElementById('message').className })`);

// The folder the saves are written into, within the tool's temporary folder.
export const saveInto = () => {
  const folder = `${scratch}/saved`;
  fs.mkdirSync(folder, { recursive: true });
  return folder;
};

// What the message line says, and its kind (as `message`).
export const messageNow = (page) => page.evaluate('({ text: document.getElementById("message").textContent, kind: document.getElementById("message").className })');
// What the help balloon says once it has come under the pointer (450 ms after the pointer rests on a thing,
// tips.js), waited for at most 5 seconds; null when none came.
export const BALLOON = `(async () => { const box = document.getElementById('balloon'); await until(() => !box.hidden, 5); return box.hidden ? null : box.textContent; })()`;
// What the balloon says once it has come (BALLOON), the pointer then moved away.
export const balloonOf = (page) => page.evaluate(BALLOON).then(async (shown) => { await page.move(0, 400); return shown; });
// #save pressed, waited for until the page is no longer busy.
export const pressSave = async (page) => {
  await page.click('#save');
  await page.evaluate(`(async () => { ${settled} })()`);
};

// The theme set ('dark' or 'light') by the page's own button.
export const themed = (theme) => `(async () => {
  if (document.documentElement.dataset.theme !== ${JSON.stringify(theme)}) document.getElementById('theme').click();
  await pause(0.3);
})()`;

// A select of a target row's own settings (rows.js), by the setting it sets: divisi, doublingMain,
// doublingSub. Its options' values: '' (the piece's setting), then '1' … or 'true', 'false'.
export const ownSelect = (id, key) => `[data-key="t:${id}"] select[data-setting="${key}"]`;

// The page's language set ('ko', 'en', 'ja') by its own select.
export const language = (code) => `(async () => {
  const select = document.getElementById('language');
  select.value = ${JSON.stringify(code)};
  select.dispatchEvent(new Event('change'));
  await pause(0.2);
})()`;

// The press of a button that asks the server (auto-arrange, start over), waited for until the page is no longer busy.
export async function pressed(page, selector) {
  await page.click(selector);
  await page.evaluate('(async () => { for (let tries = 0; separator.S.busy && tries < 600; tries++) await pause(0.1); })()');
}

// #engine as the page shows it: its options (value, words, whether it is off), the one it shows, whether it is
// off, the engine chosen, its own balloon (null: the label's, tip.engine), its label, what has the focus.
export const ENGINE_SHOWN = `(() => {
  const select = document.getElementById('engine');
  return { options: [...select.options].map((option) => [option.value, option.textContent, option.disabled]), value: select.value,
           off: select.disabled, chosen: separator.S.engine, tip: select.dataset.tipText ?? null,
           label: select.closest('label').querySelector('span').textContent,
           focused: document.activeElement === document.body ? '' : document.activeElement.id || document.activeElement.tagName };
})()`;

// What a server says of itself (/api/status), given its address.
export const statusOf = async (base) => (await fetch(`${base}/api/status`)).json();

// The source of a script that holds back a function of the page until the step lets it go. `at`: where the
// function is (an expression the script assigns to: 'separator.api.render', 'window.fetch'); `name`: what the
// step calls it. window.letGo[name]() lets it go; window.answered[name] turns true once a held call has been
// answered; window.unheld[name]() puts the function back. `when`: 'before' holds a call before it is made,
// 'after' holds its answer once it has come. `only`: an expression of the call's arguments (`args`) that a held
// call meets (others go through at once). For page.evaluate, or for page.beforeEveryLoad.
export function holding(at, name, { when = 'before', only = 'true' } = {}) {
  const key = JSON.stringify(name);
  return `(() => {
    const original = ${at};
    const held = new Promise((resolve) => { (window.letGo ??= {})[${key}] = resolve; });
    (window.answered ??= {})[${key}] = false;
    (window.unheld ??= {})[${key}] = () => { ${at} = original; };
    ${at} = async (...args) => {
      if (!(${only})) return original(...args);
      try {
        if (${JSON.stringify(when)} === 'before') await held;
        const answer = await original(...args);
        if (${JSON.stringify(when)} === 'after') await held;
        return answer;
      } finally {
        window.answered[${key}] = true;
      }
    };
  })()`;
}
