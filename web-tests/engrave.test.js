// What a bar of a score is drawn as (web/engrave.js): node --test web-tests/
// Most of these are the tests of the same name-sake in Played MIDI to MusicXML (test/engrave.test.js),
// with the same expected values; only their input is made here, from exact notes by staffOf and
// grandStaffOf. There a note was played at a time in seconds, a beat a second, and a hand was said in
// the notes; here a note stands at a beat of a quarter (480 file ticks) with a length in quarters, and
// `hand` is kept for a grand staff. Each test says which of theirs it is.
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { DIV, barsOf, grandStaffOf, spelled, staffOf } from '../web/notation.js';
import { BOTTOM_LINE, ROW_HIGH, ROW_LOW, barsSeen, engraveBar, staffPos, withinRow } from '../web/engrave.js';
import { randomPiece, seeded } from './pieces.js';

// [beat, pitch, length, hand?] in quarters (from beat 0) -> the notes the page gives, frozen, each with
// where it sounds (a quarter a second): ids '1:0', '1:1' ... in the order given
const notesOf = (list) => list.map(([beat, pitch, length = 0.9, hand], i) => Object.freeze({
  id: `1:${i}`, tick: Math.round(beat * 480), dur: Math.round(length * 480), pitch, seconds: beat, ...(hand ? { hand } : {}),
}));
const rh = (beat, pitch, length) => [beat, pitch, length, 'right'];
const lh = (beat, pitch, length) => [beat, pitch, length, 'left'];
// the bars of 4/4: so many of them
const bars44 = (count = 2) => barsOf([[0, 4, 4]], [], 480, count * 1920);
// ... as a grand staff, and as one staff in a clef
const grand = (list, bars = bars44()) => { const notes = notesOf(list); return grandStaffOf(notes, bars, spelled(notes, bars)); };
const staff = (clef, list, bars = bars44()) => { const notes = notesOf(list); return staffOf(notes, bars, spelled(notes, bars), clef); };

const main = (one) => one.voices.find((v) => v.main);
const chordsOf = (voice) => voice.runs.flatMap((run) => run.chords);
const upper = (score, bi) => main(engraveBar(score, bi).staves[0]);

// there: 'a place on the staff: half spaces up from its bottom line'
test('a place on the staff: half spaces up from its bottom line', () => {
  const at = (step, octave, clef, ottava) => staffPos({ step, octave }, clef, ottava);
  assert.deepEqual([at('E', 4, 'G'), at('B', 4, 'G'), at('C', 4, 'G'), at('A', 5, 'G')], [0, 4, -2, 10]);
  assert.deepEqual([at('G', 2, 'F'), at('D', 3, 'F'), at('C', 4, 'F')], [0, 4, 10]);
  assert.equal(at('C', 6, 'G', true), 5); // under an 8va: an octave lower
  assert.deepEqual([at('C', 2, 'G'), at('C', 7, 'F')], [-16, 31]); // far off the staff: its place all the same
  assert.deepEqual(['G', 'F', 'C3', 'C4', 'G8'].map((clef) => at('C', 4, clef)), [-2, 10, 4, 6, 5]);
  assert.deepEqual([at('F', 3, 'C3'), at('G', 4, 'C3'), at('D', 3, 'C4'), at('E', 3, 'G8'), at('E', 4, 'G8')], [0, 8, 0, 0, 7]);
  // the contrabass's clef: a bass staff, its notes written an octave above where they sound
  assert.equal(BOTTOM_LINE.F8, BOTTOM_LINE.F);
  assert.deepEqual([at('G', 2, 'F8'), at('E', 2, 'F8')], [0, -2]);
});

// new: the contrabass's lowest string, in a staff built for it
test('in a staff of the contrabass E1 (28) stands on the first ledger line below the bass staff', () => {
  const score = staff('F8', [[0, 28, 1], [1, 31, 1]]);
  const bar = engraveBar(score, 0).staves[0];
  assert.deepEqual([bar.clef, bar.clefChanged, bar.ottava], ['F8', false, 0]);
  assert.deepEqual(chordsOf(main(bar)).map((c) => c.notes.map((n) => n.pos)), [[-2], [0]]); // written E2 and G2: the first ledger line below the staff, and the bottom line
});

// there: 'a bar of a part of one staff: one staff, in the part's clef from the first bar to the last'
test('a bar of a part of one staff: one staff, in the part\'s clef from the first bar to the last', () => {
  const viola = staff('C3', [[0, 60], [1, 62], [2, 55, 1.9], [4, 72, 3.9]]);
  const bars = [0, 1].map((bi) => engraveBar(viola, bi));
  assert.deepEqual(bars.map((b) => b.staves.length), [1, 1]);
  assert.deepEqual(bars.map((b) => [b.staves[0].clef, b.staves[0].clefChanged, b.staves[0].ottava]), [['C3', false, 0], ['C3', false, 0]]);
  assert.deepEqual(chordsOf(main(bars[0].staves[0])).map((c) => [c.type, c.notes.map((n) => n.pos)]), [['quarter', [4]], ['quarter', [5]], ['half', [1]]]); // C4, D4, G3
  assert.deepEqual(chordsOf(main(bars[1].staves[0])).map((c) => [c.type, c.notes.map((n) => n.pos)]), [['whole', [11]]]); // C5: a line above the staff
  assert.equal(bars[0].timeSig, true);
  // a guitar's: the treble clef an octave down; a cello's: the bass clef; the piano's two staves as ever
  const guitar = engraveBar(staff('G8', [[0, 52]]), 0).staves[0];
  assert.equal(guitar.clef, 'G8');
  assert.deepEqual(chordsOf(main(guitar)).map((c) => c.notes[0].pos), [0]); // E3, on the bottom line
  assert.equal(engraveBar(staff('F', [[0, 48]]), 0).staves[0].clef, 'F');
  assert.equal(engraveBar(grand([rh(0, 72)]), 0).staves.length, 2);
});

