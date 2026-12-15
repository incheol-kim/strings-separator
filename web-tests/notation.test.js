// The score's arithmetic (web/notation.js): node --test web-tests/
import assert from 'node:assert/strict';
import { test } from 'node:test';

import {
  CLEFS, DIV, H, S, T, U, accidentalsOf, barVoices, barsOf, beamBreaks, beamStarts, clefBars, cutsOfGroups, fits, fitsDotted,
  grandStaffOf, groupSizes, hookAhead, keyAlter, notate, octaveLines, ottavaBars, spelled, splitDotted, splitHands, splitPlain,
  staffClefBars, staffOf, toFile, toScore, voiced,
} from '../web/notation.js';
import { barLines } from '../web/geometry.js';
import { randomPiece, seeded } from './pieces.js';

// [tick, dur, pitch] in file ticks -> the notes voiced takes
const notesOf = (list) => list.map(([tick, dur, pitch], i) => ({ id: `1:${i}`, tick, dur, pitch }));
// ... and what it makes of them, as [tick, end, pitches] in score ticks
const written = (bars, ...list) => voiced(notesOf(list), bars).map((e) => [e.tick, e.end, e.notes.map((n) => n.pitch)]);
// bars of 4/4 at 480 ticks to the quarter: four file ticks to a score tick
const quarterBars = (count = 1) => barsOf([[0, 4, 4]], [], 480, count * 1920);
// what notate writes, as [s, dur, value, a triplet?]
const shape = (pieces) => pieces.map((p) => [p.s, p.dur, (p.rest ? 'rest ' : '') + (p.measure ? 'bar' : p.type + '.'.repeat(p.dots)), Boolean(p.triplet)]);

test('the bars of a file: their kind, their place in the file and in the score', () => {
  const bars = barsOf([[0, 4, 4], [1920, 6, 8]], [], 480, 3360);
  assert.deepEqual(bars.map((b) => [b.start, b.n, Boolean(b.dotted), b.tick, b.beat, b.sig]),
    [[0, 4, false, 0, 480, [4, 4]], [480, 2, true, 1920, 720, [6, 8]]]);
  assert.equal(toScore(bars, 2640), 600);
  assert.equal(toFile(bars, 600), 2640);
  assert.equal(barsOf([[0, 7, 8]], [], 480, 1680)[0].group, '3+2+2');
  assert.deepEqual(barsOf([[0, 3, 2]], [], 480, 2880).map((b) => [b.n, b.half, b.beat]), [[6, true, 480]]);
  assert.equal(barsOf([[0, 4, 4]], [[0, -3, false]], 480, 1920)[0].key, -3);
});

test('notes are moved to the nearest place of the grid and written as one voice', () => {
  const bars = barsOf([[0, 4, 4]], [], 480, 1920);
  const at = (...notes) => voiced(notes.map(([tick, dur, pitch], i) => ({ id: `1:${i}`, tick, dur, pitch })), bars)
    .map((e) => [e.tick, e.end, e.notes.map((n) => n.pitch)]);
  assert.deepEqual(at([0, 470, 60], [485, 400, 62]), [[0, 120, [60]], [120, 240, [62]]]);        // legato, and the rest filled to the beat
  assert.deepEqual(at([0, 240, 60], [960, 480, 62]), [[0, 60, [60]], [240, 360, [62]]]);        // a real rest stays
  assert.deepEqual(at([5, 150, 60], [150, 150, 62], [330, 150, 64]), [[0, 40, [60]], [40, 80, [62]], [80, 120, [64]]]);   // a loose triplet
  assert.deepEqual(at([0, 110, 60], [120, 110, 62], [240, 110, 64], [360, 110, 65]).map((e) => e[0]), [0, 30, 60, 90]);
  assert.deepEqual(at([0, 70, 60], [80, 70, 62], [160, 70, 64], [240, 70, 65], [320, 70, 67], [400, 70, 69]).map((e) => [e[0], e[2].length]),
    [[0, 1], [30, 2], [60, 1], [90, 2]]);                                                        // a sextuplet: the nearest sixteenths
  assert.deepEqual(at([0, 0, 60]), [[0, 30, [60]]]);                                             // no length: one place
  assert.deepEqual(at([0, 480, 60], [3, 480, 64], [0, 480, 60]), [[0, 120, [60, 64]]]);          // one chord, the same pitch once
});

test('whatever the notes, the voice is on the grid, in order, and loses no note', () => {
  const random = seeded(20261215);
  for (let k = 0; k < 300; k++) {
    const { timeSigs, ppq, length, notes } = randomPiece(random);
    const said = `piece ${k}: ${JSON.stringify({ timeSigs, ppq, length })}`;
    const bars = barsOf(timeSigs, [], ppq, length);
    const end = bars.at(-1).start + bars.at(-1).n * DIV; // where voiced and notate end the piece
    // every bar a whole number of score ticks long, ending exactly where the next begins
    bars.forEach((bar, bi) => {
      assert.ok(Number.isInteger(bar.n * DIV), `${said}: bar ${bi + 1} is ${bar.n * DIV} long`);
      assert.equal(bar.start + bar.n * DIV, bi + 1 < bars.length ? bars[bi + 1].start : end, `${said}: bar ${bi + 1}`);
    });
    // ... and beginning where the roll's bar lines stand, up to the end of the file
    if (timeSigs[0]?.[0] === 0 && length > 0)
      assert.deepEqual(bars.map((b) => b.tick), barLines(timeSigs, ppq, length).map((b) => b.tick).filter((t) => t < length), said);
    const events = voiced(notes, bars);
    // on the grid of its beat: its 16ths (the sixths of a dotted beat, the halves of an eighth beat),
    // or the thirds of a whole quarter beat
    const onGrid = (x) => {
      const bar = bars.findLast((b) => b.start <= x), o = x - bar.start;
      if (bar.dotted) return o % U === 0;
      if (bar.group) return o % H === 0;
      if (o % S === 0) return true;
      const beat = Math.floor(o / DIV);
      return (beat + 1) * DIV <= bar.n * DIV && (o - beat * DIV) % T === 0;
    };
    events.forEach((e, i) => {
      assert.ok(onGrid(e.tick) && onGrid(e.end), `${said}: ${e.tick} to ${e.end} is off the grid`);
      assert.ok(e.tick >= 0 && e.tick < e.end && e.end <= end, `${said}: ${e.tick} to ${e.end}`);
      if (i > 0) assert.ok(events[i - 1].end <= e.tick, `${said}: ${events[i - 1].end} after ${e.tick}`);
      assert.ok(e.notes.every((n, j) => j === 0 || e.notes[j - 1].pitch < n.pitch), `${said}: the pitches of ${e.tick}`);
      assert.deepEqual(e.group, {});
    });
    // every note is in a chord, once, or went into a note of its pitch at its place: no chord lies
    // nearer to where it begins than its own (one may lie as near), so a chord nearest it holds its pitch
    const given = new Set(notes);
    assert.ok(events.every((e) => e.notes.every((n) => given.has(n))), `${said}: a note not given`);
    const ids = events.flatMap((e) => e.notes.map((n) => n.id));
    assert.equal(new Set(ids).size, ids.length, `${said}: a note twice`);
    const kept = new Set(ids);
    const missing = notes.filter((note) => !kept.has(note.id));
    assert.equal(ids.length + missing.length, notes.length, said);
    for (const note of missing) {
      const x = Math.min(Math.max(toScore(bars, note.tick), 0), end);
      const nearest = Math.min(...events.map((e) => Math.abs(e.tick - x)));
      const there = events.filter((e) => Math.abs(e.tick - x) <= nearest + 1e-9);
      assert.ok(there.some((e) => e.notes.some((n) => n.pitch === note.pitch)), `${said}: ${note.id} lost`);
    }
    // and notate writes every bar whole
    let pieces;
    assert.doesNotThrow(() => { pieces = notate(events, bars); }, said);
    pieces.forEach((list, bi) => {
      let at = 0;
      for (const p of list) {
        assert.equal(p.s, at, `${said}: bar ${bi + 1}`);
        at += p.dur;
      }
      assert.equal(at, bars[bi].n * DIV, `${said}: bar ${bi + 1}`);
    });
  }
});

// ---------- the bars ----------

test('a file without a time signature is in 4/4; before its first one too; and it has a bar at least', () => {
  const row = (bars) => bars.map((b) => [b.start, b.n, b.tick, b.sig]);
  assert.deepEqual(row(barsOf([], [], 480, 4000)), [[0, 4, 0, [4, 4]], [480, 4, 1920, [4, 4]], [960, 4, 3840, [4, 4]]]);
  assert.deepEqual(row(barsOf([[1920, 3, 4]], [], 480, 3360)), [[0, 4, 0, [4, 4]], [480, 3, 1920, [3, 4]]]);
  assert.deepEqual(row(barsOf([[0, 4, 4]], [], 480, 0)), [[0, 4, 0, [4, 4]]]); // no notes: one bar
  assert.deepEqual(row(barsOf([[0, 3, 4]], [], 480, 1500)), [[0, 3, 0, [3, 4]], [360, 3, 1440, [3, 4]]]); // the last bar whole
  assert.equal(barsOf([[0, 4, 4], [1920, 3, 4]], [], 480, 1920).length, 1); // a time signature after the end begins no bar
});

