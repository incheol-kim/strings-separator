// The exact notes of a MIDI file as a score writes them: the bars of the file and its two kinds of
// ticks, the notes of a staff moved to the grid as one voice, and the values, ties, rests and triplets
// they are written in; the names of the notes and their accidentals, the beams, the clefs and the
// octave lines, the two staves of a grand staff, and the score of a staff that the engraver
// (engrave.js) draws a bar of. No document here, so that it is tested with node --test
// (web-tests/notation.test.js). Nothing here changes what it is given: the grid is only how the notes
// are written, the file's notes stay as they are.
//
// Two kinds of ticks. A file tick is the file's own (ppq to a quarter note). A score tick is a
// 120th (DIV) of a beat of the bar's own kind: a quarter in a bar over 4 or over 2, a dotted quarter
// in 6/8, 9/8 and 12/8, an eighth in 5/8, 7/8 and the other bars over 8. A bar's `start` is the sum
// of the beats before it times DIV, so that a score tick measures no time across bars of different
// kinds: toScore and toFile go from one to the other bar by bar.
//
// The note values and notate, the names, the accidentals, the beams, the clefs and octave lines,
// splitHands and barVoices are the score maker's of Played MIDI to MusicXML (tools/score_lib.mjs),
// as they were there. That score maker first finds the beats and the bar lines of a free performance
// and moves its notes to them; here the file says where its bars are and its ticks are exact, so what
// stands in the place of that is new: barsOf, toScore, toFile and voiced, and spelled, staffOf and
// grandStaffOf, which put a staff's score together.

// A beat is 120 score ticks, so that its 16th (S), its triplet eighth (T), its eighth (H) and the
// sixth of a dotted beat (U, its 16th) are whole numbers.
export const DIV = 120;
export const S = DIV / 4, T = DIV / 3, H = DIV / 2, U = DIV / 6;

// The grid of a bar, the score ticks from one of its places to the next: its 16ths. They are S in a
// bar of quarter beats (over 4, over 2), U in a bar of dotted beats (a sixth of the beat), H in a bar
// of eighth beats (half the beat). A shorter note is written on the nearest of them, as is a
// sextuplet: only a whole quarter beat may be written in thirds instead (T; voiced chooses).
const stepOf = (bar) => (bar.dotted ? U : bar.group ? H : S);

// What the length of a bar cut short is rounded to: a quarter of its beat (S) in a bar of quarter
// beats, half its beat (H) in a bar of dotted or of eighth beats, a place of their grids. So its n is
// so many quarters or halves of a beat, which a double holds exactly, and every reader of n × DIV
// (voiced, notate, the engraver) gets back the whole number it was; a sixth of a beat it does not
// hold (25 sixths times DIV is 500.00000000000006).
const cutStepOf = (bar) => (bar.dotted || bar.group ? H : S);

// ---------- the bars of a file, and its two kinds of ticks (new) ----------

// The time signatures of a file by tick, from tick 0: four quarters where the file names none, and
// before the first it names; of two at one tick the later stays.
function signaturesOf(timeSigs) {
  const byTick = new Map();
  for (const [tick, numerator, denominator] of [...timeSigs].sort((a, b) => a[0] - b[0]))
    byTick.set(Math.max(0, tick), [numerator, denominator]);
  if (!byTick.has(0)) byTick.set(0, [4, 4]);
  return [...byTick].sort((a, b) => a[0] - b[0]).map(([tick, [numerator, denominator]]) => [tick, numerator, denominator]);
}

// The groups of a bar of so many eighths, as `group` writes them: threes first, then twos (5 is
// 3+2, 7 is 3+2+2, 8 is 3+3+2, 4 is 2+2). A bar of more groups than groupSizes reads is one group.
function groupOf(eighths) {
  if (eighths < 4) return String(eighths);
  const twos = [0, 2, 1][eighths % 3];
  const sizes = [...Array((eighths - 2 * twos) / 3).fill(3), ...Array(twos).fill(2)];
  return sizes.length > 64 ? String(eighths) : sizes.join('+');
}

// What the bars of a time signature are written as: { n, dotted | half | group, beat, whole }, n
// beats of `beat` file ticks, `whole` file ticks to the bar (as the roll's bar lines count them:
// geometry.barLines). Over 4 the beat is a quarter. Over 2 the bar is written in quarters too, two to
// each of its half notes (half). Over 8 a number that three divides is so many dotted quarters
// (dotted), any other so many eighths in groups (group). Over 16 and 32 as over 8, the beat being
// the file's note of that value, written a value longer (the 16th as an eighth). Over 1 as over 4,
// with four times as many quarters.
function kindOf(numerator, denominator, ppq) {
  const top = Math.max(1, numerator), under = denominator >= 1 ? denominator : 4;
  const note = (ppq * 4) / under; // the file ticks of the note the lower number names
  const whole = Math.max(1, Math.round(note * top));
  if (under >= 8) return top % 3 === 0 ? { n: top / 3, dotted: true, beat: 3 * note, whole } : { n: top, group: groupOf(top), beat: note, whole };
  if (under >= 4) return { n: top, beat: note, whole };
  if (under >= 2) return { n: 2 * top, half: true, beat: note / 2, whole };
  return { n: 4 * top, beat: note / 4, whole };
}

// The bars of a file: [{ start, n, dotted?, half?, group?, key, sig, tick, beat }], from tick 0 to
// the bar that holds the file's last tick (one bar when it has none). start: where the bar begins, in
// score ticks; n: its beats; key: the key signature in force where it begins (sharps above 0, flats
// below, 0 where the file names none; one inside a bar counts from the next); sig: the file's time
// signature, [numerator, denominator], as it is written; tick: where the bar begins in the file;
// beat: the file ticks of one of its beats. timeSigs: [tick, numerator, denominator]; keySigs:
// [tick, sharps or minus flats, minor?].
// The bars begin where the roll's bar lines stand (geometry.barLines), on purpose, so that the score
// stands under them: a time signature that stands inside a bar begins a bar there, even one at or
// after the end of the file, and the bar before it is cut short. Such a bar keeps its kind and is as
// long as the file has it, to the nearest cutStepOf (one at least). Its n then has a fraction (4/4
// cut after two beats and a 16th: n 2.25), and its beat is its file ticks over its beats, so that
// toScore and toFile stay one the other's inverse.
export function barsOf(timeSigs, keySigs, ppq, length) {
  const keys = [...keySigs].sort((a, b) => a[0] - b[0]);
  const until = Math.max(1, length);
  const bars = [];
  let start = 0, nextKey = 0, key = 0;
  signaturesOf(timeSigs).forEach(([tick, numerator, denominator], i, sigs) => {
    const { n, beat, whole, ...kind } = kindOf(numerator, denominator, ppq);
    const change = i + 1 < sigs.length ? sigs[i + 1][0] : Infinity;
    const cut = cutStepOf(kind);
    for (let at = tick; at < change && at < until; at += whole) {
      while (nextKey < keys.length && keys[nextKey][0] <= at) key = keys[nextKey++][1];
      const ticks = Math.min(whole, change - at); // the file ticks of this bar: fewer when cut short
      const room = ticks === whole ? n * DIV : Math.max(cut, Math.round((ticks * DIV) / beat / cut) * cut);
      bars.push({ start, n: room / DIV, ...kind, key, sig: [numerator, denominator], tick: at, beat: (ticks * DIV) / room });
      start += room;
    }
  });
  return bars;
}

// The last of the bars whose `field` is at or before a value (the first when none is).
function barAt(bars, field, value) {
  let low = 0, high = bars.length - 1;
  while (low < high) {
    const middle = (low + high + 1) >> 1;
    if (bars[middle][field] <= value) low = middle;
    else high = middle - 1;
  }
  return low;
}

// A file tick as a score tick, in the bar that holds it (before the first bar and after the last, at
// their rates).
export function toScore(bars, fileTick) {
  const bar = bars[barAt(bars, 'tick', fileTick)];
  return bar.start + ((fileTick - bar.tick) * DIV) / bar.beat;
}

// A score tick as a file tick: where the score's notes stand on the file's time axis.
export function toFile(bars, scoreTick) {
  const bar = bars[barAt(bars, 'start', scoreTick)];
  return bar.tick + ((scoreTick - bar.start) * bar.beat) / DIV;
}

// ---------- one voice on the grid (new) ----------

// The nearest place of a grid that begins at `from`, a place every `unit`; halfway, the earlier.
const nearest = (x, from, unit) => from + Math.ceil((x - from) / unit - 0.5) * unit;