// there: 'a bar: where it begins, its beats, and whether its number of beats is written'
test('a bar: where it begins, its beats, and whether its time signature is written', () => {
  const bars = barsOf([[0, 4, 4], [1920, 3, 4]], [], 480, 1920 + 2 * 1440);
  const score = grand([rh(0, 72), rh(4, 72), rh(7, 72)], bars);
  const drawn = [0, 1, 2].map((bi) => engraveBar(score, bi));
  assert.deepEqual(drawn.map((b) => [b.tick, b.n, b.timeSig, b.sig]), [[0, 4, true, [4, 4]], [4 * DIV, 3, true, [3, 4]], [7 * DIV, 3, false, [3, 4]]]);
  assert.equal(drawn[0].staves.length, 2);
});

// there: 'a stem goes away from the note farthest from the middle line; down from the middle line itself'
test('a stem goes away from the note farthest from the middle line; down from the middle line itself', () => {
  // A4, B4 (the middle line), C5, and C4 with A5 (as far below as above); then C4 E4, and E5 G5
  const score = grand([rh(0, 69), rh(1, 71), rh(2, 72), rh(3, 60), rh(3, 81), rh(4, 60), rh(4, 64), rh(5, 76), rh(5, 79)]);
  assert.deepEqual(upper(score, 0).runs.map((run) => run.up), [true, false, false, false]);
  assert.deepEqual(upper(score, 1).runs.map((run) => run.up), [true, false]);
  assert.deepEqual(chordsOf(upper(score, 0))[3].notes.map((n) => n.pos), [-2, 10]); // a chord's notes from the lowest up
});

// there: 'eighths and 16ths that follow each other inside one beat share a beam; ...'
test('eighths and 16ths that follow each other inside one beat share a beam; a quarter does not; another beat begins another', () => {
  const score = grand([rh(0, 72, 0.5), rh(0.5, 74, 0.5), rh(1, 76, 1), rh(2, 72, 0.25), rh(2.25, 74, 0.25), rh(2.5, 76, 0.25), rh(2.75, 77, 0.25), rh(3, 79, 0.5), rh(3.5, 77, 0.5)]);
  const runs = upper(score, 0).runs;
  assert.deepEqual(runs.map((run) => [run.beamed, run.chords.map((c) => c.flags)]), [[true, [1, 1]], [false, [0]], [true, [2, 2, 2, 2]], [true, [1, 1]]]);
  assert.deepEqual(runs.map((run) => run.chords[0].tick), [0, DIV, 2 * DIV, 3 * DIV]);
  assert.deepEqual(runs[2].chords.map((c) => [c.tick, c.dur, c.type]), [[240, 30, '16th'], [270, 30, '16th'], [300, 30, '16th'], [330, 30, '16th']]);
});

// there: 'a note with a flag that has no neighbour to share a beam with stands alone'
test('a note with a flag that has no neighbour to share a beam with stands alone', () => {
  // a dotted quarter and an eighth, in the second bar
  const score = grand([rh(0, 72), rh(4, 72, 1.5), rh(5.5, 74, 0.5), lh(4, 48)]);
  const runs = upper(score, 1).runs;
  assert.deepEqual(runs.map((run) => [run.beamed, run.chords.map((c) => [c.type, c.dots, c.flags])]), [[false, [['quarter', 1, 0]]], [false, [['eighth', 0, 1]]]]);
});

// there: 'a triplet of eighths is one beam and needs no bracket; a triplet with a quarter does'
test('a triplet of eighths is one beam and needs no bracket; a triplet with a quarter does', () => {
  const third = 1 / 3;
  const score = grand([rh(0, 72, third), rh(third, 74, third), rh(2 * third, 76, third), rh(1, 77, 1), rh(2, 72, 2 * third), rh(2 + 2 * third, 74, third), rh(3, 76, 0.9)]);
  const voice = upper(score, 0);
  assert.deepEqual(voice.runs.map((run) => [run.beamed, run.chords.map((c) => c.flags)]), [[true, [1, 1, 1]], [false, [0]], [false, [0]], [false, [1]], [false, [0]]]);
  assert.deepEqual(voice.tuplets, [
    { number: 3, from: 0, to: DIV, up: false, bracket: false },
    { number: 3, from: 2 * DIV, to: 3 * DIV, up: false, bracket: true },
  ]);
  assert.deepEqual(voice.runs[2].chords.map((c) => [c.tick, c.dur, c.type]), [[240, 80, 'quarter']]); // two of the three: written as a quarter
});

