// The score's staves on a canvas: a staff (or a grand staff) for each track the piano roll shows,
// one under the other, along the roll's time axis. What is drawn where in a bar is worked out by the
// pure modules (notation.js writes a staff's notes as a score, engrave.js a bar of it as what is
// drawn: places on the staves, accidentals, stems, beams, rests, tuplets); this file turns it into
// pixels. It is handed its canvas, its colours and what to draw, and holds nothing of the page but
// whether the music font has come (fontIs).
//
// A note's head begins exactly where its written place is on the roll's time axis, as a note of the
// roll begins where it is played: the two can be compared, and the playhead meets both alike. A bar
// line is drawn a little before its time (BACK), as a score sets it before the first note of its
// bar, so that an accidental of that note has room after it. The time signature (the file's own, as
// it is written there) stands between the staves of a grand staff and under a staff alone, where no
// downbeat's note stands; the key signature beside it, as its number and sign ("3♭"), where it
// changes. Beams are level. Not drawn: loudness, tempo words, texts.
//
// The drawing is Played MIDI to MusicXML's (tools/editor/score_view.js), as it was there, but for
// what a score of this program does not have (chord names, the bands of tuplets set by hand, the
// buttons of held notes, the pedal, a line of words under the staves) and the time axis: there seconds,
// here the roll's ticks (xOf).
//
// Music font: Bravura (Steinberg Media Technologies; SIL Open Font License 1.1: fonts/Bravura-OFL.txt),
// by the code points of SMuFL. A glyph is four staff spaces to the em and has its origin where SMuFL
// sets it (a notehead's on its line, a clef's on the line it names). Words are in the page's font.
//
//   fontIs(state)       whether the music font has come: 'loading', 'ready' or 'failed' (the page loads
//                       it and says which); fontState() what it was told last
//   drawStaves(ctx, rect, xOf, staves, colours, { chosen, from, to, said })
//                       the staves that lie in rect, and of them the bars in view. said: what the pane says in
//                       place of them (geometry.scoreSays): 'score.failed' or 'score.loading', that sentence
//                       alone; 'score.zoom' (too narrow to read), the staves' lines and the sentence, nothing
//                       engraved; null (not given), the staves. Gives back { first, last }: the bars drawn
//                       (first > last: none)
//   drawGutter(ctx, rect, staves, colours, leftTick, said)
//                       the strip left of the staves: each staff's name, and the clef, the time signature and
//                       the key in force at the left edge of what is seen; with said 'score.zoom' the names
//                       and the staves' beginnings alone, with the font's sentences nothing
//
// rect: { y, h, width, bands }: the pane on its canvas, and where each staff lies in it (geometry.scoreBands,
//   one for each of staves). staves: [{ key, name, staves (1, or 2: a grand staff), score (notation.js's
//   staffOf or grandStaffOf; null: it cannot be written, and its band says so), drawn (what each bar is
//   drawn as, kept here for the score's life: an array, empty at first) }]; their scores have the same bars.
// colours: { paper, ink, muted (words), line (between two staves), chosen (the head of a chosen note),
//   font (the page's font family, for words) }. xOf: a score tick -> x on the canvas. chosen: the ids of
//   the notes chosen. from, to: the file ticks in view (the bars drawn: engrave.barsSeen). leftTick: the
//   file tick at the left edge of what is seen.
import { DIV } from './notation.js';
import { barsSeen, engraveBar, withinRow } from './engrave.js';
import { STAFF_ROOM } from './geometry.js';
import { t } from './i18n.js';

