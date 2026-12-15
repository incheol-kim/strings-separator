// The piano roll under the rows: its keys at the right end of its left column (#keys) and its notes
// along the time axis of the ruler (#roll), with its own view toggles (#roll-source, #roll-target:
// which side the roll shows; they change nothing of the render or the sound) and under them the
// switches of the kinds of result notes it shows (#roll-kind-normal, -divisi, -doubled, -fixed, -out,
// -deleted, -differs, one for each of state.KINDS: S.rollKinds, not kept with the work, every file
// opening with all of them on), each with a sample of its mark painted as the notes are. The last, the
// notes the two engines place differently (state.differing), can be used only while the last results of
// both engines fit the piece as it stands (state.differsSwitch); otherwise it is off and unchecked and its
// balloon says why. S.rollKinds.differs is the person's own, left as it is meanwhile. What it shows is
// state.rollNotes': the sources' notes as outlines in their track's colour, behind the result notes,
// one entry a note, each filled with the colour of the first target it is shown on. The pitch axis
// (S.roll) is fitted to the notes shown when a file opens and on #zoom-fit, and moved by the plain
// wheel by the wheel's own measure (geometry.wheelRows: a mouse's notch three rows, a touchpad's small
// steps by their sum); until it is moved, a new height of the roll (target rows added above it, the
// border dragged, the window) fits the same pitches again. Only what can be seen is drawn.
//
// How a result note is drawn. Every mark holds at any width; only the patterns (the stripes, the
// hatching) need a note 6 pixels long and high:
//   placed     filled with its target's colour, the outline of its source around it
//   divisi     (sounding with another note on its track) no mark of its own: placed, as it is
//   fixed      a cap over its left end, a pixel higher and lower than the note, and with room a
//              frame along its inside (--note-pin)
//   doubled    stripes of its targets' colours (one of them shown: that colour and a paler one);
//              too short for stripes, a band across it for each
//   deleted    hollow: a frame in the deleted row's colour, with room thin hatching inside, without
//              room a line through its middle (struck out)
//   out        (outside the range of a string it is on, fixed or not) a dashed border in the colour
//              of what is wrong, over a solid line of the ground's colour (--note-out-back) so that
//              the gaps of the dashes show on any colour
//   differs    (the two engines place it differently) at its top right corner a right-angled triangle
//              of 5 pixels in --note-differs; a note under 6 pixels across or up has a bar 2 pixels
//              wide over its height at its right end instead (geometry.differsMark); over the other marks
//   pale       (all its rows drawn pale, mix.faded) faint, as are the outlines of a pale source
//   chosen     a ring just outside it, two pixels thick, above everything else
//
//   initRoll(S, page)   the page's state S, and what this needs of the page:
//                         page.lines(): the bars' lines of the open file (draw.linesOf)
//                         page.drawSoon(): the rows, the roll, the score and the playhead drawn at the next frame
//                         page.chosenChanged(): what is chosen changed (showRoll let go of notes)
//                         page.drawn(): the roll was drawn (what lies over it is placed again)
//                         page.viewChanged(): a view toggle changed (it is kept with the work on the file)
//   showRoll()          the notes the roll shows found again (after the state, the mix, a view or the
//                       kinds changed), what is chosen and the anchor kept to those (the page told
//                       when that let go of any), and drawn at once
//   drawRoll()          the keys, the roll and the kinds' samples drawn again as S has them (after
//                       the view moved), and the page told (page.drawn); gives back how many notes it
//                       painted
//   fitRoll()           the pitch axis fitted to the notes shown (nothing drawn)
//   fitHeight()         the pitch axis kept to the roll's height after it changed (nothing drawn)
//   shownNotes()        the notes the roll shows: state.rollNotes' { sources, results }
//   differsNow()        the ids of the notes the two engines place differently, as the roll last found
//                       them (state.differing: null when there is nothing to compare)
//   shownNote(id)       the result note of that id the roll shows; undefined when it shows none
//   chosenNotes()       the chosen notes as the roll shows them (its results' entries, in the order
//                       they were chosen): what the hand's actions and the menu are given
//   resultsWithin(x0, y0, x1, y1)
//                       the result notes the roll shows that lie within that part of it (its pixels,
//                       left, top, right, bottom) or touch it, found as the drawing finds them
//   placeOf(id)         the middle of what is seen of a result note, in the window's pixels; null when unseen