// there: 'an accidental where the note on a line or in a space changes in the bar, as the MusicXML writer has it'
test('an accidental where the note on a line or in a space changes in the bar', () => {
  // as they are spelled: F#4 F#4 F#4 F4 | Gb4 F4 C#4 Db4
  const score = grand([66, 66, 66, 65, 66, 65, 61, 61].map((pitch, k) => rh(k, pitch)));
  const accidentals = (bi) => chordsOf(upper(score, bi)).map((c) => c.notes[0].acc);
  assert.deepEqual(accidentals(0), [1, null, null, 0]); // said once; a natural where it is taken back
  assert.deepEqual(accidentals(1), [-1, null, 1, -1]); // a new bar begins anew: F is plain again without a sign
  assert.deepEqual(chordsOf(upper(score, 0)).map((c) => c.notes[0].column), [0, null, null, 0]);
});

// there: 'accidentals a sixth or less apart stand in columns'
test('accidentals a sixth or less apart stand in columns', () => {
  const score = grand([rh(0, 66), rh(0, 73), rh(4, 66), rh(4, 78)]); // F#4 with C#5; F#4 with F#5
  assert.deepEqual(chordsOf(upper(score, 0))[0].notes.map((n) => [n.pos, n.acc, n.column]), [[1, 1, 1], [5, 1, 0]]); // the upper next to its note, the lower a column further left
  assert.deepEqual(chordsOf(upper(score, 1))[0].notes.map((n) => [n.pos, n.acc, n.column]), [[1, 1, 0], [8, 1, 0]]);
});

// there: 'of two notes a step apart one stands aside: the upper with a stem up, the lower with a stem down'
test('of two notes a step apart one stands aside: the upper with a stem up, the lower with a stem down', () => {
  const score = grand([rh(0, 60), rh(0, 62), rh(1, 71), rh(1, 72), rh(2, 60), rh(2, 62), rh(2, 64)]); // C4 D4; B4 C5; C4 D4 E4
  const voice = upper(score, 0);
  assert.deepEqual(voice.runs.map((run) => run.up), [true, false, true]);
  assert.deepEqual(chordsOf(voice).map((c) => c.notes.map((n) => n.aside)), [[false, true], [true, false], [false, true, false]]);
});

// there: 'rests: their values where a hand is silent, a bar's rest where it has nothing in the bar'
test('rests: their values where a hand is silent, a bar\'s rest where it has nothing in the bar', () => {
  const score = grand([rh(0, 72), rh(4, 72, 1.5), rh(5.5, 74, 0.5), lh(4, 48)]);
  const [high, low] = engraveBar(score, 0).staves;
  assert.deepEqual(main(high).rests, [
    { tick: DIV, dur: DIV, type: 'quarter', dots: 0, measure: false, off: 0 },
    { tick: 2 * DIV, dur: 2 * DIV, type: 'half', dots: 0, measure: false, off: 0 },
  ]);
  assert.deepEqual(low.voices.length, 1);
  assert.deepEqual(main(low).rests, [{ tick: 0, dur: 4 * DIV, type: null, dots: 0, measure: true, off: 0 }]);
  assert.deepEqual(main(low).runs, []);
  assert.deepEqual(main(low).tuplets, []);
});

// there: 'a chord written in two pieces is tied, and its accidental is not said again'
test('a chord written in two pieces is tied, and its accidental is not said again', () => {
  const score = grand([rh(0, 72), rh(3.5, 66, 1.5), rh(5, 72)]); // F#4 from the last eighth of the bar into the next
  const last = chordsOf(upper(score, 0)).at(-1), first = chordsOf(upper(score, 1))[0];
  assert.deepEqual([last.tick, last.type, last.tied, last.notes[0].acc], [3.5 * DIV, 'eighth', true, 1]);
  assert.deepEqual([first.tick, first.type, first.tied, first.notes[0].acc], [4 * DIV, 'quarter', false, null]);
});

// there: 'under an 8va the notes stand an octave lower'
test('under an 8va the notes stand an octave lower', () => {
  const score = grand([rh(0, 96), rh(1, 84), rh(4, 72)]); // C7 and C6; then C5
  const bars = [0, 1].map((bi) => engraveBar(score, bi).staves[0]);
  assert.deepEqual(bars.map((s) => s.ottava), [1, 0]);
  assert.deepEqual(chordsOf(main(bars[0])).map((c) => c.notes[0].pos), [12, 5]);
  assert.deepEqual(chordsOf(main(bars[1])).map((c) => c.notes[0].pos), [5]);
});

// there: 'a staff's clef, and where it changes'
test('a staff\'s clef, and where it changes', () => {
  const score = grand([lh(0, 48), lh(4, 60), lh(5, 71), rh(0, 84), rh(4, 84)]); // the left hand goes up to middle C and B4
  const low = [0, 1].map((bi) => engraveBar(score, bi).staves[1]);
  assert.deepEqual(low.map((s) => [s.clef, s.clefChanged]), [['F', false], ['G', true]]);
  assert.deepEqual(chordsOf(main(low[1])).map((c) => c.notes[0].pos), [-2, 4]);
  assert.deepEqual([0, 1].map((bi) => engraveBar(score, bi).staves[0]).map((s) => [s.clef, s.clefChanged]), [['G', false], ['G', false]]);
  assert.equal(chordsOf(upper(score, 0))[0].notes[0].pos, 12); // C6: two lines above the staff
});

