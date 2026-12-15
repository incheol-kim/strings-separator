// The score under the piano roll: a staff for each track the roll shows (state.staffList: the sources'
// notes that are music on a grand staff, a staff for each target, the deleted notes' staff), along the
// time axis of the ruler; its gutter (#score-gutter, the pane's left column) names them and shows the
// clef, the time signature and the key in force at the left edge. The roll's switches of kinds are the
// roll's alone: a staff has every note of its track. The notes chosen in the roll are drawn so in the
// score.
//
// A staff's score (notation.js: staffOf, grandStaffOf) is worked out when it is to be drawn, and kept: it
// is worked out again only when its sign (state.staffSign: its notes, their places, its clef) or the file
// changes. Its notes take their names and times from the file (state.namedNotes: every note of the file
// named at once, worked out once a file, when first needed), so that a note has one name on every staff
// and a staff's score depends on its sign and the file alone. So scrolling, zooming, playing and the theme
// work out nothing, and a note fixed by hand works out the staves it left and went to. Nothing is worked
// out nor engraved while the pane is folded to no height, nor while the view is too narrow to read
// (geometry.scoreReads: the pane then draws the staves' lines and says to zoom in); what changed meanwhile
// is worked out when it can be read again. What a bar is drawn as (engrave.js) is kept with its staff's
// score, and only the bars in view are drawn (score_view.js).
// What the pane says in place of its staves is geometry.scoreSays': that the music font could not come,
// that it is coming, that the view is too narrow. The music font (Bravura, fonts/) is loaded as the page
// begins.
// A staff that cannot be written says so in its place (score.unwritable) and the others are drawn; why
// it cannot is logged once, as it is worked out, so that a fault of the program does not pass for music
// that cannot be written.
// A fault that is not foreseen, anywhere in listing, working out, engraving or drawing the staves, is caught
// here and goes no further: the rows, the roll, the sound, the playhead and a file's opening go on as if the
// pane were folded. The pane then says score.fault and draws nothing else, and nothing of the score is tried
// again until the state changes (showScore). The fault is written to the console once (as "the score cannot be
// shown:"): not again, whatever state comes meanwhile with the same fault, until the score has drawn again.
// The plain wheel over the pane moves the staves up and down (geometry.scoreWheel), a bar at its right
// end showing where while they are higher than it (geometry.scoreThumb); Shift and Ctrl with the wheel are
// the stage's (along the piece, zooming).
//
//   initScore(S, page)   the page's state S, and what this needs of the page:
//                          page.drawSoon(): the rows, the roll, the score and the playhead drawn at the next frame
//                          page.layOut(): the panes' heights set again (geometry.paneHeights)
//   showScore()          the staves found again (after the state, a row's view or the roll's view changed),
//                        the panes laid out again when their height changed, and drawn at once
//   drawScore()          the gutter and the staves drawn again as S has them (after the view moved), the
//                        staves that are due worked out first
//   drawScoreSoon()      the same at the next frame, once however often it is asked meanwhile (the notes
//                        chosen changed: a box drawn over a long piece changes them at every move)
//   scoreContent()       the height the staves take, in pixels (geometry.paneHeights' content.score)
//   scoreFacts           for the tools (window.separator.score): staves() [{ key, name, staves, clef, notes
//                        (how many) }], drawnBars() [first, last] drawn last, scroll() how far the staves are
//                        moved up, built() how many staves were worked out since the page began, said() the
//                        key of the sentence the pane says in place of its staves (null: it draws them;
//                        score.fault: a fault stopped it), names() each staff's notes as its score writes
//                        them ({ key: { id: step and alter } })

import { fit, pageColor } from './draw.js';
import { SCORE_SPACE, STAFF_ROOM, scoreBands, scoreReads, scoreSays, scoreScroll, scoreThumb, scoreWheel, tickToX, xToTick } from './geometry.js';
import { t } from './i18n.js';
import { barsOf, grandStaffOf, staffOf, toFile } from './notation.js';
import { drawGutter, drawStaves, fontIs, fontState } from './score_view.js';
import { namedNotes, staffList, staffSign } from './state.js';

const $ = (id) => document.getElementById(id);
const BAR = 8; // the width of the scroll bar at the pane's right end