// A staff's notes as the score writes them, as one voice: [{ tick, end, notes, group: {} }] in score
// ticks, in order, each ending at or before the next begins. notes: [{ id, tick, dur, pitch }] in
// file ticks, in any order; an event holds them as they were given, the lowest first.
//   1. A note begins at the nearest place of the grid of its beat: the 16ths of its bar (stepOf),
//      or, in a quarter beat, its thirds (T) when the notes that begin in that beat lie nearer them
//      all told than the 16ths (the 16ths when as near). A place nearer the end of the beat is the
//      next beat's first.
//   2. The notes at one place are one chord. Of one pitch there the note begun first stays (by tick,
//      then as given) and the others go into it.
//   3. A chord ends where its longest note ends, at the nearest place of the grid of the beat that
//      holds that end; a place after its start at least, and not after the next chord begins (a
//      long note under moving ones is written as long as the step to the next chord).
//   4. A rest after a chord that is no longer than a place, or than a quarter of the chord, is
//      written as part of the chord: up to the next chord, or after the last one to the end of its
//      beat (unless it ends on a beat).
//   5. Nothing is written outside the bars: a note begun before the first bar begins with it, one
//      begun after the last at its last place, and an end after the last bar is cut there.
// So a note of no length is a place long, and every note is in a chord or went into a note of its
// pitch there.
// thirds: false writes every quarter beat on its 16ths (the second try of staffOf and grandStaffOf).
export function voiced(notes, bars, { thirds = true } = {}) {
  const first = bars[0].start, last = bars.at(-1), end = last.start + last.n * DIV;
  // the beat a score tick lies in (the last one for the end of the piece): from and to in score
  // ticks, to being the bar's end in the last beat of a bar cut short
  const beatAt = (x) => {
    const bar = bars[barAt(bars, 'start', x)];
    const from = bar.start + Math.min(Math.floor((x - bar.start) / DIV), Math.ceil(bar.n) - 1) * DIV;
    return { bar, from, to: Math.min(from + DIV, bar.start + bar.n * DIV) };
  };
  const within = (x) => Math.min(Math.max(x, first), end);
  const starts = notes.map((note) => within(toScore(bars, note.tick)));
  const reaches = notes.map((note) => within(toScore(bars, note.tick + Math.max(0, note.dur))));

  // how far the notes that begin in each whole quarter beat lie from its 16ths and from its thirds
  const away = new Map(); // the beat's first tick -> [from the 16ths, from the thirds]
  for (const x of starts) {
    const beat = beatAt(x);
    if (!thirds || beat.bar.dotted || beat.bar.group || beat.to - beat.from < DIV) continue;
    const sums = away.get(beat.from) ?? away.set(beat.from, [0, 0]).get(beat.from);
    sums[0] += Math.abs(x - nearest(x, beat.from, stepOf(beat.bar)));
    sums[1] += Math.abs(x - nearest(x, beat.from, T));
  }
  const unitOf = (beat) => {
    const sums = away.get(beat.from);
    return sums && sums[1] < sums[0] ? T : stepOf(beat.bar);
  };
  const snap = (x) => {
    const beat = beatAt(x);
    return nearest(x, beat.from, unitOf(beat));
  };

  const places = starts.map((x) => {
    const place = snap(x);
    return place < end ? place : end - unitOf(beatAt(end));
  });
  const chords = [];
  for (const i of notes.map((_, i) => i).sort((i, j) => places[i] - places[j] || notes[i].tick - notes[j].tick)) {
    let chord = chords.at(-1);
    if (chord?.tick !== places[i]) chords.push((chord = { tick: places[i], reach: reaches[i], byPitch: new Map() }));
    chord.reach = Math.max(chord.reach, reaches[i]);
    if (!chord.byPitch.has(notes[i].pitch)) chord.byPitch.set(notes[i].pitch, notes[i]);
  }

  return chords.map(({ tick, reach, byPitch }, k) => {
    const next = k + 1 < chords.length ? chords[k + 1].tick : null;
    let at = reach < end ? snap(reach) : end;
    at = Math.min(Math.max(at, tick + unitOf(beatAt(tick))), next ?? end);
    if (at < end) {
      const beat = beatAt(at);
      const target = next ?? (at === beat.from ? at : beat.to);
      if (target - at <= Math.max(unitOf(beat), (at - tick) / 4)) at = target;
    }
    return { tick, end: at, notes: [...byPitch.values()].sort((a, b) => a.pitch - b.pitch), group: {} };
  });
}

// ---------- note values (from Played MIDI to MusicXML, tools/score_lib.mjs) ----------

// A grouping of a bar's eighths, as a bar's `group` writes it: sizes joined by "+", and "a x n" for a
// size said n times ("2+2+3"; "1x7": seven groups of one; "7x1": one of seven; "1x3+5+3" is
// "1+1+1+5+3"; the x may be X, * or ×). -> the sizes, or null when it is not written so.
export function groupSizes(text) {
  if (typeof text !== 'string' || !/^\d+(?:[xX*×]\d+)?(?:\+\d+(?:[xX*×]\d+)?)*$/.test(text)) return null;
  const sizes = [];
  for (const term of text.split('+')) {
    const [size, times = 1] = term.split(/[xX*×]/).map(Number);
    if (!(size >= 1) || !(times >= 1) || sizes.length + times > 64) return null;
    for (let k = 0; k < times; k++) sizes.push(size);
  }
  return sizes;
}

// A bar's time signature, [so many, of which note]: n quarters over 4; in a bar of dotted beats
// (dotted) the three eighths of each of its n beats, over 8; in a bar over two (half) its n / 2 half notes.
// A bar of eighth beats (group) has n of them.
export const timeSigOf = (bar) => (bar.dotted ? [3 * bar.n, 8] : bar.group ? [bar.n, 8] : bar.half ? [bar.n / 2, 2] : [bar.n, 4]);

const VALUE = {
  [4 * DIV]: ['whole', 0], [3 * DIV]: ['half', 1], [2 * DIV]: ['half', 0], [3 * H]: ['quarter', 1], [DIV]: ['quarter', 0],
  [3 * S]: ['eighth', 1], [H]: ['eighth', 0], [S]: ['16th', 0],
};
// a bar over two has the dotted whole besides (see fits); the notes of a tuplet do not, in any bar
const VALUE_HALF = { ...VALUE, [6 * DIV]: ['whole', 1] };
const VALUES = [4 * DIV, 3 * DIV, 2 * DIV, 3 * H, DIV, 3 * S, H, S];
const VALUES_HALF = [6 * DIV, ...VALUES];
// A bar of eighth beats: a beat is DIV ticks there too, so that every value is written a level
// shorter than in a bar of quarter beats (two beats are a quarter), and there are two longer ones.
const VALUE_EIGHTH = {
  [8 * DIV]: ['whole', 0], [6 * DIV]: ['half', 1], [4 * DIV]: ['half', 0], [3 * DIV]: ['quarter', 1], [2 * DIV]: ['quarter', 0],
  [3 * H]: ['eighth', 1], [DIV]: ['eighth', 0], [3 * S]: ['16th', 1], [H]: ['16th', 0], [S]: ['32nd', 0],
};
const VALUES_EIGHTH = [8 * DIV, 6 * DIV, ...VALUES];
// Where a bar of eighth beats divides: where two of its groups meet (sizes: groupSizes' result),
// but not between two groups of one, which are no shape to keep visible ("1x7" divides nowhere).
export function cutsOfGroups(sizes) {
  const cuts = [];
  let at = 0;
  sizes.forEach((size, k) => {
    if (k && (size > 1 || sizes[k - 1] > 1)) cuts.push(at * DIV);
    at += size;
  });
  return cuts;
}
// what fits and splitPlain take as a bar's shape: false (quarters over four), true (over two), or
// { cuts } for a bar of eighth beats
const shapeOf = (bar) => (bar.group ? { cuts: cutsOfGroups(groupSizes(bar.group)) } : Boolean(bar.half));

// where a bar divides: the middle of 4/4; 5/4 is 3 + 2; 6/4 is 2 + 2 + 2 here (its chords change in
// twos), not the two dotted halves of a 6/4 that swings
const CUTS = { 4: [2 * DIV], 5: [3 * DIV], 6: [2 * DIV, 4 * DIV] };
// a bar over two divides at each of its half notes: 2/2 as 4/4 does, 3/2 as the 6/4 above
const cutsOf = (n, half) => (half ? Array.from({ length: Math.ceil(n / 2) - 1 }, (_, k) => (k + 1) * 2 * DIV) : CUTS[n] ?? []);