import { fit, grid, pageColor } from './draw.js';
import { boundsOf, clampTop, differsMark, firstAtOrAfter, fitPitch, noteBox, pitchToY, shownSpan, tickToX, trackColor, wheelRows, xToTick, yToPitch } from './geometry.js';
import { faded, paleResult } from './mix.js';
import { setTip } from './tips.js';
import { t } from './i18n.js';
import { KINDS, differing, differsSwitch, pitchName, rollNotes, trackKeys } from './state.js';

const $ = (id) => document.getElementById(id);
const light = () => document.documentElement.dataset.theme === 'light';

const BLACK = [false, true, false, true, false, false, true, false, true, false, true, false]; // by pitch class
const NOTHING = { sources: [], results: [] };
const ROOM = 6; // pixels a note needs, across and up, for a pattern (stripes, hatching) or a frame inside it
const PALE = 0.3; // the opacity of what is drawn pale
const BAND = 5; // the width of a doubled note's stripe, across
const CAP = 3; // the width of the cap on a fixed note's left end

let S = null;
let page = null;
let shown = NOTHING;
// What drawing needs of the notes shown, made with them: the notes cut into layers (a source track,
// the result notes of one first target) in the order they are drawn, each as [tick, note] in the
// order of the ticks, with its longest note; the result notes by id; the rows' keys (for mix.faded).
let sourceLayers = [];
let resultLayers = [];
let byId = new Map();
let rowKeys = [];
// The notes the two engines place differently (state.differing), worked out when the roll's notes are, from
// the state it was last worked out for (not at every drawing: the state's parts are never changed in place).
let differs = null;
let differsFor = null; // { doc, project, results }
// The pitches the roll was last fitted to, the height then and the axis fitPitch gave: while S.roll
// is still that axis, a new height fits the same pitches again.
let fitted = null; // { low, high, height, roll }
// The part of a row the wheel has moved and the roll not yet (geometry.wheelRows).
let wheelCarried = 0;

export function initRoll(state, answers) {
  S = state;
  page = answers;
  // The view toggles: which side the roll shows, at once.
  for (const side of ['source', 'target']) {
    const box = $(`roll-${side}`);
    box.addEventListener('change', () => {
      box.blur();
      S.rollView = { ...S.rollView, [side]: box.checked };
      showRoll();
      page.viewChanged();
    });
  }
  // The kinds' switches: which kinds of result notes the roll shows, at once (not kept with the work).
  for (const kind of KINDS) {
    const box = $(`roll-kind-${kind}`);
    box.addEventListener('change', () => {
      box.blur();
      S.rollKinds = { ...S.rollKinds, [kind]: box.checked };
      showRoll();
    });
  }
  // The plain wheel over the roll moves it up or down, as far as the wheel turned (geometry.wheelRows);
  // Shift, Ctrl and a sideways wheel are the stage's (along the piece, and zooming).
  $('roll-row').addEventListener('wheel', (event) => {
    if (!S.doc || event.ctrlKey || event.shiftKey || event.deltaY === 0 || Math.abs(event.deltaX) > Math.abs(event.deltaY)) return;
    event.preventDefault();
    const height = $('roll').clientHeight;
    const moved = wheelRows(wheelCarried, event.deltaY, event.deltaMode, height / S.roll.pxPerKey);
    wheelCarried = moved.carried;
    if (moved.rows === 0) return;
    S.roll = { ...S.roll, top: clampTop(S.roll.top + moved.rows, S.roll.pxPerKey, height) };
    page.drawSoon();
  }, { passive: false });
}

// The notes cut into runs that share `of` (a source's track, a result's first target), each run in
// the order of its ticks: the order of the list is the drawing order, run after run.
function layers(notes, of) {
  const made = [];
  let run = null;
  for (const note of notes) {
    const key = of(note);
    if (!run || run.key !== key) {
      run = { key, events: [], longest: 0 };
      made.push(run);
    }
    run.events.push([note.tick, note]);
    run.longest = Math.max(run.longest, note.dur);
  }
  for (const layer of made) layer.events.sort((a, b) => a[0] - b[0]); // (stable: of one tick, the order given)
  return made;
}