let S = null;
let page = null;
let list = []; // the staves (staffList's), each with its sign
let content = 0; // their height in pixels
let doc = null; // the file they are of, its bars, and its notes' names and times (namedNotes, when first needed)
let bars = null;
let named = null;
const kept = new Map(); // a staff's key -> { sign, bars, score (null: it cannot be written), drawn }
let built = 0;
let scroll = 0;
let drawn = { first: 0, last: -1, said: null };
let soon = false;
let broken = false; // a fault came since the state last changed: the pane says score.fault
let told = null; // the fault last written to the console (its text), until the score draws again

// What the music font did ('ready' or 'failed'): the drawer is told, and the page's style (the clef button
// of a viola's row shows glyphs or letters by it).
function musicFontIs(state) {
  fontIs(state);
  document.documentElement.dataset.musicFont = state;
}

export function initScore(state, answers) {
  S = state;
  page = answers;
  try {
    new FontFace('Bravura', 'url(fonts/Bravura.woff2)').load().then((loaded) => {
      document.fonts.add(loaded);
      musicFontIs('ready');
      page.drawSoon();
    }, () => {
      musicFontIs('failed');
      page.drawSoon();
    });
  } catch {
    musicFontIs('failed');
  }
  $('score-row').addEventListener('wheel', (event) => {
    if (!S.doc || event.ctrlKey || event.shiftKey || event.deltaY === 0 || Math.abs(event.deltaX) > Math.abs(event.deltaY)) return;
    const height = $('score').clientHeight;
    if (!scoreThumb(scroll, content, height)) return; // (the staves fit: nothing to move)
    event.preventDefault();
    scroll = scoreWheel(scroll, event.deltaY, event.deltaMode, content, height);
    drawScoreSoon();
  }, { passive: false });
}

export const scoreContent = () => content;

export function showScore() {
  if (!S) return;
  broken = false; // (the state changed: the score is tried again)
  let height = content;
  try {
    if (S.doc !== doc) {
      const fileBars = S.doc ? barsOf(S.doc.timeSigs, S.doc.keySigs, S.doc.ppq, S.doc.length) : null;
      doc = S.doc;
      bars = fileBars;
      named = null;
      kept.clear();
      scroll = 0;
    }
    list = doc ? staffList(doc, S.project, S.aside, S.mix, S.rollView, S.clefs).map((staff) => ({ ...staff, sign: staffSign(staff) })) : [];
    for (const key of [...kept.keys()]) if (!list.some((staff) => staff.key === key)) kept.delete(key);
    height = list.reduce((sum, staff) => sum + staff.staves, 0) * STAFF_ROOM * SCORE_SPACE;
  } catch (error) {
    broke(error); // (the pane keeps its height, and says so)
  }
  if (height !== content) {
    content = height;
    page.layOut();
    page.drawSoon(); // (the roll's height changed with it)
  }
  drawScore();
}

// The staves whose score is not kept, or was worked out for other notes, another clef or other bars,
// worked out now, their notes named and timed as the file has them.
function workOut() {
  const due = list.filter((staff) => {
    const had = kept.get(staff.key);
    return !had || had.sign !== staff.sign || had.bars !== bars;
  });
  if (due.length === 0) return;
  named ??= namedNotes(doc, bars);
  for (const staff of due) {
    const notes = staff.notes.map((note) => ({ ...note, seconds: named.seconds.get(note.id) }));
    const score = staff.staves === 2 ? grandStaffOf(notes, bars, named.names) : staffOf(notes, bars, named.names, staff.clef);
    built += 1;
    if (score.error) console.warn(`the staff ${staff.key} cannot be written:`, score.cause);
    kept.set(staff.key, { sign: staff.sign, bars, score: score.error ? null : score, drawn: [] });
  }
}

export function drawScore() {
  if (!S) return;
  if (broken) {
    showBroken(false);
    return;
  }
  try {
    drawStavesNow();
    told = null;
  } catch (error) {
    broke(error);
    showBroken(true);
  }
}

// A fault of the score: written to the console unless it is the one written last, and the pane broken until the
// state changes.
function broke(error) {
  broken = true;
  if (told === String(error)) return;
  told = String(error);
  console.error('the score cannot be shown:', error);
}