// May a note or a rest of d ticks start at tick s of a bar of n quarters? The bar's shape stays
// visible: a note lies across a place where the bar divides only when it fills whole parts of the
// bar (and, in 4/4, from the downbeat, or as the syncopated half from the second beat).
// shape true: the bar is over two (2/2, 3/2: n is twice its number). It is written as the bar over
// four of as many quarters, with two things more: it divides at every half note however long it is,
// and it has the dotted whole (a note only: the one that fills 3/2, or three half notes of a longer
// bar).
// shape { cuts }: the bar is of eighth beats, and divides at those ticks (cutsOfGroups). The rules
// are the same, of beats that are eighths; it has the notes of six and of eight beats (a dotted
// half, a whole), which fill whole groups as every note across a division does.
export function fits(s, d, rest, n, shape = false) {
  const pos = s % DIV, L = n * DIV, e = s + d;
  const grouped = Boolean(shape && shape.cuts);
  const cuts = grouped ? shape.cuts : cutsOf(n, shape === true);
  const crosses = cuts.some((c) => s < c && e > c);
  const edge = (x) => x === 0 || x === L || cuts.includes(x);
  if (e > L) return false;
  if (d === 8 * DIV) return grouped && !rest && edge(s) && edge(e);
  if (d === 6 * DIV) return Boolean(shape) && !rest && edge(s) && edge(e);
  if (d === S) return pos % S === 0;
  if (d === H) return pos % H === 0;
  if (d === 3 * S) return pos === 0 || (!rest && pos === S);
  if (pos !== 0) return d === DIV && !rest && pos === H && !crosses;
  if (d === DIV) return true;
  if (rest) {
    if (crosses) return false;
    const from = Math.max(0, ...cuts.filter((c) => c <= s)); // the part of the bar s is in
    if (d === 2 * DIV) return (grouped || n !== 3) && ((s - from) / DIV) % 2 === 0;
    if (d === 4 * DIV && grouped) return edge(s) && edge(e); // a group of four at rest: a half rest
    return d === 3 * DIV && edge(s) && edge(e);
  }
  if (!crosses) return true;
  if (n === 4 && !grouped) return s === 0 || (s === DIV && (d === 2 * DIV || d === 3 * DIV));
  // (over two: a dotted half from a half note's beat, as a dotted quarter stands on a beat of a bar
  // over four; not across the middle of a bar of four half notes)
  if (shape === true && d === 3 * DIV && edge(s) && !(n === 8 && s < L / 2 && e > L / 2)) return true;
  return edge(s) && edge(e);
}

// [s, e) inside a bar of n quarters, on the 16th grid -> the lengths it is written in
// (shape: the bar is over two, or of eighth beats: see fits)
export function splitPlain(s, e, rest, n, shape = false) {
  if (!rest && !shape && n === 5 && s === 0 && e === 4 * DIV) return [[0, e]]; // four beats and then the fifth: a whole note
  const values = shape && shape.cuts ? VALUES_EIGHTH : shape ? VALUES_HALF : VALUES;
  const out = [];
  while (s < e) {
    // a quarter off the beat is the plain syncopation only: a longer note comes to the beat with an eighth
    // (and a note of two wholes is two wholes, tied: there is no breve here, and a dotted whole would hide the bar's middle)
    const d = values.find((v) => v <= e - s && fits(s, v, rest, n, shape) && !(v === DIV && s % DIV === H && e - s > DIV) && !(shape === true && v === 6 * DIV && e - s === 8 * DIV));
    if (!d) throw new Error(`no note value fits at tick ${s} for ${e - s} ticks`);
    out.push([s, d]);
    s += d;
  }
  return out;
}

// The values of a bar of dotted-quarter beats (6/8, 9/8, 12/8), in the ticks they take there: a beat
// is DIV ticks in such a bar too, so that a 16th is a sixth of it (U) and a dotted quarter the beat.
const VALUE_DOTTED = {
  [U]: ['16th', 0], [2 * U]: ['eighth', 0], [3 * U]: ['eighth', 1], [4 * U]: ['quarter', 0],
  [DIV]: ['quarter', 1], [2 * DIV]: ['half', 1], [4 * DIV]: ['whole', 1],
};
const VALUES_DOTTED = [4 * DIV, 2 * DIV, DIV, 4 * U, 3 * U, 2 * U, U];

// May a note or a rest of d ticks start at tick s of a bar of n dotted-quarter beats? The beat stays
// visible, and its three eighths: a dotted quarter stands on the beat; a quarter on the beat or (a
// note) on its second eighth; an eighth on an eighth's place or (a note) between two; a dotted eighth
// (a note only) on the beat or its middle, which is how two notes to the beat are written. Longer:
// a dotted half on a beat, not across the middle of a bar of four beats (12/8); a dotted whole is
// that bar. A rest longer than a beat is half a bar of 12/8 only: elsewhere the rests go beat by beat.
export function fitsDotted(s, d, rest, n) {
  const pos = s % DIV, L = n * DIV;
  if (s + d > L) return false;
  if (d === U) return pos % U === 0;
  if (d === 2 * U) return pos % (2 * U) === 0 || (!rest && pos + d <= DIV);
  if (d === 3 * U) return !rest && (pos === 0 || pos === 3 * U);
  if (d === 4 * U) return pos === 0 || (!rest && pos === 2 * U);
  if (pos !== 0) return false;
  if (d === DIV) return true;
  if (d === 2 * DIV) return n === 4 ? s % (2 * DIV) === 0 : !rest;
  return d === 4 * DIV && !rest && n === 4;
}

// [s, e) inside a bar of n dotted-quarter beats, on its grid of sixths -> the lengths it is written in
export function splitDotted(s, e, rest, n) {
  const out = [];
  while (s < e) {
    const d = VALUES_DOTTED.find((v) => v <= e - s && fitsDotted(s, v, rest, n));
    if (!d) throw new Error(`no note value fits at tick ${s} for ${e - s} ticks (a bar in eighths)`);
    out.push([s, d]);
    s += d;
  }
  return out;
}

// A stretch divided in its own way: so many notes (actual) in the time of fewer plain ones (normal),
// each written as the plain value `unit` ticks long, the shortest value of which fewer than `actual`
// fill the stretch: three in two beats are quarters (3 for 2), five in two beats eighths (5 for 4),
// three in one beat eighths (3 for 2), four in a beat and a half eighths (4 for 3). null: no such value.
export const tupletShape = (span, n) => {
  const unit = [S, H, DIV, 2 * DIV].find((v) => span % v === 0 && span / v < n);
  return unit ? { actual: n, normal: span / unit, unit } : null;
};

// ... and in a bar of dotted beats: two or four notes to one dotted beat, written as so many eighths
// in the time of the beat's three.
const tupletShapeDotted = (span, n) => (span === DIV && (n === 2 || n === 4) ? { actual: n, normal: 3, unit: 2 * U } : null);

// One voice's events -> for every bar, what is written: notes and rests with their values, ties and
// tuplets. events: [{ tick, end, notes, group }] in score ticks, in order and apart (voiced); bars:
// [{ start, n, dotted?, half?, group? }] (barsOf); tuplets: stretches to be divided in their own way,
// [{ start, end, slot }] in score ticks (none are handed in from this program yet). A quarter beat
// with something at one of its thirds is a triplet by itself; a dotted beat's thirds are its eighths.
export function notate(events, bars, tuplets = []) {
  const pieces = bars.map(() => []);
  const segs = [];
  let at = bars[0].start;
  const endTick = bars.at(-1).start + bars.at(-1).n * DIV;
  for (const ev of events) {
    if (ev.tick > at) segs.push({ s: at, e: ev.tick, ev: null });
    segs.push({ s: ev.tick, e: ev.end, ev });
    at = ev.end;
  }
  if (at < endTick) segs.push({ s: at, e: endTick, ev: null });

  bars.forEach((bar, bi) => {
    const L = bar.n * DIV, b0 = bar.start;
    const inBar = segs.filter((g) => g.e > b0 && g.s < b0 + L).map((g) => ({ s: Math.max(g.s, b0) - b0, e: Math.min(g.e, b0 + L) - b0, ev: g.ev }));
    if (inBar.length === 1 && !inBar[0].ev) {
      pieces[bi].push({ s: 0, dur: L, rest: true, measure: true });
      return;
    }
    const edges = new Set(inBar.flatMap((g) => [g.s, g.e]));
    // the stretches of the bar written as tuplets: those handed in that this voice plays in (it has a
    // note beginning or ending inside), then every other beat with something at one of its thirds
    const regions = [];
    for (const t of tuplets) {
      const s = t.start - b0, e = t.end - b0;
      if (s < 0 || s >= L) continue;
      let used = false;
      for (let x = s + t.slot; x < e; x += t.slot) used ||= edges.has(x);
      if (used) regions.push({ s, e, slot: t.slot, ...(bar.dotted ? tupletShapeDotted : tupletShape)(e - s, (e - s) / t.slot) });
    }
    for (let b = 0; b < bar.n && !bar.dotted; b++) {
      const s = b * DIV;
      if ((edges.has(s + T) || edges.has(s + 2 * T)) && !regions.some((r) => s < r.e && s + DIV > r.s)) regions.push({ s, e: s + DIV, slot: T, ...tupletShape(DIV, 3) });
    }
    regions.sort((a, b) => a.s - b.s);
    for (const g of inBar) {
      let p = g.s;
      while (p < g.e) {
        const r = regions.find((r) => p >= r.s && p < r.e);
        if (r) {
          const e = Math.min(g.e, r.e);
          if ((p - r.s) % r.slot || (e - r.s) % r.slot) throw new Error(`bar ${bi + 1}: a note begins or ends between the places of its tuplet (tick ${p} to ${e} of the bar)`);
          const value = bar.dotted ? VALUE_DOTTED : bar.group ? VALUE_EIGHTH : VALUE;
          for (let k = (e - p) / r.slot; k > 0;) { // so many of the tuplet's notes long: in the values there are for that
            let j = k;
            while (!value[j * r.unit]) j--;
            const [type, dots] = value[j * r.unit], plain = value[r.unit][0];
            // normalType: the value the tuplet is counted in, where this piece is written in another (a quarter among triplet eighths)
            pieces[bi].push({ s: p, dur: j * r.slot, rest: !g.ev, ev: g.ev, type, dots, triplet: true, mod: [r.actual, r.normal], ...(type !== plain || dots ? { normalType: plain } : {}) });
            p += j * r.slot;
            k -= j;
          }
        } else {
          const e = Math.min(g.e, ...regions.filter((r) => r.s > p).map((r) => r.s));
          const value = bar.dotted ? VALUE_DOTTED : bar.group ? VALUE_EIGHTH : bar.half ? VALUE_HALF : VALUE;
          for (const [s, d] of (bar.dotted ? splitDotted : splitPlain)(p, e, !g.ev, bar.n, shapeOf(bar)))
            pieces[bi].push({ s, dur: d, rest: !g.ev, ev: g.ev, type: value[d][0], dots: value[d][1] });
          p = e;
        }
      }
    }
    for (const r of regions) {
      const inside = pieces[bi].filter((p) => p.s >= r.s && p.s < r.e);
      inside[0].tuplet = 'start';
      inside.at(-1).tuplet = 'stop';
    }
  });

  // ties between the pieces of one chord
  const byEvent = new Map();
  for (const bar of pieces) for (const p of bar) if (p.ev) (byEvent.get(p.ev) ?? byEvent.set(p.ev, []).get(p.ev)).push(p);
  for (const list of byEvent.values())
    list.forEach((p, i) => {
      p.first = i === 0;
      p.tieStop = i > 0;
      p.tieStart = i < list.length - 1;
    });
  return pieces;
}

