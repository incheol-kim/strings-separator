// The page's pure part: node --test web-tests/
import assert from 'node:assert/strict';
import { test } from 'node:test';

import {
  barLines, boundsOf, boxFrom, boxOf, chooseMode, chosenAfter, clampTop, firstAtOrAfter, fitPitch, formatClock, menuPlace,
  differsMark, noteAt, noteBox, notesIn, onIncremental, picked, pitchSpan, paneHeights, scoreShown, pitchToY, shownSpan, tempoMap, tickToX, trackColor, wheelRows, xToTick, yToPitch,
  SCORE_QUARTER, SCORE_SPACE, STAFF_ROOM, scoreBands, scoreReads, scoreSays, scoreScroll, scoreThumb, scoreWheel,
} from '../web/geometry.js';
import { barsOf } from '../web/notation.js';

test('seconds across a tempo change, and back', () => {
  const tempo = tempoMap([[0, 500000], [960, 1000000]], 480); // 120, then 60 at beat 2
  assert.equal(tempo.seconds(0), 0);
  assert.equal(tempo.seconds(960), 1);
  assert.equal(tempo.seconds(1440), 2);
  assert.equal(tempo.ticks(2), 1440);
  assert.equal(tempo.ticks(0.5), 480);
  assert.equal(tempo.seconds(2400), 4); // beyond the last change
});

test('bar lines follow the time signatures', () => {
  const bars = barLines([[0, 4, 4], [3840, 3, 4]], 480, 6720);
  assert.deepEqual(bars.map((bar) => bar.tick), [0, 1920, 3840, 5280, 6720]);
  assert.deepEqual(bars.map((bar) => bar.number), [1, 2, 3, 4, 5]);
  assert.deepEqual(bars[2].beat, 480); // a beat of 3/4 is a quarter
  assert.deepEqual(barLines([[0, 6, 8]], 480, 2880).map((bar) => bar.tick), [0, 1440, 2880]);
});

test("the roll's bars and the score's begin where the server's do, for the signatures the server reads", () => {
  // what parse_midi gives for a file of 3/4, 0/4 (or 3/256, or 3/2**255) at beat 3 and 2/4 at beat 6
  const sigs = [[0, 3, 4], [2880, 2, 4]];
  assert.deepEqual(barLines(sigs, 480, 4080).map((bar) => bar.tick), [0, 1440, 2880, 3840, 4800]);
  assert.deepEqual(barsOf(sigs, [], 480, 4080).map((bar) => bar.tick), [0, 1440, 2880, 3840]);
});

test('a piece shorter than a bar has bar 1 and the line at the end of that bar', () => {
  assert.deepEqual(barLines([[0, 4, 4]], 480, 960).map((bar) => [bar.tick, bar.number]), [[0, 1], [1920, 2]]);
  assert.deepEqual(barLines([[0, 4, 4]], 480, 1).map((bar) => [bar.tick, bar.number]), [[0, 1], [1920, 2]]);
});

test('a tick is a place across, and a place is a tick', () => {
  const view = { scrollTick: 960, pxPerTick: 0.05 };
  assert.equal(tickToX(960, view), 0);
  assert.equal(tickToX(2960, view), 100);
  assert.equal(xToTick(100, view), 2960);
});

test('the first event at or after a tick', () => {
  const events = [[0, 1], [10, 2], [20, 3], [30, 4]];
  assert.equal(firstAtOrAfter(events, -5), 0);
  assert.equal(firstAtOrAfter(events, 10), 1);
  assert.equal(firstAtOrAfter(events, 11), 2);
  assert.equal(firstAtOrAfter(events, 99), 4);
  assert.equal(firstAtOrAfter([], 5), 0);
});

test('incremental saving adds _001 once', () => {
  assert.equal(onIncremental('song_emo.mid'), 'song_emo_001.mid');
  assert.equal(onIncremental('song_emo_003.mid'), 'song_emo_003.mid');
  assert.equal(onIncremental('song_12.MID'), 'song_12_001.MID');
  assert.equal(onIncremental('take'), 'take_001');
});

test('incremental switched on with no name leaves the name empty', () => {
  assert.equal(onIncremental(''), '');
  assert.equal(onIncremental('   '), '   ');
  assert.equal(onIncremental('a.mid'), 'a_001.mid');
});

test('a clock', () => {
  assert.equal(formatClock(0), '0:00.0');
  assert.equal(formatClock(75.34), '1:15.3');
  assert.equal(formatClock(599.96), '10:00.0');
});

