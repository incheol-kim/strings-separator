// The page's pure part: time, places, colours. No document, no canvas, so that
// it is tested with node --test (web-tests/geometry.test.js).
//
// The piano roll: its pitch axis, the boxes of notes and the place of the menu. A `roll` is
// { top, pxPerKey }: `top` is the pitch whose row is the first one, and may have a fraction, so that
// the middle of the range sits in the middle of the pane. Row
// `pitch` begins at y = (top - pitch) * pxPerKey. A `view` is the time axis (see tickToX). A note is
// any object with tick, dur and pitch. A box is { tick0, tick1, low, high }. Nothing here changes
// what it is given.

// Twelve colours for tracks, chosen to stay apart on a dark ground; they come round after twelve.
// On the light ground the same hues in the same order, darker: a thin curve in a pastel is lost on white.
const COLORS = ['#e0a458', '#6fb1e0', '#8fcf7a', '#e07a9a', '#b79cf0', '#5fd0c0',
                '#e6d163', '#f08a5d', '#7f9cf5', '#c5e06a', '#d68fd6', '#9fb3c8'];
const COLORS_ON_LIGHT = ['#b3700f', '#2478b8', '#3a8a2c', '#c23a66', '#7a4fd0', '#0d8a7b',
                         '#8f7d00', '#cc5119', '#3558d6', '#6a8a0c', '#a844a8', '#5a6f86'];

export function trackColor(number, light = false) {
  const colors = light ? COLORS_ON_LIGHT : COLORS;
  return colors[(number - 1) % colors.length];
}

// The tempo map of a file: changes are [tick, microseconds a quarter note], the first at tick 0.
export function tempoMap(changes, ppq) {
  const at = changes.map(([tick]) => tick);
  const perTick = changes.map(([, tempo]) => tempo / 1e6 / ppq);
  const starts = [0];
  for (let i = 1; i < at.length; i++) starts.push(starts[i - 1] + (at[i] - at[i - 1]) * perTick[i - 1]);
  const stretch = (list, value) => {
    let i = list.length - 1;
    while (i > 0 && list[i] > value) i--;
    return i;
  };
  return {
    seconds(tick) { const i = stretch(at, tick); return starts[i] + (tick - at[i]) * perTick[i]; },
    ticks(seconds) { const i = stretch(starts, seconds); return at[i] + (seconds - starts[i]) / perTick[i]; },
  };
}

// Where the bars begin: [{tick, number, beat}], the last being the bar line at or after the end.
// timeSigs are [tick, numerator, denominator]; `beat` is the length of the bar's beat in ticks.
export function barLines(timeSigs, ppq, length) {
  const bars = [];
  timeSigs.forEach(([tick, numerator, denominator], place) => {
    const last = place + 1 === timeSigs.length;
    const until = last ? length : timeSigs[place + 1][0];
    const beat = (ppq * 4) / denominator;
    const bar = Math.max(1, Math.round(beat * numerator));
    let at = tick;
    for (; at < until; at += bar) bars.push({ tick: at, number: bars.length + 1, beat });
    if (last) bars.push({ tick: at, number: bars.length + 1, beat });
  });
  return bars;
}

export function tickToX(tick, view) {
  return (tick - view.scrollTick) * view.pxPerTick;
}

export function xToTick(x, view) {
  return view.scrollTick + x / view.pxPerTick;
}

// The index of the first of `events` ([tick, ...], in order) at or after a tick.
export function firstAtOrAfter(events, tick) {
  let low = 0, high = events.length;
  while (low < high) {
    const middle = (low + high) >> 1;
    if (events[middle][0] < tick) low = middle + 1; else high = middle;
  }
  return low;
}

// The file name when incremental saving is switched on: "_001" is added unless a number is there.
// A name that is not there yet (empty, or blanks) stays as it is.
export function onIncremental(name) {
  if (name.trim() === '') return name;
  const found = /\.midi?$/i.exec(name);
  const stem = found ? name.slice(0, found.index) : name;
  const extension = found ? found[0] : '';
  return /_\d{3,}$/.test(stem) ? name : `${stem}_001${extension}`;
}

export function formatClock(seconds) {
  const tenths = Math.round(seconds * 10);
  const minutes = Math.floor(tenths / 600);
  const rest = (tenths - minutes * 600) / 10;
  return `${minutes}:${rest < 10 ? '0' : ''}${rest.toFixed(1)}`;
}

// The lowest and highest pitch of notes ([tick, length, pitch, velocity]).
export function pitchSpan(notes) {
  let low = 127, high = 0;
  for (const note of notes) {
    if (note[2] < low) low = note[2];
    if (note[2] > high) high = note[2];
  }
  return [low, high];
}