// ---------- the names of the notes (from Played MIDI to MusicXML, tools/score_lib.mjs) ----------

// A key signature is a whole number: so many sharps (above 0) or flats (below), 0 for none: the
// file's, in force where a bar begins (barsOf).
// The letters in the order of the line of fifths, which is the order the sharps come in (F C G D A
// E B; the flats come the other way): the place p on that line (C is 0, G 1, F -1; sharps go on
// up, flats on down) has the letter LETTERS[(p + 1) mod 7] and floor((p + 1) / 7) sharps.
const LETTERS = 'FCGDAEB';
const mod7 = (v) => ((v % 7) + 7) % 7, mod12 = (v) => ((v % 12) + 12) % 12;
// what a signature gives a letter: 1 a sharp, -1 a flat, 0 nothing
export const keyAlter = (step, key) => {
  const at = LETTERS.indexOf(step);
  return key > 0 ? (at < key ? 1 : 0) : key < 0 ? (6 - at < -key ? -1 : 0) : 0;
};
// The notes of a key's scale by the key of the keyboard (0 to 11): [letter, sign, place on the line
// of fifths]. They are the seven places from the key's own less one to five above it (C major:
// F C G D A E B; seven sharps: all with a sharp, E sharp and B sharp among them).
const SCALES = new Map();
const scaleOf = (key) => {
  if (!SCALES.has(key)) SCALES.set(key, new Map(Array.from({ length: 7 }, (_, k) => key - 1 + k).map((p) => [mod12(7 * p), [LETTERS[mod7(p + 1)], Math.floor((p + 1) / 7), p]])));
  return SCALES.get(key);
};

// place on the line of fifths: F C G D A E B are -1..5, sharps go on up, flats on down
const LOF_WHITE = { 0: 0, 2: 2, 4: 4, 5: -1, 7: 1, 9: 3, 11: 5 };
const BLACK = { 1: [['C', 1, 7], ['D', -1, -5]], 3: [['D', 1, 9], ['E', -1, -3]], 6: [['F', 1, 6], ['G', -1, -6]], 8: [['G', 1, 8], ['A', -1, -4]], 10: [['A', 1, 10], ['B', -1, -2]] };
const WHITE_STEP = { 0: 'C', 2: 'D', 4: 'E', 5: 'F', 7: 'G', 9: 'A', 11: 'B' };

// Every black key is a sharp or a flat, whichever lies nearer on the line of fifths to the notes
// sounding around it (within `window` seconds), decided twice so that the black keys agree.
// notes: [{ t (seconds), pitch }], each given its name here: step, alter, octave are written on the
// note itself, so spelled hands it copies and is the page's way in (spell is not exported).
// around: notes that sound around these too, which are only looked at: one that has its name already
// counts as it is named, a black key without a name does not count (spelled names all the notes in
// view at once and has none).
// keyOf: (a note) => the key in force where it is written (not given: no key anywhere). In a key a
// note of its scale has the name the signature gives it, whatever sounds around it (three flats:
// E flat, A flat, B flat; seven sharps: E sharp and B sharp too, in the octave of their letter).
// Outside the scale a white key is its natural, and a black key is chosen as without a key (so no
// note is ever a double sharp or flat), what is preferred where nothing decides being moved to the key.
function spell(notes, window = 1.5, around = [], keyOf = null) {
  const own = new Set(notes);
  const sorted = [...notes, ...around].sort((a, b) => a.t - b.t);
  const lof = new Map(), inKey = new Map(); // inKey: the name a key gives one of these notes
  for (const n of sorted) {
    const pc = n.pitch % 12, scale = keyOf && keyOf(n) ? scaleOf(keyOf(n)) : null;
    if (!own.has(n) && n.step) lof.set(n, LETTERS.indexOf(n.step) - 1 + 7 * n.alter); // (named already: as it is named)
    else if (scale?.has(pc)) {
      lof.set(n, scale.get(pc)[2]);
      if (own.has(n)) inKey.set(n, scale.get(pc));
    } else if (pc in LOF_WHITE) lof.set(n, LOF_WHITE[pc]);
  }
  for (let pass = 0; pass < 2; pass++) {
    const chosen = new Map();
    let lo = 0;
    sorted.forEach((n) => {
      const pc = n.pitch % 12, key = keyOf ? keyOf(n) : 0;
      if (!(pc in BLACK) || !own.has(n) || inKey.has(n)) return;
      while (sorted[lo].t < n.t - window) lo++;
      let sum = 0, cnt = 0;
      for (let k = lo; k < sorted.length && sorted[k].t <= n.t + window; k++) {
        const v = sorted[k] === n ? undefined : lof.get(sorted[k]);
        if (v !== undefined) { sum += v; cnt++; }
      }
      const centre = cnt ? sum / cnt : 1 + key;
      const [sharp, flat] = BLACK[pc];
      const dSharp = Math.abs(sharp[2] - centre), dFlat = Math.abs(flat[2] - centre);
      // a tie goes the common way: F sharp and C sharp, B flat, E flat and A flat; in a key, the same
      // choice moved to the key (its raised fourth and first are sharps: in one flat B is white and F sharp is a sharp)
      const raised = mod12(pc - 7 * key);
      chosen.set(n, dSharp < dFlat || (dSharp === dFlat && (raised === 6 || raised === 1)) ? sharp : flat);
    });
    for (const [n, c] of chosen) lof.set(n, c[2]);
    if (pass === 1) for (const [n, c] of chosen) { n.step = c[0]; n.alter = c[1]; }
  }
  for (const n of notes) {
    if (inKey.has(n)) [n.step, n.alter] = inKey.get(n);
    else if (n.pitch % 12 in WHITE_STEP) { n.step = WHITE_STEP[n.pitch % 12]; n.alter = 0; }
    n.octave = Math.floor((n.pitch - n.alter) / 12) - 1; // (the octave of the letter: B sharp 3 is the key of C4)
  }
}

// The names of the notes in view, all at once, so that a note has the same name on every staff it
// is on: Map(id -> { step, alter, octave }). notes: [{ id, tick, pitch, seconds }]: tick in file
// ticks (the key signature of the bar that holds it is the note's key), seconds where it sounds (the
// page has them from the tempo map: what sounds within a second and a half of a black key names it).
// A note given twice is named once. The notes given are not changed.
export function spelled(notes, bars) {
  const own = [], seen = new Set();
  for (const note of notes) {
    if (seen.has(note.id)) continue;
    seen.add(note.id);
    own.push({ id: note.id, t: note.seconds, pitch: note.pitch, key: bars[barAt(bars, 'tick', note.tick)].key ?? 0 });
  }
  spell(own, undefined, [], (n) => n.key);
  return new Map(own.map((n) => [n.id, { step: n.step, alter: n.alter, octave: n.octave }]));
}