// The notes the two engines place differently for the state as it is: kept while the document, the project and
// the remembered results are the same objects (a change of any is a new object), else worked out again.
function findDiffers() {
  if (!S.doc) {
    differs = null;
    differsFor = null;
  } else if (!differsFor || differsFor.doc !== S.doc || differsFor.project !== S.project || differsFor.results !== S.results) {
    differs = differing(S.doc, S.project, S.results);
    differsFor = { doc: S.doc, project: S.project, results: S.results };
  }
  return differs;
}

export function showRoll() {
  if (!S) return;
  findDiffers();
  shown = S.doc ? rollNotes(S.doc, S.project, S.aside, S.mix, S.rollView, S.rollKinds, differs) : NOTHING;
  rowKeys = S.doc ? trackKeys(S.doc, S.project, S.aside) : [];
  sourceLayers = layers(shown.sources, (note) => note.track);
  resultLayers = layers(shown.results, (note) => note.targets[0]);
  byId = new Map(shown.results.map((note) => [note.id, note]));
  const chosen = S.chosen.filter((id) => byId.has(id));
  const lost = chosen.length !== S.chosen.length || (S.anchor !== null && !byId.has(S.anchor));
  if (chosen.length !== S.chosen.length) S.chosen = chosen;
  if (S.anchor !== null && !byId.has(S.anchor)) S.anchor = null;
  for (const side of ['source', 'target']) {
    $(`roll-${side}`).disabled = !S.doc;
    $(`roll-${side}`).checked = S.rollView[side];
  }
  for (const kind of KINDS) {
    if (kind === 'differs') continue; // (below: only while there is something to compare)
    $(`roll-kind-${kind}`).disabled = !S.doc;
    $(`roll-kind-${kind}`).checked = S.rollKinds[kind];
  }
  // (differs: the person's own setting stays in S.rollKinds; the rule says what the switch shows and its balloon)
  const compare = differsSwitch(differs, S.rollKinds.differs);
  $('roll-kind-differs').disabled = !compare.usable;
  $('roll-kind-differs').checked = compare.checked;
  setTip($('roll-kind-differs').closest('label'), compare.tip ? t(`tip.roll.kind.differs.${compare.tip}`) : '');
  drawRoll();
  if (lost) page.chosenChanged();
}

export function shownNotes() {
  return shown;
}

export function differsNow() {
  return differs;
}

export function shownNote(id) {
  return byId.get(id);
}

export function chosenNotes() {
  return S ? S.chosen.map((id) => byId.get(id)).filter(Boolean) : [];
}

export function resultsWithin(x0, y0, x1, y1) {
  if (!S) return [];
  const seen = { from: xToTick(x0, S.view), to: xToTick(x1, S.view), low: Math.max(0, yToPitch(y1, S.roll)), high: Math.min(127, yToPitch(y0, S.roll)) };
  const found = [];
  for (const layer of resultLayers) eachSeen(layer, seen, (note) => found.push(note));
  return found;
}

// The pitch axis that shows the notes shown (the sources' notes that are music and the result
// notes), or 48..84 when there is none (geometry.fitPitch).
export function fitRoll() {
  if (!S) return;
  const [low, high] = shownSpan(shown.sources, shown.results);
  const height = $('roll').clientHeight;
  S.roll = fitPitch(low, high, height);
  fitted = { low, high, height, roll: S.roll };
}

// The pitch axis kept to the roll's height after the height changed (the rows built, the border
// dragged, the window): an axis still as fitRoll made it fits the same pitches again; any other
// keeps its rows' height and is kept within the keys (clampTop). Nothing drawn.
export function fitHeight() {
  if (!S) return;
  const height = $('roll').clientHeight;
  if (fitted?.roll === S.roll && fitted.height !== height) {
    S.roll = fitPitch(fitted.low, fitted.high, height);
    fitted = { ...fitted, height, roll: S.roll };
  }
  const top = clampTop(S.roll.top, S.roll.pxPerKey, height);
  if (top !== S.roll.top) S.roll = { ...S.roll, top };
}

