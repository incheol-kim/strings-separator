// What a bar of a score is drawn as: the pure part of the score under the piano roll. A score
// (notation.js's staffOf and grandStaffOf) says which notes are written, how long, tied to what;
// that says no more than a file of MusicXML would, and a notation program decides the rest. The page
// draws without one, so what such a program would decide is decided here, in the simplest way that
// reads: where a note stands on its staff, which accidentals are shown, which way a stem goes, which
// notes share a beam, which rests are printed and where. No pixels: places are counted in score ticks
// from the start of the piece and in half staff spaces; the drawer paints them. No document, so
// that it is tested with node --test (web-tests/engrave.test.js).
// The rules are those of Played MIDI to MusicXML's tools/engrave.mjs, as they were there, but for
// what a score of this program does not have: voices of held notes, and chord names and fermatas
// (the file has none).
import { barVoices, beamStarts, beamBreaks, hookAhead, accidentalsOf } from './notation.js';

const STEPS = { C: 0, D: 1, E: 2, F: 3, G: 4, A: 5, B: 6 };
const MIDDLE = 4; // the middle line

// Where a note stands on a staff: half spaces up from the staff's bottom line (0 the bottom line,
// 4 the middle one, 8 the top one; below 0 and above 8 on lines of their own). note: { step, octave },
// as spelled names it (the note as it is written: in a staff of 'F8' already an octave up); clef: a
// code of notation.js's CLEF_CODE, or 'F8'. Under an 8va (ottava: 1) a note is written an octave
// lower, under an 8vb (-1) an octave higher.
// BOTTOM_LINE: the bottom line's note of each clef, as its step (C is 0 ... B is 6) and seven times
// its octave: E4 for 'G'; G2 for 'F'; F3 for the alto clef 'C3'; D3 for the tenor 'C4'; E3 for the
// treble clef an octave down 'G8'; and for 'F8', the contrabass's bass clef, G2 as for 'F': its
// notes are written an octave above where they sound, so that it is the bass staff's own.
// (The keys are quoted: tests/test_public_files.py takes a bare clef code after a comma for a decision.)
export const BOTTOM_LINE = Object.freeze({ 'G': 30, 'F': 18, 'C3': 24, 'C4': 22, 'G8': 23, 'F8': 18 });
export function staffPos(note, clef, ottava = 0) {
  return STEPS[note.step] + 7 * note.octave - BOTTOM_LINE[clef] - 7 * ottava;
}

// The bars to draw when a stretch of the roll's time axis is seen: those that begin from the last one
// before it to the last one at or before its end, and one more at either side (a tie comes in from
// the bar before, a clef change stands before its bar). barTicks: where each bar begins, in file
// ticks, in order; from, to: the stretch, in file ticks. -> [first, last], both included; with no
// bars, [0, -1], a range of nothing.
export function barsSeen(barTicks, from, to) {
  let first = 0, last = barTicks.length - 1;
  while (first < barTicks.length - 1 && barTicks[first + 1] < from) first++;
  while (last > 0 && barTicks[last] > to) last--;
  return [Math.max(0, first - 1), Math.min(barTicks.length - 1, last + 1)];
}

// The room a staff has in the score row, in half spaces from its bottom line: four and a quarter
// staff spaces above and below it, in which a note's head is whole down to ROW_LOW and up to
// ROW_HIGH. A note beyond is drawn as many octaves nearer as bring it into the room with space for a
// figure beside it (down to MARK_LOW, up to MARK_HIGH), and says how many (octave: 1, it sounds an
// octave above where it is drawn; -1, an octave below; 2 ...): the drawer writes "8" (15, 22) beside
// its head, as an octave is written for one note. So notes that are different notes stay different,
// where the row would cut them off: on the side of a staff that faces no other staff (a grand staff's
// upper staff above, its lower staff below; a staff alone both ways). The score has such a note at
// its own height. The bar given is not changed; the same bar is given back when nothing is beyond.
export const ROW_LOW = -7, ROW_HIGH = 15;
const MARK_LOW = -4, MARK_HIGH = 12;
export function withinRow(bar) {
  const fit = (staff, si) => {
    const below = si === bar.staves.length - 1, above = si === 0;
    const beyond = (n) => (below && n.pos < ROW_LOW ? -Math.ceil((MARK_LOW - n.pos) / 7) : above && n.pos > ROW_HIGH ? Math.ceil((n.pos - MARK_HIGH) / 7) : 0);
    if (!staff.voices.some((v) => v.runs.some((run) => run.chords.some((chord) => chord.notes.some(beyond))))) return staff;
    const note = (n) => (beyond(n) ? { ...n, pos: n.pos - 7 * beyond(n), octave: beyond(n) } : n);
    return { ...staff, voices: staff.voices.map((v) => ({ ...v, runs: v.runs.map((run) => ({ ...run, chords: run.chords.map((chord) => ({ ...chord, notes: chord.notes.map(note).sort((a, b) => a.pos - b.pos) })) })) })) };
  };
  const staves = bar.staves.map(fit);
  return staves.every((staff, si) => staff === bar.staves[si]) ? bar : { ...bar, staves };
}