// ---------- the accidentals (from Played MIDI to MusicXML, tools/score_lib.mjs) ----------

// The accidentals of one staff's bar: which notes show a sign. pieces: what the staff's voices
// have in the bar (notate's pieces, of all its voices); key: the bar's key signature.
// -> Map(a piece that is no rest and that no tie leads to -> for each of its notes the sign shown
// (-1, 0, 1) or null).
// A sign is shown where the note on a line or in a space is another than the last one there in
// the bar, in the order of time over all the voices; before any, than the key signature has that
// letter. Two notes of one chord that share a line (B flat with B natural) both show theirs. A
// note a tie leads to shows none; one that comes over the bar line with a sign the signature
// does not give leaves its line unsettled, and the next note there says what it is, whatever it
// is. This is what MuseScore 4 shows of such a bar (as Played MIDI to MusicXML measured it), so
// that the score shows the signs a notation program would.
export function accidentalsOf(pieces, key = 0) {
  const last = new Map(), shown = new Map(); // last: a line or space -> the sign of the last note there (null: unsettled)
  for (const p of pieces.filter((p) => !p.rest).sort((a, b) => a.s - b.s)) {
    const notes = p.ev.notes, places = notes.map((n) => n.step + n.octave);
    if (p.tieStop) {
      if (p.s === 0) notes.forEach((n, k) => { if (n.alter !== keyAlter(n.step, key)) last.set(places[k], null); });
      continue;
    }
    shown.set(p, notes.map((n, k) => {
      const was = last.has(places[k]) ? last.get(places[k]) : keyAlter(n.step, key);
      return was !== n.alter || notes.some((other, j) => j !== k && places[j] === places[k] && other.alter !== n.alter) ? n.alter : null;
    }));
    notes.forEach((n, k) => last.set(places[k], n.alter));
  }
  return shown;
}

// ---------- beams (from Played MIDI to MusicXML, tools/score_lib.mjs) ----------

// Which notes share a beam is decided here, for the engraver (engrave.js).
// A note has a flag when it is an eighth or shorter; flagged notes that follow each other without
// a gap share a beam when they belong together:
// - the notes of a tuplet (in a bar of quarter beats a tuplet that begins or ends between two beats
//   does not end the beam there: an eighth before four notes in a beat and a half goes on into them);
// - in a bar of eighth beats, the notes of a group of its grouping ("7x1": the whole bar;
//   "1x7": each eighth by itself, two 16ths inside one together);
// - in a bar of dotted beats, the notes of a beat;
// - in a bar over two, the notes of a half note, but a beat that begins with a 16th begins a beam;
// - in a bar over four, the notes of a beat; and where the bar has parts of several beats (4/4,
//   5/4, 6/4: CUTS), an eighth on a beat goes on the beam of the beat before it in its part when
//   neither of the two beats holds anything shorter than an eighth, or a tuplet (the four eighths
//   of a half bar are one beam; beats with 16ths keep to themselves).
// The rules are what MuseScore 4 does by itself in these metres, as far as Played MIDI to MusicXML
// looked at it.
// pieces: one voice of one bar, in order (notate's) -> for each piece: null (a rest, or a note
// without a flag), true (it begins a beam, or stands alone), false (it goes on the beam before it).
const FLAGS = { eighth: 1, '16th': 2, '32nd': 3 };
const flagsOf = (p) => (p.rest ? 0 : FLAGS[p.type] ?? 0);
export function beamStarts(pieces, bar) {
  const sizes = bar.group ? groupSizes(bar.group) : null;
  const bounds = sizes ? sizes.reduce((all, size) => [...all, all.at(-1) + size * DIV], [0]) : null;
  // a bar over four: the beats that hold nothing shorter than an eighth and no tuplet, and the part of the bar each beat is in
  const cuts = !bar.group && !bar.dotted && !bar.half ? CUTS[bar.n] ?? null : null;
  const eighthsOnly = (beat) => pieces.every((p) => Math.floor(p.s / DIV) !== beat || (!p.triplet && flagsOf(p) < 2 && !(flagsOf(p) && p.dots)));
  const partOf = (beat) => cuts.filter((c) => c <= beat * DIV).length;
  let tuplet = 0;
  const keys = pieces.map((p, i) => {
    if (p.triplet) {
      const before = pieces[i - 1];
      if (!before?.triplet || before.tuplet === 'stop' || p.tuplet === 'start') tuplet++;
      return `tuplet ${tuplet}`;
    }
    if (bounds) return `group ${bounds.findLastIndex((b) => b <= p.s)}`;
    if (bar.dotted) return `beat ${Math.floor(p.s / DIV)}`;
    if (bar.half) return `half ${Math.floor(p.s / (2 * DIV))}`;
    return `beat ${Math.floor(p.s / DIV)}`;
  });
  return pieces.map((p, i) => {
    if (!flagsOf(p)) return null;
    const before = pieces[i - 1];
    if (!before || !flagsOf(before) || before.s + before.dur !== p.s) return true;
    if (keys[i - 1] !== keys[i]) {
      const beat = p.s / DIV;
      // the next beat of a part of a bar over four: plain eighths go on
      if (cuts && Number.isInteger(beat) && beat > 0 && partOf(beat - 1) === partOf(beat) && eighthsOnly(beat - 1) && eighthsOnly(beat)) return false;
      // another beam, but where a tuplet begins or ends off the beat inside what would be one beam without it
      const offBeat = (p.triplet || before.triplet) && !bar.dotted && !bar.group && !Number.isInteger(beat);
      if (!offBeat) return true;
      const unit = bar.half ? 2 * DIV : DIV;
      return Math.floor(before.s / unit) !== Math.floor(p.s / unit);
    }
    return Boolean(bar.half) && !p.triplet && p.s % DIV === 0 && flagsOf(p) >= 2; // a 16th on the second beat of a half note
  });
}

// Where the second and third beams of one beam break, the first going on: before every note that
// stands on a beat, when the beam holds a 32nd (a bar of eighth beats alone has them). So eight
// 32nds over two eighths are read as four and four, which is how a notation program beams them by
// itself. flags: how many each note of the beam has. -> (a note's place in ticks) -> whether the
// beams break before it (asked of the notes after the beam's first)
export const beamBreaks = (bar, flags) => (bar.group && flags.some((n) => n >= 3) ? (tick) => tick % DIV === 0 : () => false);

// Which way the hook of a note points that has a beam of its own and no neighbour to share it
// with (a 16th between eighths): to the note its figure belongs with. k: its place among the
// count notes of its beam; s, dur: where it stands in its bar and how long it is, in ticks; back,
// on: whether it has a neighbour before it and after it on its own side of a break of the
// second beams (beamBreaks). With a neighbour on one side only, that way; with both, forward from
// an even place of its own length, else back. -> true: forward
export const hookAhead = (k, count, s, dur, back = k > 0, on = k < count - 1) => (back !== on ? on : k === 0 || (k < count - 1 && s % (2 * dur) === 0));

// ---------- clefs and octave lines (from Played MIDI to MusicXML, tools/score_lib.mjs) ----------

// The bars to write an octave lower under "8va": those whose notes go above `peak` (as they stand
// in the treble clef), and the bars beside them that stay high.
export function ottavaBars(ranges, { peak = 93, floor = 79, high = 89 } = {}) {
  const on = ranges.map((r) => !!r && r[1] > peak);
  const stays = (r) => !!r && r[0] >= floor && r[1] >= high;
  for (let i = 1; i < on.length; i++) if (on[i - 1] && !on[i] && stays(ranges[i])) on[i] = true;
  for (let i = on.length - 2; i >= 0; i--) if (on[i + 1] && !on[i] && stays(ranges[i])) on[i] = true;
  for (let i = 0; i < on.length; i++) if (on[i] && ranges[i][0] < floor - 7) on[i] = false; // a low note would fall off the staff
  const runs = [];
  on.forEach((v, i) => {
    if (!v) return;
    if (runs.length && runs.at(-1)[1] === i - 1) runs.at(-1)[1] = i;
    else runs.push([i, i]);
  });
  return runs;
}