test('the bars begin where the roll\'s bar lines stand: a time signature at or after the end cuts the last bar too', () => {
  const row = (bars) => bars.map((b) => [b.start, b.n, b.tick]);
  assert.deepEqual(row(barsOf([[0, 4, 4], [2000, 3, 4]], [], 480, 1930)), [[0, 4, 0], [480, 0.25, 1920]]);
  assert.deepEqual(row(barsOf([[0, 4, 4], [2500, 4, 4]], [], 480, 2500)), [[0, 4, 0], [480, 1.25, 1920]]);
  for (const [timeSigs, ppq, length] of [
    [[[0, 4, 4], [2000, 3, 4]], 480, 1930], [[[0, 4, 4], [2500, 4, 4]], 480, 2500], [[[0, 4, 4], [5000, 3, 4]], 480, 3000],
    [[[0, 3, 4]], 480, 1500], [[[0, 6, 8], [1000, 2, 4]], 480, 1960], [[[0, 7, 8], [1000, 4, 4], [2000, 15, 8]], 480, 9000],
    [[[0, 5, 8], [500, 12, 8], [1300, 15, 16]], 96, 3000],
  ]) assert.deepEqual(barsOf(timeSigs, [], ppq, length).map((b) => b.tick), barLines(timeSigs, ppq, length).map((b) => b.tick).filter((t) => t < length));
});

test('a bar cut short is a whole number of score ticks long, whatever its kind', () => {
  // 15/8 cut after 3000 ticks: 500 score ticks would be n 25/6, which a double cannot hold
  const bars = barsOf([[0, 15, 8], [3000, 4, 4]], [], 480, 4920);
  assert.deepEqual(bars.map((b) => [b.start, b.n, b.tick, b.beat]), [[0, 4, 0, 750], [480, 4, 3000, 480]]);
  assert.ok(Number.isInteger(bars[0].n * DIV) && bars[0].start + bars[0].n * DIV === bars[1].start);
  assert.doesNotThrow(() => notate(voiced(notesOf([[0, 3000, 60]]), bars), bars));
  assert.deepEqual(notate([], bars)[0], [{ s: 0, dur: 480, rest: true, measure: true }]);
  // ... and as the last bar
  const last = barsOf([[0, 15, 8], [3000, 4, 4]], [], 480, 2000);
  const events = voiced(notesOf([[0, 5000, 60], [2990, 10, 62]]), last);
  assert.deepEqual(events.map((e) => [e.tick, e.end]), [[0, 460], [460, 480]]);
  assert.ok(events.every((e) => e.tick % U === 0 && e.end % U === 0 && e.end - e.tick >= U));
  assert.doesNotThrow(() => notate(events, last));
  // a bar of every kind, cut at every tick
  for (const [n, d] of [[6, 8], [9, 8], [12, 8], [15, 8], [18, 8], [15, 16], [5, 8], [7, 8], [3, 4], [4, 4], [3, 2]]) {
    for (let cut = 1; cut < (480 * 4 * n) / d; cut++) {
      const [bar, next] = barsOf([[0, n, d], [cut, 4, 4]], [], 480, cut + 1920);
      if (!Number.isInteger(bar.n * DIV) || bar.start + bar.n * DIV !== next.start) assert.fail(`${n}/${d} cut at ${cut}: ${bar.n * DIV}`);
    }
  }
});

test('a time signature inside a bar cuts the bar before it short, and the short bar is written', () => {
  const bars = barsOf([[0, 4, 4], [1080, 3, 4]], [], 480, 2520);
  assert.deepEqual(bars.map((b) => [b.start, b.n, b.tick, b.beat, b.sig]), [[0, 2.25, 0, 480, [4, 4]], [270, 3, 1080, 480, [3, 4]]]);
  const events = voiced(notesOf([[0, 1560, 60]]), bars);
  assert.deepEqual(events.map((e) => [e.tick, e.end]), [[0, 390]]);
  const [cut, next] = notate(events, bars);
  assert.deepEqual(shape(cut), [[0, 240, 'half', false], [240, 30, '16th', false]]);
  assert.deepEqual(shape(next), [[0, 120, 'quarter', false], [120, 120, 'rest quarter', false], [240, 120, 'rest quarter', false]]);
  assert.ok(cut[0].tieStart && cut[1].tieStop && cut[1].tieStart && next[0].tieStop && !next[0].tieStart);
  // a bar of dotted beats cut: to the nearest half of its beat, its beat stretched to the ticks it has
  const dotted = barsOf([[0, 6, 8], [1000, 2, 4]], [], 480, 1960);
  assert.deepEqual(dotted.map((b) => [b.start, b.n, Boolean(b.dotted), b.tick, b.beat]), [[0, 1.5, true, 0, (1000 * DIV) / 180], [180, 2, false, 1000, 480]]);
  assert.deepEqual([toScore(dotted, 1000), toFile(dotted, 180)], [180, 1000]);
  assert.ok(Math.abs(toScore(dotted, 500) - 90) < 1e-9 && Math.abs(toFile(dotted, 90) - 500) < 1e-9);
  assert.deepEqual(shape(notate(voiced(notesOf([[0, 1000, 60]]), dotted), dotted)[0]), [[0, 120, 'quarter.', false], [120, 60, 'eighth.', false]]);
  // cut after a few ticks: a 16th of a quarter beat long at least, half a dotted beat
  assert.deepEqual(barsOf([[0, 4, 4], [5, 4, 4]], [], 480, 1925).map((b) => [b.start, b.n, b.tick, b.beat]), [[0, 0.25, 0, 20], [30, 4, 5, 480]]);
  assert.deepEqual(barsOf([[0, 6, 8], [5, 4, 4]], [], 480, 1925).map((b) => [b.start, b.n, b.tick, b.beat]), [[0, 0.5, 0, 10], [60, 4, 5, 480]]);
});

test('the kinds of bars: over 4, over 2, over 8 in dotted beats or in groups, over 16 and 32 as over 8, over 1', () => {
  const kind = (n, d) => {
    const [bar] = barsOf([[0, n, d]], [], 480, 1);
    return [bar.n, bar.dotted ?? false, bar.half ?? false, bar.group ?? null, bar.beat];
  };
  assert.deepEqual(kind(3, 4), [3, false, false, null, 480]);
  assert.deepEqual(kind(2, 2), [4, false, true, null, 480]);
  assert.deepEqual(kind(9, 8), [3, true, false, null, 720]);
  assert.deepEqual(kind(12, 8), [4, true, false, null, 720]);
  assert.deepEqual(kind(5, 8), [5, false, false, '3+2', 240]);
  assert.deepEqual([8, 4, 2, 1].map((n) => kind(n, 8)[3]), ['3+3+2', '2+2', '2', '1']);
  assert.deepEqual(kind(3, 16), [1, true, false, null, 360]); // the file's 16ths, written as eighths
  assert.deepEqual(kind(7, 16), [7, false, false, '3+2+2', 120]);
  assert.deepEqual(kind(5, 32), [5, false, false, '3+2', 60]);
  assert.deepEqual(kind(2, 1), [8, false, false, null, 480]);
  assert.deepEqual(barsOf([[0, 2, 1]], [], 480, 1)[0].sig, [2, 1]); // the time signature is the file's
  for (const n of [1, 2, 4, 5, 7, 8, 10, 11, 13]) assert.equal(groupSizes(kind(n, 8)[3]).reduce((a, b) => a + b), n);
});

test('the key of a bar is the one in force where it begins', () => {
  assert.deepEqual(barsOf([[0, 4, 4]], [[0, 2, false], [2000, -1, true]], 480, 5760).map((b) => b.key), [2, 2, -1]);
  assert.deepEqual(barsOf([[0, 4, 4]], [], 480, 3840).map((b) => b.key), [0, 0]);
});

test('score ticks and file ticks, both ways, across bars of every kind', () => {
  const bars = barsOf([[0, 4, 4], [1920, 6, 8], [3360, 7, 8], [5040, 3, 2]], [], 480, 7920);
  assert.deepEqual(bars.map((b) => [b.start, b.tick]), [[0, 0], [480, 1920], [720, 3360], [1560, 5040]]);
  assert.equal(toScore(bars, 3600), 840); // the second eighth of the 7/8
  assert.equal(toScore(bars, 5520), 1680);
  assert.equal(toScore(bars, -480), -120); // before the first bar, at its rate
  assert.equal(toScore(bars, 8400), 2400); // after the last
  for (let tick = -100; tick < 8500; tick += 37) assert.ok(Math.abs(toFile(bars, toScore(bars, tick)) - tick) < 1e-9, `${tick}`);
});

// ---------- the voice ----------

test('a note begins at the nearest place of its beat: 16ths, or thirds where they lie nearer the beat\'s starts', () => {
  const bars = quarterBars(2);
  const starts = (...list) => written(bars, ...list).map((e) => e[0]);
  // the first beat in thirds, the second in 16ths, in one bar
  assert.deepEqual(written(bars, [0, 160, 60], [160, 160, 62], [320, 160, 64], [480, 120, 65], [600, 120, 67]).map((e) => [e[0], e[1]]),
    [[0, 40], [40, 80], [80, 120], [120, 150], [150, 180]]);
  assert.deepEqual(starts([140, 100, 60]), [30]); // as near a 16th as a third: the 16th
  assert.deepEqual(starts([420, 60, 60]), [90]); // halfway between two places: the earlier
  assert.deepEqual(starts([440, 60, 60], [1900, 100, 62]), [120, 480]); // nearer the end of the beat: the next beat's first place, and the next bar's
});

test('a bar over two: thirds as over four, and the dotted whole', () => {
  const bars = barsOf([[0, 2, 2]], [], 480, 1920);
  const events = voiced(notesOf([[0, 160, 60], [160, 160, 62], [320, 160, 64]]), bars);
  assert.deepEqual(events.map((e) => [e.tick, e.end]), [[0, 40], [40, 80], [80, 120]]);
  const [bar] = notate(events, bars);
  assert.deepEqual(shape(bar), [[0, 40, 'eighth', true], [40, 40, 'eighth', true], [80, 40, 'eighth', true], [120, 120, 'rest quarter', false], [240, 240, 'rest half', false]]);
  assert.deepEqual(bar.filter((p) => p.triplet).map((p) => [p.mod, p.tuplet]), [[[3, 2], 'start'], [[3, 2], undefined], [[3, 2], 'stop']]);
  const three = barsOf([[0, 3, 2]], [], 480, 2880);
  assert.deepEqual(shape(notate(voiced(notesOf([[0, 2880, 60]]), three), three)[0]), [[0, 720, 'whole.', false]]);
});

