// The rows of the track view: one for each source that is not removed, one for each target, and the
// deleted row when a note is deleted, in the order state.trackKeys gives. A row's left side says
// what it is (S1 and the track's name, T1 and the result track's name) and holds its controls; its
// right side is a canvas with its notes, small, along the time axis of the ruler. Above the rows
// the ruler is drawn here too, with the same bars; the bars' lines are made once for a file, and
// the piano roll draws the same (pieceLines).
//
// A source's row: its instrument (marked when it was read from the track's name), use, × (remove),
// M, S, its volume, view. A target's row: its instrument (other only where no other target has it),
// × (delete), M, S, its volume, view (a viola's, beside its instrument, the clef button: its staff in the
// score in its own clef, or in treble and bass by its notes); and, but for the other track's, a third line of its own
// settings: divisi, doubling main and doubling sub, each on the piece's setting or a value of its
// own. The deleted row: view. A source out of use is drawn faded.
//
//   buildRows(S, on)   the rows made anew from the page's state S, and drawn. on: what the page does
//                      when a row's control is used:
//                        on.source(id, change)      a source's {instrument}, {use} or {removed}
//                        on.target(id, instrument)  a target's instrument
//                        on.targetSetting(id, change)
//                                                   a target's own {divisi}, {doublingMain} or
//                                                   {doublingSub}: a value, or null for the piece's
//                        on.removeTarget(id)        a target's ×
//                        on.mix(key, change)        a row's {mute}, {solo}, {volume} or {view} (S.mix)
//                        on.clef(id)                a viola target's clef button (S.clefs)
//   showRows()         the left sides again: what is pressed, what is off while the page is busy, and
//                      the piece's settings the targets' own follow
//   drawRows()         the ruler and every row again, after the view moved (scroll, zoom, a new size)
//   pieceLines()       the bars' lines of the open file (draw.linesOf), for the roll

import { drawNotes, drawRuler, linesOf, pageColor } from './draw.js';
import { barLines, pitchSpan, trackColor } from './geometry.js';
import { t } from './i18n.js';
import { mixOf as mixOfTrack } from './mix.js';
import { INSTRUMENTS, clefMode, clefToggle, TARGET_SETTINGS, TRACK_NAMES, copies, hasOwnSettings, instrumentChoices, settingChoices, targetNames, targetSetting,
         rowLabel, trackKeys } from './state.js';
import { GLYPH } from './score_view.js';
import { setTip } from './tips.js';

let S = null;
let on = {};
let lines = linesOf([]);
let linesOfDoc = null; // the document `lines` was made from
const rows = new Map(); // key -> { element, kind, own, label, name, whole, color, shape }

const $ = (id) => document.getElementById(id);
const light = () => document.documentElement.dataset.theme === 'light';
const mixOf = (key) => mixOfTrack(S.mix, key);

function element(tag, className, text) {
  const made = document.createElement(tag);
  if (className) made.className = className;
  if (text !== undefined) made.textContent = text;
  return made;
}

// What a row is: its kind, whether it has settings of its own (a target that is not other), its
// label (S1, T1; the deleted row has no number), its name (a target's as a save writes it,
// state.targetNames) and colour.
function describe(key) {
  if (key === 'deleted') return { kind: 'deleted', own: false, label: rowLabel(key, S.doc, S.project), name: TRACK_NAMES.deleted, whole: '', color: pageColor('--note-deleted') };
  const id = key.slice(2);
  if (key.startsWith('s:')) {
    const track = S.doc.tracks.find((one) => one.id === id);
    return { kind: 'source', own: false, label: rowLabel(key, S.doc, S.project), name: track.name || t('noname'), whole: track.name, color: trackColor(track.number, light()) };
  }
  const number = S.project.targets.findIndex((target) => target.id === id) + 1;
  return { kind: 'target', own: hasOwnSettings(S.project.targets[number - 1]), label: rowLabel(key, S.doc, S.project), name: targetNames(S.project.targets)[id], whole: '',
           color: trackColor(number, light()) };
}

// The result notes by target ("deleted" for the deleted ones), each list in the order of its ticks.
function resultNotes() {
  const by = new Map();
  for (const { target, tick, dur, pitch } of copies(S.doc, S.project, S.aside)) {
    if (!by.has(target)) by.set(target, []);
    by.get(target).push([tick, dur, pitch]);
  }
  for (const notes of by.values()) notes.sort((a, b) => a[0] - b[0]);
  return by;
}