// The pitch on the bottom line and on the top line of each clef's staff (the clefs by their codes:
// CLEF_CODE).
// (Clef codes as keys are quoted: tests/test_public_files.py takes them, bare, for decisions.)
const STAFF_LINES = { 'G': [64, 77], 'F': [43, 57], 'C3': [53, 67], 'C4': [50, 64], 'G8': [52, 65] };
// The octave lines of a score's staves, whatever clef a bar is written in: an 8va over the bars
// whose notes go far above the staff, an 8vb under those that go far below.
// staffRanges: for each staff, for every bar the lowest and highest note written in it (one that
// begins there, or is tied into it), or null; clefs: for each staff the clef of every bar (its code).
// -> [{ from, to (bars, from 0), staff (0: the upper), below (an 8vb) }], by where they begin
// An 8va is what ottavaBars says of the bar seen from the treble clef (as far above the top line
// as it lies above its own): from the fifth ledger line. An 8vb is the same turned over, a ledger
// line later (from the sixth; in the bass clef below C1, the three lowest keys of a piano: the
// octave C1 to C2 that ends many a piece is read from its ledger lines). A bar never has both: a
// bar that reaches far the other way has neither, its notes would leave the staff.
// both: for each staff, whether it also has the lines no clef usually has, an 8va over a bass or
// a C clef and an 8vb under a treble or a C clef. They are for a staff whose clef stays: a staff
// that may change its clef is written as scores are, with an 8va over the treble clef and an 8vb
// under the bass clef alone (so a bar of a grand staff's lower staff that goes from E3 up to E5,
// which keeps its bass clef, has no 8va: its high notes stand on ledger lines).
// kept: for each staff, the bars in which nothing begins while notes are tied into them. Such a
// bar is under the line of the bar before it, or under none: a line must not end in the middle
// of a tie, and none begins where nothing begins.
// tied: for each staff, the bars into which a note is tied from the bar before. A tie should not
// cross the edge of a line (the two notes it joins would be written an octave apart). Where the
// two bars of a tie are not under the same line: the other bar takes the line when it can (its
// notes stay on the staff under it, though it would have none by itself); else the line gives
// way in the bar that has it, and in the bar tied to that one, when no more than GIVE_WAY bars
// lose it so. A longer run of bars that are tied each to the next keeps its line, and the one
// tie crosses its edge: without the line the whole run would stand on ledger lines.
const GIVE_WAY = 2;
export function octaveLines(staffRanges, clefs, { both = [], kept = [], tied = [] } = {}) {
  const lines = [];
  staffRanges.forEach((ranges, si) => {
    const [TOP, LATER] = [STAFF_LINES.G[1], 3];
    const usual = (bi, below) => both[si] || (below ? clefs[si][bi] === 'F' : clefs[si][bi] === 'G' || clefs[si][bi] === 'G8');
    const above = ranges.map((r, bi) => (r && usual(bi, false) ? r.map((pitch) => pitch - STAFF_LINES[clefs[si][bi]][1] + TOP) : null));
    const under = ranges.map((r, bi) => (r && usual(bi, true) ? [r[1], r[0]].map((pitch) => STAFF_LINES[clefs[si][bi]][0] - pitch + TOP) : null));
    const state = ranges.map(() => 0); // of every bar: 1 under an 8va, -1 over an 8vb, 0
    for (const [from, to] of ottavaBars(above)) state.fill(1, from, to + 1);
    for (const [from, to] of ottavaBars(under, { peak: 93 + LATER })) state.fill(-1, from, to + 1);
    state.forEach((_, bi) => { if (kept[si]?.[bi]) state[bi] = bi ? state[bi - 1] : 0; });
    const joined = (bi) => bi > 0 && bi < state.length && Boolean(tied[si]?.[bi] || kept[si]?.[bi]); // a tie joins bar bi to the bar before it
    // (a bar can be under a line when the line is one its clef has and none of its notes would leave the staff: ottavaBars' own measure)
    const canBe = (bi, s) => { const r = (s > 0 ? above : under)[bi]; return Boolean(r) && r[0] >= 79 - 7; };
    const left = new Set(); // the edges at which a tie is let cross
    for (let rounds = 0, again = true; again && rounds < 2 * state.length + 2; rounds++) {
      again = false;
      for (let bi = 1; bi < state.length; bi++) {
        if (!joined(bi) || state[bi] === state[bi - 1] || left.has(bi)) continue;
        again = true;
        const on = state[bi] ? bi : bi - 1, off = state[bi] ? bi - 1 : bi, s = state[on];
        if (state[bi] && state[bi - 1]) { state[bi] = state[bi - 1] = 0; continue; } // (an 8va tied to an 8vb: neither)
        if (canBe(off, s)) { state[off] = s; continue; }
        // the bars that would lose the line: the one at the edge, and those tied to it one after the other under the same line
        const run = [on], away = on < off ? -1 : 1;
        for (let k = on; state[k + away] === s && joined(away < 0 ? k : k + 1); k += away) run.push(k + away);
        if (run.length <= GIVE_WAY) for (const k of run) state[k] = 0;
        else left.add(bi);
      }
    }
    state.forEach((s, bi) => {
      if (!s) return;
      if (bi && state[bi - 1] === s) lines.at(-1).to = bi;
      else lines.push({ from: bi, to: bi, staff: si, below: s < 0 });
    });
  });
  return lines.sort((a, b) => a.from - b.from || a.staff - b.staff);
}

// The clef of a staff of a grand staff in every bar: its own (home: 'G' for the upper staff, 'F'
// for the lower), or the other one from a bar whose notes all lie far on the other side until a bar
// that comes back. ranges: for every bar the lowest and highest note on the staff, or null.
export function clefBars(ranges, home) {
  let cur = home;
  return ranges.map((r) => {
    if (r && home === 'F') cur = r[0] >= (cur === 'F' ? 60 : 57) && (cur === 'G' || r[1] >= 71) ? 'G' : 'F';
    // (the upper staff also goes to the bass clef for a bar that reaches down to D3 and no higher than D4)
    if (r && home === 'G') cur = r[1] <= (cur === 'G' ? 57 : 62) || (r[1] <= 62 && r[0] <= 50) ? 'F' : 'G';
    return cur;
  });
}

// The clef of a staff of its own in every bar: its own (home: by its code, 'G', 'F', 'C3', 'C4',
// 'G8'), or another from a bar whose notes all lie far from it until a bar that comes back, as the
// staves of a grand staff change theirs. ranges: for every bar the lowest and highest note that
// begins in it, or null (a bar of rests keeps the clef it follows).
//   up:   to the clef `clef` from a bar that begins at `from` or higher and reaches `peak`; back
//         when a bar goes below `back`
//   down: to the clef `clef` from a bar that stays at `to` or lower and has a note below `under`
//         (or stays at `back` or lower and goes down to `deep`); back when a bar goes above `back`
// A note that only peaks changes nothing: the whole bar must lie there. The treble clef has no
// way up (its 8va is for that) and goes down only for notes a violin has not, below G3; the alto
// clef only for notes a viola has not, below C3: an instrument in its own range keeps its clef.
// The bass clef goes to the treble clef, as the lower staff of a grand staff does (the tenor clef
// of a cello's high passages is a custom of the instrument, which is not known here).
// One bar that would come home between two bars of the other clef stays in it when it lies near
// (within CLEF_NEAR semitones of where that clef is left: some three ledger lines): a tune whose
// lowest note goes back and forth over the edge had its clef changed at every bar.
const CLEF_NEAR = 5;
const STAFF_CLEFS = {
  'F': { up: { clef: 'G', from: 60, peak: 71, back: 57 } },
  'G': { down: { clef: 'F', to: 57, under: 55, back: 62, deep: 50 } },
  'C3': { up: { clef: 'G', from: 67, peak: 77, back: 64 }, down: { clef: 'F', to: 50, under: 48, back: 55, deep: 43 } },
  'C4': { up: { clef: 'G', from: 64, peak: 74, back: 60 }, down: { clef: 'F', to: 55, under: 45, back: 59, deep: 40 } },
};
export function staffClefBars(ranges, home) {
  const { up, down } = STAFF_CLEFS[home] ?? {};
  let cur = home;
  const clefs = ranges.map((r) => {
    if (!r) return cur;
    const [lo, hi] = r;
    if (up && cur === up.clef && cur !== home && lo >= up.back) return cur; // still up there
    if (down && cur === down.clef && cur !== home && hi <= down.back && !(up && lo >= up.from && hi >= up.peak)) return cur; // still down there
    cur = up && lo >= up.from && hi >= up.peak ? up.clef
      : down && ((hi <= down.to && lo < down.under) || (hi <= down.back && lo <= down.deep)) ? down.clef : home;
    return cur;
  });
  // the bars that came home for one bar only (of the bars that have notes: the bars of rests follow theirs)
  const played = ranges.flatMap((r, i) => (r ? [i] : []));
  played.forEach((i, k) => {
    const away = clefs[played[k - 1]];
    if (clefs[i] !== home || away === undefined || away === home || clefs[played[k + 1]] !== away) return;
    const [lo, hi] = ranges[i];
    if (up && away === up.clef ? lo >= up.back - CLEF_NEAR : down && away === down.clef && hi <= down.back + CLEF_NEAR) clefs[i] = away;
  });
  for (let i = 1; i < clefs.length; i++) if (!ranges[i]) clefs[i] = clefs[i - 1]; // (a bar of rests keeps the clef it follows)
  return clefs;
}