test('a bar of dotted beats: its sixths, never thirds', () => {
  const bars = barsOf([[0, 6, 8]], [], 480, 1440);
  const events = voiced(notesOf([[0, 240, 60], [240, 240, 62], [480, 240, 64], [720, 720, 65]]), bars);
  assert.deepEqual(events.map((e) => [e.tick, e.end]), [[0, 40], [40, 80], [80, 120], [120, 240]]);
  assert.deepEqual(shape(notate(events, bars)[0]), [[0, 40, 'eighth', false], [40, 40, 'eighth', false], [80, 40, 'eighth', false], [120, 120, 'quarter.', false]]);
  assert.deepEqual(written(bars, [130, 100, 60]), [[20, 40, [60]]]); // a 16th after the beat
});

test('a bar of eighth beats: its 16ths, never 32nds or thirds, and its groups', () => {
  const bars = barsOf([[0, 7, 8]], [], 480, 1680);
  // a 32nd (from 120 to 150) is written a 16th long, and the note after it begins at the nearer 16th
  const events = voiced(notesOf([[0, 120, 60], [120, 120, 62], [240, 60, 64], [340, 1340, 65]]), bars);
  assert.deepEqual(events.map((e) => [e.tick, e.end]), [[0, 60], [60, 120], [120, 180], [180, 840]]);
  // the last note: a 16th to the second eighth, an eighth to the end of the group of three, the two groups of two
  assert.deepEqual(shape(notate(events, bars)[0]).map((p) => p.slice(0, 3)),
    [[0, 60, '16th'], [60, 60, '16th'], [120, 60, '16th'], [180, 60, '16th'], [240, 120, 'eighth'], [360, 480, 'half']]);
  assert.deepEqual(written(bars, [0, 60, 60], [70, 60, 62], [190, 60, 64]).map((e) => e[0]), [0, 60, 120]); // 32nds: the nearer 16th
  assert.deepEqual(written(bars, [0, 80, 60], [80, 80, 62], [160, 80, 64]).map((e) => [e[0], e[2]]), [[0, [60]], [60, [62, 64]]]); // thirds too
  // a place is a 16th: the length of a note of no length, the least rest filled
  assert.deepEqual(written(bars, [0, 0, 60], [960, 240, 62]), [[0, 60, [60]], [480, 600, [62]]]);
  assert.deepEqual(written(bars, [0, 120, 60], [240, 120, 62]), [[0, 120, [60]], [120, 240, [62]]]);
  // ... and a bar of eighths cut short is as long as the nearest 16th
  assert.deepEqual(barsOf([[0, 7, 8], [1000, 4, 4]], [], 480, 2920).map((b) => [b.start, b.n, b.group ?? null, b.tick, b.beat]),
    [[0, 4, '3+2+2', 0, 250], [480, 4, null, 1000, 480]]);
});

test('a bar over four: a note over the bar line is tied', () => {
  const bars = quarterBars(2);
  const events = voiced(notesOf([[1440, 960, 60]]), bars);
  assert.deepEqual(events.map((e) => [e.tick, e.end]), [[360, 600]]);
  const [first, second] = notate(events, bars);
  assert.deepEqual(shape(first), [[0, 240, 'rest half', false], [240, 120, 'rest quarter', false], [360, 120, 'quarter', false]]);
  assert.deepEqual(shape(second), [[0, 120, 'quarter', false], [120, 120, 'rest quarter', false], [240, 240, 'rest half', false]]);
  assert.ok(first[2].tieStart && second[0].tieStop);
});

test('the notes at one place are one chord: the lowest first, a pitch once, the note begun first kept', () => {
  const bars = quarterBars();
  const given = [
    { id: 'a', tick: 4, dur: 400, pitch: 60 }, { id: 'b', tick: 0, dur: 400, pitch: 60 }, { id: 'c', tick: 0, dur: 400, pitch: 64 },
    { id: 'd', tick: 0, dur: 400, pitch: 60 }, { id: 'e', tick: 2, dur: 400, pitch: 55 },
  ];
  const events = voiced(given, bars);
  assert.deepEqual(events.map((e) => [e.tick, e.notes.map((n) => n.id)]), [[0, ['e', 'b', 'c']]]);
  assert.equal(events[0].notes[1], given[1]); // the notes as they were given
  const many = Array.from({ length: 300 }, (_, i) => ({ id: `m${i}`, tick: 960, dur: 480, pitch: 30 + (i % 50) }));
  const [chord, ...more] = voiced(many, bars);
  assert.deepEqual([chord.tick, chord.end, more.length], [240, 360, 0]);
  assert.deepEqual(chord.notes.map((n) => n.id), Array.from({ length: 50 }, (_, i) => `m${i}`));
});

test('a chord ends where its longest note ends, a place after its start at least, and not after the next chord begins', () => {
  const bars = quarterBars();
  assert.deepEqual(written(bars, [0, 240, 60], [0, 480, 64]), [[0, 120, [60, 64]]]);
  // the longest note may be one that went into a note of its pitch: the chord lasts as long all the same
  assert.deepEqual(voiced(notesOf([[0, 240, 60], [0, 480, 60]]), bars).map((e) => [e.tick, e.end, e.notes.map((n) => n.id)]), [[0, 120, ['1:0']]]);
  assert.deepEqual(written(bars, [0, 160, 60], [160, 0, 62], [320, 160, 64]), [[0, 40, [60]], [40, 80, [62]], [80, 120, [64]]]); // no length among thirds: a third
  assert.deepEqual(written(barsOf([[0, 6, 8]], [], 480, 1440), [0, 0, 60]), [[0, 20, [60]]]); // ... in a bar of dotted beats: a sixth
  // a long note under moving ones is written as long as the step to the next chord
  assert.deepEqual(written(bars, [0, 1920, 48], [480, 480, 60], [960, 480, 62]), [[0, 120, [48]], [120, 240, [60]], [240, 360, [62]]]);
});

test('a short rest after a chord is written as part of it', () => {
  const bars = quarterBars(2);
  assert.deepEqual(written(bars, [0, 360, 60], [480, 480, 62]), [[0, 120, [60]], [120, 240, [62]]]); // a place long
  assert.deepEqual(written(bars, [0, 1600, 60], [1920, 480, 62]), [[0, 480, [60]], [480, 600, [62]]]); // a quarter of the note
  assert.deepEqual(written(bars, [0, 480, 60], [1440, 480, 62]), [[0, 120, [60]], [360, 480, [62]]]); // longer: a rest
  assert.deepEqual(written(bars, [0, 400, 60]), [[0, 120, [60]]]); // after the last chord: to the end of its beat
  assert.deepEqual(written(bars, [0, 960, 60]), [[0, 240, [60]]]); // ... unless it ends on a beat
  assert.deepEqual(written(bars, [0, 160, 60], [320, 160, 62]), [[0, 80, [60]], [80, 120, [62]]]); // among thirds a place is a third
});

test('nothing is written outside the bars', () => {
  const bars = quarterBars();
  assert.deepEqual(written(bars, [1440, 2000, 60]), [[360, 480, [60]]]); // an end after the last bar is cut there
  assert.deepEqual(written(bars, [2500, 100, 60]), [[450, 480, [60]]]); // begun after it: at its last place
  assert.deepEqual(written(bars, [1900, 100, 60]), [[450, 480, [60]]]); // ... and nearer its end than its last place: there too
  assert.deepEqual(written(bars, [-100, 300, 60]), [[0, 60, [60]]]); // begun before the first bar: at its beginning
  assert.deepEqual(voiced([], bars), []);
});

// ---------- the note values (from Played MIDI to MusicXML, test/score.test.js) ----------

// The places and lengths below are written in twelfths of a beat (a 16th is 3, a triplet eighth 4, a
// quarter 12), which is easy to read.
const u = DIV / 12;
const twelfths = (ticks) => ticks / u;

// there: 'note values: what may stand where in a bar'
test('note values: what may stand where in a bar', () => {
  const fit = (s, d, rest, n) => fits(s * u, d * u, rest, n);
  const split = (s, e, rest, n) => splitPlain(s * u, e * u, rest, n).map((x) => x.map(twelfths));
  assert.ok(fit(0, 48, false, 4) && fit(0, 36, false, 4) && fit(24, 24, false, 4));
  assert.ok(fit(12, 24, false, 4)); // the syncopated half
  assert.ok(!fit(12, 18, false, 4)); // a dotted quarter over the middle of the bar
  assert.ok(fit(6, 12, false, 4) && !fit(18, 12, false, 4)); // an off-beat quarter, but not over the middle
  assert.ok(!fit(12, 24, true, 4) && fit(24, 24, true, 4)); // rests show the beats
  assert.ok(fit(0, 36, false, 5) && !fit(0, 48, false, 5) && fit(36, 24, false, 5)); // 5/4 is 3 + 2
  assert.ok(fit(0, 48, false, 6) && !fit(0, 36, false, 6) && fit(24, 48, false, 6)); // 6/4 is 2 + 2 + 2
  assert.deepEqual(split(0, 30, false, 4), [[0, 24], [24, 6]]);
  assert.deepEqual(split(6, 18, false, 4), [[6, 12]]); // the plain syncopation
  assert.deepEqual(split(6, 36, false, 4), [[6, 6], [12, 24]]); // a longer note comes to the beat first
  assert.deepEqual(split(6, 48, false, 4), [[6, 6], [12, 36]]);
  assert.deepEqual(split(3, 12, false, 4), [[3, 9]]);
  assert.deepEqual(split(0, 60, false, 5), [[0, 36], [36, 24]]);
  assert.deepEqual(split(0, 48, false, 5), [[0, 48]]); // four beats and the fifth
  assert.deepEqual(split(0, 48, true, 5), [[0, 36], [36, 12]]);
  assert.deepEqual(split(12, 48, true, 4), [[12, 12], [24, 24]]);
});