// What drawing needs of a row's notes (draw.drawNotes). A source row has all its track's notes, the
// ones S.aside names (no music) marked; a target row the notes placed on it.
function shapeOf(key, results) {
  let notes = [];
  let music = null;
  if (key.startsWith('s:')) {
    const track = S.doc.tracks.find((one) => one.id === key.slice(2));
    notes = track.notes;
    const aside = S.aside[track.id] ?? [];
    if (aside.length) {
      music = notes.map(() => true);
      for (const place of aside) music[place] = false;
    }
  } else {
    notes = results.get(key === 'deleted' ? 'deleted' : key.slice(2)) ?? [];
  }
  const heard = music ? notes.filter((note, place) => music[place]) : notes;
  const [low, high] = pitchSpan(heard.length ? heard : notes);
  return { notes, music, low, high, longest: notes.reduce((most, note) => Math.max(most, note[1]), 0) };
}

// --- the controls ------------------------------------------------------------------------------------

// A button that says a word and has a balloon; a press does `press` and lets go of the focus (so
// that Space plays).
function button(className, text, tip, press) {
  const made = element('button', className, text);
  setTip(made, tip);
  made.addEventListener('click', () => {
    press();
    made.blur();
  });
  return made;
}

// The clef button of a viola target's row: the C clef while its staff is in its own clef, the G and F clefs
// while it is in treble and bass by its notes. Bravura's glyphs when the music font is there (the page says
// so: html[data-music-font]), else letters. Its press changes the score alone.
const CLEF_GLYPHS = { own: String.fromCodePoint(GLYPH.cClef), auto: String.fromCodePoint(GLYPH.gClef, GLYPH.fClef) };
function clefButton(id) {
  const made = button('toggle clef', '', t('tip.clef'), () => {
    on.clef(id);
    show(rows.get(`t:${id}`));
  });
  made.setAttribute('aria-label', t('tip.clef'));
  made.append(element('span', 'glyph'), element('span', 'letters'));
  return made;
}

// The instrument of a source (any of the six) or of a target (instrumentChoices).
function instrumentSelect(choices, chosen, tip, choose) {
  const select = element('select', 'instrument');
  for (const instrument of choices) {
    const option = element('option', '', t(`instrument.${instrument}`));
    option.value = instrument;
    select.append(option);
  }
  select.value = chosen;
  setTip(select, tip);
  select.addEventListener('change', () => {
    select.blur();
    choose(select.value);
  });
  return select;
}

// M, S, the volume and view: what the row sounds like and whether it is shown (S.mix only).
function mixControls(key) {
  const toggle = (name, text, tip) => button(`toggle ${name}`, text, tip, () => {
    on.mix(key, { [name]: !mixOf(key)[name] });
    show(rows.get(key));
  });
  const volume = element('input', 'volume');
  Object.assign(volume, { type: 'range', min: '0', max: '1', step: '0.01' });
  volume.value = String(mixOf(key).volume);
  setTip(volume, t('tip.row.volume'));
  volume.addEventListener('input', () => on.mix(key, { volume: Number(volume.value) }));
  volume.addEventListener('change', () => volume.blur());
  return [toggle('mute', t('row.mute'), t('tip.row.mute')), toggle('solo', t('row.solo'), t('tip.row.solo')), volume];
}

// The words of a setting's value: a divisi its number, doubling on or off.
const said = (value) => (typeof value === 'boolean' ? (value ? t('row.on') : t('row.off')) : String(value));

// The name and the balloon of each of a target's own settings.
const SETTING_WORDS = {
  divisi: () => [t('row.divisi'), t('tip.row.divisi')],
  doublingMain: () => [t('row.doubling-main'), t('tip.row.doubling-main')],
  doublingSub: () => [t('row.doubling-sub'), t('tip.row.doubling-sub')],
};

// A target's own settings, on a line: each its name and a select of what it may be
// (state.settingChoices), the piece's setting first (its words, which say what that is now, are
// show()'s). A choice sets it (no request: Render comes on) and lets go of the focus, so that Space
// plays. An option's value is its choice written out ('' for the piece's, '2', 'true'), for the tools
// that look at the page; what is set is the choice itself.
function ownSettings(target) {
  const line = element('div', 'settings');
  for (const key of Object.keys(TARGET_SETTINGS)) {
    const [name, tip] = SETTING_WORDS[key]();
    const label = element('label', 'setting');
    const select = element('select');
    select.dataset.setting = key;
    const choices = settingChoices(S.project, target.id, key);
    for (const value of choices) {
      const option = element('option', '', value === null ? '' : said(value));
      option.value = value === null ? '' : String(value);
      select.append(option);
    }
    select.selectedIndex = Math.max(0, choices.indexOf(targetSetting(target, key)));
    select.addEventListener('change', () => {
      const value = choices[select.selectedIndex];
      select.blur();
      on.targetSetting(target.id, { [key]: value });
    });
    label.append(element('span', 'word', name), select);
    setTip(label, tip);
    line.append(label);
  }
  return line;
}