test('the span of a track\'s pitches, never empty', () => {
  assert.deepEqual(pitchSpan([[0, 10, 60, 80], [0, 10, 72, 80]]), [60, 72]);
  assert.deepEqual(pitchSpan([[0, 10, 60, 80]]), [60, 60]);
});

test('every track has a colour, and neighbours differ', () => {
  assert.match(trackColor(1), /^#[0-9a-f]{6}$/);
  assert.notEqual(trackColor(1), trackColor(2));
  assert.equal(trackColor(1), trackColor(13)); // they come round
});

// How far two colours stand apart (the contrast ratio of WCAG, 1 to 21).
function contrast(a, b) {
  const light = (hex) => {
    const [r, g, bl] = [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16) / 255)
      .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
    return 0.2126 * r + 0.7152 * g + 0.0722 * bl;
  };
  const [high, low] = [light(a), light(b)].sort((x, y) => y - x);
  return (high + 0.05) / (low + 0.05);
}

test('a track has a colour for the dark ground and one for the light, each seen well on its ground', () => {
  const dark = Array.from({ length: 12 }, (_, i) => trackColor(i + 1));
  const light = Array.from({ length: 12 }, (_, i) => trackColor(i + 1, true));
  assert.equal(new Set(dark).size, 12);
  assert.equal(new Set(light).size, 12);
  assert.equal(trackColor(13), dark[0]); // they come round after twelve
  assert.equal(trackColor(13, true), light[0]);
  assert.equal(trackColor(1, false), dark[0]);
  for (const colour of dark) assert.ok(contrast(colour, '#14161a') >= 4.5, `${colour} on the dark ground`);
  // a thin curve on white needs a colour well darker than the ground (3 to 1 is what a drawn line is asked for)
  for (const colour of light) assert.ok(contrast(colour, '#fbfcfe') >= 3.2, `${colour} on the light ground: ${contrast(colour, '#fbfcfe').toFixed(2)}`);
  for (const colour of light) assert.ok(contrast('#ffffff', colour) >= 3.2, `white on ${colour}`); // the number on a track's badge
});

const roll = { top: 72, pxPerKey: 10 }, view = { pxPerTick: 0.1, scrollTick: 0 };

test('a pitch has a row of the roll, and a y falls on one pitch', () => {
  assert.equal(pitchToY(72, roll), 0);
  assert.equal(pitchToY(60, roll), 120);
  assert.deepEqual([0, 9.9, 10, 125].map((y) => yToPitch(y, roll)), [72, 72, 71, 60]);
  assert.deepEqual([4.9, 5].map((y) => yToPitch(y, { top: 72.5, pxPerKey: 10 })), [73, 72]);
});

test('the pitch axis fits the pitches in use, within the heights a key may have', () => {
  assert.deepEqual(fitPitch(48, 72, 290), { top: 74, pxPerKey: 10 });
  assert.deepEqual(fitPitch(60, 60, 400), { top: 72, pxPerKey: 16 });
  assert.deepEqual(fitPitch(21, 108, 200), { top: 89, pxPerKey: 4 });
  assert.deepEqual(fitPitch(120, 127, 290), { top: 127, pxPerKey: 16 });
  assert.deepEqual(fitPitch(0, 3, 290), { top: 17.125, pxPerKey: 16 });
  assert.deepEqual([clampTop(200, 10, 290), clampTop(10, 10, 290), clampTop(60, 2, 400)], [127, 28, 127]);
});

test('the note under the pointer is the one drawn last there', () => {
  const below = { id: 'a', tick: 0, dur: 480, pitch: 70 }, above = { id: 'b', tick: 240, dur: 480, pitch: 70 };
  assert.deepEqual(noteBox({ tick: 200, dur: 480, pitch: 70 }, { pxPerTick: 0.1, scrollTick: 100 }, roll), { x: 10, y: 20, w: 48, h: 10 });
  assert.equal(noteBox({ tick: 0, dur: 5, pitch: 70 }, view, roll).w, 2);
  assert.equal(noteAt([below, above], 30, 25, view, roll).id, 'b');
  assert.equal(noteAt([below, above], 10, 25, view, roll).id, 'a');
  assert.equal(noteAt([below, above], 10, 35, view, roll), null);
});