// there: 'a hand is written bar by bar: rests, ties over the bar line, a whole-bar rest, a triplet';
// here the events are those of notes at exact file ticks (480 to the quarter: 40 file ticks to a twelfth)
test('a voice is written bar by bar: rests, ties over the bar line, a whole-bar rest, a triplet', () => {
  const bars = quarterBars(3);
  const file = (s, e) => [s * 40, (e - s) * 40, 60];
  const events = voiced(notesOf([file(18, 60), file(60, 64), file(64, 68), file(68, 72)]), bars);
  assert.deepEqual(events.map((e) => [twelfths(e.tick), twelfths(e.end)]), [[18, 60], [60, 64], [64, 68], [68, 72]]);
  const p = notate(events, bars);
  assert.deepEqual(p[0].map((x) => [twelfths(x.s), twelfths(x.dur), x.rest]), [[0, 12, true], [12, 6, true], [18, 6, false], [24, 24, false]]);
  assert.ok(p[0][2].first && p[0][2].tieStart && p[0][3].tieStop && p[0][3].tieStart && p[1][0].tieStop && !p[1][0].tieStart);
  assert.deepEqual(p[1].map((x) => [twelfths(x.s), twelfths(x.dur), !!x.triplet, x.tuplet]), [[0, 12, false, undefined], [12, 4, true, 'start'], [16, 4, true, undefined], [20, 4, true, 'stop'], [24, 24, false, undefined]]);
  assert.deepEqual(p[1].filter((x) => x.triplet).map((x) => [x.type, x.mod]), [['eighth', [3, 2]], ['eighth', [3, 2]], ['eighth', [3, 2]]]);
  assert.deepEqual(p[2], [{ s: 0, dur: 4 * DIV, rest: true, measure: true }]);
});

// there: 'note values in a dotted bar: the beat stays visible, and its three eighths'
test('note values in a dotted bar: the beat stays visible, and its three eighths', () => {
  const split = (s, e, rest, n) => splitDotted(s, e, rest, n);
  assert.deepEqual(split(0, 120, false, 2), [[0, 120]]); // a dotted quarter
  assert.deepEqual(split(0, 120, true, 2), [[0, 120]]); // ... and its rest
  assert.deepEqual(split(0, 80, false, 2), [[0, 80]]); // a quarter, and then an eighth
  assert.deepEqual(split(40, 120, false, 2), [[40, 80]]); // an eighth, and then a quarter
  assert.deepEqual(split(40, 120, true, 2), [[40, 40], [80, 40]]); // ... but two eighth rests
  assert.deepEqual(split(0, 80, true, 2), [[0, 80]]); // a quarter rest stands at the beat only
  assert.deepEqual(split(40, 160, false, 2), [[40, 80], [120, 40]]); // over the beat: tied there
  assert.deepEqual(split(0, 240, false, 2), [[0, 240]]); // the bar of 6/8: a dotted half
  assert.deepEqual(split(0, 480, false, 4), [[0, 480]]); // the bar of 12/8: a dotted whole
  assert.deepEqual(split(240, 480, false, 4), [[240, 240]]); // its second half
  assert.deepEqual(split(120, 360, false, 4), [[120, 120], [240, 120]]); // across its middle: tied
  assert.deepEqual(split(0, 360, false, 3), [[0, 240], [240, 120]]); // the bar of 9/8
  assert.deepEqual(split(120, 360, false, 3), [[120, 240]]);
  assert.deepEqual(split(0, 240, true, 4), [[0, 240]]); // half a bar of 12/8 rests
  assert.deepEqual(split(0, 240, true, 3), [[0, 120], [120, 120]]); // rests of a bar of 9/8: beat by beat
  assert.deepEqual(split(0, 60, false, 2), [[0, 60]]); // a dotted eighth, a 16th, an eighth
  assert.deepEqual(split(60, 120, false, 2), [[60, 60]]); // two notes to the beat: two dotted eighths
  assert.deepEqual(split(0, 60, true, 2), [[0, 40], [40, 20]]); // (no dotted rest)
  assert.deepEqual(split(20, 120, true, 2), [[20, 20], [40, 40], [80, 40]]);
  assert.deepEqual(split(20, 60, false, 2), [[20, 40]]); // a 16th, an eighth, a 16th
  assert.deepEqual(split(20, 60, true, 2), [[20, 20], [40, 20]]);
  assert.deepEqual(split(100, 140, false, 2), [[100, 20], [120, 20]]); // over the beat by a 16th
  assert.ok(!fitsDotted(200, 80, false, 2)); // nothing runs past the bar's end
  assert.ok(!fitsDotted(120, 240, false, 4) && fitsDotted(120, 240, false, 3));
  assert.ok(!fitsDotted(0, 480, true, 4)); // (a bar's rest is the bar's rest, not a value)
});

// there: 'note values in a bar tapped in eighths: a level shorter, and the bar divides where its groups meet'
test('note values in a bar of eighth beats: a level shorter, and the bar divides where its groups meet', () => {
  assert.deepEqual(cutsOfGroups([2, 2, 3]), [240, 480]);
  assert.deepEqual(cutsOfGroups([1, 1, 1, 5, 3]), [360, 960]); // (no division between two groups of one)
  assert.deepEqual([cutsOfGroups([1, 1, 1, 1, 1, 1, 1]), cutsOfGroups([7])], [[], []]);
  const split = (s, e, rest, g) => splitPlain(s, e, rest, groupSizes(g).reduce((a, b) => a + b), { cuts: cutsOfGroups(groupSizes(g)) });
  assert.deepEqual(split(0, 840, false, '2+2+3'), [[0, 480], [480, 360]]); // the note that fills the bar: a half tied to a dotted quarter
  assert.deepEqual(split(0, 840, false, '3+2+2'), [[0, 360], [360, 480]]); // ... a dotted quarter tied to a half
  assert.deepEqual(split(0, 240, false, '2+2+3'), [[0, 240]]); // a quarter fills a group of two
  assert.deepEqual(split(480, 840, false, '2+2+3'), [[480, 360]]); // a dotted quarter the group of three
  assert.deepEqual(split(120, 360, false, '2+2+3'), [[120, 120], [240, 120]]); // across a boundary: tied there
  assert.deepEqual(split(360, 720, false, '2+2+3'), [[360, 120], [480, 240]]);
  assert.deepEqual(split(0, 180, false, '2+2+3'), [[0, 180]]); // a dotted eighth inside a group
  assert.deepEqual(split(120, 300, false, '2+2+3'), [[120, 120], [240, 60]]); // ... not across a boundary
  assert.deepEqual(split(60, 180, false, '2+2+3'), [[60, 120]]); // a 16th, an eighth, a 16th
  assert.deepEqual(split(480, 840, true, '2+2+3'), [[480, 360]]); // the rest of a group of three
  assert.deepEqual(split(0, 480, true, '2+2+3'), [[0, 240], [240, 240]]); // rests go group by group
  assert.deepEqual(split(600, 840, true, '2+2+3'), [[600, 120], [720, 120]]);
  assert.deepEqual(split(0, 960, false, '3+3+2'), [[0, 960]]); // a whole note is the bar of 8/8
  assert.deepEqual(split(0, 720, false, '3+3+2'), [[0, 720]]); // a dotted half its two groups of three
  assert.deepEqual(split(0, 720, false, '3+2+3'), [[0, 360], [360, 240], [600, 120]]);
  // one group, or groups of one: nothing divides the bar
  assert.deepEqual(split(120, 360, false, '7x1'), [[120, 240]]);
  assert.deepEqual(split(120, 360, false, '1x7'), [[120, 240]]);
  assert.deepEqual(split(0, 840, false, '7x1'), [[0, 480], [480, 360]]);
  assert.deepEqual(split(0, 600, false, '1x3+5+3'), [[0, 360], [360, 240]]); // 1+1+1 | 5 | 3: tied where the five begin
  // (a bar of quarter beats is as it was: its fifth argument says nothing)
  assert.deepEqual(splitPlain(120, 360, false, 7), [[120, 240]]);
  assert.ok(!fits(0, 960, false, 8) && !fits(0, 720, false, 8));
});

// ---------- the score of a staff: names, accidentals, beams, clefs and octave lines, two hands ----------
// (where a test says "there", its values are those of Played MIDI to MusicXML's test/score.test.js or
// test/engrave.test.js, as they are; the notes are made at exact file ticks)

// [tick, dur, pitch] in file ticks at 480 to the quarter -> the notes the page gives, frozen (nothing
// may change them), each with where it sounds: a quarter a second
const timed = (list) => notesOf(list).map((note) => Object.freeze({ ...note, seconds: note.tick / 480 }));
// ... written as one staff in a clef, named as the page names them
const staffIn = (bars, clef, ...list) => {
  const notes = timed(list);
  return staffOf(notes, bars, spelled(notes, bars), clef);
};
// a note's name as the tests there write it: its letter, its sign, its octave
const nameText = ({ step, alter, octave }) => step + alter + octave;
// the chords a staff writes, bar after bar: for each piece that is no rest, its notes as [id, pitch, name]
const chordsIn = (staff) => staff.flat().filter((p) => !p.rest).map((p) => p.ev.notes.map((n) => [n.id, n.pitch, nameText(n)]));