// there: 'a fermata on the chord the map names; a note's name where it has one' (the fermata is not here)
test('a note\'s key is the id of its note', () => {
  const notes = [69, 71, 72].map((pitch, k) => Object.freeze({ id: `2:${k + 10}`, tick: k * 480, dur: 432, pitch, seconds: k }));
  const bars = bars44(1);
  const score = grandStaffOf(notes.map((n) => ({ ...n, hand: 'right' })), bars, spelled(notes, bars));
  assert.deepEqual(chordsOf(upper(score, 0)).map((c) => c.notes[0].key), ['2:10', '2:11', '2:12']);
  // and in a staff built for the contrabass, a note written an octave up keeps the id of the note it is
  const bass = staffOf([Object.freeze({ id: '5:3', tick: 0, dur: 480, pitch: 28, seconds: 0 })], bars, undefined, 'F8');
  assert.deepEqual(chordsOf(main(engraveBar(bass, 0).staves[0])).map((c) => c.notes.map((n) => n.key)), [['5:3']]);
});

// there: 'the bars that are seen, and one either side' (their seconds are here file ticks)
test('the bars that are seen, and one either side', () => {
  const barTicks = [480, 2400, 4320, 6240, 8160]; // when each bar begins
  assert.deepEqual(barsSeen(barTicks, 2900, 4800), [0, 3]);
  assert.deepEqual(barsSeen(barTicks, -2400, 240), [0, 1]); // a span before the first bar
  assert.deepEqual(barsSeen(barTicks, 0, 48000), [0, 4]);
  assert.deepEqual(barsSeen(barTicks, 24000, 28800), [3, 4]); // after the last
  // a span that ends exactly on a bar line has that bar in sight, and the one after it; one that ends
  // a tick before it has not that bar's next
  assert.deepEqual(barsSeen(barTicks, 2500, 4320), [0, 3]);
  assert.deepEqual(barsSeen(barTicks, 2500, 4319), [0, 2]);
  assert.deepEqual(barsSeen(barTicks, 4320, 4320), [0, 3]); // a span of no length on a bar line: the bar before it too
  assert.deepEqual(barsSeen(barTicks, 4321, 4321), [1, 3]);
  assert.deepEqual(barsSeen([480], 0, 100), [0, 0]); // one bar
  assert.deepEqual(barsSeen([], 0, 100), [0, -1]); // none: an empty range, which nothing is drawn in
});

// there: 'a rest in a triplet is printed, and the triplet then needs its bracket'
test('a rest in a triplet is printed, and the triplet then needs its bracket', () => {
  const third = 1 / 3;
  const score = grand([rh(third, 74, third), rh(2 * third, 76, third), rh(1, 77, 0.9)]);
  const voice = upper(score, 0);
  assert.deepEqual(voice.rests[0], { tick: 0, dur: DIV / 3, type: 'eighth', dots: 0, measure: false, off: 0 });
  assert.deepEqual(voice.runs[0].chords.map((c) => c.tick), [DIV / 3, (2 * DIV) / 3]);
  assert.equal(voice.runs[0].beamed, true);
  assert.deepEqual(voice.tuplets, [{ number: 3, from: 0, to: DIV, up: false, bracket: true }]);
});

// there: 'a dotted eighth has an eighth's flag and shares its beam with the 16th after it'
test('a dotted eighth has an eighth\'s flag and shares its beam with the 16th after it', () => {
  const score = grand([rh(0, 72, 0.75), rh(0.75, 74, 0.25), rh(1, 76, 1)]);
  const runs = upper(score, 0).runs;
  assert.deepEqual(runs[0].chords.map((c) => [c.type, c.dots, c.flags]), [['eighth', 1, 1], ['16th', 0, 2]]);
  assert.equal(runs[0].beamed, true);
});

// there: 'over an 8vb the notes stand an octave higher: the lower staff's lowest notes'
test('over an 8vb the notes stand an octave higher: the lower staff\'s lowest notes', () => {
  const score = grand([rh(0, 72), lh(0, 21), lh(0, 33), rh(4, 72), lh(4, 36)]); // A0 and A1; then C2
  const bars = [0, 1].map((bi) => engraveBar(score, bi).staves[1]);
  assert.deepEqual(bars.map((s) => s.ottava), [-1, 0]);
  assert.deepEqual(chordsOf(main(bars[0])).map((c) => c.notes.map((n) => n.pos)), [[-6, 1]]); // written A1 and A2
  assert.deepEqual(chordsOf(main(bars[1])).map((c) => c.notes[0].pos), [-4]);
  assert.equal(engraveBar(score, 0).staves[0].ottava, 0);
  assert.equal(staffPos({ step: 'A', octave: 0 }, 'F', -1), -6);
});

// there: 'a fermata stands on the first piece of a chord only; an 8va of the upper staff is not the lower staff's' (the second half)
test('an 8va of the upper staff is not the lower staff\'s', () => {
  const score = grand([rh(0, 96), rh(1, 84), lh(0, 48), rh(4, 72)]);
  const low = engraveBar(score, 0).staves[1];
  assert.equal(low.ottava, 0);
  assert.deepEqual(chordsOf(main(low)).map((c) => c.notes[0].pos), [3]); // C3 where it always is
});