// The pitches the roll is fitted to: its result notes ({ pitch }) and the sources' notes that are music
// ({ pitch, music }); 48..84 when there is none.
export function shownSpan(sources, results) {
  const heard = [...sources.filter((note) => note.music), ...results];
  if (heard.length === 0) return [48, 84];
  return pitchSpan(heard.map((note) => [0, 0, note.pitch]));
}

export const KEY_MIN = 4, KEY_MAX = 16; // the height in pixels a key may have

export function pitchToY(pitch, roll) {
  return (roll.top - pitch) * roll.pxPerKey;
}

export function yToPitch(y, roll) {
  return Math.ceil(roll.top - y / roll.pxPerKey);
}

// Keeps rows 0 and 127 from scrolling out of the pane's middle: no row above 127 and none below 0.
export function clampTop(top, pxPerKey, height) {
  return Math.min(127, Math.max(top, height / pxPerKey - 1));
}

// A notch of a mouse's wheel, as a browser measures it: about 100 pixels, or 3 lines. It moves the
// roll three rows.
const NOTCH_PIXELS = 100, NOTCH_ROWS = 3;

// How far the plain wheel moves the roll, by the wheel's own measure (deltaY in pixels, lines or pages:
// deltaMode 0, 1, 2; a page is the `pageRows` the roll shows). Gives { rows, carried }: the whole rows
// to move (up, towards the high pitches, when the wheel turns away from the hand: deltaY below 0), and
// the part of a row left over, which the next event carries on (`carried`, as this gave it). So a
// mouse's notch moves three rows, and a touchpad's many small events add up to the same distance
// instead of three rows each.
export function wheelRows(carried, deltaY, deltaMode = 0, pageRows = 1) {
  const rows = deltaMode === 1 ? deltaY : deltaMode === 2 ? deltaY * pageRows : (deltaY * NOTCH_ROWS) / NOTCH_PIXELS;
  const total = carried - rows;
  // (a sum of small steps that should be whole is a hair off it in floating point)
  const whole = Math.trunc(total + Math.sign(total) * 1e-9) || 0;
  return { rows: whole, carried: total - whole || 0 };
}

// The axis that shows low..high and two more rows above and below, as large as the limits allow,
// with the middle of the range in the middle of the pane.
export function fitPitch(low, high, height) {
  const rows = high - low + 5;
  const pxPerKey = Math.min(KEY_MAX, Math.max(KEY_MIN, height / rows));
  const top = clampTop((low + high) / 2 - 0.5 + height / (2 * pxPerKey), pxPerKey, height);
  return { top, pxPerKey };
}

// The rectangle of a note on the roll; a very short note is still two pixels wide, to be seen and hit.
export function noteBox(note, view, roll) {
  return {
    x: tickToX(note.tick, view),
    y: pitchToY(note.pitch, roll),
    w: Math.max(2, note.dur * view.pxPerTick),
    h: roll.pxPerKey,
  };
}

// The note at a point: of the notes whose rectangle holds it, the last of the list, which is the
// one drawn last and so on top. null when there is none.
export function noteAt(notes, x, y, view, roll) {
  for (let i = notes.length - 1; i >= 0; i--) {
    const box = noteBox(notes[i], view, roll);
    if (x >= box.x && x < box.x + box.w && y >= box.y && y < box.y + box.h) return notes[i];
  }
  return null;
}

// The note a press at (x, y) picks: the id of the topmost one there (noteAt), or null.
export function picked(notes, x, y, view, roll) {
  return noteAt(notes, x, y, view, roll)?.id ?? null;
}

// The smallest box that holds two notes, whichever comes first.
export function boxOf(a, b) {
  return {
    tick0: Math.min(a.tick, b.tick),
    tick1: Math.max(a.tick + a.dur, b.tick + b.dur),
    low: Math.min(a.pitch, b.pitch),
    high: Math.max(a.pitch, b.pitch),
  };
}

// The box that two corners on the screen draw, in either order.
export function boxFrom(x0, y0, x1, y1, view, roll) {
  const [left, right] = x0 <= x1 ? [x0, x1] : [x1, x0];
  const [upper, lower] = y0 <= y1 ? [y0, y1] : [y1, y0];
  return {
    tick0: xToTick(left, view),
    tick1: xToTick(right, view),
    low: yToPitch(lower, roll),
    high: yToPitch(upper, roll),
  };
}

// The notes that sound inside a box's time and lie in its pitches. A note of no length counts
// when it begins inside.
export function notesIn(notes, box) {
  return notes.filter((note) => note.pitch >= box.low && note.pitch <= box.high
    && (note.dur > 0 ? note.tick < box.tick1 && note.tick + note.dur > box.tick0
                     : note.tick >= box.tick0 && note.tick < box.tick1));
}