// there: 'black keys are named by the notes around them'
test('the names of the notes: a black key by the notes around it; in a key, a note of its scale as the key names it', () => {
  const at = (pitches, tick = 0) => pitches.map((pitch, i) => Object.freeze({ id: `${tick}:${i}`, tick, pitch, seconds: tick / 480 }));
  const named = (notes, bars = quarterBars()) => {
    const names = spelled(notes, bars);
    return notes.map((n) => nameText(names.get(n.id)));
  };
  assert.deepEqual(named(at([57, 61, 64, 66, 69])), ['A03', 'C14', 'E04', 'F14', 'A04']); // A major with a sixth
  assert.deepEqual(named(at([37, 44, 56, 65])), ['D-12', 'A-12', 'A-13', 'F04']); // D flat major
  // the key is that of the bar the note begins in: none in the first bar, three flats in the second; the
  // same notes four seconds apart, so that they do not name each other
  const bars = barsOf([[0, 4, 4]], [[1920, -3, false]], 480, 3840);
  const tune = [59, 63, 66, 71];
  assert.deepEqual(named([...at(tune, 0), ...at(tune, 1920)], bars), ['B03', 'D14', 'F14', 'B04', 'B03', 'E-14', 'F14', 'B04']);
  // a note given twice is named once; a note has its letter's octave
  const twice = spelled([...at([63]), ...at([63])], quarterBars());
  assert.deepEqual([...twice.keys()], ['0:0']);
  assert.deepEqual(twice.get('0:0'), { step: 'E', alter: -1, octave: 4 });
  assert.deepEqual([keyAlter('B', -3), keyAlter('A', -3), keyAlter('D', -3), keyAlter('F', 1), keyAlter('C', 1)], [-1, -1, 0, 1, 0]);
});

// there: 'an accidental where the note on a line or in a space changes in the bar, ...' and 'a chord
// written in two pieces is tied, and its accidental is not said again'
test('an accidental where the note on a line or in a space changes in the bar; none on a note a tie leads to', () => {
  const bars = quarterBars(2);
  // for each bar, the signs of each piece that is no rest ('tied': a tie leads to it, it shows none)
  const signs = (score, list = bars) => score.staves[0].map((pieces, bi) => {
    const shown = accidentalsOf(pieces, list[bi].key);
    return pieces.filter((p) => !p.rest).map((p) => (shown.has(p) ? shown.get(p) : 'tied'));
  });
  // as they are named: F#4 F#4 F#4 F4 | Gb4 F4 C#4 Db4
  const plain = staffIn(bars, 'G', ...[66, 66, 66, 65, 66, 65, 61, 61].map((pitch, k) => [k * 480, 480, pitch]));
  assert.deepEqual(chordsIn(plain.staves[0]).map((chord) => chord[0][2]), ['F14', 'F14', 'F14', 'F04', 'G-14', 'F04', 'C14', 'D-14']);
  assert.deepEqual(signs(plain), [[[1], [null], [null], [0]], [[-1], [null], [1], [-1]]]); // said once; a natural where it is taken back; a bar begins anew
  // D5 A4 E5 and an F#4 tied over the bar line | the F#4 tied, an F#4, A4, F#4: the tie leaves the line unsettled
  const tied = staffIn(bars, 'G', [0, 480, 74], [480, 480, 69], [960, 720, 76], [1680, 720, 66], [2400, 480, 66], [2880, 480, 69], [3360, 480, 66]);
  assert.deepEqual(signs(tied), [[[null], [null], [null], [1]], ['tied', [1], [null], [null]]]);
  // a key of one sharp: F sharp is the key's, F says its natural
  const sharp = barsOf([[0, 4, 4]], [[0, 1, false]], 480, 1920);
  assert.deepEqual(signs(staffIn(sharp, 'G', [0, 480, 66], [480, 480, 65], [960, 480, 66]), sharp), [[[null], [0], [1]]]);
});

// One bar of a time signature (and of a grouping of its own), at 480 to the quarter, with notes at
// [place, length] in its beats (there: a bar at a beat a second), as one staff -> the places of the
// notes each beam holds (a note alone: one place)
const beamsIn = ([n, d], right, group = null) => {
  const bars = barsOf([[0, n, d]], [], 480, (1920 * n) / d).map((bar) => (group ? { ...bar, group } : bar));
  const notes = right.map(([at, len], k) => Object.freeze({ id: `1:${k}`, tick: at * bars[0].beat, dur: len * bars[0].beat, pitch: 72 + (k % 5), seconds: at }));
  const score = staffOf(notes, bars, spelled(notes, bars), 'G');
  const starts = beamStarts(score.staves[0][0], score.bars[0]), out = [];
  score.staves[0][0].forEach((p, i) => {
    if (starts[i] === true) out.push([p.s]);
    else if (starts[i] === false) out.at(-1).push(p.s);
  });
  return out;
};
const eighths = (from, n = 2) => Array.from({ length: n }, (_, k) => [from + k / 2, 0.5]);
const sixteenths = (from, n = 4) => Array.from({ length: n }, (_, k) => [from + k / 4, 0.25]);

// there: 'beams in a bar over four: by the beat; the plain eighths of a half bar of 4/4 together'
test('beams in a bar over four: by the beat; the plain eighths of a half bar of 4/4 together', () => {
  assert.deepEqual(beamsIn([4, 4], eighths(0, 8)), [[0, 60, 120, 180], [240, 300, 360, 420]]);
  assert.deepEqual(beamsIn([4, 4], sixteenths(0, 16)), [[0, 30, 60, 90], [120, 150, 180, 210], [240, 270, 300, 330], [360, 390, 420, 450]]);
  // a beat with 16ths keeps to itself, and so does the beat beside it
  assert.deepEqual(beamsIn([4, 4], [[0, 0.5], [0.5, 0.25], [0.75, 0.25], ...eighths(1), ...eighths(2), [3, 0.5], [3.5, 0.25], [3.75, 0.25]]), [[0, 60, 90], [120, 180], [240, 300], [360, 420, 450]]);
  // a quarter has no flag and ends a beam; the eighths after it are a half bar's
  assert.deepEqual(beamsIn([4, 4], [...eighths(0), [1, 1], ...eighths(2, 4)]), [[0, 60], [240, 300, 360, 420]]);
  // a rest ends a beam: an eighth alone has its flag
  assert.deepEqual(beamsIn([4, 4], [[0, 1], [1.5, 0.5], [2, 0.5], [3, 1]]).at(0), [180]);
  // a triplet has its own beam
  assert.deepEqual(beamsIn([4, 4], [...eighths(0), ...eighths(1), [2, 1 / 3], [2 + 1 / 3, 1 / 3], [2 + 2 / 3, 1 / 3], ...eighths(3)]), [[0, 60, 120, 180], [240, 280, 320], [360, 420]]);
  // 2/4 and 3/4: beat by beat; 5/4: three beats and two
  assert.deepEqual(beamsIn([2, 4], eighths(0, 4)), [[0, 60], [120, 180]]);
  assert.deepEqual(beamsIn([3, 4], eighths(0, 6)), [[0, 60], [120, 180], [240, 300]]);
  assert.deepEqual(beamsIn([5, 4], eighths(0, 10)), [[0, 60, 120, 180, 240, 300], [360, 420, 480, 540]]);
  assert.deepEqual(beamsIn([7, 4], eighths(0, 14)).length, 7);
});

// there: 'beams in a bar over two and in a bar of dotted beats'
test('beams in a bar over two and in a bar of dotted beats', () => {
  // over two: the two beats of a half note together, but a beat that begins with a 16th begins a beam
  assert.deepEqual(beamsIn([2, 2], eighths(0, 8)), [[0, 60, 120, 180], [240, 300, 360, 420]]);
  assert.deepEqual(beamsIn([2, 2], [[0, 0.5], [0.5, 0.25], [0.75, 0.25], ...eighths(1), ...eighths(2), ...sixteenths(3)]), [[0, 60, 90, 120, 180], [240, 300], [360, 390, 420, 450]]);
  assert.deepEqual(beamsIn([3, 2], eighths(0, 12)), [[0, 60, 120, 180], [240, 300, 360, 420], [480, 540, 600, 660]]);
  // dotted beats: the three eighths of a beat, and its 16ths
  assert.deepEqual(beamsIn([6, 8], [[0, 1 / 3], [1 / 3, 1 / 3], [2 / 3, 1 / 3], [1, 1 / 3], [1 + 1 / 3, 1 / 6], [1.5, 1 / 6], [1 + 2 / 3, 1 / 3]]), [[0, 40, 80], [120, 160, 180, 200]]);
});

// there: 'beams in a bar tapped in eighths: group by group' (a file's 7/8 is 3+2+2; the other groupings
// are given to the bar by hand)
test('beams in a bar of eighth beats: group by group', () => {
  const seven = Array.from({ length: 7 }, (_, k) => [k, 1]); // seven eighths, a beat each
  assert.deepEqual(beamsIn([7, 8], seven, '2+2+3'), [[0, 120], [240, 360], [480, 600, 720]]);
  assert.deepEqual(beamsIn([7, 8], seven), [[0, 120, 240], [360, 480], [600, 720]]);
  assert.deepEqual(beamsIn([7, 8], seven, '7x1'), [[0, 120, 240, 360, 480, 600, 720]]);
  assert.deepEqual(beamsIn([7, 8], seven, '1x7'), [[0], [120], [240], [360], [480], [600], [720]]);
  assert.deepEqual(beamsIn([7, 8], seven, '1x2+5'), [[0], [120], [240, 360, 480, 600, 720]]);
  // 16ths go with their group; a quarter has no flag, and what stands beside it in the group is alone
  assert.deepEqual(beamsIn([7, 8], [[0, 1], [1, 0.5], [1.5, 0.5], [2, 2], [4, 2], [6, 1]], '2+2+3'), [[0, 120, 180], [720]]);
  // two 16ths in a group of one are beamed, the eighths around them are not
  assert.deepEqual(beamsIn([7, 8], [[0, 1], [1, 0.5], [1.5, 0.5], [2, 1], [3, 4]], '1x7'), [[0], [120, 180], [240]]);
});