export const GLYPH = {
  gClef: 0xE050, gClef8vb: 0xE052, cClef: 0xE05C, fClef: 0xE062, fClef8vb: 0xE064, gClefChange: 0xE07A, cClefChange: 0xE07B, fClefChange: 0xE07C, timeSig0: 0xE080,
  whole: 0xE0A2, half: 0xE0A3, black: 0xE0A4, flag8thUp: 0xE240, flag8thDown: 0xE241, flag16thUp: 0xE242, flag16thDown: 0xE243, flag32ndUp: 0xE244, flag32ndDown: 0xE245,
  flat: 0xE260, natural: 0xE261, sharp: 0xE262, restWhole: 0xE4E3, restHalf: 0xE4E4, restQuarter: 0xE4E5, rest8th: 0xE4E6, rest16th: 0xE4E7, rest32nd: 0xE4E8,
  dot: 0xE1E7, tuplet0: 0xE880, ottava: 0xE511, ottavaBassa: 0xE51C,
};
// A clef by its code (notation.js's CLEF_CODE, and 'F8' the contrabass's: the bass clef with an 8 under
// it, SMuFL's fClef8vb): its sign, and the line it stands on (half spaces up from the bottom line).
// (The keys are quoted: tests/test_public_files.py takes a bare clef code after a comma for a decision.)
const CLEF = { 'G': [GLYPH.gClef, 2], 'F': [GLYPH.fClef, 6], 'C3': [GLYPH.cClef, 4], 'C4': [GLYPH.cClef, 6], 'G8': [GLYPH.gClef8vb, 2], 'F8': [GLYPH.fClef8vb, 6] };
// ... and as it is drawn small where a staff goes over to it
const CLEF_CHANGE = { 'G': [GLYPH.gClefChange, 2], 'F': [GLYPH.fClefChange, 6], 'C3': [GLYPH.cClefChange, 4], 'C4': [GLYPH.cClefChange, 6], 'G8': [GLYPH.gClefChange, 2], 'F8': [GLYPH.fClefChange, 6] };
const ACCIDENTAL = { '-1': GLYPH.flat, 0: GLYPH.natural, 1: GLYPH.sharp };
const REST = { whole: GLYPH.restWhole, half: GLYPH.restHalf, quarter: GLYPH.restQuarter, eighth: GLYPH.rest8th, '16th': GLYPH.rest16th, '32nd': GLYPH.rest32nd };
const FLAG = { 1: '8th', 2: '16th', 3: '32nd' }; // a note's flag by how many it has
const ch = (code) => String.fromCodePoint(code);
// A key signature as it is written: its number and sign ("3♭", "2♯"), a natural where it ends.
const keyLabel = (key) => (key > 0 ? `${key}♯` : key < 0 ? `${-key}♭` : '♮');
const GUTTER_STAFF = 64; // pixels of the gutter's right end where the staves begin, with their clef and key

// Whether the music font has come: 'loading', 'ready' or 'failed'. The page loads the font and says
// which; a browser asked whether it has a font of that name answers yes for one it has not, so it is
// not asked. Until the font is ready the pane says where it is, and draws no staff.
let font = 'loading';
export const fontIs = (state) => { font = state; };
export const fontState = () => font;

// Where the staves of a band lie (band: { y, h, staves }): sp is a staff space, top the y of each
// staff's top line; a place on a staff is counted in half spaces up from its bottom line
// (engrave.js's staffPos). A staff has four and a half spaces over it and four under it; a grand
// staff's lower staff the other way round. The key signature is not drawn on the staves (they lie on
// a time axis: seven signs after a bar line would stand on the first beat's notes): it is written as
// its number and sign where the metre stands. The accidentals of the notes go by it.
function geometry(band) {
  const staves = band.staves ?? 1, sp = band.h / (STAFF_ROOM * staves);
  const top = staves === 1 ? [band.y + 4.5 * sp] : [band.y + 4.5 * sp, band.y + 16.5 * sp];
  return { sp, top, yOf: (si, pos) => top[si] + 4 * sp - (pos * sp) / 2 };
}
const seenIn = (rect, band) => band.y + band.h > rect.y && band.y < rect.y + rect.h;