// there: 'a bar in eighths: its metre is said where count or metre change, and the three eighths of a beat share a beam'
test('a bar in eighths: its metre is said where it changes, and the three eighths of a beat share a beam', () => {
  const bars = barsOf([[0, 6, 8], [2880, 2, 4]], [], 480, 2880 + 960);
  const eighths = [0, 1, 2, 3, 4, 5].map((k) => [k / 2, 72 + (k % 3), 0.5]);
  const score = staff('G', [...eighths, [3, 72, 2.9], [6, 72, 1.9]], bars);
  const drawn = [0, 1, 2].map((bi) => engraveBar(score, bi));
  assert.deepEqual(drawn.map((b) => [b.n, b.dotted, b.timeSig]), [[2, true, true], [2, true, false], [2, false, true]]);
  const runs = drawn[0].staves[0].voices[0].runs;
  assert.deepEqual(runs.map((r) => [r.beamed, r.chords.length]), [[true, 3], [true, 3]]);
  assert.deepEqual(runs[0].chords.map((c) => [c.type, c.dots, c.flags]), [['eighth', 0, 1], ['eighth', 0, 1], ['eighth', 0, 1]]);
  // the note that fills the second bar: a dotted half
  assert.deepEqual(drawn[1].staves[0].voices[0].runs[0].chords.map((c) => [c.type, c.dots]), [['half', 1]]);
});

// there: 'a bar over two: its metre is said where it changes, though the beats are as many; a dotted whole fills 3/2'
test('a bar over two: its time signature is said where it changes, though the beats are as many; a dotted whole fills 3/2', () => {
  const bars = barsOf([[0, 4, 4], [1920, 2, 2], [5760, 3, 2], [8640, 6, 4]], [], 480, 11520);
  const score = staff('G', [[0, 72, 3.9], [4, 74, 3.9], [8, 76, 3.9], [12, 77, 6], [18, 79, 6]], bars);
  const drawn = [0, 1, 2, 3, 4].map((bi) => engraveBar(score, bi));
  assert.deepEqual(drawn.map((b) => [b.n, b.half, b.dotted, b.timeSig]), [[4, false, false, true], [4, true, false, true], [4, true, false, false], [6, true, false, true], [6, false, false, true]]);
  const chords = (b) => b.staves.flatMap((s) => s.voices.flatMap((v) => v.runs.flatMap((r) => r.chords.map((c) => [c.type, c.dots, c.tied]))));
  assert.deepEqual(chords(drawn[3]), [['whole', 1, false]]);
  assert.deepEqual(chords(drawn[4]), [['whole', 0, true], ['half', 0, false]]);
});

// there: 'the runs of the score row are the beams the score maker works out: a half bar of eighths in 4/4, the groups of 7/8'
test('the runs are the beams the score maker works out: a half bar of eighths in 4/4, the groups of 7/8', () => {
  const bars = barsOf([[0, 4, 4], [1920, 7, 8]], [], 480, 1920 + 1680);
  const list = [...Array.from({ length: 8 }, (_, k) => [k / 2, 72 + (k % 5), 0.45]), ...Array.from({ length: 7 }, (_, k) => [4 + k / 2, 72 + (k % 5), 0.45])];
  const runs = (score, bi) => engraveBar(score, bi).staves[0].voices[0].runs.map((r) => [r.beamed, r.chords.length]);
  const plain = staff('G', list, bars);
  assert.deepEqual(runs(plain, 0), [[true, 4], [true, 4]]);
  assert.deepEqual(engraveBar(plain, 1).group, '3+2+2'); // the grouping this program gives 7/8: threes first
  assert.deepEqual(runs(plain, 1), [[true, 3], [true, 2], [true, 2]]);
  // the grouping of there, 2+2+3, as a bar can be given it
  const again = staff('G', list, plain.bars.map((b, bi) => (bi === 1 ? { ...b, group: '2+2+3' } : b)));
  assert.deepEqual(runs(again, 1), [[true, 2], [true, 2], [true, 3]]);
});

// there: 'in a key the accidentals go by the signature: none on a note of it, a natural on one that leaves it; the bar says its key ...'
test('in a key the accidentals go by the signature; the bar says its key and whether it is written', () => {
  // three bars; two sharps in the first, none from the second on
  const bars = barsOf([[0, 4, 4]], [[0, 2, false], [1920, 0, false]], 480, 3 * 1920);
  const score = staff('G', [[0, 66], [1, 65], [2, 65], [3, 66], [4, 66], [5, 65], [8, 60]], bars);
  const signs = (bi) => chordsOf(upper(score, bi)).map((chord) => chord.notes[0].acc);
  assert.deepEqual(signs(0), [null, 0, null, 1]); // F sharp (the signature's), F natural, F again, F sharp again
  assert.deepEqual(signs(1), [1, 0]); // without a signature the F sharp has its sign
  assert.deepEqual([0, 1, 2].map((bi) => { const { key, keyShown } = engraveBar(score, bi); return [key, keyShown]; }), [[2, true], [0, true], [0, false]]);
  // a score without a key: nothing is written of one
  const plain = staff('G', [[0, 66], [4, 66]]);
  assert.deepEqual([0, 1].map((bi) => { const { key, keyShown } = engraveBar(plain, bi); return [key, keyShown]; }), [[0, false], [0, false]]);
});