test('a box holds two notes, or is drawn from corner to corner, and names the notes that sound in it', () => {
  const a = { id: 'a', tick: 0, dur: 100, pitch: 60 }, b = { id: 'b', tick: 300, dur: 50, pitch: 67 };
  assert.deepEqual(boxOf(b, a), { tick0: 0, tick1: 350, low: 60, high: 67 });
  assert.deepEqual(boxFrom(50, 35, 10, 5, view, roll), { tick0: 100, tick1: 500, low: 69, high: 72 });
  const notes = [{ id: 'n1', tick: 0, dur: 100, pitch: 60 }, { id: 'n2', tick: 100, dur: 100, pitch: 64 },
                 { id: 'n3', tick: 60, dur: 0, pitch: 62 }, { id: 'n4', tick: 60, dur: 30, pitch: 65 }];
  assert.deepEqual(notesIn(notes, { tick0: 50, tick1: 100, low: 60, high: 64 }).map((n) => n.id), ['n1', 'n3']);
});

test('what a gesture chooses: a press and a box, with Shift and Ctrl', () => {
  const mode = (gesture, shift, ctrl) => chooseMode(gesture, { shift, ctrl });
  assert.deepEqual([mode('press', false, false), mode('press', true, false), mode('press', false, true), mode('press', true, true)], ['only', 'only', 'toggle', 'add']);
  assert.deepEqual([mode('box', false, false), mode('box', true, false), mode('box', false, true), mode('box', true, true)], ['only', 'add', 'toggle', 'add']);
  assert.deepEqual(chosenAfter(['a', 'b'], ['b', 'c'], 'only'), ['b', 'c']);
  assert.deepEqual(chosenAfter(['a', 'b'], ['b', 'c'], 'add'), ['a', 'b', 'c']);
  assert.deepEqual(chosenAfter(['a', 'b'], ['b', 'c'], 'toggle'), ['a', 'c']);
  assert.deepEqual(chosenAfter(['a'], ['c', 'b', 'c', 'a'], 'add'), ['a', 'c', 'b']);
  assert.deepEqual(chosenAfter(['a', 'b'], ['c', 'b', 'c'], 'toggle'), ['a', 'c']);
});

test('what a box chooses is found at once among tens of thousands of notes', () => {
  // (a box over a whole long piece, drawn with Shift or Ctrl over as many chosen: worked out at every
  // move of the pointer, so a search through the chosen for each note is far too slow)
  const ids = Array.from({ length: 40000 }, (_, i) => `1:${i}`);
  const had = ids.filter((_, i) => i % 2 === 0);
  const began = performance.now();
  const added = chosenAfter(had, ids, 'add');
  const toggled = chosenAfter(had, ids, 'toggle');
  const only = chosenAfter(had, ids, 'only');
  const took = performance.now() - began;
  assert.equal(added.length, 40000);
  assert.deepEqual(toggled, ids.filter((_, i) => i % 2 === 1));
  assert.equal(only.length, 40000);
  assert.ok(took < 200, `${took.toFixed(0)} ms`);
});

test('the menu stands beside what is chosen, inside the pane, never over it while there is room', () => {
  const menu = { w: 150, h: 120 }, pane = { w: 800, h: 300 };
  assert.deepEqual(boundsOf([{ x: -20, y: 10, w: 40, h: 10 }, { x: 100, y: 50, w: 30, h: 10 }, { x: 900, y: 0, w: 10, h: 10 }], 800, 300), { x: 0, y: 10, w: 130, h: 50 });
  assert.equal(boundsOf([{ x: 900, y: 0, w: 10, h: 10 }], 800, 300), null);
  assert.deepEqual(menuPlace({ x: 100, y: 50, w: 60, h: 40 }, menu, pane), { x: 168, y: 50 });   // to its right
  assert.deepEqual(menuPlace({ x: 700, y: 50, w: 60, h: 40 }, menu, pane), { x: 542, y: 50 });   // at the right edge: to its left
  assert.deepEqual(menuPlace({ x: 100, y: 250, w: 60, h: 40 }, menu, pane), { x: 168, y: 180 }); // at the bottom: moved up
  assert.deepEqual(menuPlace({ x: 0, y: 200, w: 800, h: 60 }, menu, pane), { x: 650, y: 72 });   // as wide as the pane: above
  assert.deepEqual(menuPlace({ x: 0, y: 20, w: 800, h: 60 }, menu, pane), { x: 650, y: 88 });    // and at the top: below
  assert.deepEqual(menuPlace({ x: 0, y: 0, w: 800, h: 300 }, menu, pane), { x: 642, y: 8 });     // all of the pane: its corner
});