export function placeOf(id) {
  const note = byId.get(id);
  if (!note || !S) return null;
  const canvas = $('roll');
  const seen = boundsOf([noteBox(note, S.view, S.roll)], canvas.clientWidth, canvas.clientHeight);
  if (!seen) return null;
  const at = canvas.getBoundingClientRect();
  return { x: at.left + seen.x + seen.w / 2, y: at.top + seen.y + seen.h / 2 };
}

// --- drawing ---------------------------------------------------------------------------------------

// Where a row of the roll and of the keys begins, on a whole pixel (the keys and the notes share it).
const rowTop = (pitch) => Math.round(pitchToY(pitch, S.roll));

// A note's rectangle (geometry.noteBox) on whole pixels, as the rows are.
function rectOf(note) {
  const box = noteBox(note, S.view, S.roll);
  const x = Math.round(box.x), y = rowTop(note.pitch);
  return { x, y, w: Math.max(1, Math.round(box.x + box.w) - x), h: rowTop(note.pitch - 1) - y };
}

// Calls `draw` with each note of a layer that can be seen: its ticks within the view (found by a
// search, from the longest note's length before the left edge on), its pitch within the rows shown.
// Gives back how many it drew.
function eachSeen(layer, seen, draw) {
  const { events, longest } = layer;
  let drawn = 0;
  for (let i = firstAtOrAfter(events, seen.from - longest); i < events.length && events[i][0] <= seen.to; i++) {
    const note = events[i][1];
    if (note.pitch >= seen.low && note.pitch <= seen.high && note.tick + note.dur >= seen.from) {
      draw(note);
      drawn += 1;
    }
  }
  return drawn;
}

// Draws the keys and the roll as S has them, and gives back how many notes it painted (the
// sources' and the results': what the tools count to see that only what is seen is drawn).
export function drawRoll() {
  if (!S) return 0;
  const isLight = light();
  const marks = { deleted: pageColor('--note-deleted'), pin: pageColor('--note-pin'), bad: pageColor('--bad'), outBack: pageColor('--note-out-back'), differs: pageColor('--note-differs') };
  drawSamples(marks, isLight);
  const { ctx, width, height } = fit($('roll'));
  const seen = { from: xToTick(0, S.view), to: xToTick(width, S.view),
                 low: Math.max(0, yToPitch(height, S.roll)), high: Math.min(127, yToPitch(0, S.roll)) };
  drawKeys(seen);
  drawGround(ctx, seen, width);
  if (!S.doc) {
    page.drawn();
    return 0;
  }
  grid(ctx, S.view, page.lines(), width, height);
  const pale = new Set(faded(rowKeys, S.mix, S.listen, S.project));
  let painted = drawSources(ctx, seen, pale, isLight);
  const colours = { ...marks, target: new Map(S.project.targets.map((target, place) => [target.id, trackColor(place + 1, isLight)])) };
  for (const layer of resultLayers) painted += eachSeen(layer, seen, (note) => drawResult(ctx, note, colours, pale));
  ctx.globalAlpha = 1;
  drawBox(ctx);
  drawChosen(ctx, width, height);
  page.drawn();
  return painted;
}