// How a gesture changes what is chosen. Pressing a note: Ctrl toggles it, Ctrl+Shift adds the notes
// between it and the anchor, Shift alone also chooses only the notes between. Dragging a box: Shift
// or Ctrl+Shift adds, Ctrl toggles.
export function chooseMode(gesture, keys) {
  if (keys.ctrl && keys.shift) return 'add';
  if (keys.ctrl) return 'toggle';
  if (gesture === 'box' && keys.shift) return 'add';
  return 'only';
}

// The ids chosen after a gesture picked some: instead of what was chosen, in addition to it, or
// flipping each picked one. (By sets: a box over a long piece picks tens of thousands at every
// move of the pointer.)
export function chosenAfter(had, picked, mode) {
  const once = [...new Set(picked)];
  if (mode === 'only') return once;
  const before = new Set(had);
  const fresh = once.filter((id) => !before.has(id));
  if (mode === 'add') return [...had, ...fresh];
  const flipped = new Set(once);
  return [...had.filter((id) => !flipped.has(id)), ...fresh];
}

// The box that wraps the visible parts of boxes ({ x, y, w, h }) in a pane width by height; null
// when none of them is visible.
export function boundsOf(boxes, width, height) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const box of boxes) {
    const left = Math.max(0, box.x), top = Math.max(0, box.y);
    const right = Math.min(width, box.x + box.w), bottom = Math.min(height, box.y + box.h);
    if (right <= left || bottom <= top) continue;
    x0 = Math.min(x0, left); y0 = Math.min(y0, top);
    x1 = Math.max(x1, right); y1 = Math.max(y1, bottom);
  }
  return x0 === Infinity ? null : { x: x0, y: y0, w: x1 - x0, h: y1 - y0 };
}

// The heights of the three panes under the ruler: the rows, the piano roll, the score. room: the
// height they share (the stage without the ruler, the scroll bar and the two borders); kept: the
// heights the borders were dragged to ({ rows, score }, null: never); content: the heights the rows
// and the staves themselves take ({ rows, score }). Without a kept height the rows are as high as
// they need, at most 45% of the room; the score as high as its staves need, at most 30%. A kept score
// of 0 is a folded pane (it stays, and its border with it). The rows keep the height of the lowest
// row (62 pixels, style.css; a target row with settings of its own is higher), the roll 120 at
// least: when the room cannot give all, the score gives first, down to 0, then the rows, and where the
// room is too small for the rows' 62 and the roll's 120 the rows go on giving, down to 0: the roll's
// height comes first.
const ROWS_LEAST = 62, ROLL_LEAST = 120;

// Whether the score pane (and its border) is there: when the staves have a height to take. One folded
// to no height by its border is still there, so that the border can drag it up again.
export const scoreShown = (content) => content.score > 0;

export function paneHeights(kept, content, room) {
  let rows = Math.max(ROWS_LEAST, kept.rows ?? Math.min(content.rows, room * 0.45));
  let score = Math.max(0, Math.min(content.score, kept.score ?? room * 0.3));
  score -= Math.min(score, Math.max(0, rows + score + ROLL_LEAST - room));
  rows = Math.max(0, Math.min(rows, room - ROLL_LEAST - score));
  return { rows, roll: room - rows - score, score };
}

// The staves of the score pane: a staff space is SCORE_SPACE pixels at every zoom, and a staff has
// STAFF_ROOM spaces of the pane (four and a half above its top line, four below its bottom line), a
// grand staff twice that. The pane's content is so many staves' room (paneHeights' content.score).
export const SCORE_SPACE = 7, STAFF_ROOM = 12.5;

// Where each staff of the score lies in the pane, one under the other from its top, moved up by the
// scroll (pixels): staves, how many staves each has (1, or 2 for a grand staff). -> [{ y, h, staves }].
export function scoreBands(staves, scroll) {
  let y = 0 - scroll; // (0 - 0 is 0, where -0 would not be)
  return staves.map((count) => {
    const band = { y, h: count * STAFF_ROOM * SCORE_SPACE, staves: count };
    y += band.h;
    return band;
  });
}

// How far the staves are scrolled up: the scroll asked for, within what their height (content) has
// beyond the pane's (height); 0 while they fit.
export function scoreScroll(scroll, content, height) {
  return Math.min(Math.max(0, content - height), Math.max(0, scroll));
}