// The places beside a box at { x: 100, y: 150, w: 60, h: 40 } for a menu of 150 by 120 in a pane of
// 800 by 300 (the left ones and the ones below do not fit):
//   right, top at its top           168..318 × 150..270
//   right, bottom at its top        168..318 ×  30..150
//   right, bottom at its bottom     168..318 ×  70..190
//   above, right edge at its right   10..160 ×  22..142
//   above, left edge at its left    100..250 ×  22..142
// and beside one at { x: 400, ... } the left ones too: 242..392 × 150..270, × 30..150, × 70..190.
test('the menu stands where it lies over the fewest notes that are not chosen, the earliest place of those', () => {
  const menu = { w: 150, h: 120 }, pane = { w: 800, h: 300 };
  const around = { x: 100, y: 150, w: 60, h: 40 }, further = { x: 400, y: 150, w: 60, h: 40 };
  const note = (x, y) => ({ x, y, w: 30, h: 10 });
  assert.deepEqual(menuPlace(around, menu, pane, []), { x: 168, y: 150 });   // nothing to cover: as without
  // a note under the first place, none under the second: the second
  assert.deepEqual(menuPlace(around, menu, pane, [note(200, 200)]), { x: 168, y: 30 });
  // one note under each place to the right, none to the left: the first to the left
  assert.deepEqual(menuPlace(further, menu, pane, [note(500, 100), note(500, 200)]), { x: 242, y: 150 });
  // the first place over three, every other over one: the earliest of those (right, bottom at the top)
  const counts = [note(200, 220), note(250, 250), note(290, 40), note(290, 160), note(120, 60)];
  assert.deepEqual(menuPlace(around, menu, pane, counts), { x: 168, y: 30 });
  // a note that only touches the first place's edge (its right edge, its top edge) does not count
  assert.deepEqual(menuPlace(around, menu, pane, [note(318, 200), { x: 200, y: 140, w: 10, h: 10 }]), { x: 168, y: 150 });
  // every place over a note: the fewest; none that fits: the pane's corner, as without
  assert.deepEqual(menuPlace(around, menu, pane, [{ x: 0, y: 0, w: 800, h: 300 }]), { x: 168, y: 150 });
  assert.deepEqual(menuPlace({ x: 0, y: 0, w: 800, h: 300 }, menu, pane, [note(10, 10)]), { x: 642, y: 8 });
  // a tall box: the first place (468..618 × 20..140) over a note, the second outside the pane, the
  // third (bottom at its bottom, 468..618 × 160..280) over none
  assert.deepEqual(menuPlace({ x: 400, y: 20, w: 60, h: 260 }, menu, pane, [note(500, 100)]), { x: 468, y: 160 });
});

test('three panes share the room: the rows, the roll, the score', () => {
  const content = { rows: 500, score: 612.5 };
  assert.deepEqual(paneHeights({ rows: null, score: null }, content, 800), { rows: 360, roll: 200, score: 240 });
  assert.deepEqual(paneHeights({ rows: null, score: null }, content, 400), { rows: 180, roll: 120, score: 100 });
  assert.deepEqual(paneHeights({ rows: null, score: null }, content, 250), { rows: 112.5, roll: 120, score: 17.5 });
  assert.deepEqual(paneHeights({ rows: 300, score: 0 }, content, 800), { rows: 300, roll: 500, score: 0 });       // folded
  assert.deepEqual(paneHeights({ rows: 300, score: 900 }, content, 800), { rows: 300, roll: 120, score: 380 });   // never past its content or the roll's least
  assert.deepEqual(paneHeights({ rows: 700, score: 0 }, content, 800), { rows: 680, roll: 120, score: 0 });
  assert.deepEqual(paneHeights({ rows: null, score: null }, { rows: 500, score: 0 }, 800), { rows: 360, roll: 440, score: 0 });   // no staff, no pane
  assert.deepEqual(paneHeights({ rows: 600, score: null }, { rows: 500, score: 612.5 }, 800), { rows: 600, roll: 120, score: 80 });   // the rows dragged down: the score gives way first
});

test('the staves of the score lie one under the other, a staff in 12.5 spaces of 7 pixels, a grand staff in twice that', () => {
  assert.equal(SCORE_SPACE, 7);
  assert.equal(STAFF_ROOM, 12.5);
  assert.deepEqual(scoreBands([2, 1, 1], 0), [{ y: 0, h: 175, staves: 2 }, { y: 175, h: 87.5, staves: 1 }, { y: 262.5, h: 87.5, staves: 1 }]);
  // moved up by the scroll
  assert.deepEqual(scoreBands([1, 2], 50), [{ y: -50, h: 87.5, staves: 1 }, { y: 37.5, h: 175, staves: 2 }]);
  assert.deepEqual(scoreBands([], 0), []);
});