// Where each bar of a score's bars begins in the file (barsSeen's list), made once for the bars.
const barTicks = new WeakMap();
const ticksOf = (bars) => {
  if (!barTicks.has(bars)) barTicks.set(bars, bars.map((bar) => bar.tick));
  return barTicks.get(bars);
};
// The bar that holds a file tick (the first when the tick is before it).
function barAtTick(bars, tick) {
  let bi = bars.length - 1;
  while (bi > 0 && bars[bi].tick > tick) bi--;
  return bi;
}

// A text as wide as there is room for (width), with "…" where it is cut.
function fitted(ctx, text, width) {
  if (ctx.measureText(text).width <= width) return text;
  let cut = text;
  while (cut.length > 1 && ctx.measureText(`${cut}…`).width > width) cut = cut.slice(0, -1);
  return `${cut}…`;
}

export function drawGutter(ctx, rect, staves, colours, leftTick, said = null) {
  const c = colours;
  ctx.save();
  ctx.beginPath();
  ctx.rect(0, rect.y, rect.width, rect.h);
  ctx.clip();
  ctx.fillStyle = c.paper;
  ctx.fillRect(0, rect.y, rect.width, rect.h);
  if (said !== null && said !== 'score.zoom') { // (the font has not come: no staff, no clef)
    ctx.restore();
    return;
  }
  const x0 = Math.max(0, rect.width - GUTTER_STAFF);
  staves.forEach((staff, k) => {
    const band = rect.bands[k];
    if (!band || !seenIn(rect, band)) return;
    const { sp, top, yOf } = geometry(band);
    if (k > 0) { // a faint line between two staves
      ctx.fillStyle = c.line;
      ctx.fillRect(0, Math.round(band.y), rect.width, 1);
    }
    // whose staff it is: its name, in the middle of its staff (between the two of a grand staff)
    const middle = top.length > 1 ? (top[0] + 4 * sp + top[1]) / 2 : top[0] + 2 * sp;
    ctx.font = `12px ${c.font}`;
    ctx.textBaseline = 'middle';
    ctx.textAlign = 'left';
    ctx.fillStyle = c.muted;
    ctx.fillText(fitted(ctx, staff.name, x0 - 16), 8, middle);
    if (said === null && !staff.score) return; // (it cannot be written: its band says so)
    // the staves' beginnings, and the clef, the time signature and the key in force at the left edge of what
    // is seen (too narrow to read, the beginnings alone: there is no score to take them from)
    ctx.fillStyle = c.ink;
    ctx.globalAlpha = 0.5;
    for (const y of top) for (let line = 0; line < 5; line++) ctx.fillRect(x0, Math.round(y + line * sp), rect.width - x0, 1);
    ctx.globalAlpha = 1;
    ctx.fillRect(x0, top[0], 1, top.at(-1) + 4 * sp - top[0]);
    if (said !== null) return;
    const { bars, clefs } = staff.score, bi = barAtTick(bars, leftTick);
    ctx.font = `${4 * sp}px Bravura`;
    ctx.textBaseline = 'alphabetic';
    // the clef, and after it the time signature on the staff, each of its numbers in two of its spaces
    // (the staves draw the time signature where it changes, which at the very beginning lies left of them)
    const numbers = bars[bi].sig.map((number) => [...String(number)].map((digit) => ch(GLYPH.timeSig0 + Number(digit))).join(''));
    const wide = Math.max(...numbers.map((text) => ctx.measureText(text).width));
    top.forEach((_, si) => {
      const [sign, line] = CLEF[clefs[si][bi]] ?? CLEF.G;
      ctx.fillText(ch(sign), x0 + 8, yOf(si, line));
      numbers.forEach((text, k) => ctx.fillText(text, x0 + 8 + 3.3 * sp + (wide - ctx.measureText(text).width) / 2, yOf(si, k === 0 ? 6 : 2)));
    });
    const key = bars[bi].key ?? 0;
    if (key) {
      ctx.font = `700 ${Math.max(10, Math.round(1.5 * sp))}px ${c.font}`;
      ctx.textBaseline = 'middle';
      ctx.textAlign = 'right';
      ctx.fillText(keyLabel(key), rect.width - 2, top.length > 1 ? middle : top[0] + 6 * sp);
      ctx.textAlign = 'left';
    }
  });
  ctx.restore();
}

