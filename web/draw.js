// Drawing on a canvas: the ruler, the notes of a row, and the bars' lines across a row or the piano
// roll. Every function draws one canvas anew from what it is given; nothing is kept between calls
// but the page's colours. The bars come as `lines` (linesOf), made once for a file.

import { firstAtOrAfter, tickToX, xToTick } from './geometry.js';

const PAD = 5; // pixels kept free above and below the notes of a row

// The colours the canvases are drawn with are the page's own (style.css has them for the dark and
// the light theme): read from the page, once for each theme.
let read = null;
function colours() {
  const theme = document.documentElement.dataset.theme;
  if (!read || read.theme !== theme) {
    const style = getComputedStyle(document.documentElement);
    const of = (name) => style.getPropertyValue(name).trim();
    read = {
      theme, of, grid: of('--grid'), gridStrong: of('--grid-strong'), ruler: of('--ruler'), text: of('--ruler-text'),
      aside: of('--note-aside'), noteAlpha: Number(of('--note-alpha')) || 0.55,
    };
  }
  return read;
}

// A colour of the page by its name in style.css ('--note-deleted'), in the theme that is set.
export function pageColor(name) {
  return colours().of(name);
}

// Makes the canvas's pixels fit its box on the screen and returns a context that draws in CSS pixels.
export function fit(canvas) {
  const ratio = window.devicePixelRatio || 1;
  const width = canvas.clientWidth, height = canvas.clientHeight;
  if (canvas.width !== Math.round(width * ratio) || canvas.height !== Math.round(height * ratio)) {
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
  }
  const ctx = canvas.getContext('2d');
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  ctx.clearRect(0, 0, width, height);
  return { ctx, width, height };
}

// The bars of a piece as the drawings take them, made once for a file (the ruler, the rows and the
// roll draw the same): the bars (geometry.barLines), their ticks as a list to search, and the
// length in ticks of the narrowest bar (Infinity with fewer than two lines).
export function linesOf(bars) {
  let narrowest = Infinity;
  for (let i = 0; i + 1 < bars.length; i++) narrowest = Math.min(narrowest, bars[i + 1].tick - bars[i].tick);
  return { bars, ticks: bars.map((bar) => [bar.tick]), narrowest };
}

// The bars that can be seen (with the one already begun at the left edge), each with where the next
// begins. The last of the bars is the line at the end: nothing follows it.
function barsInView(lines, view, width) {
  const { bars } = lines;
  const from = xToTick(0, view), to = xToTick(width, view);
  const first = Math.max(0, firstAtOrAfter(lines.ticks, from) - 1);
  const shown = [];
  for (let i = first; i < bars.length && bars[i].tick <= to; i++) shown.push({ ...bars[i], next: bars[i + 1]?.tick ?? bars[i].tick });
  return shown;
}

// The beats of a bar, as x positions on the canvas.
function beatsOf(bar, view) {
  const xs = [];
  for (let tick = bar.tick + bar.beat; tick < bar.next - 1; tick += bar.beat) xs.push(Math.round(tickToX(tick, view)) + 0.5);
  return xs;
}

function line(ctx, x, top, bottom) {
  ctx.moveTo(x, top);
  ctx.lineTo(x, bottom);
}

const NUMBERS = '11px "Segoe UI", system-ui, sans-serif'; // the font of the bar numbers

// Which bars the ruler numbers: every first, second, fourth, eighth ..., so that each number has
// room in the narrowest bar of the piece (the numbers are then 1, 5, 9 ... as in a DAW, and stay
// where they are while the view scrolls). The rows draw a strong line at the same bars, so that a
// number can be followed down. The last of the bars is the line at the end, not a bar: no number.
function numbering(ctx, lines, view) {
  const count = lines.bars.length;
  ctx.font = NUMBERS;
  const room = ctx.measureText(String(count)).width + 10;
  const narrowest = lines.narrowest * view.pxPerTick;
  let step = 1;
  while (step * narrowest < room && step < 1 << 16) step *= 2;
  return (bar) => (bar.number - 1) % step === 0 && bar.number < count;
}

const isEnd = (bar, lines) => bar.number === lines.bars.length;
const BAR_ROOM = 6; // pixels a bar needs before its line is drawn among the numbered ones
const BEAT_ROOM = 14; // and a beat across a row

