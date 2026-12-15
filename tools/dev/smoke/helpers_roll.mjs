// What several groups of the page's smoke test use to choose result notes on the roll and to read
// the menu of the chosen notes.

import { piece } from './machinery.mjs';
import { themed } from './helpers.mjs';

// What is chosen: the ids, the anchor, the box being drawn.
export const CHOSEN = '({ chosen: [...separator.S.chosen], anchor: separator.S.anchor, box: separator.S.box })';

// Throws unless the notes chosen are `chosen` (their ids, in that order), with `anchor`.
export async function chosenIs(page, what, chosen, anchor) {
  const now = await page.evaluate(CHOSEN);
  if (JSON.stringify(now.chosen) !== JSON.stringify(chosen) || now.anchor !== anchor) {
    throw new Error(`${what}: chosen ${JSON.stringify(now.chosen)} with the anchor ${now.anchor}, not ${JSON.stringify(chosen)} with ${anchor}`);
  }
}

// A press of the real mouse at a place of the window ({ x, y }), Shift or Ctrl held; the pointer
// moved `by` pixels to the right while the button is down.
export async function pressAt(page, at, keys = {}, by = 0) {
  await page.mouse('down', at.x, at.y, keys);
  if (by) await page.mouse('move', at.x + by, at.y, keys);
  await page.mouse('up', at.x + by, at.y, keys);
  await page.evaluate('pause(0.05)');
}

// The sketch's first four bars across the roll (an eighth note some 40 pixels long), the pitches
// sounding there filling it. Gives back the result notes that a press on the middle of what is seen
// of them finds (geometry.noteAt there gives that note: no other lies over the place), as
// { id, tick, dur, pitch, targets, x, y } (x, y: the place in the window, in whole pixels), in the
// order of their ticks and pitches.
export const PRESSABLE = `(async () => {
  const { fitPitch, noteAt } = await import('/geometry.js'), { scrollToTick } = await import('/app.js');
  const S = separator.S, roll = document.getElementById('roll'), bars = S.doc.ppq * 16;
  const early = separator.roll.shown().results.filter((note) => note.tick < bars);
  S.view.pxPerTick = roll.clientWidth / bars;
  S.roll = fitPitch(Math.min(...early.map((note) => note.pitch)), Math.max(...early.map((note) => note.pitch)), roll.clientHeight);
  scrollToTick(0);
  await pause(0.2);
  const results = separator.roll.shown().results, at = roll.getBoundingClientRect(), found = [];
  for (const note of results) {
    const place = separator.roll.placeOf(note.id);
    if (!place) continue;
    const x = Math.round(place.x), y = Math.round(place.y);
    if (noteAt(results, x - at.left, y - at.top, S.view, S.roll) === note) found.push({ id: note.id, tick: note.tick, dur: note.dur, pitch: note.pitch, targets: note.targets, x, y });
  }
  return found.sort((a, b) => a.tick - b.tick || a.pitch - b.pitch);
})()`;

// Whether the roll itself is at a place of the window ({ x, y }), not the menu of the chosen notes
// that lies over it: what a person sees there, and presses.
export const ROLL_THERE = `((place) => document.elementFromPoint(place.x, place.y) === document.getElementById('roll'))`;

// The menu as it stands: whether it is shown, its lines' words and which are off, its box and the
// roll's (in the window's pixels), and whether the focus is in it.
export const MENU = `(() => {
  const menu = document.getElementById('menu'), lines = [...menu.querySelectorAll('button')];
  const box = (element) => { const at = element.getBoundingClientRect(); return { left: at.left, top: at.top, right: at.right, bottom: at.bottom }; };
  return { shown: !menu.hidden, lines: lines.map((line) => line.textContent), off: lines.map((line) => line.disabled),
           box: box(menu), roll: box(document.getElementById('roll')), focused: menu.contains(document.activeElement) };
})()`;

// Where a note is: its placement, its record of the hand (null: none), how the roll shows it (null:
// not at all), and what is chosen.
export const noteNow = (id) => `(() => {
  const S = separator.S, shown = separator.roll.shown().results.filter((note) => note.id === ${JSON.stringify(id)});
  return { placement: S.project.placement[${JSON.stringify(id)}] ?? null, manual: S.project.manual[${JSON.stringify(id)}] ?? null, times: shown.length,
           shown: shown[0] ? { targets: shown[0].targets, fixed: shown[0].fixed, doubled: shown[0].doubled } : null, chosen: [...S.chosen],
           deletedRow: !!document.querySelector('[data-key="deleted"]') };
})()`;

// The ids of the target tracks, in order.
export const targetIds = (page) => page.evaluate('separator.S.project.targets.map((target) => target.id)');
// Whether a note of PRESSABLE is placed on one target alone (not two, not deleted).
export const onOne = (note) => note.targets.length === 1 && note.targets[0] !== 'deleted';
// What the message line should say after a hand on the notes (i18n.handSentence): kind 'fix' or
// 'delete', how many notes, the track they were fixed to, and how many of them are out of range.
export const handSaid = (page, kind, count, track = '', outside = 0) => page.evaluate(`(async () => (await import('/i18n.js')).handSentence(${JSON.stringify({ kind, count, target: track, outside })}))()`);
// How many of these notes (their ids, or an expression of the page that gives them) are out of range
// as the page's state has them, worked out here: the note's pitch against the range of every string
// target it is placed on.
export const outOfRangeNow = (page, ids) => page.evaluate(`(() => {
  const S = separator.S, strings = ['vn1', 'vn2', 'va', 'vc', 'cb'];
  return ${Array.isArray(ids) ? JSON.stringify(ids) : ids}.filter((id) => {
    const at = id.lastIndexOf(':'), pitch = S.doc.tracks.find((track) => track.id === id.slice(0, at)).notes[Number(id.slice(at + 1))][2];
    return (S.project.placement[id] ?? []).some((target) => {
      const instrument = S.project.targets.find((one) => one.id === target)?.instrument, range = S.project.ranges[instrument];
      return strings.includes(instrument) && range && (pitch < range[0] || pitch > range[1]);
    });
  }).length;
})()`);
// Whether two values are the same, their objects' keys in the same order.
export const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// One note chosen alone with the real mouse (what was chosen let go first with Escape, so that no
// menu lies over it).
export async function chooseOnly(page, note) {
  await page.key('Escape');
  await pressAt(page, note);
  await chosenIs(page, `${note.id} pressed`, [note.id], note.id);
}

// The sketch opened and auto-arranged, its first bars across the roll: the notes a press finds there.
export async function handStart(page) {
  await page.evaluate(themed('dark'));
  await page.evaluate(`(async () => { await separator.openPath(${JSON.stringify(piece('sketch'))}); await separator.auto(); })()`);
  return page.evaluate(PRESSABLE);
}