// there: 'after the review: the row has the signs MuseScore shows after a tie over the bar line and on two notes of a chord that share a line'
test('the signs after a tie over the bar line, and on two notes of a chord that share a line', () => {
  const sharp = barsOf([[0, 4, 4]], [[0, 1, false]], 480, 2 * 1920);
  // F natural held over the bar line, then F sharp: the sharp is said again
  const tied = staff('G', [[0, 62], [1, 64], [2, 66], [3, 65, 2.9], [7, 66]], sharp);
  assert.deepEqual(chordsOf(upper(tied, 1)).map((chord) => chord.notes[0].acc), [null, 1]);
  // B flat and B natural struck together (one flat): both signs, in two columns, and one head aside
  const flat = barsOf([[0, 4, 4]], [[0, -1, false]], 480, 1920);
  const [chord] = chordsOf(upper(staff('G', [[0, 70, 0.9], [0, 71, 0.9]], flat), 0));
  assert.deepEqual(chord.notes.map((n) => [n.acc, n.column]).sort((a, b) => a[0] - b[0]), [[-1, 1], [0, 0]]);
  assert.equal(chord.notes[0].pos, chord.notes[1].pos);
  assert.equal(chord.notes.filter((n) => n.aside).length, 1);
});

// there: 'a part of one staff whose clef changes: the bar says its clef and that it is another'
test('a part of one staff whose clef changes: the bar says its clef and that it is another', () => {
  const score = staff(null, [[0, 43, 0.5], [4, 60, 0.5], [5, 74, 0.5], [8, 45, 0.5]], bars44(3));
  assert.deepEqual([0, 1, 2].map((bi) => { const [one] = engraveBar(score, bi).staves; return [one.clef, one.clefChanged]; }), [['F', false], ['G', true], ['F', true]]);
});

// there: 'a short note alone among longer ones on a beam: its hook points in the row the way the file says' (the MusicXML it was compared with is not here: the hooks it wrote, forward on the first 16th, back on the second, are written in)
test('a short note alone among longer ones on a beam: its hook points the way the file says', () => {
  // a bar of 6/8: an eighth, a 16th, a dotted eighth in the first beat (the 16th stands on an even place of its own length); then a dotted eighth, a 16th, an eighth
  const bars = barsOf([[0, 6, 8]], [], 480, 1440);
  const score = staff('G', [[0, 72, 0.5], [0.5, 74, 0.25], [0.75, 76, 0.75], [1.5, 77, 0.75], [2.25, 79, 0.25], [2.5, 81, 0.5]], bars);
  const chords = main(engraveBar(score, 0).staves[0]).runs.filter((run) => run.beamed).flatMap((run) => run.chords);
  assert.deepEqual(chords.map((chord) => chord.type), ['eighth', '16th', 'eighth', 'eighth', '16th', 'eighth']);
  assert.deepEqual(chords.map((chord) => (chord.type === '16th' ? (chord.ahead ? 'ahead' : 'back') : null)), [null, 'ahead', null, null, 'back', null]);
});

// there: 'a note beyond the room its staff has in the score row is drawn an octave nearer, and says so'
test('a note beyond the room its staff has is drawn an octave nearer, and says so', () => {
  assert.deepEqual([ROW_LOW, ROW_HIGH], [-7, 15]);
  // the left hand's octave C1 to C2 under a right hand's A6; then notes well inside
  const score = grand([rh(0, 93), lh(0, 24), lh(0, 36), rh(4, 72), lh(4, 48)]);
  const as = (bar, si) => chordsOf(main(bar.staves[si])).map((chord) => chord.notes.map((n) => [n.pos, n.octave ?? 0]));
  const plain = engraveBar(score, 0), fitted = withinRow(plain);
  assert.deepEqual([as(plain, 0), as(plain, 1)], [[[[17, 0]]], [[[-11, 0], [-4, 0]]]]);
  assert.deepEqual([as(fitted, 0), as(fitted, 1)], [[[[10, 1]]], [[[-4, -1], [-4, 0]]]]); // (A6 where A5 stands; C1 where C2 stands, beside the C2 that is played with it)
  assert.deepEqual(as(plain, 1), [[[-11, 0], [-4, 0]]]); // (the bar that was given is as it was)
  assert.deepEqual(withinRow(engraveBar(score, 1)), engraveBar(score, 1)); // nothing beyond: the same bar
  // the sides that face the other staff of a grand staff are left alone: a right hand's note far below its staff, a left hand's far above
  const inner = withinRow(engraveBar(grand([rh(0, 40, 0.9), lh(0, 84, 0.9), rh(4, 72, 0.9), lh(4, 48, 0.9)]), 0));
  assert.ok(inner.staves.every((one) => chordsOf(main(one)).every((chord) => chord.notes.every((n) => n.octave === undefined))));
  // a staff of its own has both of its sides
  const part = staff('F', [[0, 24, 0.5], [1, 96, 0.5], [4, 60, 0.5]]);
  // (C1, an octave nearer; C7 in the bass clef, three octaves nearer: as many as bring it into the room, with room for its figure)
  assert.deepEqual(chordsOf(main(withinRow(engraveBar(part, 0)).staves[0])).map((chord) => chord.notes.map((n) => [n.pos, n.octave])), [[[-4, -1]], [[10, 3]]]);
  // notes that are different notes stay different: F1, E1, D1, C1 in the lower staff
  const four = withinRow(engraveBar(grand([rh(0, 72, 0.9), lh(0, 29, 0.4), lh(1, 28, 0.4), lh(2, 26, 0.4), lh(3, 24, 0.4), rh(4, 72, 0.9), lh(4, 48, 0.9)]), 0));
  assert.deepEqual(chordsOf(main(four.staves[1])).map((chord) => chord.notes[0].pos), [-1, -2, -3, -4]);
});