test('the staves scroll within what they have beyond the pane, and not at all while they fit', () => {
  assert.equal(scoreScroll(999, 350, 200), 150);
  assert.equal(scoreScroll(-5, 350, 200), 0);
  assert.equal(scoreScroll(40, 150, 200), 0);
  assert.equal(scoreScroll(60, 350, 200), 60);
  assert.equal(scoreScroll(60, 350, 0), 60); // (folded: all of it lies beyond the pane)
});

test("the wheel moves the staves by the wheel's own measure, as far as they go, and not at all while they fit", () => {
  assert.equal(scoreWheel(0, 100, 0, 1000, 200), 100); // a mouse's notch: 100 pixels
  assert.equal(scoreWheel(100, -30, 0, 1000, 200), 70); // a touchpad's small step back
  assert.equal(scoreWheel(0, 3, 1, 1000, 200), 100); // three lines are a notch, as they are for the roll (wheelRows)
  assert.equal(scoreWheel(0, 1, 1, 1000, 200), 100 / 3);
  assert.equal(scoreWheel(0, 1, 2, 1000, 200), 200); // a page: the pane's height
  assert.equal(scoreWheel(700, 500, 0, 1000, 200), 800); // stops at the end
  assert.equal(scoreWheel(50, -500, 0, 1000, 200), 0); // and at the top
  assert.equal(scoreWheel(0, 100, 0, 150, 200), 0); // staves that fit do not move
  assert.equal(scoreWheel(0, 100, 0, 200, 200), 0);
});

test("the bar's thumb: as much of the bar as is seen of the staves, where they are scrolled to; none while they fit", () => {
  assert.equal(scoreThumb(0, 150, 200), null);
  assert.equal(scoreThumb(0, 200, 200), null);
  assert.equal(scoreThumb(0, 400, 0), null); // (folded: no bar)
  assert.deepEqual(scoreThumb(0, 800, 200), { y: 0, h: 50 }); // at the top
  assert.deepEqual(scoreThumb(300, 800, 200), { y: 75, h: 50 }); // in the middle
  assert.deepEqual(scoreThumb(600, 800, 200), { y: 150, h: 50 }); // at the bottom: its foot at the pane's
  assert.deepEqual(scoreThumb(9999, 800, 200), { y: 150, h: 50 }); // (a scroll beyond the end is the end)
});

test('the score reads while a quarter note is 16 pixels wide at least; narrower, it is not engraved', () => {
  assert.equal(SCORE_QUARTER, 16);
  assert.equal(scoreReads({ pxPerTick: 0.0625, scrollTick: 0 }, 256), true); // 16 pixels: reads
  assert.equal(scoreReads({ pxPerTick: 0.0625, scrollTick: 999 }, 255), false); // 15.9: does not
  assert.equal(scoreReads({ pxPerTick: 0.05, scrollTick: 0 }, 480), true);
  assert.equal(scoreReads({ pxPerTick: 0.002, scrollTick: 0 }, 384), false); // a long piece at the zoom it opens with
});

test('what the score pane says in place of its staves: a font that failed, then one still loading, then too narrow a view, else nothing', () => {
  assert.equal(scoreSays('failed', true), 'score.failed');
  assert.equal(scoreSays('failed', false), 'score.failed');
  assert.equal(scoreSays('loading', false), 'score.loading');
  assert.equal(scoreSays('loading', true), 'score.loading');
  assert.equal(scoreSays('ready', false), 'score.zoom');
  assert.equal(scoreSays('ready', true), null);
});

test('the score pane is there when there are staves, also folded to no height by its border; without staves it is not', () => {
  assert.equal(scoreShown({ rows: 500, score: 612.5 }), true);
  assert.equal(scoreShown({ rows: 500, score: 0 }), false);
  assert.equal(scoreShown({ rows: 500, score: 0.5 }), true);
});

test('the rows above the roll: as high as dragged, else as their rows need up to 45%; one row at least, the roll 120 pixels first', () => {
  const rows = (kept, content, room) => paneHeights({ rows: kept, score: null }, { rows: content, score: 0 }, room).rows;
  assert.equal(rows(null, 300, 800), 300);  // as high as the rows need
  assert.equal(rows(null, 600, 800), 360);  // at most 45% of the room
  assert.equal(rows(null, 41, 800), 62);    // (no file: only the button below the rows) one row
  assert.equal(rows(500, 300, 800), 500);   // dragged: as dragged, whatever the rows need
  assert.equal(rows(750, 300, 800), 680);   // the roll keeps 120 pixels
  assert.equal(rows(10, 300, 800), 62);     // the rows keep one row
  assert.equal(rows(300, 300, 150), 30);    // no room for both: the roll's 120 pixels first
  assert.equal(rows(null, 300, 100), 0);
});