// The scroll after a turn of the plain wheel over the score pane, by the wheel's own measure (deltaY
// in pixels, lines or pages: deltaMode 0, 1, 2), as wheelRows takes it: a notch of three lines moves the
// staves as far as a mouse's notch of NOTCH_PIXELS, a page the pane's height. Down when the wheel turns
// towards the hand (deltaY above 0); within scoreScroll's bounds, so not at all while the staves fit.
export function scoreWheel(scroll, deltaY, deltaMode, content, height) {
  const pixels = deltaMode === 1 ? (deltaY * NOTCH_PIXELS) / NOTCH_ROWS : deltaMode === 2 ? deltaY * height : deltaY;
  return scoreScroll(scroll + pixels, content, height);
}

// The thumb of the bar at the pane's right end, which shows how far the staves are scrolled:
// { y, h } in the pane, as much of the pane's height as is seen of the staves' (content), where they
// are scrolled to (the scroll kept within scoreScroll's bounds); null while they fit (no bar), and in a
// pane of no height.
export function scoreThumb(scroll, content, height) {
  if (height <= 0 || content <= height) return null;
  return { y: (scoreScroll(scroll, content, height) * height) / content, h: (height * height) / content };
}

// The score is read while a quarter note of the file (ppq ticks) is SCORE_QUARTER pixels wide at least
// at the view's zoom: narrower, its notes would run into one another (at the zoom a long piece opens with,
// every bar into a solid mass), and the pane engraves nothing.
export const SCORE_QUARTER = 16;
export const scoreReads = (view, ppq) => ppq * view.pxPerTick >= SCORE_QUARTER;

// What the score pane says in place of its staves (the key of the sentence), in this order: that the
// music font could not be loaded (font: 'failed'), that it is still loading (any other than 'ready'),
// that the view is too narrow to read (reads: scoreReads'); null when it draws them.
export function scoreSays(font, reads) {
  if (font === 'failed') return 'score.failed';
  if (font !== 'ready') return 'score.loading';
  return reads ? null : 'score.zoom';
}

// The gap in pixels between the menu and the box it stands beside (and the pane's corner).
export const MENU_GAP = 8;

// Where the menu ({ w, h }) stands in a pane ({ w, h }) beside a box `around`, a gap of MENU_GAP
// between, so that it lies over as few of the boxes `taken` (the other notes, { x, y, w, h }) as it
// can. The places, in this order: to the right with its top at the box's top (moved up to stay in
// the pane), to the right with its bottom at the box's top, to the right with its bottom at the
// box's bottom; the same three to the left; above with its right edge at the box's right (moved
// along to stay in the pane), above with its left edge at the box's left; below the same two ways.
// Of the places wholly inside the pane and not over the box, the one over the fewest boxes of
// `taken` (a box that only touches its edge does not count), the earliest of equals; when none is
// inside, the pane's top right corner. With nothing taken, the first that fits.
export function menuPlace(around, menu, pane, taken = []) {
  const between = (value, most) => Math.min(most, Math.max(0, value));
  const right = around.x + around.w + MENU_GAP, left = around.x - MENU_GAP - menu.w;
  const above = around.y - MENU_GAP - menu.h, below = around.y + around.h + MENU_GAP;
  const top = between(around.y, pane.h - menu.h), onTop = around.y - menu.h, onBottom = around.y + around.h - menu.h;
  const rightEdge = between(around.x + around.w - menu.w, pane.w - menu.w);
  const places = [
    { x: right, y: top }, { x: right, y: onTop }, { x: right, y: onBottom },
    { x: left, y: top }, { x: left, y: onTop }, { x: left, y: onBottom },
    { x: rightEdge, y: above }, { x: around.x, y: above },
    { x: rightEdge, y: below }, { x: around.x, y: below },
  ];
  const over = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
  let best = null, fewest = Infinity;
  for (const place of places) {
    const box = { ...place, w: menu.w, h: menu.h };
    if (place.x < 0 || place.y < 0 || place.x + menu.w > pane.w || place.y + menu.h > pane.h || over(box, around)) continue;
    let count = 0;
    for (let i = 0; i < taken.length && count < fewest; i++) if (over(box, taken[i])) count += 1;
    if (count < fewest) {
      best = place;
      fewest = count;
      if (count === 0) break;
    }
  }
  return best ?? { x: pane.w - menu.w - MENU_GAP, y: MENU_GAP };
}

// The mark of a note the two engines place differently, by the note's size on the roll (whole pixels): a
// right-angled triangle of 5 pixels at its top right corner; on a note narrower than 6 pixels or lower than 6
// (where a triangle would cover it) a bar 2 pixels wide over its whole height at its right end.
export function differsMark(width, height) {
  return width >= 6 && height >= 6 ? { shape: 'triangle', size: 5 } : { shape: 'bar', size: 2 };
}