// ---------- what a file's bars ask of the engraver, which that score maker had not (new) ----------

test('a bar cut short by a time signature inside it: engraved, no time signature of its own, the new one at the bar after it', () => {
  // 4/4 for a bar and 1080 ticks, then 3/4: the second bar is cut short (n 2.25) and keeps the file's 4/4
  const bars = barsOf([[0, 4, 4], [3000, 3, 4]], [], 480, 3000 + 1440);
  assert.deepEqual(bars.map((b) => [b.n, b.sig]), [[4, [4, 4]], [2.25, [4, 4]], [3, [3, 4]]]);
  const score = staff('G', [[0, 72, 1], [4, 74, 1], [5, 76, 1.5], [6.25, 77, 1], [7.25, 79, 1]], bars);
  let drawn;
  assert.doesNotThrow(() => { drawn = bars.map((_, bi) => engraveBar(score, bi)); });
  assert.deepEqual(drawn.map((b) => [b.timeSig, b.sig]), [[true, [4, 4]], [false, [4, 4]], [true, [3, 4]]]);
  assert.equal(drawn[1].n, 2.25);
  assert.equal(drawn[1].tick, bars[1].start);
  // the same in a grand staff
  const both = grand([rh(0, 72, 1), lh(4, 48, 1)], bars);
  assert.deepEqual(bars.map((_, bi) => engraveBar(both, bi).timeSig), [true, false, true]);
});

// the rule of timeSig: written at the first bar, and wherever a bar's file signature differs from the
// one before it; nowhere else. Each case below fails if engraveBar compares anything else (the score's
// figure timeSigOf, the bar's n or kind) or leaves out the first bar or the comparison.
const shown = (score, bars) => bars.map((_, bi) => engraveBar(score, bi)).map((b) => [b.timeSig, b.sig]);
test('a time signature is shown at the first bar and where the file\'s signature differs from the bar before\'s: a cut first bar shows it too', () => {
  // the first bar cut short by a 3/4 at 1080 (n 2.25): it is the first bar, so it shows 4/4; the next shows 3/4
  // (fails if the first bar is left out of the rule, or if a cut bar is never given one)
  const bars = barsOf([[0, 4, 4], [1080, 3, 4]], [], 480, 1080 + 1440);
  assert.deepEqual(bars.map((b) => [b.n, b.sig]), [[2.25, [4, 4]], [3, [3, 4]]]);
  assert.deepEqual(shown(staff('G', [[0, 72, 2], [2.25, 74, 1]], bars), bars), [[true, [4, 4]], [true, [3, 4]]]);
});

test('a cut bar that is the first of its own signature shows it, and so does the bar after it', () => {
  // 4/4, then 3/4 at 1920, then 2/4 at 2400: the 3/4 bar is cut to one beat, and is the first of 3/4
  // (fails if a cut bar shows none by its being cut, e.g. a rule that looks at n; or if the bar after does not compare to the cut bar's sig)
  const bars = barsOf([[0, 4, 4], [1920, 3, 4], [2400, 2, 4]], [], 480, 2400 + 960);
  assert.deepEqual(bars.map((b) => [b.n, b.sig]), [[4, [4, 4]], [1, [3, 4]], [2, [2, 4]]]);
  assert.deepEqual(shown(staff('G', [[0, 72, 4], [4, 74, 1]], bars), bars), [[true, [4, 4]], [true, [3, 4]], [true, [2, 4]]]);
});

test('the same signature said again inside a bar shows nothing anywhere', () => {
  // 4/4 and a 4/4 at 3000: the bar in the middle is cut short and has the signature of the bar before it, as does the bar after it;
  // this is the rule's plain consequence (the file's signature did not change)
  // (fails if the rule compared bars by their start or kind instead of their signature)
  const bars = barsOf([[0, 4, 4], [3000, 4, 4]], [], 480, 3000 + 1920);
  assert.deepEqual(bars.map((b) => b.sig), [[4, 4], [4, 4], [4, 4]]);
  assert.deepEqual(shown(staff('G', [[0, 72, 4], [6.25, 74, 1]], bars), bars).map((x) => x[0]), [true, false, false]);
});