// The lines across a row or the roll: strong at the numbered bars and at the end, faint at the
// other bars and the beats when they stand far enough apart to be lines and not a shade.
export function grid(ctx, view, lines, width, height) {
  const { grid: GRID, gridStrong: GRID_STRONG } = colours();
  const shown = barsInView(lines, view, width);
  const numbered = numbering(ctx, lines, view);
  const at = (bar) => Math.round(tickToX(bar.tick, view)) + 0.5;
  ctx.lineWidth = 1;
  ctx.strokeStyle = GRID;
  ctx.beginPath();
  for (const bar of shown) {
    if (!numbered(bar) && !isEnd(bar, lines) && (bar.next - bar.tick) * view.pxPerTick >= BAR_ROOM) line(ctx, at(bar), 0, height);
    if (bar.beat * view.pxPerTick >= BEAT_ROOM) for (const x of beatsOf(bar, view)) line(ctx, x, 0, height);
  }
  ctx.stroke();
  ctx.strokeStyle = GRID_STRONG;
  ctx.beginPath();
  for (const bar of shown) if (numbered(bar) || isEnd(bar, lines)) line(ctx, at(bar), 0, height);
  ctx.stroke();
}

// The ruler: at a numbered bar a line through it and the number, a short line at the other bars
// and the end, and shorter ones at the beats, each when they stand apart.
export function drawRuler(canvas, view, lines) {
  const { ctx, width, height } = fit(canvas);
  const { ruler, gridStrong: GRID_STRONG, text: TEXT } = colours();
  ctx.fillStyle = ruler;
  ctx.fillRect(0, 0, width, height);
  const shown = barsInView(lines, view, width);
  if (!shown.length) return;
  const numbered = numbering(ctx, lines, view);
  const at = (bar) => Math.round(tickToX(bar.tick, view)) + 0.5;
  ctx.lineWidth = 1;
  ctx.strokeStyle = GRID_STRONG;
  ctx.beginPath();
  for (const bar of shown) {
    if (numbered(bar)) line(ctx, at(bar), 0, height);
    else if (isEnd(bar, lines) || (bar.next - bar.tick) * view.pxPerTick >= BAR_ROOM) line(ctx, at(bar), height - 10, height);
    if (bar.beat * view.pxPerTick >= 5) for (const x of beatsOf(bar, view)) line(ctx, x, height - 4, height);
  }
  ctx.stroke();
  ctx.fillStyle = TEXT;
  ctx.textBaseline = 'middle';
  for (const bar of shown) if (numbered(bar)) ctx.fillText(String(bar.number), at(bar) + 3.5, Math.round(height / 2) - 3);
}

// A row's notes, small: a bar for each, its height by pitch within the row's own span of pitches.
// shape: { notes: [[tick, length, pitch, ...]] in the order of their ticks, music: [true | false]
// for each note or null (all are music), low, high (the span), longest (the longest length) }.
// A note that is no music (a key switch, a note that holds the place) is drawn grey and thin, at
// the edge of the row when it lies outside the span. Only what can be seen is drawn.
export function drawNotes(canvas, view, lines, shape, color) {
  const { ctx, width, height } = fit(canvas);
  grid(ctx, view, lines, width, height);
  const { notes, music, low, high, longest } = shape;
  if (!notes.length) return;
  const { aside, noteAlpha } = colours();
  const from = xToTick(0, view), to = xToTick(width, view);
  const span = high - low + 1;
  const thick = Math.max(2, Math.min(5, (height - 2 * PAD) / (span + 1)));
  const place = span > 1 ? (pitch) => PAD + ((high - pitch) / (span - 1)) * (height - 2 * PAD - thick) : () => (height - thick) / 2;
  let kind = null;
  for (let i = firstAtOrAfter(notes, from - longest); i < notes.length && notes[i][0] <= to; i++) {
    const [tick, length, pitch] = notes[i];
    if (tick + length < from) continue;
    const isMusic = !music || music[i];
    if (isMusic !== kind) {
      kind = isMusic;
      ctx.fillStyle = isMusic ? color : aside;
      ctx.globalAlpha = isMusic ? noteAlpha : 0.4; // (a note in a track's colour is paler on white: drawn fuller there)
    }
    const y = place(Math.min(Math.max(pitch, low), high));
    ctx.fillRect(tickToX(tick, view), y, Math.max(1.5, length * view.pxPerTick - 1), isMusic ? thick : Math.max(1.5, thick * 0.6));
  }
  ctx.globalAlpha = 1;
}