// The clefs of a score's staves bar by bar, and its octave lines: what follows from its chords
// and the notes as they are written. score: { bars, groups (the chords, each with its bar and its
// notes' staves and pitches), staves and extra (the voices' pieces: what is tied over a bar line),
// staffCount, home (the staves' own clefs, by their codes) }.
// clefChange: whether a staff is written in another clef where its notes go far from its own
// (true), or keeps its own in every bar (false); for a grand staff also one for each staff,
// [upper, lower]. The octave lines are written either way, by the clef each bar then has; a
// staff whose clef stays has them in both directions (octaveLines' `both`).
// A clef goes by the notes that begin in a bar (a bar in which none begins keeps the clef it
// follows); an octave line by all that is written in it, the notes tied into it too.
// -> { clefs: for each staff the clef of every bar, ottavas: octaveLines' }
export function staffSigns(score, clefChange = true) {
  const { bars, groups, staffCount = 2, home = ['G', 'F'], staves = [], extra = [] } = score;
  const wider = (r, pitch) => (r ? [Math.min(r[0], pitch), Math.max(r[1], pitch)] : [pitch, pitch]);
  const ranges = [bars.map(() => null), bars.map(() => null)]; // the lowest and highest note of each staff that begins in each bar
  for (const g of groups) for (const n of g.notes) ranges[n.staff - 1][g.bar] = wider(ranges[n.staff - 1][g.bar], n.pitch);
  // ... and of all that is written in each bar: with the notes that are tied into it (of the staff's own voice and of the held notes' voices)
  const written = ranges.map((list) => list.slice());
  written.forEach((list, si) => [staves[si] ?? [], ...(extra[si] ?? [])].forEach((voice) => voice.forEach((pieces, bi) => {
    for (const p of pieces) if (!p.rest && p.tieStop) for (const n of p.ev.notes) list[bi] = wider(list[bi], n.pitch);
  })));
  const tiedOnly = ranges.map((list, si) => list.map((r, bi) => !r && Boolean(written[si][bi]))); // the bars in which nothing begins while notes are tied into them
  // ... and the bars into which a note is tied from the bar before (a piece at the bar's start that a tie leads to)
  const tiedInto = ranges.map((list, si) => list.map((_, bi) => [staves[si] ?? [], ...(extra[si] ?? [])].some((voice) => (voice[bi] ?? []).some((p) => !p.rest && p.tieStop && p.s === 0))));
  const may = (si) => (Array.isArray(clefChange) ? clefChange[si] : clefChange) !== false;
  const kept = (clef) => bars.map(() => clef);
  // (a staff changes its clef where the notes go far to the other side: the two of a grand staff, and a staff of its own from its own clef)
  const clefs = staffCount === 1 ? [may(0) ? staffClefBars(ranges[0], home[0]) : kept(home[0]), kept('F')]
    : [may(0) ? clefBars(ranges[0], 'G') : kept('G'), may(1) ? clefBars(ranges[1], 'F') : kept('F')];
  const count = staffCount === 1 ? 1 : 2;
  return { clefs, ottavas: octaveLines(written.slice(0, count), clefs, { both: [!may(0), !may(1)], kept: tiedOnly, tied: tiedInto }) };
}

// The clefs of a staff by the names of its settings, as a score has them by their codes: G and F as
// the staves of a grand staff have them, the C clef on the third line (alto) and on the fourth
// (tenor), and the G clef an octave down.
export const CLEF_CODE = { treble: 'G', bass: 'F', alto: 'C3', tenor: 'C4', treble8: 'G8' };

// ---------- the two staves of a grand staff (from Played MIDI to MusicXML, tools/score_lib.mjs) ----------

// The notes of a grand staff go to its two staves as a pianist's two hands would take them. Each
// chord is cut once: the notes below the cut are the left hand's (staff 2), the rest the right
// hand's (staff 1). The cut is where the least is wrong: notes on the far side of middle C, a hand
// stretched past an octave, a cut through a tight cluster, a hand far from where it just was.
// groups: the chords in order, [{ t, last (seconds: when its first and its last note sound), tick
// (its place in its bar, in score ticks: whether it is on a beat), notes: [{ pitch, vel?, hand? }] }];
// each note is given its staff here (grandStaffOf hands copies). A note without a velocity never
// sings out over the notes below it.
// A note whose hand is given (note.hand: 'right' or 'left') keeps it: only the other notes of its
// chord are divided, and a chord of given notes is not cut at all (no note of this program has a
// hand yet).
const mod = (a, n) => ((a % n) + n) % n;
export function splitHands(groups) {
  let cl = 0, cr = 0, tl = -1e9, tr = -1e9;
  let before = { t: -1e9, only: 0, pitch: null }; // the chord before: when, the one staff it was all on (0: both), its pitch if a single note
  for (const g of groups) {
    const all = g.notes.slice().sort((a, b) => a.pitch - b.pitch);
    const ps = all.filter((p) => !p.hand), n = ps.length; // the notes to divide
    const stretch = g.last - g.t >= 0.15 ? 0.4 : 2; // a rolled chord is not held under one hand at once
    const hand = (i0, i1, c, tc) => {
      if (i0 >= i1) return 0;
      const lo = ps[i0].pitch, hi = ps[i1 - 1].pitch;
      let v = 0;
      if (hi - lo > 12) v += stretch * (hi - lo - 12);
      if (i1 - i0 > 5) v += 10 * (i1 - i0 - 5);
      if (g.t - tc < 2.5) v += 0.15 * Math.abs((lo + hi) / 2 - c);
      return v;
    };
    // a run (single notes in quick steps) stays in the hand it is in until a beat
    const quick = n === 1 && before.pitch !== null && Math.abs(ps[0].pitch - before.pitch) <= 7 && g.t - before.t < 0.25 && mod(g.tick ?? 0, DIV) !== 0;
    let best = Infinity, cut = 0;
    for (let k = 0; k <= n; k++) {
      let c = hand(0, k, cl, tl) + hand(k, n, cr, tr);
      for (let i = 0; i < n; i++) {
        const p = ps[i].pitch;
        // the far side of middle C; and a note that would hang far off its staff on ledger lines
        c += i < k ? Math.max(0, p - 59) + 1.5 * Math.max(0, p - 64) : Math.max(0, 60 - p) + 3 * Math.max(0, 55 - p);
      }
      const gap = k > 0 && k < n ? ps[k].pitch - ps[k - 1].pitch : 99; // notes this close are one hand's
      c += gap < 5 ? 3 : gap < 8 ? 1.5 : 0;
      // ... unless the upper one sings out over what is below it: the melody over the left hand's chord
      if (k > 0 && k < n && ps[k].vel - ps.slice(0, k).reduce((a, p) => a + p.vel, 0) / k >= 25) c -= 2;
      if (quick && ((k === n && before.only === 1) || (k === 0 && before.only === 2))) c += 4;
      if (c < best) { best = c; cut = k; }
    }
    ps.forEach((p, i) => { p.staff = i < cut ? 2 : 1; });
    for (const p of all) if (p.hand) p.staff = p.hand === 'left' ? 2 : 1;
    // where each hand is now: by the notes that fell to it and those that were given to it
    const left = all.filter((p) => p.staff === 2), right = all.filter((p) => p.staff === 1);
    if (left.length) { cl = (left[0].pitch + left.at(-1).pitch) / 2; tl = g.t; }
    if (right.length) { cr = (right[0].pitch + right.at(-1).pitch) / 2; tr = g.t; }
    before = { t: g.t, only: !left.length ? 1 : !right.length ? 2 : 0, pitch: all.length === 1 ? all[0].pitch : null };
  }
}

// ---------- the score of a staff (new, but barVoices) ----------

// The clef of each instrument's staff, by its code: the violins' treble clef, the viola's alto clef,
// the cello's bass clef, the contrabass's bass clef with an 8 under it ('F8': its notes are written
// an octave above where they sound); null for a staff whose clef goes by its notes, treble or bass,
// and may change from bar to bar.
export const CLEFS = { vn1: 'G', vn2: 'G', va: 'C3', vc: 'F', cb: 'F8', other: null, deleted: null };

// The names of a staff's notes: those given (spelled's, of every note in view), and for the notes
// that have none there, the names spelled gives them by themselves.
function namesOf(notes, bars, names) {
  const missing = notes.filter((note) => !names?.has(note.id));
  return missing.length ? new Map([...spelled(missing, bars), ...(names ?? [])]) : names;
}

// The chords of a staff's voice as staffSigns reads them: [{ bar (its index), notes (with their
// staff and pitch) }].
const chordsOf = (events, bars) => events.map((ev) => ({ bar: barAt(bars, 'start', ev.tick), notes: ev.notes }));