test('where the second beams break, and which way the hook of a note alone on them points', () => {
  const [bar] = barsOf([[0, 7, 8]], [], 480, 1680);
  const breaks = beamBreaks(bar, [1, 3, 3]);
  assert.deepEqual([breaks(120), breaks(150)], [true, false]); // with 32nds, before every note on a beat
  assert.equal(beamBreaks(bar, [1, 2, 2])(120), false);
  assert.equal(beamBreaks(quarterBars()[0], [3, 3])(120), false);
  // with a neighbour on one side only, that way; with both, forward from an even place of its own length
  assert.deepEqual([hookAhead(1, 2, 90, 30), hookAhead(0, 2, 0, 30), hookAhead(1, 3, 60, 30), hookAhead(1, 3, 90, 30)], [false, true, true, false]);
});

// ---------- the clefs and the octave lines ----------

test('the clefs of the staves: violins treble, viola alto, cello bass, contrabass bass an octave up, the rest by their notes', () => {
  assert.deepEqual(CLEFS, { vn1: 'G', vn2: 'G', va: 'C3', vc: 'F', cb: 'F8', other: null, deleted: null });
});

test('a contrabass staff: written an octave higher, in the bass clef with an 8 under it in every bar', () => {
  const bars = quarterBars(2);
  // E1 and G2; then middle C a bar long, which takes a staff free to change its clef to the treble clef
  const score = staffIn(bars, 'F8', [0, 480, 28], [480, 480, 43], [1920, 1920, 60]);
  assert.deepEqual(chordsIn(score.staves[0]), [[['1:0', 40, 'E02']], [['1:1', 55, 'G03']], [['1:2', 72, 'C05']]]);
  assert.deepEqual(score.clefs[0], ['F8', 'F8']);
  assert.deepEqual(staffClefBars([null, [72, 72]], 'F'), ['F', 'G']);
  assert.equal(score.staffCount, 1);
});

test('a viola staff keeps its alto clef wherever its notes go; a staff that keeps its clef has octave lines either way', () => {
  // bars as low as a viola goes, above its top line up to G5, and high again: a staff free to change would go to the treble clef
  const ranges = [[48, 67], [67, 79], [65, 76]];
  const list = ranges.flatMap(([low, high], bi) => [[bi * 1920, 480, low], [bi * 1920 + 480, 480, high]]);
  assert.deepEqual(staffIn(quarterBars(3), 'C3', ...list).clefs[0], ['C3', 'C3', 'C3']);
  assert.deepEqual(staffClefBars(ranges, 'C3'), ['C3', 'G', 'G']);
  // an 8va over the alto clef, an 8vb under the treble clef
  assert.deepEqual(staffIn(quarterBars(), 'C3', [0, 480, 62], [480, 480, 84]).ottavas, [{ from: 0, to: 0, staff: 0, below: false }]);
  assert.deepEqual(staffIn(quarterBars(), 'G', [0, 480, 43], [480, 480, 60]).ottavas, [{ from: 0, to: 0, staff: 0, below: true }]);
  assert.deepEqual(staffIn(quarterBars(), null, [0, 480, 43], [480, 480, 60]).ottavas, []); // (one free to change has the usual lines only)
});

test('a staff without a clef of its own: treble or bass by the middle of its notes, another clef from a bar that lies far from it', () => {
  // there, the bass clef's table: [[40, 55], [60, 72], [58, 70], [50, 65], null, [36, 50]] gives F G G F F F
  const pairs = [[40, 55], [60, 72], [58, 70], [50, 65], null, [36, 50]];
  const list = pairs.flatMap((pair, bi) => (pair ? pair.map((pitch, k) => [bi * 1920 + k * 480, 480, pitch]) : []));
  assert.deepEqual(staffIn(quarterBars(6), null, ...list).clefs[0], ['F', 'G', 'G', 'F', 'F', 'F']);
  assert.deepEqual(staffIn(quarterBars(2), null, [0, 480, 40], [1920, 480, 48]).clefs[0], ['F', 'F']); // low notes only
  assert.deepEqual(staffIn(quarterBars(2), null, [0, 480, 60], [1920, 480, 72]).clefs[0], ['G', 'G']);
  assert.deepEqual(staffIn(quarterBars(), null, [0, 480, 59], [480, 480, 61]).clefs[0], ['G']); // the middle at middle C: treble
  assert.deepEqual(staffIn(quarterBars(), null, [0, 480, 58], [480, 480, 61]).clefs[0], ['F']);
});

// there: 'a part of one staff goes to another clef from a bar whose notes all lie far from its own, ...'
// and '... does not change its clef at every bar ...'
test('a staff free to change its clef: from a bar whose notes all lie far from its own, back with some room, not at every bar', () => {
  // the bass clef: up to the treble clef when the bar begins at middle C or higher and reaches B4; back when it goes below A3
  assert.deepEqual(staffClefBars([[40, 55], [60, 72], [58, 70], [50, 65], null, [36, 50]], 'F'), ['F', 'G', 'G', 'F', 'F', 'F']);
  assert.deepEqual(staffClefBars([[45, 72], [59, 80], [60, 70]], 'F'), ['F', 'F', 'F']); // (a peak, a bar that begins just below, a bar that does not reach)
  // the treble clef: down only for notes a violin has not, below G3; up never (its 8va is for that)
  assert.deepEqual(staffClefBars([[55, 57], [50, 57], [52, 62], null, [60, 72], [48, 60]], 'G'), ['G', 'F', 'F', 'F', 'G', 'F']);
  assert.deepEqual(staffClefBars([[55, 90], [55, 56], [84, 100]], 'G'), ['G', 'G', 'G']);
  // the alto clef: up when the bar lies above its top line and reaches F5; down only below the viola's C3
  assert.deepEqual(staffClefBars([[48, 67], [67, 79], [65, 76], [60, 70], [48, 50], [43, 50]], 'C3'), ['C3', 'G', 'G', 'C3', 'C3', 'F']);
  assert.deepEqual(staffClefBars([[50, 64], [64, 76], [61, 70], [55, 62], [40, 52]], 'C4'), ['C4', 'G', 'G', 'C4', 'F']);
  // from one side straight to the other; the treble clef an octave down stays
  assert.deepEqual(staffClefBars([[67, 79], [40, 48]], 'C3'), ['G', 'F']);
  assert.deepEqual(staffClefBars([[30, 40], [80, 100]], 'G8'), ['G8', 'G8']);
  assert.deepEqual(staffClefBars([null, null], 'C3'), ['C3', 'C3']);
  // a tune whose lowest note goes back and forth over the edge: the treble clef all through
  assert.deepEqual(staffClefBars([[60, 72], [55, 72], [60, 72], [55, 72], [60, 72]], 'F'), ['G', 'G', 'G', 'G', 'G']);
  assert.deepEqual(staffClefBars([[60, 72], [45, 60], [60, 72]], 'F'), ['G', 'F', 'G']); // ... a bar between that goes far down comes home all the same
  assert.deepEqual(staffClefBars([[60, 72], [55, 72]], 'F'), ['G', 'F']); // ... and so does the bar after which the staff does not go back
  assert.deepEqual(staffClefBars([[60, 72], [55, 72], [40, 50]], 'F'), ['G', 'F', 'F']);
  assert.deepEqual(staffClefBars([[60, 72], [55, 72], [50, 65], [60, 72]], 'F'), ['G', 'F', 'F', 'G']); // (two bars at home are at home)
  assert.deepEqual(staffClefBars([[60, 72], [55, 72], null, [60, 72]], 'F'), ['G', 'G', 'G', 'G']); // a bar of rests after it keeps the clef it follows
  assert.deepEqual(staffClefBars([[50, 57], [52, 66], [50, 57]], 'G'), ['F', 'F', 'F']);
  assert.deepEqual(staffClefBars([[50, 57], [52, 70], [50, 57]], 'G'), ['F', 'G', 'F']);
  assert.deepEqual(staffClefBars([[67, 79], [55, 66], [40, 48]], 'C3'), ['G', 'C3', 'F']); // between two clefs that differ nothing stays
});

// there: 'a staff takes the other clef while its hand stays far on the other side'
test('a staff of a grand staff takes the other clef while its notes stay far on the other side', () => {
  assert.deepEqual(clefBars([[36, 55], [62, 67], [62, 74], [64, 67], null, [40, 60]], 'F'), ['F', 'F', 'G', 'G', 'G', 'F']);
  assert.deepEqual(clefBars([[60, 80], [45, 54], [50, 62], [50, 64], null], 'G'), ['G', 'F', 'F', 'G', 'G']);
  assert.deepEqual(clefBars([[60, 80], [50, 62], [52, 62], [60, 80]], 'G'), ['G', 'F', 'F', 'G']); // down to D3 and no higher than D4: the bass clef at once
});