test('a regrouped bar of the same signature shows no time signature', () => {
  // there: 'a bar tapped in eighths as it is drawn' (its grouping text is not kept here, only what is said of the signature)
  // (fails if the grouping, or the score's figure for the bar, counted in the comparison)
  const bars = barsOf([[0, 7, 8]], [], 480, 2 * 1680).map((b, bi) => (bi === 1 ? { ...b, group: '2+2+3' } : b));
  const drawn = [0, 1].map((bi) => engraveBar(staff('G', [[0, 72, 3.5], [3.5, 74, 3.5]], bars), bi));
  assert.deepEqual(drawn.map((b) => [b.group, b.timeSig]), [['3+2+2', true], ['2+2+3', false]]);
});

test('a bar of 2/1 says 2/1, as the file has it', () => {
  const bars = barsOf([[0, 2, 1]], [], 480, 2 * 3840);
  const score = staff('G', [[0, 72, 8]], bars);
  const drawn = engraveBar(score, 0);
  assert.deepEqual([drawn.sig, drawn.timeSig, drawn.n], [[2, 1], true, 8]);
  assert.equal(engraveBar(score, 1).timeSig, false);
});

test('what is handed out cannot change the bar: its sig is a copy and the table of clefs is frozen', () => {
  const score = staff('G', [[0, 72, 1]]);
  engraveBar(score, 0).sig.push(99);
  assert.deepEqual(engraveBar(score, 0).sig, [4, 4]);
  assert.deepEqual(score.bars[0].sig, [4, 4]);
  assert.ok(Object.isFrozen(BOTTOM_LINE));
});

test('a bar of 7/16 says 7/16, as the file has it, though it is written in eighths', () => {
  const bars = barsOf([[0, 7, 16]], [], 480, 840 * 2);
  const score = staff('G', [[0, 72, 0.25], [0.25, 74, 0.25], [0.5, 76, 0.5]], bars);
  const drawn = engraveBar(score, 0);
  assert.deepEqual([drawn.sig, drawn.timeSig, drawn.n], [[7, 16], true, 7]);
  assert.deepEqual(engraveBar(score, 1).sig, [7, 16]);
  assert.equal(engraveBar(score, 1).timeSig, false);
});

test('a score of rests alone: a bar\'s rest in every bar of every staff', () => {
  const bars = bars44(2);
  for (const score of [staffOf([], bars, new Map(), 'G'), staffOf([], bars, new Map(), 'F8'), staffOf([], bars, new Map(), null), grandStaffOf([], bars, new Map())]) {
    assert.equal(score.error, undefined);
    for (const bi of [0, 1]) {
      const drawn = engraveBar(score, bi);
      assert.equal(drawn.staves.length, score.staffCount);
      for (const one of drawn.staves) {
        assert.deepEqual(one.voices.map((v) => [v.main, v.runs, v.tuplets]), [[true, [], []]]);
        assert.deepEqual(main(one).rests, [{ tick: bi * 4 * DIV, dur: 4 * DIV, type: null, dots: 0, measure: true, off: 0 }]);
      }
      assert.deepEqual(withinRow(drawn), drawn);
    }
  }
});

test('whatever the piece, every bar of a staff in every clef and of a grand staff is engraved: nothing thrown, every place a number', () => {
  const random = seeded(20261215);
  const clefs = ['G', 'F', 'C3', 'F8', null];
  for (let k = 0; k < 300; k++) {
    const { timeSigs, ppq, length, notes } = randomPiece(random);
    const keySigs = k % 3 ? [] : [[0, (k % 15) - 7, false], [Math.floor(length / 2), ((k * 7) % 15) - 7, true]];
    const bars = barsOf(timeSigs, keySigs, ppq, length);
    const given = notes.map((note) => Object.freeze({ ...note, seconds: note.tick / ppq / 2 }));
    const names = spelled(given, bars);
    for (const [what, score] of [...clefs.map((clef) => [`a staff in ${clef}`, staffOf(given, bars, names, clef)]), ['a grand staff', grandStaffOf(given, bars, names)]]) {
      const said = `piece ${k}, ${what}: ${JSON.stringify({ timeSigs, keySigs, ppq, length })}`;
      assert.equal(score.error, undefined, said);
      bars.forEach((bar, bi) => {
        let drawn;
        assert.doesNotThrow(() => { drawn = withinRow(engraveBar(score, bi)); }, `${said}, bar ${bi + 1}`);
        assert.equal(drawn.tick, bar.start, said);
        assert.deepEqual(drawn.sig, bar.sig, said);
        assert.equal(drawn.staves.length, score.staffCount, said);
        // the rule in its words: the first bar, or a file signature unlike the one before it
        const first = bi === 0, unlike = !first && (bars[bi - 1].sig[0] !== bar.sig[0] || bars[bi - 1].sig[1] !== bar.sig[1]);
        assert.equal(drawn.timeSig, first || unlike, said);
        for (const one of drawn.staves) {
          assert.ok(one.voices.length === 1 && one.voices[0].main, said);
          for (const chord of one.voices[0].runs.flatMap((run) => run.chords)) {
            assert.ok(chord.tick >= bar.start && chord.tick < bar.start + bar.n * DIV, `${said}, bar ${bi + 1}: a chord at ${chord.tick}`);
            assert.ok(chord.notes.every((n, j) => Number.isFinite(n.pos) && typeof n.key === 'string' && (j === 0 || chord.notes[j - 1].pos <= n.pos)), `${said}, bar ${bi + 1}`);
          }
        }
      });
    }
  }
});