// The middle of some pitches: of an even number, halfway between the two in the middle.
const middleOf = (pitches) => {
  const sorted = [...pitches].sort((a, b) => a - b), k = sorted.length >> 1;
  return sorted.length % 2 ? sorted[k] : (sorted[k - 1] + sorted[k]) / 2;
};

// A score worked out with the thirds of the quarter beats; where something throws in that, once more
// on their 16ths alone; where that throws too, { error: the key of the sentence the page writes in
// the staff's place, cause: what the second try threw, for the page to log, so that a fault of the
// program is not taken for music that cannot be written }. Nothing is thrown, so that one staff
// that cannot be written leaves the others.
function tried(attempt) {
  try {
    return attempt(true);
  } catch {
    try {
      return attempt(false);
    } catch (cause) {
      return { error: 'score.unwritable', cause };
    }
  }
}

// The clefs a staff of its own may be given (null besides: by its notes): those of the octave lines'
// table and 'F8'.
const KNOWN_CLEFS = new Set([...Object.keys(STAFF_LINES), 'F8']);

// The score of one staff, as the engraver (engrave.js) takes it, or { error: 'score.unwritable',
// cause } (tried):
//   { bars, staves: [the staff's pieces bar by bar (notate's), and a bar's rest in every bar as a
//     second staff, which nothing reads], extra: [[], []] and holds: [] (no voices of held notes),
//     clefs: [the staff's clef in every bar, and 'F' for the second], ottavas (octaveLines'),
//     staffCount: 1, groups (its chords, which staffSigns reads) }.
// notes: [{ id, tick, dur, pitch }] in file ticks (what else a note has is kept: seconds); names:
// spelled's (a note it has not is named by itself); clef: 'G', 'F', 'C3' (or another of CLEF_CODE's
// codes) stays in every bar, with octave lines either way; 'F8' is written an octave above where it
// sounds (pitch + 12, octave + 1), worked out as the bass clef and written 'F8' in every bar; null
// is the treble clef when the middle of its notes is middle C or higher, else the bass clef, and
// changes from a bar whose notes lie far from it (staffClefBars), with the usual octave lines. No
// notes: a bar's rest in every bar. A clef of no other code is the caller's mistake: no try is
// made, and the cause says the clef is not known.
// Each note of a piece (p.ev.notes) is a copy of the note it came from, with its id (of notes that
// went into one of their pitch at their place, the first: voiced), its name (step, alter, octave),
// its staff (1), and the pitch it is written at. The notes given are not changed.
// options: { write: what writes a voice } (notate; the tests give one that fails).
export function staffOf(notes, bars, names, clef, options = {}) {
  const write = options?.write ?? notate;
  if (clef !== null && clef !== undefined && !KNOWN_CLEFS.has(clef)) {
    const said = typeof clef === 'string' ? `'${clef}'` : `of type ${typeof clef}`;
    const cause = new Error(`staffOf: the clef ${said} is not known (a staff's clef is one of ${[...KNOWN_CLEFS].join(', ')}, or null)`);
    return { error: 'score.unwritable', cause };
  }
  return tried((thirds) => {
    const named = namesOf(notes, bars, names);
    const shift = clef === 'F8' ? 12 : 0;
    const copies = notes.map((note) => {
      const { step, alter, octave } = named.get(note.id);
      return { ...note, pitch: note.pitch + shift, step, alter, octave: octave + shift / 12, staff: 1 };
    });
    const free = clef === null || clef === undefined;
    const home = clef === 'F8' ? 'F' : !free ? clef : copies.length && middleOf(copies.map((n) => n.pitch)) < 60 ? 'F' : 'G';
    const events = voiced(copies, bars, { thirds });
    const staves = [write(events, bars), write([], bars)];
    const groups = chordsOf(events, bars);
    const { clefs, ottavas } = staffSigns({ bars, groups, staffCount: 1, home: [home], staves }, free);
    if (clef === 'F8') clefs[0] = bars.map(() => 'F8');
    return { bars, staves, extra: [[], []], holds: [], clefs, ottavas, staffCount: 1, groups };
  });
}

// The score of a grand staff, as staffOf's but of two staves (staffCount 2), or { error }: the upper
// in the treble clef and the lower in the bass clef, each changing where its notes stay far on the
// other side (clefBars), with the usual octave lines. The notes at one place of the grid are one
// chord, which splitHands cuts into the two staves; each staff is then voiced and written by itself.
// Each note of a piece is a copy with its name and its staff (1 the upper, 2 the lower).
// notes may have seconds, where they sound (as spelled has them): splitHands goes by them (how long
// ago a hand played, a run of quick notes); a chord without them is taken to be half a second a beat
// from the start.
// options: { write } as staffOf's. Anything else in its place, such as the clef a caller gives
// staffOf there (a code, or null), is as nothing given: a grand staff has its own clefs.
export function grandStaffOf(notes, bars, names, options = {}) {
  const write = options?.write ?? notate;
  return tried((thirds) => {
    const named = namesOf(notes, bars, names);
    const copies = notes.map((note) => ({ ...note, ...named.get(note.id), staff: undefined }));
    const all = voiced(copies, bars, { thirds });
    splitHands(all.map((ev) => {
      const seconds = ev.notes.map((n) => n.seconds).filter(Number.isFinite);
      const t = seconds.length ? Math.min(...seconds) : ev.tick / DIV / 2;
      return { t, last: seconds.length ? Math.max(...seconds) : t, tick: ev.tick - bars[barAt(bars, 'start', ev.tick)].start, notes: ev.notes };
    }));
    // a note that went into a note of its pitch at its place goes with that note: of the chords
    // nearest where it begins (no chord lies nearer than its own: voiced), the one that has its pitch
    const first = bars[0].start, end = bars.at(-1).start + bars.at(-1).n * DIV;
    for (const copy of copies) {
      if (copy.staff !== undefined) continue;
      const x = Math.min(Math.max(toScore(bars, copy.tick), first), end);
      let low = 0, high = all.length; // the first chord at x or after it
      while (low < high) {
        const middle = (low + high) >> 1;
        if (all[middle].tick < x) low = middle + 1;
        else high = middle;
      }
      const near = [all[low - 1], all[low]].filter(Boolean);
      const away = Math.min(...near.map((ev) => Math.abs(ev.tick - x)));
      const twin = near.filter((ev) => Math.abs(ev.tick - x) <= away + 1e-9).flatMap((ev) => ev.notes).find((n) => n.pitch === copy.pitch);
      copy.staff = twin ? twin.staff : copy.pitch < 60 ? 2 : 1;
    }
    const voices = [1, 2].map((staff) => voiced(copies.filter((n) => n.staff === staff), bars, { thirds }));
    const staves = voices.map((events) => write(events, bars));
    const groups = voices.flatMap((events) => chordsOf(events, bars));
    const { clefs, ottavas } = staffSigns({ bars, groups, staffCount: 2, home: ['G', 'F'], staves });
    return { bars, staves, extra: [[], []], holds: [], clefs, ottavas, staffCount: 2, groups };
  });
}

// The voices of one staff (si: 0 the upper, 1 the lower) in one bar, each with the number it is
// written under: the staff's own voice (main) under the staff's first number (1, 5), the voices of
// its held notes under the three after it (score.extra; this program writes none, so a staff has
// its own voice alone: the rest is as Played MIDI to MusicXML has it, tools/score_lib.mjs).
// But a notation program (MuseScore) takes the voices of a staff to lie one below the other in the
// order of their numbers: it sets a voice's rest above the notes of the voices after it and below
// those of the voices before it. So in a bar where a held note's voice has a rest to show, the
// voices are numbered from the top down: those of the held notes above the staff's own, the own,
// those below it (renumbered: the bar's numbers are then not the usual ones). Not where a note is
// tied over one of the bar's lines: a tie stays in its voice.
export function barVoices(score, si, bi) {
  const first = si === 0 ? 1 : 5, L = score.bars[bi].n * DIV;
  const voices = [{ no: first, pieces: score.staves[si][bi], main: true },
    ...(score.extra?.[si] ?? []).map((v, k) => ({ no: first + k + 1, pieces: v[bi] })).filter((v) => v.pieces.length)];
  const tiedOut = (v) => v.pieces.some((p) => !p.rest && ((p.tieStop && p.s === 0) || (p.tieStart && p.s + p.dur === L)));
  let renumbered = false;
  if (voices.some((v) => !v.main && v.pieces.some((p) => p.shown)) && !voices.some(tiedOut)) {
    const up = (v) => v.pieces.find((p) => !p.rest).ev.hold.up;
    [...voices.filter((v) => !v.main && up(v)), voices[0], ...voices.filter((v) => !v.main && !up(v))].forEach((v, k) => {
      renumbered ||= v.no !== first + k;
      v.no = first + k;
    });
  }
  return { voices, renumbered };
}