// there: 'octave lines in every clef: an 8va from the fifth ledger line above, an 8vb from the sixth below'
test('octave lines in every clef: an 8va from the fifth ledger line above, an 8vb from the sixth below', () => {
  const line = (from, to, staff, below) => ({ from, to, staff, below });
  // (both: also the lines no clef usually has, an 8va over a bass or C clef, an 8vb under a treble or C clef: what a staff gets whose clef stays)
  const of = (clef, both = false) => (ranges) => octaveLines([ranges], [ranges.map(() => clef)], { both: [both] });
  assert.deepEqual(ottavaBars([[60, 72], [80, 90], [87, 99], [80, 91], [62, 95], null]), [[1, 3]]);
  assert.deepEqual(of('G')([[60, 72], [80, 90], [87, 99], [80, 91], [62, 95], null]), [line(1, 3, 0, false)]);
  // the bass clef: an 8vb below C1 only, and not where the bar's upper note would leave the staff
  assert.deepEqual(of('F')([[21, 33]]), [line(0, 0, 0, true)]);
  assert.deepEqual(of('F')([[24, 36]]), []);
  assert.deepEqual(of('F')([[21, 50]]), []);
  assert.deepEqual(of('F')([[40, 52], [26, 38], [21, 33], [28, 40], [43, 55]]), [line(1, 3, 0, true)]); // the bars beside it that stay low go with it
  assert.deepEqual(of('F', true)([[52, 76]]), [line(0, 0, 0, false)]); // an 8va from D5, when nothing in the bar lies low
  assert.deepEqual(of('F', true)([[45, 76]]), []);
  assert.deepEqual(of('F')([[52, 76]]), []);
  assert.deepEqual(of('G', true)([[43, 60]]), [line(0, 0, 0, true)]); // the treble clef's 8vb: from the sixth ledger line below, G2
  assert.deepEqual(of('G', true)([[45, 60]]), []);
  assert.deepEqual(of('G')([[43, 60]]), []);
  assert.deepEqual(of('C3', true)([[62, 84], [62, 83]]), [line(0, 0, 0, false)]);
  assert.deepEqual(of('C4', true)([[60, 81], [28, 45]]), [line(0, 0, 0, false), line(1, 1, 0, true)]);
  assert.deepEqual(of('G8', true)([[30, 45], [60, 82]]), [line(0, 0, 0, true), line(1, 1, 0, false)]);
  assert.deepEqual([of('C3')([[62, 84]]), of('C4')([[28, 45]]), of('G8')([[30, 45], [60, 82]])], [[], [], [line(1, 1, 0, false)]]);
  // each staff by itself, each bar in the clef it is written in: a line runs on through a change of clef
  assert.deepEqual(octaveLines([[[80, 95], [60, 72]], [[21, 33], null]], [['G', 'G'], ['F', 'F']]), [line(0, 0, 0, false), line(0, 0, 1, true)]);
  assert.deepEqual(octaveLines([[[52, 76], [80, 99]]], [['F', 'G']], { both: [true] }), [line(0, 1, 0, false)]);
  assert.deepEqual(octaveLines([[[52, 76], [80, 99]]], [['F', 'G']]), [line(1, 1, 0, false)]);
  // a bar in which nothing begins (it holds only notes tied into it) is under the line of the bar before it, or under none
  const tied = { kept: [[false, true, true, false]] };
  assert.deepEqual(octaveLines([[[21, 33], [21, 33], [33, 33], [40, 52]]], [['F', 'F', 'F', 'F']], tied), [line(0, 2, 0, true)]);
  assert.deepEqual(octaveLines([[[80, 99], [80, 80], [80, 80], [60, 72]]], [['G', 'G', 'G', 'G']], tied), [line(0, 2, 0, false)]);
  assert.deepEqual(octaveLines([[[40, 52], [21, 33], [21, 33], [40, 52]]], [['F', 'F', 'F', 'F']], tied), []);
});

// there: 'a tie at the edge of an octave line: the other bar takes the line where it can; else the line gives way, ...'
test('a tie at the edge of an octave line: the other bar takes the line where it can; else the line gives way, but for a long run of tied bars', () => {
  const line = (from, to, staff, below) => ({ from, to, staff, below });
  const G = (ranges, opts) => octaveLines([ranges], [ranges.map(() => 'G')], opts);
  assert.deepEqual(G([[80, 99], [60, 99], [60, 72]], { tied: [[false, true, false]] }), []);
  assert.deepEqual(G([[80, 99], [60, 99], [60, 72]]), [line(0, 0, 0, false)]);
  assert.deepEqual(G([[60, 79], [79, 99]], { tied: [[false, true]] }), []);
  assert.deepEqual(octaveLines([[[21, 33], [21, 33], [21, 55]]], [['F', 'F', 'F']], { kept: [[false, true, false]], tied: [[false, true, true]] }), []);
  assert.deepEqual(G([[80, 99], [74, 80], [60, 72]], { tied: [[false, true, false]] }), [line(0, 1, 0, false)]);
  assert.deepEqual(G([[74, 80], [80, 99]], { tied: [[false, true]] }), [line(0, 1, 0, false)]);
  assert.deepEqual(G([[80, 99], [80, 99], [80, 99], [80, 99], [60, 99]], { tied: [[false, true, true, true, true]] }), [line(0, 3, 0, false)]);
  assert.deepEqual(G([[80, 99], [80, 99], [60, 99]], { tied: [[false, true, true]] }), []); // (two bars give way)
  assert.deepEqual(G([[80, 99], [84, 99], [60, 72]], { tied: [[false, true, false]] }), [line(0, 1, 0, false)]);
  assert.deepEqual(G([[60, 72], [60, 72], [80, 99]], { tied: [[false, true, false]] }), [line(2, 2, 0, false)]);
});

// ---------- the two staves of a grand staff ----------

// there: 'the hands: split at the wide gap, a tight chord stays in one hand, a run stays in its hand until a beat'
test('a grand staff: split at the wide gap, a tight chord on one staff, a run on its staff until a beat', () => {
  // the chords there, each [file tick, seconds, pitches]: a beat a second, then a run a tenth of a second apart
  const chords = [[0, 0, [38, 48, 64, 65, 69]], [480, 1, [60, 62]], [960, 2, [50]], [1080, 2.1, [55]], [1200, 2.2, [60]], [1320, 2.3, [62]], [1440, 2.4, [64]]];
  const expected = ['22111', '11', '2', '2', '2', '2', '1'];
  // the function as it is there
  const groups = chords.map(([tick, t, pitches]) => ({ t, last: t, tick: tick / 4, notes: pitches.map((pitch) => ({ pitch, vel: 60 })) }));
  splitHands(groups);
  assert.deepEqual(groups.map((g) => g.notes.map((n) => n.staff).join('')), expected);
  // ... and the score of the notes at those places
  const notes = chords.flatMap(([tick, seconds, pitches], g) => pitches.map((pitch, k) => Object.freeze({ id: `${g}:${k}`, tick, dur: 120, pitch, seconds })));
  const bars = quarterBars();
  const score = grandStaffOf(notes, bars, spelled(notes, bars));
  const staffOfId = new Map(score.staves.flatMap((staff, si) => staff.flat().filter((p) => !p.rest).flatMap((p) => p.ev.notes.map((n) => [n.id, si + 1]))));
  assert.deepEqual(chords.map(([, , pitches], g) => pitches.map((_, k) => staffOfId.get(`${g}:${k}`)).join('')), expected);
  assert.deepEqual([score.staffCount, score.clefs, score.ottavas, score.holds, score.extra], [2, [['G'], ['F']], [], [], [[], []]]);
});

test('a grand staff: a note that went into a note of its pitch at its place is on that note\'s staff, and the chord as long as the longer', () => {
  const bars = quarterBars();
  // middle C at the top of a chord low enough to be all on the lower staff, and middle C again, a bar long
  const note = (id, pitch, dur) => Object.freeze({ id, tick: 0, dur, pitch, seconds: 0 });
  const notes = [note('c', 48, 480), note('e', 52, 480), note('g', 55, 480), note('a', 60, 480), note('b', 60, 1920)];
  const score = grandStaffOf(notes, bars, spelled(notes, bars));
  assert.deepEqual(score.staves[0][0], [{ s: 0, dur: 480, rest: true, measure: true }]);
  assert.deepEqual(score.staves[1][0].map((p) => [p.s, p.dur, p.rest, p.ev.notes.map((n) => n.id)]), [[0, 480, false, ['c', 'e', 'g', 'a']]]);
});

// ---------- the score of a staff ----------

test('the score of a staff: what the engraver reads, each note a copy with its name and the id of the note it came from', () => {
  const bars = quarterBars(2);
  const empty = staffOf([], bars, new Map(), null);
  assert.deepEqual(empty.staves, [bars.map(() => [{ s: 0, dur: 480, rest: true, measure: true }]), bars.map(() => [{ s: 0, dur: 480, rest: true, measure: true }])]);
  assert.deepEqual([empty.bars, empty.extra, empty.holds, empty.ottavas, empty.staffCount, empty.clefs, empty.groups], [bars, [[], []], [], [], 1, [['G', 'G'], ['F', 'F']], []]);
  const score = staffIn(bars, 'G', [0, 480, 67]);
  const piece = score.staves[0][0][0];
  assert.deepEqual(piece.ev.notes, [{ id: '1:0', tick: 0, dur: 480, pitch: 67, seconds: 0, step: 'G', alter: 0, octave: 4, staff: 1 }]);
  assert.deepEqual(piece.ev.group, {});
  assert.deepEqual(score.groups, [{ bar: 0, notes: piece.ev.notes }]);
  const { voices, renumbered } = barVoices(score, 0, 0);
  assert.deepEqual([voices.map((v) => [v.no, v.main, v.pieces === score.staves[0][0]]), renumbered], [[[1, true, true]], false]);
  // a note the names given do not have is named by itself
  assert.equal(nameText(staffOf(timed([[0, 480, 61]]), bars, new Map(), 'G').staves[0][0][0].ev.notes[0]), 'C14');
  // one note has one name on every staff it is on
  const notes = timed([[0, 480, 63], [0, 480, 71], [480, 480, 66]]);
  const names = spelled(notes, bars);
  const of = (written) => written.staves.flat(2).filter((p) => !p.rest).flatMap((p) => p.ev.notes.map((n) => `${n.id} ${nameText(n)}`)).sort();
  assert.deepEqual(of(staffOf(notes, bars, names, null)), of(grandStaffOf(notes, bars, names)));
});