// The keyboard: white keys, black keys from its left edge, lines where two white keys meet, and the
// name of every C when a row is high enough to read it ("C4" is middle C).
function drawKeys(seen) {
  const { ctx, width } = fit($('keys'));
  const blackWidth = Math.round(width * 0.6);
  ctx.fillStyle = pageColor('--key-white');
  ctx.fillRect(0, rowTop(seen.high), width, rowTop(seen.low - 1) - rowTop(seen.high));
  ctx.fillStyle = pageColor('--key-black');
  for (let pitch = seen.low; pitch <= seen.high; pitch++) {
    if (BLACK[pitch % 12]) ctx.fillRect(0, rowTop(pitch), blackWidth, rowTop(pitch - 1) - rowTop(pitch));
  }
  // (two white keys meet across the whole width below F and below C, else beside a black key, in its middle)
  ctx.fillStyle = pageColor('--line-strong');
  for (let pitch = seen.low; pitch <= seen.high; pitch++) {
    if (pitch % 12 === 4 || pitch % 12 === 11) ctx.fillRect(0, rowTop(pitch), width, 1);
    else if (BLACK[pitch % 12]) ctx.fillRect(blackWidth, Math.round((rowTop(pitch) + rowTop(pitch - 1)) / 2), width - blackWidth, 1);
  }
  if (S.roll.pxPerKey < 8) return;
  ctx.font = `${Math.min(11, Math.floor(S.roll.pxPerKey))}px "Segoe UI", system-ui, sans-serif`;
  ctx.fillStyle = pageColor('--key-text');
  ctx.textAlign = 'right';
  ctx.textBaseline = 'middle';
  for (let pitch = seen.low; pitch <= seen.high; pitch++) {
    if (pitch % 12 === 0) ctx.fillText(pitchName(pitch), width - 4, (rowTop(pitch) + rowTop(pitch - 1)) / 2 + 0.5);
  }
}

// The ground of the notes: the rows of the black keys shaded, a line under every C.
function drawGround(ctx, seen, width) {
  ctx.fillStyle = pageColor('--roll-black');
  for (let pitch = seen.low; pitch <= seen.high; pitch++) {
    if (BLACK[pitch % 12]) ctx.fillRect(0, rowTop(pitch), width, rowTop(pitch - 1) - rowTop(pitch));
  }
  ctx.fillStyle = pageColor('--roll-octave');
  for (let pitch = seen.low; pitch <= seen.high; pitch++) {
    if (pitch % 12 === 0) ctx.fillRect(0, rowTop(pitch - 1) - 1, width, 1);
  }
}

// The sources' notes: the outline of each in its track's colour (one that is no music grey and
// thin), a track at a time; a pale track's faint. Gives back how many it drew.
function drawSources(ctx, seen, pale, isLight) {
  const colourOf = new Map(S.doc.tracks.map((track) => [track.id, trackColor(track.number, isLight)]));
  ctx.lineWidth = 1;
  let drawn = 0;
  for (const layer of sourceLayers) {
    const music = new Path2D(), aside = new Path2D();
    drawn += eachSeen(layer, seen, (note) => {
      const r = rectOf(note);
      if (note.music) music.rect(r.x + 0.5, r.y + 0.5, r.w - 1, r.h - 1);
      else {
        const thin = Math.max(2, Math.round(r.h * 0.4));
        aside.rect(r.x + 0.5, r.y + Math.floor((r.h - thin) / 2) + 0.5, r.w - 1, thin - 1);
      }
    });
    ctx.globalAlpha = pale.has(`s:${layer.key}`) ? PALE : 1;
    ctx.strokeStyle = colourOf.get(layer.key);
    ctx.stroke(music);
    ctx.strokeStyle = pageColor('--note-aside');
    ctx.stroke(aside);
  }
  ctx.globalAlpha = 1;
  return drawn;
}

// A result note where the roll shows it, faint when all its rows are drawn pale.
function drawResult(ctx, note, colours, pale) {
  ctx.globalAlpha = paleResult(note.targets, pale) ? PALE : 1;
  paint(ctx, rectOf(note), note, colours);
}

// A result note on its rectangle r (whole pixels), inside the outline of its source (a pixel in from
// it all round). The marks that tell its kind stay at every width; only the patterns need room (ROOM).
function paint(ctx, r, note, colours) {
  const inner = r.w > 2 ? { x: r.x + 1, y: r.y + 1, w: r.w - 2, h: r.h - 2 } : { x: r.x, y: r.y + 1, w: r.w, h: r.h - 2 };
  const roomy = r.w >= ROOM && r.h >= ROOM;
  if (note.targets[0] === 'deleted') {
    hollow(ctx, inner, colours.deleted, roomy);
    return;
  }
  const own = note.targets.map((id) => colours.target.get(id));
  if (!note.doubled) fill(ctx, inner, own[0]);
  else if (roomy) stripes(ctx, inner, own);
  else bands(ctx, inner, own);
  if (note.fixed) pin(ctx, r, inner, colours.pin, roomy);
  if (note.outside) {
    ctx.lineWidth = 2;
    ctx.strokeStyle = colours.outBack; // (solid under the dashes: their gaps show on any colour)
    ctx.strokeRect(r.x, r.y, r.w, r.h);
    ctx.strokeStyle = colours.bad;
    ctx.setLineDash([4, 3]);
    ctx.strokeRect(r.x, r.y, r.w, r.h);
    ctx.setLineDash([]);
  }
  if (note.differs) mark(ctx, r, colours.differs);
}