// One bar of a score (bi: which, from 0) as what is drawn:
// { tick (where the bar begins, in score ticks), n (its beats; a fraction in a bar cut short), dotted
//   (its beats are dotted quarters), half (a bar over two: its beats are quarters), group (a bar of
//   eighths: its grouping, else null), timeSig (the file's time signature is written here: at the first
//   bar, and wherever a bar's file signature differs from that of the bar before it, and nowhere
//   else; so a bar cut short by a signature inside it writes one only when it is the first bar or
//   the first bar of its signature), sig (that signature as the file has
//   it, [numerator, denominator]: what is written), key (its key signature: so many sharps, flats
//   below 0, 0 for none), keyShown (it is another than the bar before had; in the first bar, it is
//   not none), staves: [upper, lower], or of a score of one staff (staffCount 1) [its one staff] }.
// A staff: { clef (its code: 'G' or 'F', and in a staff of its own also 'C3', 'C4', 'G8', 'F8'),
//   clefChanged (it is another than the bar before had), ottava (the bar is under an 8va, 1; under an
//   8vb, -1), voices }. A score has one voice to a staff: { main, runs, rests, tuplets }.
// A run is what one beam holds, or one note alone: { up (the stems go up), beamed, chords }.
//   Eighths and 16ths that follow each other without a gap inside one beat, or inside one tuplet,
//   share a beam (notation.js's beamStarts). The stem goes away from the note of the run farthest
//   from the middle line (down when the farthest above and below are as far).
// A chord: { tick, dur, type ('whole' ... '16th': the grid is the 16ths, so no 32nd is written here),
//   dots, flags (0, 1 an eighth's, 2 a 16th's; the code also reads 3 for a 32nd's, which a score of
//   this program does not have), apart (true: the second and third beams of its beam break before it;
//   it needs 32nds, so none here), ahead (true: a hook of its own points forward), tied (a tie goes on from it to its
//   next piece), notes }, its notes from the lowest up: { pos (staffPos), acc (-1, 0, 1: the sign to
//   show; null: none), column (of the sign: 0 next to the note, 1 a column further left ...; null
//   without a sign), aside (it stands on the other side of the stem: of two notes a step apart or on
//   one line, the upper with a stem up, the lower with a stem down), key (the id of the note it
//   writes: what the page knows the note by; a note written an octave up for a staff of 'F8' keeps the
//   id) }. An accidental is shown as notation.js's accidentalsOf says: where the note on a line or in
//   a space is another than the last one there in the bar (before any: than the key signature has that
//   letter), over all the staff's voices in the order of time, and not on a note a tie leads to.
//   Signs a sixth or less apart stand in columns.
// A rest: { tick, dur, type (null for a whole bar's), dots, measure, off (staff spaces up from where
//   a rest stands by itself: 0, a rest of a staff's one voice stands by itself) }.
// A tuplet: { number, from, to (score ticks), up (its number stands above), bracket (no single beam
//   holds all of it, so it needs one) }.
export function engraveBar(score, bi) {
  const { bars, clefs, ottavas } = score;
  const bar = bars[bi];
  const key = bar.key ?? 0, keyBefore = bi > 0 ? bars[bi - 1].key ?? 0 : 0; // the key signature: so many sharps, or flats below 0
  const staves = (score.staffCount === 1 ? [0] : [0, 1]).map((si) => {
    const clef = clefs[si][bi];
    const line = ottavas.find((o) => o.staff === si && bi >= o.from && bi <= o.to);
    const ottava = line ? (line.below ? -1 : 1) : 0;
    const { voices } = barVoices(score, si, bi);
    // the signs the bar's notes show: accidentalsOf's rule, over all the voices of the staff
    const accidentals = new Map([...accidentalsOf(voices.flatMap((v) => v.pieces), key)].map(([p, signs]) => [p, new Map(p.ev.notes.map((n, k) => [n, signs[k]]))]));
    const drawn = voices.map((v) => {
      const runs = [], rests = [], groups = []; // groups: the pieces of each tuplet, { p, chord, run }
      let run = null, inTuplet = false;
      const starts = beamStarts(v.pieces, bar); // which notes share a beam
      for (const [at, p] of v.pieces.entries()) {
        const tick = bar.start + p.s;
        if (p.triplet && !inTuplet) groups.push([]);
        inTuplet = Boolean(p.triplet) && p.tuplet !== 'stop';
        if (p.rest) {
          run = null;
          if (p.triplet) groups.at(-1).push({ p });
          rests.push({ tick, dur: p.dur, type: p.measure ? null : p.type, dots: p.measure ? 0 : p.dots, measure: Boolean(p.measure), off: 0 });
          continue;
        }
        const signs = p.tieStop ? null : accidentals.get(p);
        const chord = {
          tick, dur: p.dur, type: p.type, dots: p.dots, flags: p.type === 'eighth' ? 1 : p.type === '16th' ? 2 : p.type === '32nd' ? 3 : 0,
          tied: Boolean(p.tieStart),
          notes: p.ev.notes.map((n) => ({ pos: staffPos(n, clef, ottava), acc: signs ? signs.get(n) : null, column: null, aside: false, key: n.id }))
            .sort((a, b) => a.pos - b.pos),
        };
        if (run && starts[at] === false) run.chords.push(chord);
        else runs.push(run = { flagged: chord.flags > 0, chords: [chord] });
        if (p.triplet) groups.at(-1).push({ p, chord, run });
      }
      for (const r of runs) {
        const places = r.chords.flatMap((c) => c.notes.map((n) => n.pos));
        r.up = MIDDLE - Math.min(...places) > Math.max(...places) - MIDDLE;
        for (const chord of r.chords) {
          // of two notes a step apart one stands aside: counted from the end the stem leaves from
          let before = null;
          for (const n of r.up ? chord.notes : [...chord.notes].reverse()) {
            n.aside = before !== null && Math.abs(n.pos - before.pos) <= 1 && !before.aside; // (or on the very line: B flat with B natural)
            before = n;
          }
          // the signs from the top note down: a new column where the one in the column is a sixth or less above
          const columns = [];
          for (const n of [...chord.notes].reverse()) {
            if (n.acc === null) continue;
            let column = columns.findIndex((above) => above - n.pos >= 6);
            if (column < 0) column = columns.length;
            columns[column] = n.pos;
            n.column = column;
          }
        }
      }
      const tuplets = groups.filter((g) => g.some((it) => it.chord)).map((g) => {
        const played = g.filter((it) => it.chord);
        return {
          number: g[0].p.mod[0], from: bar.start + g[0].p.s, to: bar.start + g.at(-1).p.s + g.at(-1).p.dur,
          up: played.filter((it) => it.run.up).length * 2 >= played.length,
          // (a beam that holds a note from outside as well does not show the tuplet)
          bracket: !(played.length === g.length && played[0].run.chords.length === played.length && played.length > 1 && played.every((it) => it.run === played[0].run)),
        };
      });
      // (a beam with 32nds shows its eighths: the chords before which its second and third beams break, beamBreaks; and which way a hook of a chord points that has a beam to itself, hookAhead)
      for (const r of runs) {
        const breaks = beamBreaks(bar, r.chords.map((chord) => chord.flags));
        r.chords.forEach((chord, k) => { if (k > 0 && breaks(chord.tick)) chord.apart = true; });
        r.chords.forEach((chord, k) => {
          if (hookAhead(k, r.chords.length, chord.tick - bar.start, chord.dur, k > 0 && !chord.apart, k < r.chords.length - 1 && !r.chords[k + 1].apart)) chord.ahead = true;
        });
      }
      return { main: Boolean(v.main), runs: runs.map((r) => ({ up: r.up, beamed: r.flagged && r.chords.length > 1, chords: r.chords })), rests, tuplets };
    });
    return { clef, clefChanged: bi > 0 && clefs[si][bi - 1] !== clef, ottava, voices: drawn };
  });
  const before = bars[bi - 1];
  // (the file's own time signature, not the score's figure for the bar: 7/16 is not 7/8. Shown at the
  // first bar and wherever it differs from the bar before's; a bar cut short keeps the file's
  // signature it was cut from, so it shows one only if it is the first, or the first of its signature)
  const changed = bi === 0 || before.sig.join('/') !== bar.sig.join('/');
  return { tick: bar.start, n: bar.n, dotted: Boolean(bar.dotted), half: Boolean(bar.half), group: bar.group ?? null, timeSig: changed, sig: [...bar.sig], key, keyShown: key !== keyBefore, staves };
}