// What the pane shows while the score is broken: its paper and score.fault, the gutter its paper alone. `fresh`:
// the two canvases are set anew first (a drawing broken off half way leaves its state, its clip, behind). Should
// the canvas itself fail, the pane stays as it is: the fault is written already.
function showBroken(fresh) {
  drawn = { first: 0, last: -1, said: 'score.fault' };
  try {
    if (fresh) {
      for (const id of ['score', 'score-gutter']) {
        const canvas = $(id);
        canvas.width = canvas.width; // (set, even to what it is, the canvas's context begins anew)
      }
    }
    const gutter = fit($('score-gutter')), pane = fit($('score')), paper = pageColor('--score-paper');
    for (const { ctx, width, height } of [gutter, pane]) {
      ctx.fillStyle = paper;
      ctx.fillRect(0, 0, width, height);
    }
    pane.ctx.font = `13px ${getComputedStyle(document.body).fontFamily}`;
    pane.ctx.fillStyle = pageColor('--dim');
    pane.ctx.textBaseline = 'middle';
    pane.ctx.textAlign = 'left';
    pane.ctx.fillText(t('score.fault'), 12, pane.height / 2);
  } catch { /* (as it is) */ }
}

// The gutter and the staves drawn as S has them, the staves that are due worked out first.
function drawStavesNow() {
  const gutter = fit($('score-gutter')), pane = fit($('score'));
  if (!doc || pane.height === 0 || pane.width === 0) return;
  const said = scoreSays(fontState(), scoreReads(S.view, doc.ppq));
  if (said === null) workOut();
  scroll = scoreScroll(scroll, content, pane.height);
  const bands = scoreBands(list.map((staff) => staff.staves), scroll);
  const staves = list.map((staff) => {
    const had = kept.get(staff.key);
    return { key: staff.key, name: staff.name ?? (staff.key === 'source' ? t('score.source') : t('score.deleted')), staves: staff.staves,
             score: had?.score ?? null, drawn: had?.drawn ?? [] };
  });
  const colours = { paper: pageColor('--score-paper'), ink: pageColor('--score-ink'), muted: pageColor('--dim'), line: pageColor('--score-line'),
                    chosen: pageColor('--score-chosen'), font: getComputedStyle(document.body).fontFamily };
  const xOf = (scoreTick) => tickToX(toFile(bars, scoreTick), S.view);
  drawn = { ...drawStaves(pane.ctx, { y: 0, h: pane.height, width: pane.width, bands }, xOf, staves, colours,
                          { chosen: new Set(S.chosen), from: xToTick(0, S.view), to: xToTick(pane.width, S.view), said }), said };
  drawGutter(gutter.ctx, { y: 0, h: gutter.height, width: gutter.width, bands }, staves, colours, xToTick(0, S.view), said);
  // the bar the staves are scrolled by, while they are higher than the pane
  const thumb = scoreThumb(scroll, content, pane.height);
  if (thumb) {
    pane.ctx.fillStyle = colours.paper;
    pane.ctx.fillRect(pane.width - BAR - 1, 0, BAR + 1, pane.height);
    pane.ctx.fillStyle = pageColor('--line-strong');
    pane.ctx.fillRect(pane.width - BAR - 1, thumb.y, BAR, thumb.h);
  }
}

export function drawScoreSoon() {
  if (soon) return;
  soon = true;
  requestAnimationFrame(() => {
    soon = false;
    drawScore();
  });
}

export const scoreFacts = {
  staves: () => list.map((staff) => ({ key: staff.key, name: staff.name, staves: staff.staves, clef: staff.clef, notes: staff.notes.length })),
  drawnBars: () => [drawn.first, drawn.last],
  scroll: () => scroll,
  built: () => built,
  said: () => drawn.said,
  names: () => Object.fromEntries(list.map((staff) => {
    const written = {};
    for (const ofStaff of kept.get(staff.key)?.score?.staves ?? []) {
      for (const pieces of ofStaff) for (const piece of pieces) for (const note of piece.ev?.notes ?? []) written[note.id] = `${note.step}${note.alter}`;
    }
    return [staff.key, written];
  })),
};
