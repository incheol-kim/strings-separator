// Made-up pieces for the score's tests (node --test web-tests/): the same pieces come every time.
// Not a test itself (its name does not end in .test.js).

// Numbers from a seed (mulberry32), so that the same pieces come every time.
export function seeded(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// The time signatures of the made-up pieces: the usual ones, of quarter, half and eighth beats and of dotted
// beats from two to six (6/8 to 18/8, and 15/16), and odd ones, each one a MIDI file can hold (its
// denominator a power of two, its numerator a byte): 5/4, 13/4, 1/2, 2/1, 3/8, 11/8, 1/8, 3/16, 7/16, 1/32,
// 4/64, 255/4 and the like.
const SIGNATURES = [[4, 4], [3, 4], [6, 8], [7, 8], [2, 2], [9, 8], [12, 8], [15, 8], [18, 8], [15, 16],
  [5, 4], [2, 4], [1, 4], [6, 4], [7, 4], [9, 4], [13, 4], [3, 2], [4, 2], [1, 2], [7, 2], [1, 1], [2, 1],
  [3, 8], [5, 8], [2, 8], [4, 8], [8, 8], [10, 8], [11, 8], [13, 8], [1, 8], [17, 8], [33, 8], [63, 8], [129, 8],
  [3, 16], [5, 16], [6, 16], [7, 16], [1, 16], [12, 16], [1, 32], [9, 32], [4, 64], [255, 4]];

// A made-up piece: time signatures of those above, changing on a bar line or inside a bar (now and then
// none at tick 0, or none at all), and up to 200 notes at random ticks, of random lengths and pitches,
// with notes of no length, notes on one tick, ticks that are not whole, notes that end after the piece or
// begin outside it; in some pieces the notes begin on the grid of 32nds, in some on that of sextuplets,
// many of them 32nds or sextuplets long.
export function randomPiece(random) {
  const int = (low, high) => low + Math.floor(random() * (high - low + 1));
  const pick = (list) => list[int(0, list.length - 1)];
  const ppq = pick([480, 480, 96, 100, 384]);
  const timeSigs = [];
  let tick = random() < 0.1 ? int(1, 2 * ppq) : 0;
  const changes = random() < 0.1 ? 0 : int(1, 4);
  for (let k = 0; k < changes; k++) {
    const [n, d] = pick(SIGNATURES);
    timeSigs.push([tick, n, d]);
    const bar = Math.max(1, Math.round((ppq * 4 * n) / d)); // (a file's ticks are whole)
    tick += random() < 0.3 ? int(1, Math.max(1, bar - 1)) : bar * int(1, 3);
  }
  const length = random() < 0.05 ? 0 : int(1, tick + 8 * ppq);
  // the grid the notes of the piece begin on, and the length of its step: none, 32nds or sextuplets
  const grid = pick([null, null, null, null, ppq / 8, ppq / 6]);
  const notes = [];
  for (let i = int(0, 200); i > 0; i--) {
    const choice = random();
    const at = grid && choice >= 0.2 ? Math.round(int(0, Math.floor(length / grid)) * grid)
      : notes.length && choice < 0.15 ? pick(notes).tick
        : choice < 0.2 ? length + int(0, 2 * ppq)
          : choice < 0.23 ? -int(1, ppq)
            : choice < 0.4 ? random() * length : int(0, Math.max(0, length - 1));
    const kind = random();
    const dur = grid && kind >= 0.3 ? Math.max(1, Math.round(grid * pick([1, 1, 1, 2, 3])))
      : kind < 0.1 ? 0 : kind < 0.2 ? 2 * length + int(0, ppq) : kind < 0.3 ? random() * ppq : int(1, 2 * ppq);
    const pitch = notes.length && random() < 0.1 ? notes.at(-1).pitch : int(36, 96);
    notes.push({ id: `1:${notes.length}`, tick: at, dur, pitch });
  }
  return { timeSigs, ppq, length, notes };
}

// A MIDI file's notes as the page's document has them, in short: { ppq, length, tempo, timeSigs, keySigs,
// tracks: [{ id, number, name, notes: [[tick, length, pitch, velocity]] }] }, a track for each chunk that
// has notes (ids "1:0", "1:1" ...). A note ends at the first end of its key on its channel after it.
// For the tests that need a real piece's notes in quantity, not a reader of every file the program takes.
export function readMidi(bytes) {
  let at = 0;
  const u16 = () => (bytes[at++] << 8) | bytes[at++];
  const u32 = () => ((bytes[at++] << 24) | (bytes[at++] << 16) | (bytes[at++] << 8) | bytes[at++]) >>> 0;
  const vlq = () => {
    let value = 0, byte;
    do { byte = bytes[at++]; value = value * 128 + (byte & 0x7f); } while (byte & 0x80);
    return value;
  };
  at = 10;
  const chunks = u16(), ppq = u16();
  at = 14;
  const tempo = [], timeSigs = [], keySigs = [], tracks = [];
  let length = 0;
  for (let chunk = 0; chunk < chunks; chunk++) {
    at += 4; // MTrk
    const end = u32() + at;
    const open = new Map(), notes = [];
    let tick = 0, status = 0, name = '';
    while (at < end) {
      tick += vlq();
      if (bytes[at] & 0x80) status = bytes[at++];
      if (status === 0xff) {
        const kind = bytes[at++], size = vlq(), data = bytes.subarray(at, at + size);
        if (kind === 0x51) tempo.push([tick, (data[0] << 16) | (data[1] << 8) | data[2]]);
        if (kind === 0x58) timeSigs.push([tick, data[0], 2 ** data[1]]);
        if (kind === 0x59) keySigs.push([tick, (data[0] << 24) >> 24, data[1] === 1]);
        if (kind === 0x03) name = String.fromCharCode(...data);
        at += size;
      } else if (status === 0xf0 || status === 0xf7) {
        at += vlq();
      } else {
        const type = status & 0xf0, channel = status & 0x0f, first = bytes[at++], second = type === 0xc0 || type === 0xd0 ? 0 : bytes[at++];
        const key = `${channel}:${first}`;
        if (type === 0x90 && second > 0) {
          if (!open.has(key)) open.set(key, []);
          open.get(key).push(notes.push([tick, 0, first, second]) - 1);
        } else if ((type === 0x80 || type === 0x90) && open.get(key)?.length) {
          const place = open.get(key).shift();
          notes[place][1] = tick - notes[place][0];
        }
      }
      length = Math.max(length, tick);
    }
    at = end;
    if (notes.length) tracks.push({ id: `1:${tracks.length}`, number: tracks.length + 1, name, notes: notes.sort((a, b) => a[0] - b[0] || a[2] - b[2]) });
  }
  return { ppq, length, tempo: tempo.length ? tempo : [[0, 500000]], timeSigs: timeSigs.length ? timeSigs : [[0, 4, 4]], keySigs, tracks };
}