// The mark of a note the two engines place differently (geometry.differsMark): a triangle at its top right
// corner, or, on a note too small for one, a bar over its height at its right end.
function mark(ctx, r, colour) {
  const { shape, size } = differsMark(r.w, r.h);
  ctx.fillStyle = colour;
  if (shape === 'bar') {
    const wide = Math.min(size, r.w);
    ctx.fillRect(r.x + r.w - wide, r.y, wide, r.h);
    return;
  }
  const right = r.x + r.w;
  ctx.beginPath();
  ctx.moveTo(right, r.y);
  ctx.lineTo(right - size, r.y);
  ctx.lineTo(right, r.y + size);
  ctx.closePath();
  ctx.fill();
}

function fill(ctx, r, colour) {
  ctx.fillStyle = colour;
  ctx.fillRect(r.x, r.y, r.w, r.h);
}

// Stripes rising to the right, the colours one after the other; one colour alone alternates with
// a paler one of itself.
function stripes(ctx, r, colours) {
  const alone = colours.length === 1;
  const bands = alone ? [colours[0], colours[0]] : colours;
  const alpha = ctx.globalAlpha;
  ctx.save();
  ctx.beginPath();
  ctx.rect(r.x, r.y, r.w, r.h);
  ctx.clip();
  ctx.globalAlpha = alone ? alpha * 0.4 : alpha;
  fill(ctx, r, bands[0]);
  ctx.globalAlpha = alpha;
  for (let band = 0, x = r.x - r.h; x < r.x + r.w; band++, x += BAND) {
    if (band % bands.length === 0) continue; // (the ground's colour)
    ctx.fillStyle = bands[band % bands.length];
    ctx.beginPath();
    ctx.moveTo(x, r.y + r.h);
    ctx.lineTo(x + BAND, r.y + r.h);
    ctx.lineTo(x + BAND + r.h, r.y);
    ctx.lineTo(x + r.h, r.y);
    ctx.closePath();
    ctx.fill();
  }
  ctx.restore();
}

// A doubled note too short for stripes: a band across it for each colour, top to bottom; one colour
// alone and its paler shade.
function bands(ctx, r, colours) {
  const alone = colours.length === 1;
  const count = alone ? 2 : colours.length;
  const alpha = ctx.globalAlpha;
  for (let band = 0; band < count; band++) {
    const top = r.y + Math.round((band * r.h) / count), bottom = r.y + Math.round(((band + 1) * r.h) / count);
    ctx.globalAlpha = alone && band === 1 ? alpha * 0.4 : alpha;
    fill(ctx, { x: r.x, y: top, w: r.w, h: bottom - top }, colours[alone ? 0 : band]);
  }
  ctx.globalAlpha = alpha;
}

// A deleted note: hollow, its frame in the deleted row's colour (too narrow for sides: its top and
// bottom edges), and thin lines falling to the right inside it when there is room; without room a
// line through its middle instead, struck out (so that it is not taken for a pale note).
function hollow(ctx, r, colour, hatched) {
  ctx.fillStyle = colour;
  if (!hatched) ctx.fillRect(r.x, r.y + Math.floor(r.h / 2), r.w, 1);
  if (r.w < 3) {
    ctx.fillRect(r.x, r.y, r.w, 1);
    ctx.fillRect(r.x, r.y + r.h - 1, r.w, 1);
    return;
  }
  ctx.strokeStyle = colour;
  ctx.lineWidth = 1;
  ctx.strokeRect(r.x + 0.5, r.y + 0.5, r.w - 1, r.h - 1);
  if (!hatched) return;
  ctx.save();
  ctx.beginPath();
  ctx.rect(r.x, r.y, r.w, r.h);
  ctx.clip();
  ctx.beginPath();
  for (let x = r.x - r.h; x < r.x + r.w; x += 4) {
    ctx.moveTo(x, r.y);
    ctx.lineTo(x + r.h, r.y + r.h);
  }
  ctx.stroke();
  ctx.restore();
}