test('a voice on sixteenths only: no beat is written in thirds', () => {
  const bars = quarterBars();
  const triplet = notesOf([[0, 160, 60], [160, 160, 62], [320, 160, 64]]);
  assert.deepEqual(voiced(triplet, bars).map((e) => [e.tick, e.end]), [[0, 40], [40, 80], [80, 120]]);
  assert.deepEqual(voiced(triplet, bars, { thirds: false }).map((e) => [e.tick, e.end]), [[0, 30], [30, 90], [90, 120]]);
  // (a dotted beat has no thirds of its own: its eighths are on its grid either way)
  const eighthsOf68 = notesOf([[0, 240, 60], [240, 240, 62], [480, 240, 64]]);
  assert.deepEqual(voiced(eighthsOf68, barsOf([[0, 6, 8]], [], 480, 1440), { thirds: false }).map((e) => [e.tick, e.end]), [[0, 40], [40, 80], [80, 120]]);
});

test('a staff that cannot be written in thirds is written on sixteenths; one that cannot be written at all says why; nothing is thrown', () => {
  const bars = quarterBars();
  const notes = timed([[0, 160, 60], [160, 160, 62], [320, 160, 64]]);
  const names = spelled(notes, bars);
  // what writes a voice: notate, after failing so many times; and what it threw
  const thrown = [];
  const failing = (times) => {
    let left = times;
    return (events, list) => {
      if (left-- > 0) {
        const error = new Error(`cannot, ${thrown.length + 1}`);
        thrown.push(error);
        throw error;
      }
      return notate(events, list);
    };
  };
  const played = (score, si = 0) => score.staves[si][0].filter((p) => !p.rest).map((p) => [p.s, p.dur, Boolean(p.triplet), p.ev.notes[0].id]);
  const onSixteenths = [[0, 30, false, '1:0'], [30, 30, false, '1:1'], [60, 30, false, '1:1'], [90, 30, false, '1:2']];
  assert.deepEqual(played(staffOf(notes, bars, names, 'G')), [[0, 40, true, '1:0'], [40, 40, true, '1:1'], [80, 40, true, '1:2']]);
  assert.deepEqual(played(staffOf(notes, bars, names, 'G', { write: failing(1) })), onSixteenths);
  assert.deepEqual(played(grandStaffOf(notes, bars, names, { write: failing(1) })), onSixteenths);
  // both tries fail: the sentence's key, and what the second try threw
  for (const build of [() => staffOf(notes, bars, names, 'G', { write: failing(2) }), () => grandStaffOf(notes, bars, names, { write: failing(2) })]) {
    const failed = build();
    assert.deepEqual(Object.keys(failed), ['error', 'cause']);
    assert.equal(failed.error, 'score.unwritable');
    assert.equal(failed.cause, thrown.at(-1));
    assert.equal(failed.cause.message, `cannot, ${thrown.length}`);
  }
  // whatever is given
  for (const failed of [staffOf(null, bars, names, 'G'), grandStaffOf(null, bars, names)]) {
    assert.equal(failed.error, 'score.unwritable');
    assert.ok(failed.cause instanceof TypeError, String(failed.cause));
  }
});

test('a grand staff given a clef, as a staff of one is, or null, is written as if given nothing', () => {
  const bars = quarterBars(2);
  const notes = timed([[0, 480, 43], [0, 480, 67], [480, 480, 72], [1920, 960, 50]]);
  const names = spelled(notes, bars);
  const plain = grandStaffOf(notes, bars, names);
  assert.equal(plain.error, undefined);
  assert.deepEqual(grandStaffOf(notes, bars, names, null), plain);
  assert.deepEqual(grandStaffOf(notes, bars, names, 'G'), plain);
});

test('a staff in a clef that is not known is not written and says so, before any work; nothing is thrown', () => {
  const bars = quarterBars();
  const notes = timed([[0, 480, 67]]);
  const names = spelled(notes, bars);
  let calls = 0;
  const counting = (events, list) => {
    calls += 1;
    return notate(events, list);
  };
  const unknown = staffOf(notes, bars, names, 'X', { write: counting });
  assert.equal(unknown.error, 'score.unwritable');
  assert.ok(unknown.cause instanceof Error && unknown.cause.message.includes("the clef 'X' is not known"), String(unknown.cause));
  assert.equal(calls, 0);
  assert.equal(staffOf(notes, bars, names, 7).cause.message.includes('is not known'), true);
  // the clefs there are, and none
  for (const clef of ['G', 'F', 'C3', 'C4', 'G8', 'F8', null, undefined]) assert.equal(staffOf(notes, bars, names, clef).error, undefined, String(clef));
});

// the pieces of the voice's test above, now each as a staff (its clef in turn) and as a grand staff
test('whatever the notes, a staff in every clef and a grand staff are written in thirds at the first try: nothing thrown, no error, every bar whole, no note lost', () => {
  const random = seeded(20261215);
  const clefs = ['G', 'F', 'C3', 'F8', null];
  // what writes a voice here: notate, keeping what it is given and counting what it throws
  let throws = 0, calls = [];
  const write = (events, list) => {
    calls.push(events);
    try {
      return notate(events, list);
    } catch (error) {
      throws += 1;
      throw error;
    }
  };
  for (let k = 0; k < 300; k++) {
    const { timeSigs, ppq, length, notes } = randomPiece(random);
    const keySigs = k % 3 ? [] : [[0, (k % 15) - 7, false], [Math.floor(length / 2), ((k * 7) % 15) - 7, true]];
    const bars = barsOf(timeSigs, keySigs, ppq, length);
    const end = bars.at(-1).start + bars.at(-1).n * DIV;
    const given = notes.map((note) => Object.freeze({ ...note, seconds: note.tick / ppq / 2 }));
    const names = spelled(given, bars);
    const ids = new Set(notes.map((note) => note.id));
    const clef = clefs[k % clefs.length];
    const piece = `piece ${k}: ${JSON.stringify({ timeSigs, keySigs, ppq, length })}`;
    let staff, grand, staffCalls, grandCalls;
    assert.doesNotThrow(() => {
      calls = [];
      staff = staffOf(given, bars, names, clef, { write });
      [staffCalls, calls] = [calls, []];
      grand = grandStaffOf(given, bars, names, { write });
      grandCalls = calls;
    }, piece);
    // written at the first try, with thirds: each staff once, the staff of one the voice voiced gives the notes
    assert.deepEqual([staffCalls.length, grandCalls.length], [2, 2], piece);
    assert.deepEqual(staffCalls[0].map((e) => [e.tick, e.end]), voiced(given, bars).map((e) => [e.tick, e.end]), piece);
    for (const [what, score] of [[`a staff in ${clef}`, staff], ['a grand staff', grand]]) {
      const said = `piece ${k}, ${what}: ${JSON.stringify({ timeSigs, keySigs, ppq, length })}`;
      assert.equal(score.error, undefined, said);
      assert.deepEqual([score.bars, score.holds, score.extra, score.staves.length, score.clefs.length], [bars, [], [[], []], 2, 2], said);
      for (const row of score.clefs) assert.ok(row.length === bars.length && row.every((c) => ['G', 'F', 'C3', 'F8'].includes(c)), `${said}: ${row}`);
      if (score.staffCount === 1) assert.ok(score.clefs[0].every((c) => (clef ? c === clef : c === 'G' || c === 'F')), `${said}: ${score.clefs[0]}`);
      score.staves.forEach((list, si) => list.forEach((pieces, bi) => {
        let at = 0;
        for (const p of pieces) {
          assert.equal(p.s, at, `${said}: staff ${si + 1}, bar ${bi + 1}`);
          at += p.dur;
        }
        assert.equal(at, bars[bi].n * DIV, `${said}: staff ${si + 1}, bar ${bi + 1}`);
      }));
      const written = score.staves.flat(2).filter((p) => !p.rest).flatMap((p) => p.ev.notes);
      assert.ok(written.every((n) => ids.has(n.id) && 'CDEFGAB'.includes(n.step) && [-1, 0, 1].includes(n.alter) && Number.isInteger(n.octave) && n.staff >= 1), said);
      assert.ok(score.ottavas.every((o) => o.from >= 0 && o.from <= o.to && o.to < bars.length && o.staff < score.staffCount), said);
      // every note given is written, or went into a note of its pitch at its place: of the chords of
      // one of the staves, those nearest where it begins have one of its pitch (as it is written)
      const shift = score === staff && clef === 'F8' ? 12 : 0;
      const chords = score.staves.map((list) => [...new Set(list.flat().filter((p) => !p.rest).map((p) => p.ev))]);
      const writtenIds = new Set(written.map((n) => n.id));
      for (const note of given) {
        if (writtenIds.has(note.id)) continue;
        const x = Math.min(Math.max(toScore(bars, note.tick), 0), end);
        const there = chords.some((list) => {
          const nearest = Math.min(...list.map((e) => Math.abs(e.tick - x)));
          return list.some((e) => Math.abs(e.tick - x) <= nearest + 1e-9 && e.notes.some((n) => n.pitch === note.pitch + shift));
        });
        assert.ok(there, `${said}: ${note.id} lost`);
      }
    }
  }
  assert.equal(throws, 0);
});

test('one staff of 9,600 notes over 600 bars is written in under two seconds', () => {
  const random = seeded(9600);
  const bars = barsOf([[0, 4, 4]], [], 480, 600 * 1920);
  const notes = Array.from({ length: 9600 }, (_, i) => ({ id: `1:${i}`, tick: i * 120, dur: 120, pitch: 48 + Math.floor(random() * 36), seconds: i / 8 }));
  const from = performance.now();
  const score = staffOf(notes, bars, spelled(notes, bars), null);
  const took = performance.now() - from;
  assert.equal(score.error, undefined);
  assert.equal(score.staves[0].flat().filter((p) => !p.rest && p.first).length, 9600);
  assert.ok(took < 2000, `${Math.round(took)} ms`);
});