export function drawStaves(ctx, rect, xOf, staves, colours, { chosen = new Set(), from = -Infinity, to = Infinity, said = null } = {}) {
  const c = colours;
  ctx.save();
  ctx.beginPath();
  ctx.rect(0, rect.y, rect.width, rect.h);
  ctx.clip();
  ctx.fillStyle = c.paper;
  ctx.fillRect(0, rect.y, rect.width, rect.h);
  // (a text wider than the pane is broken into lines, about the height it was to stand at)
  const say = (text, y = rect.y + rect.h / 2, px = 13, least = rect.y) => {
    ctx.font = `${px}px ${c.font}`;
    ctx.fillStyle = c.muted;
    ctx.textBaseline = 'middle';
    ctx.textAlign = 'left';
    const lines = [''];
    for (const word of String(text).split(' ')) {
      const longer = lines.at(-1) ? `${lines.at(-1)} ${word}` : word;
      if (lines.at(-1) && ctx.measureText(longer).width > rect.width - 24) lines.push(word);
      else lines[lines.length - 1] = longer;
    }
    const step = px + 4, first = Math.max(least + step / 2 + 2, y - ((lines.length - 1) * step) / 2);
    lines.forEach((line, k) => ctx.fillText(line, 12, first + k * step));
  };
  if (said === 'score.failed' || said === 'score.loading') {
    say(said === 'score.failed' ? t('score.failed') : t('score.loading'));
    ctx.restore();
    return { first: 0, last: -1 };
  }
  const bands = rect.bands;
  // Too narrow to read: the staves' lines across the pane, and in the middle of the pane, on a patch of
  // paper that the lines do not run through, the sentence that says to zoom in. Nothing is engraved.
  if (said === 'score.zoom') {
    staves.forEach((staff, k) => {
      const band = bands[k];
      if (!band || !seenIn(rect, band)) return;
      const { sp, top } = geometry(band);
      if (k > 0) {
        ctx.fillStyle = c.line;
        ctx.fillRect(0, Math.round(band.y), rect.width, 1);
      }
      ctx.fillStyle = c.ink;
      ctx.globalAlpha = 0.5;
      for (const y of top) for (let line = 0; line < 5; line++) ctx.fillRect(0, Math.round(y + line * sp), rect.width, 1);
      ctx.globalAlpha = 1;
    });
    const text = t('score.zoom'), middle = rect.y + rect.h / 2;
    ctx.font = `13px ${c.font}`;
    const wide = ctx.measureText(text).width;
    ctx.fillStyle = c.paper;
    ctx.fillRect(Math.round((rect.width - wide) / 2 - 12), Math.round(middle - 13), Math.round(wide + 24), 26);
    ctx.fillStyle = c.muted;
    ctx.textBaseline = 'middle';
    ctx.textAlign = 'center';
    ctx.fillText(text, rect.width / 2, middle);
    ctx.restore();
    return { first: 0, last: -1 };
  }

  const bars = staves.find((staff) => staff.score)?.score.bars ?? [];
  const [first, last] = barsSeen(ticksOf(bars), from, to);
  // What is drawn with a band's geometry: its staff space, where its staves lie, the fonts in its size,
  // and how a time and a glyph are put there.
  const toolsOf = (band) => {
    const { sp, top, yOf } = geometry(band);
    const X = xOf;
    const BACK = 1.4 * sp, stemT = Math.max(1, 0.12 * sp), beamT = 0.5 * sp;
    const barX = (bi) => Math.round(X(bars[bi].start) - BACK);
    const big = `${4 * sp}px Bravura`, small = `${3 * sp}px Bravura`;
    const glyph = (code, x, y, font = big) => {
      if (ctx.font !== font) ctx.font = font;
      ctx.fillText(ch(code), x, y);
    };
    const widthOf = (code, font = big) => {
      if (ctx.font !== font) ctx.font = font;
      return ctx.measureText(ch(code)).width;
    };
    const bottom = (si) => top[si] + 4 * sp;
    return { sp, top, yOf, X, BACK, stemT, beamT, barX, big, small, glyph, widthOf, bottom, lowest: bottom(top.length - 1) };
  };

  // One staff in its band: the staves, every bar that is seen (notes, rests, tuplets, bar lines, the
  // metre and the key where they change), the 8va. A staff that cannot be written says so, in its band.
  const drawStaff = (staff, band, nth) => {
    if (nth > 0) { // a faint line between two staves
      ctx.fillStyle = c.line;
      ctx.fillRect(0, Math.round(band.y), rect.width, 1);
    }
    if (!staff.score) {
      say(t('score.unwritable'), band.y + band.h / 2, 12, band.y);
      return;
    }
    const { score } = staff, { ottavas } = score;
    const { sp, top, yOf, X, BACK, stemT, beamT, barX, small, glyph, widthOf, bottom, lowest } = toolsOf(band);
    ctx.textBaseline = 'alphabetic';
    ctx.textAlign = 'left';
    ctx.fillStyle = c.ink;
    const width = { black: widthOf(GLYPH.black), whole: widthOf(GLYPH.whole), restWhole: widthOf(GLYPH.restWhole) };

    // the staves, as far as the piece goes
    const end = bars.at(-1).start + bars.at(-1).n * DIV;
    const xa = Math.max(0, X(bars[0].start) - BACK), xb = Math.min(rect.width, X(end));
    ctx.globalAlpha = 0.5;
    for (const y of top) for (let k = 0; k < 5; k++) ctx.fillRect(xa, Math.round(y + k * sp), Math.max(0, xb - xa), 1);
    ctx.globalAlpha = 1;

    const ledgers = (x, w, si, lo, hi) => {
      for (let pos = -2; pos >= lo; pos -= 2) ctx.fillRect(x - 0.4 * sp, Math.round(yOf(si, pos)), w + 0.8 * sp, 1);
      for (let pos = 10; pos <= hi; pos += 2) ctx.fillRect(x - 0.4 * sp, Math.round(yOf(si, pos)), w + 0.8 * sp, 1);
    };
    const tie = (x1, x2, y, below) => {
      if (x2 - x1 < 2) return;
      const h = (below ? 1 : -1) * Math.min(0.9 * sp, 0.3 * sp + 0.05 * (x2 - x1));
      ctx.beginPath();
      ctx.moveTo(x1, y);
      ctx.quadraticCurveTo((x1 + x2) / 2, y + 2 * h, x2, y);
      ctx.quadraticCurveTo((x1 + x2) / 2, y + 1.4 * h, x1, y);
      ctx.fill();
    };

    // One beam's notes, or a note alone. ends: where each chord's stem ends (for a tuplet's number).
    const drawRun = (run, si, ends) => {
      const { up } = run, mid = yOf(si, 4);
      // a stem is three and a half spaces long, and reaches the middle line at least
      const tipOf = (chord) => (up ? Math.min(yOf(si, chord.notes.at(-1).pos) - 3.5 * sp, mid) : Math.max(yOf(si, chord.notes[0].pos) + 3.5 * sp, mid));
      const beam = run.beamed ? (up ? Math.min(...run.chords.map(tipOf)) : Math.max(...run.chords.map(tipOf))) : null;
      const stems = [];
      for (const chord of run.chords) {
        const x = X(chord.tick), whole = chord.type === 'whole';
        const head = whole ? GLYPH.whole : chord.type === 'half' ? GLYPH.half : GLYPH.black, w = whole ? width.whole : width.black;
        // a note that stands aside is on the other side of the stem
        const side = (up ? 1 : -1) * (w - stemT), anyAside = chord.notes.some((n) => n.aside);
        const left = x + (anyAside && !up ? side : 0), right = x + w + (anyAside && up ? side : 0);
        ctx.fillStyle = c.ink;
        ledgers(left, right - left, si, chord.notes[0].pos, chord.notes.at(-1).pos);
        for (const n of chord.notes) {
          const y = yOf(si, n.pos);
          if (n.acc !== null) glyph(ACCIDENTAL[n.acc], left - 0.25 * sp - (n.column + 1) * 1.05 * sp, y);
          if (n.key !== null && chosen.has(n.key)) { // a chosen note: its head in the colour of what is chosen, a little heavier
            ctx.fillStyle = c.chosen;
            ctx.strokeStyle = c.chosen;
            ctx.lineWidth = Math.max(1, 0.15 * sp);
            glyph(head, x + (n.aside ? side : 0), y);
            ctx.strokeText(ch(head), x + (n.aside ? side : 0), y);
          } else {
            ctx.fillStyle = c.ink;
            glyph(head, x + (n.aside ? side : 0), y);
          }
          if (n.octave) { // the note lies further down (up) than the staff has room for: it is drawn so many octaves nearer, with the figure for that beyond its head
            const size = Math.max(8, Math.round(1.25 * sp));
            ctx.font = `italic 700 ${size}px ${c.font}`;
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';
            ctx.fillText(String(7 * Math.abs(n.octave) + 1), x + w / 2 + (n.aside ? side : 0), y - Math.sign(n.octave) * 1.5 * sp);
            ctx.textAlign = 'left';
            ctx.textBaseline = 'alphabetic';
          }
          ctx.fillStyle = c.ink;
          for (let k = 0; k < chord.dots; k++) glyph(GLYPH.dot, right + 0.35 * sp + k * 0.6 * sp, y - (n.pos % 2 === 0 ? sp / 2 : 0)); // (a dot beside a line stands in the space above)
          if (chord.tied) tie(right + 0.15 * sp, X(chord.tick + chord.dur) - 0.15 * sp, y + (up ? 0.55 : -0.55) * sp, up);
        }
        let tip = up ? yOf(si, chord.notes.at(-1).pos) - 0.6 * sp : yOf(si, chord.notes[0].pos) + 0.6 * sp; // (a whole note: the edge of its head)
        let stem = null;
        if (!whole) {
          const yLow = yOf(si, chord.notes[0].pos), yHigh = yOf(si, chord.notes.at(-1).pos);
          tip = beam ?? tipOf(chord);
          stem = up ? x + w - stemT : x;
          if (up) ctx.fillRect(stem, tip, stemT, yLow - 0.168 * sp - tip);
          else ctx.fillRect(stem, yHigh + 0.168 * sp, stemT, tip - yHigh - 0.168 * sp);
          if (beam === null && chord.flags) glyph(GLYPH[`flag${FLAG[chord.flags] ?? '16th'}${up ? 'Up' : 'Down'}`], stem, tip);
        }
        ends.set(chord, tip);
        stems.push({ x: stem, flags: chord.flags, apart: Boolean(chord.apart), ahead: Boolean(chord.ahead) });
      }
      if (beam !== null) {
        ctx.fillStyle = c.ink;
        ctx.fillRect(stems[0].x, up ? beam : beam - beamT, stems.at(-1).x + stemT - stems[0].x, beamT);
        for (const level of [2, 3]) { // the second beam of the 16ths, the third of the 32nds
          const further = up ? beam + (level - 1) * 0.75 * sp : beam - beamT - (level - 1) * 0.75 * sp;
          stems.forEach((s, k) => {
            if (s.flags < level) return;
            // (the beams of this level break before a chord that says so: a beam with 32nds shows its eighths)
            const next = stems[k + 1], prev = stems[k - 1], joinsNext = next?.flags >= level && !next.apart, joinsPrev = prev?.flags >= level && !s.apart;
            if (joinsNext) ctx.fillRect(s.x, further, next.x + stemT - s.x, beamT);
            else if (!joinsPrev) { // a 16th alone among eighths (a 32nd among 16ths): a stub towards the note its figure belongs with
              const back = Boolean(prev) && !(s.ahead && next);
              const stub = Math.min(width.black, 0.5 * Math.abs((back ? prev : next ?? prev).x - s.x));
              ctx.fillRect(back ? s.x - stub : s.x, further, stub + (back ? stemT : 0), beamT);
            }
          });
        }
      }
    };

    const drawn = staff.drawn; // (what each bar is drawn as is worked out once for a score)
    for (let bi = first; bi <= last; bi++) {
      const bar = drawn[bi] ??= withinRow(engraveBar(score, bi)); // (a note beyond the room of its staff is drawn an octave nearer, with an 8 beside it)
      bar.staves.forEach((barStaff, si) => {
        for (const voice of barStaff.voices) {
          const ends = new Map();
          for (const run of voice.runs) drawRun(run, si, ends);
          ctx.fillStyle = c.ink;
          for (const rest of voice.rests) {
            const code = rest.measure ? GLYPH.restWhole : REST[rest.type];
            // a bar's rest in the middle of its bar; the others at their time
            const x = rest.measure ? (barX(bi) + X(bar.tick + bar.n * DIV) - BACK) / 2 - width.restWhole / 2 : X(rest.tick);
            glyph(code, x, yOf(si, rest.measure || rest.type === 'whole' ? 6 : 4) - rest.off * sp);
            for (let k = 0; k < rest.dots; k++) glyph(GLYPH.dot, x + widthOf(code) + 0.3 * sp + k * 0.6 * sp, yOf(si, 5) - rest.off * sp);
          }
          // tuplets: their number, in a bracket unless one beam holds them all
          for (const tuplet of voice.tuplets) {
            const inside = (thing) => thing.tick >= tuplet.from && thing.tick < tuplet.to;
            const played = voice.runs.flatMap((run) => run.chords).filter(inside);
            const x1 = X(tuplet.from), x2 = Math.max(...played.map((chord) => X(chord.tick)), ...voice.rests.filter(inside).map((rest) => X(rest.tick))) + width.black;
            const tips = played.map((chord) => ends.get(chord));
            const edge = tuplet.up ? Math.min(top[si], ...tips) - 0.5 * sp : Math.max(bottom(si), ...tips) + 0.5 * sp;
            const digits = [...String(tuplet.number)], nw = widthOf(GLYPH.tuplet0, small) * digits.length, mid = (x1 + x2) / 2;
            digits.forEach((d, k) => glyph(GLYPH.tuplet0 + Number(d), mid - nw / 2 + (k * nw) / digits.length, tuplet.up ? edge : edge + 1.15 * sp, small));
            if (tuplet.bracket) {
              const y = Math.round(tuplet.up ? edge - 0.55 * sp : edge + 0.55 * sp), hook = (tuplet.up ? 1 : -1) * 0.5 * sp;
              ctx.fillRect(x1, y, Math.max(0, mid - nw / 2 - 0.3 * sp - x1), 1);
              ctx.fillRect(mid + nw / 2 + 0.3 * sp, y, Math.max(0, x2 - mid - nw / 2 - 0.3 * sp), 1);
              ctx.fillRect(x1, Math.min(y, y + hook), 1, Math.abs(hook));
              ctx.fillRect(x2 - 1, Math.min(y, y + hook), 1, Math.abs(hook));
            }
          }
        }
        // a clef that changes (a grand staff's, or a staff's whose clef goes by its notes): the new one small, before the bar line
        if (barStaff.clefChanged) glyph((CLEF_CHANGE[barStaff.clef] ?? CLEF_CHANGE.G)[0], barX(bi) - 2.1 * sp, yOf(si, (CLEF_CHANGE[barStaff.clef] ?? CLEF_CHANGE.G)[1]));
      });
      // the bar line, through the band's staves; the file's time signature where it changes, between
      // the staves of a grand staff and under a staff that stands alone (where no downbeat's note
      // stands), each of its two numbers in the middle of the wider
      ctx.globalAlpha = 0.8;
      ctx.fillRect(barX(bi), top[0], 1, lowest - top[0]);
      ctx.globalAlpha = 1;
      const between = top.length > 1 ? (bottom(0) + top[1]) / 2 : bottom(0) + 2 * sp;
      let beside = barX(bi) + 0.4 * sp; // where the key stands: after the metre's figures, when they are drawn
      // (figures that would begin left of the pane are not drawn: cut, they would be marks of no meaning;
      // the gutter shows the metre and the key in force there)
      if (beside < 0) continue;
      if (bar.timeSig) {
        const [over, under] = bar.sig.map((number) => [...String(number)]), wide = Math.max(over.length, under.length);
        const figures = (digits, y) => digits.forEach((d, k) => glyph(GLYPH.timeSig0 + Number(d), barX(bi) + 0.4 * sp + ((wide - digits.length) * 0.65 + k * 1.3) * sp, y, small));
        figures(over, between - 0.85 * sp);
        figures(under, between + 0.85 * sp);
        beside += wide * 1.3 * sp + 0.3 * sp;
      }
      // the key signature where it changes: its number and sign, beside the metre ("♮": it ends there)
      if (bar.keyShown) {
        ctx.font = `700 ${Math.max(11, Math.round(1.6 * sp))}px ${c.font}`;
        ctx.textBaseline = 'middle';
        ctx.fillText(keyLabel(bar.key), beside, between);
        ctx.textBaseline = 'alphabetic';
      }
    }

    // the octave lines: an 8va over the bars of a staff that are written an octave lower, an 8vb
    // under those written an octave higher (its hook turns up, towards the staff)
    for (const { from: a, to: b, staff: si, below } of ottavas) {
      const x1 = barX(a), x2 = X(bars[b].start + bars[b].n * DIV) - BACK;
      if (x2 < 0 || x1 > rect.width || top[si] === undefined) continue;
      const sign = below ? GLYPH.ottavaBassa : GLYPH.ottava;
      // (an 8va of the lower staff lies where the metre is written, between the staves: it begins after the figures that stand in its first bar)
      const opening = si === 1 && !below ? drawn[a] : null;
      const after = opening?.timeSig ? (Math.max(...opening.sig.map((number) => String(number).length)) * 1.3 + 0.8) * sp : 0;
      const y = below ? bottom(si) + 3.4 * sp : top[si] - 2.6 * sp, start = Math.max(x1 + 2, 2) + (x1 + 2 >= 2 ? after : 0);
      const dash = Math.round(below ? y - 0.2 * sp : y - 0.6 * sp);
      glyph(sign, start, y, small);
      // (the dashes as far as the pane goes, as the staves' lines: a line may run hundreds of bars beyond it)
      for (let x = start + widthOf(sign, small) + 4, end = Math.min(x2 - 4, rect.width); x < end; x += 8) ctx.fillRect(x, dash, 4, 1);
      ctx.fillRect(Math.round(x2 - 4), below ? dash - Math.round(0.9 * sp) + 1 : dash, 1, 0.9 * sp);
    }

    // ... and the end of the piece, as a score closes
    const xe = X(end);
    ctx.fillStyle = c.ink;
    ctx.fillRect(xe - 0.5 * sp, top[0], 0.5 * sp, lowest - top[0]);
    ctx.fillRect(Math.round(xe - 0.9 * sp) - 1, top[0], 1, lowest - top[0]);
  };
  staves.forEach((staff, k) => { if (bands[k] && seenIn(rect, bands[k])) drawStaff(staff, bands[k], k); });
  ctx.restore();
  return { first, last };
}