// A fixed note's mark in --note-pin, which stands out from the ground and from the notes' colours:
// a cap over its left end, a pixel higher and lower than the note (a pin's head, seen at any
// width), and with room a frame along its inside.
function pin(ctx, r, inner, colour, framed) {
  ctx.fillStyle = colour;
  ctx.fillRect(r.x, r.y - 1, Math.min(CAP, r.w), r.h + 2);
  if (!framed) return;
  ctx.strokeStyle = colour;
  ctx.lineWidth = 1;
  ctx.strokeRect(inner.x + 0.5, inner.y + 0.5, inner.w - 1, inner.h - 1);
}

// The samples beside the kinds' switches: the notes of each kind painted as the roll paints its notes
// (paint), in the first target's colour (a doubled note's stripes in the first two targets'), so that
// the switches say what the marks mean. Divisi has no mark of its own: two plain notes at the same
// time, one above the other. Differs: a plain note with the mark at its corner. Drawn with the roll, they
// follow the theme and the page's zoom.
const PLAIN = { targets: ['sample'], doubled: false, fixed: false, outside: false, differs: false };
const SAMPLES = {
  normal: [PLAIN],
  divisi: [PLAIN, PLAIN],
  doubled: [{ ...PLAIN, targets: ['sample', 'second'], doubled: true }],
  fixed: [{ ...PLAIN, fixed: true }],
  out: [{ ...PLAIN, outside: true }],
  deleted: [{ ...PLAIN, targets: ['deleted'] }],
  differs: [{ ...PLAIN, differs: true }],
};

function drawSamples(marks, isLight) {
  const colours = { ...marks, target: new Map([['sample', trackColor(1, isLight)], ['second', trackColor(2, isLight)]]) };
  for (const kind of KINDS) {
    const { ctx, width, height } = fit(document.querySelector(`#roll-kind-${kind} + .sample`));
    // (room kept about the notes for the dashed border and the cap, which reach past them; notes one
    // above the other share its height)
    const notes = SAMPLES[kind], top = (place) => 2 + Math.round((place * (height - 4)) / notes.length);
    notes.forEach((note, place) => paint(ctx, { x: 1, y: top(place), w: width - 2, h: top(place + 1) - top(place) }, note, colours));
  }
}

// The box being drawn to choose notes (S.box, in ticks and pitches): a faint fill and its edge.
function drawBox(ctx) {
  if (!S.box) return;
  const x0 = Math.round(tickToX(S.box.tick0, S.view)), x1 = Math.round(tickToX(S.box.tick1, S.view));
  const y0 = rowTop(S.box.high), y1 = rowTop(S.box.low - 1);
  ctx.fillStyle = pageColor('--note-chosen');
  ctx.strokeStyle = ctx.fillStyle;
  ctx.globalAlpha = 0.12;
  ctx.fillRect(x0, y0, x1 - x0, y1 - y0);
  ctx.globalAlpha = 1;
  ctx.lineWidth = 1;
  ctx.strokeRect(x0 + 0.5, y0 + 0.5, x1 - x0 - 1, y1 - y0 - 1);
}

// The chosen notes: a ring just outside each, over everything.
function drawChosen(ctx, width, height) {
  ctx.strokeStyle = pageColor('--note-chosen');
  ctx.lineWidth = 2;
  for (const id of S.chosen) {
    const note = byId.get(id);
    if (!note) continue;
    const r = rectOf(note);
    if (r.x + r.w < -2 || r.x > width + 2 || r.y + r.h < -2 || r.y > height + 2) continue;
    ctx.strokeRect(r.x - 1, r.y - 1, r.w + 2, r.h + 2);
  }
}