function rowElement(key, kind) {
  const row = element('div', 'row');
  row.dataset.key = key;
  const left = element('div', 'left');
  const title = element('div', 'title');
  title.append(element('span', 'number'), element('span', 'name'));
  const controls = element('div', 'controls');
  let settings = null;
  const view = button('toggle view', t('row.view'), t('tip.row.view'), () => {
    on.mix(key, { view: !mixOf(key).view });
    show(rows.get(key));
  });
  const id = key.slice(2);
  if (kind === 'source') {
    const source = S.project.sources[id];
    if (source.named) {
      const tag = element('span', 'tag', t('row.named'));
      setTip(tag, t('tip.row.named'));
      title.append(tag);
    }
    title.append(instrumentSelect(INSTRUMENTS, source.instrument, t('tip.row.source-instrument'), (instrument) => on.source(id, { instrument })));
    controls.append(button('toggle use', t('row.use'), t('tip.row.use'), () => on.source(id, { use: !S.project.sources[id].use })),
                    button('remove', '×', t('tip.row.remove'), () => on.source(id, { removed: true })),
                    ...mixControls(key), view);
  } else if (kind === 'target') {
    const target = S.project.targets.find((one) => one.id === id);
    title.append(instrumentSelect(instrumentChoices(S.project, id), target.instrument, t('tip.row.target-instrument'), (instrument) => on.target(id, instrument)));
    if (clefToggle(target.instrument)) title.append(clefButton(id));
    controls.append(button('remove', '×', t('tip.row.delete'), () => on.removeTarget(id)), ...mixControls(key), view);
    if (hasOwnSettings(target)) settings = ownSettings(target);
  } else {
    controls.append(view);
  }
  left.append(title, controls, ...(settings ? [settings] : []));
  const right = element('div', 'right');
  right.append(element('canvas'));
  row.append(left, right);
  return row;
}

// The row's left side as `row` says it is, its toggles as the state has them, the first entry of each
// of a target's own settings saying the piece's setting as it is now; a target's instrument, own
// settings and × are off while the page is busy (a render's answer would undo them).
function show(row) {
  const { element: box, kind } = row;
  const key = box.dataset.key;
  const unused = kind === 'source' && !S.project.sources[key.slice(2)].use;
  box.className = `row ${kind}${unused ? ' unused' : ''}${row.own ? ' own' : ''}`;
  box.style.setProperty('--track', row.color);
  box.querySelector('.number').textContent = row.label;
  const name = box.querySelector('.name');
  name.textContent = row.name;
  setTip(name, row.whole); // (the whole name, when it is too long for its place)
  const mix = mixOf(key);
  const pressed = { use: !unused, mute: mix.mute, solo: mix.solo, view: mix.view, clef: kind === 'target' && clefMode(S.clefs, key.slice(2)) === 'auto' };
  for (const toggle of box.querySelectorAll('button.toggle')) {
    toggle.setAttribute('aria-pressed', String(pressed[toggle.classList[1]]));
  }
  for (const clef of box.querySelectorAll('button.clef')) {
    const mode = clefMode(S.clefs, key.slice(2));
    clef.querySelector('.glyph').textContent = CLEF_GLYPHS[mode];
    clef.querySelector('.letters').textContent = t(`row.clef.${mode}`);
  }
  for (const select of box.querySelectorAll('select[data-setting]')) {
    select.options[0].textContent = t('row.global', { value: said(S.project[TARGET_SETTINGS[select.dataset.setting]]) });
  }
  if (kind === 'target') for (const control of box.querySelectorAll('select, .remove')) control.disabled = Boolean(S.busy);
}

function draw(row) {
  drawNotes(row.element.querySelector('canvas'), S.view, lines, row.shape, row.color);
}

export function buildRows(state, answers = {}) {
  S = state;
  on = answers;
  rows.clear();
  const box = $('tracks');
  for (const old of box.querySelectorAll('.row[data-key]')) old.remove();
  if (S.doc !== linesOfDoc) {
    linesOfDoc = S.doc;
    lines = linesOf(S.doc ? barLines(S.doc.timeSigs, S.doc.ppq, S.doc.length) : []);
  }
  if (S.doc) {
    const results = resultNotes();
    const end = box.querySelector('.add-row');
    for (const key of trackKeys(S.doc, S.project, S.aside)) {
      const described = describe(key);
      const row = { element: rowElement(key, described.kind), ...described, shape: shapeOf(key, results) };
      rows.set(key, row);
      box.insertBefore(row.element, end);
      show(row);
    }
  }
  drawRows();
}

export function showRows() {
  for (const row of rows.values()) show(row);
}

export function drawRows() {
  if (!S) return;
  drawRuler($('ruler'), S.view, lines);
  for (const row of rows.values()) draw(row);
}

export function pieceLines() {
  return lines;
}