test("the plain wheel over the roll moves it by the wheel's own measure: a mouse's notch three rows, a touchpad's small steps by their sum", () => {
  // a notch of a mouse, in pixels (100) or in lines (3): three rows, up when turned away from the hand
  assert.deepEqual(wheelRows(0, -100, 0), { rows: 3, carried: 0 });
  assert.deepEqual(wheelRows(0, 100, 0), { rows: -3, carried: 0 });
  assert.deepEqual(wheelRows(0, -3, 1), { rows: 3, carried: 0 });
  assert.deepEqual(wheelRows(0, 3, 1), { rows: -3, carried: 0 });
  // a page: the rows the roll shows
  assert.deepEqual(wheelRows(0, 1, 2, 24), { rows: -24, carried: 0 });
  // half a notch: one row, half a row carried, and the next half notch moves the other two
  assert.deepEqual(wheelRows(0, -50, 0), { rows: 1, carried: 0.5 });
  assert.deepEqual(wheelRows(0.5, -50, 0), { rows: 2, carried: 0 });
  // a touchpad: twenty-five steps of 4 pixels are one notch, three rows in all, not three each
  const steps = (count, deltaY) => {
    let carried = 0, rows = 0;
    for (let step = 0; step < count; step++) {
      const moved = wheelRows(carried, deltaY, 0);
      rows += moved.rows;
      carried = moved.carried;
    }
    return { rows, carried };
  };
  const touchpad = steps(25, -4);
  assert.equal(touchpad.rows, 3);
  assert.ok(Math.abs(touchpad.carried) < 1e-9);
  // and two hundred steps of 1.5 pixels, down: 300 pixels, nine rows
  assert.equal(steps(200, 1.5).rows, -9);
  // a hundred steps of 1 pixel up: a notch, three rows
  assert.equal(steps(100, -1).rows, 3);
  // a step too small for a row moves nothing and carries all of it
  assert.deepEqual(wheelRows(0, -10, 0), { rows: 0, carried: 0.3 });
});

test('the note a press picks is the topmost one under it, or none', () => {
  const view = { scrollTick: 0, pxPerTick: 1 }, roll = { top: 72, pxPerKey: 10 };
  const notes = [{ id: 'a', tick: 0, dur: 100, pitch: 60 }, { id: 'b', tick: 50, dur: 100, pitch: 60 }];
  assert.equal(picked(notes, 20, 125, view, roll), 'a');
  assert.equal(picked(notes, 70, 125, view, roll), 'b');
  assert.equal(picked(notes, 70, 5, view, roll), null);
  assert.equal(picked([], 70, 125, view, roll), null);
});

test('the pitches the roll is fitted to: result notes and the sources\' notes that are music; 48..84 when none', () => {
  const sources = [{ pitch: 40, music: true }, { pitch: 20, music: false }, { pitch: 90, music: true }];
  assert.deepEqual(shownSpan(sources, [{ pitch: 100 }]), [40, 100]);
  assert.deepEqual(shownSpan(sources, []), [40, 90]);
  assert.deepEqual(shownSpan([{ pitch: 20, music: false }], [{ pitch: 55 }]), [55, 55]);
  assert.deepEqual(shownSpan([{ pitch: 20, music: false }], []), [48, 84]);
  assert.deepEqual(shownSpan([], []), [48, 84]);
});

test('the mark of a note the two engines place differently: a triangle of 5 pixels at its corner, a bar 2 pixels wide on a note too small for it', () => {
  assert.deepEqual(differsMark(6, 6), { shape: 'triangle', size: 5 });
  assert.deepEqual(differsMark(40, 12), { shape: 'triangle', size: 5 });
  assert.deepEqual(differsMark(6, 100), { shape: 'triangle', size: 5 });
  // narrower than 6, or lower than 6: the bar at its right end
  for (const [width, height] of [[5, 12], [2, 12], [1, 20], [40, 5], [40, 2], [3, 3]]) {
    assert.deepEqual(differsMark(width, height), { shape: 'bar', size: 2 }, `${width} x ${height}`);
  }
});
