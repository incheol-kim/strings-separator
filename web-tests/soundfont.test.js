// Reading a SoundFont (web/soundfont.js): node --test web-tests/
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { test } from 'node:test';

import { controlsOf, envelopeOf, parseSoundFont, samplesOf, voicesFor } from '../web/soundfont.js';

// --- a small SoundFont made here: one preset of two instruments -------------------------------------

function chunk(tag, ...parts) {
  const body = Buffer.concat(parts);
  const head = Buffer.alloc(8);
  head.write(tag, 0, 'latin1');
  head.writeUInt32LE(body.length, 4);
  return Buffer.concat([head, body, Buffer.alloc(body.length & 1)]);
}
const list = (kind, ...chunks) => chunk('LIST', Buffer.from(kind, 'latin1'), ...chunks);
function record(size, write) {
  const made = Buffer.alloc(size);
  write(made);
  return made;
}
const named = (name, size, write) => record(size, (b) => { b.write(name, 0, 'latin1'); write(b); });
const gen = (id, amount) => record(4, (b) => { b.writeUInt16LE(id, 0); b.writeInt16LE(amount, 2); });
const range = (id, low, high) => record(4, (b) => { b.writeUInt16LE(id, 0); b.writeUInt8(low, 2); b.writeUInt8(high, 3); });
const index = (id, value) => record(4, (b) => { b.writeUInt16LE(id, 0); b.writeUInt16LE(value, 2); });
const bag = (genIndex, modIndex = 0) => record(4, (b) => { b.writeUInt16LE(genIndex, 0); b.writeUInt16LE(modIndex, 2); });
// A modulator: what moves (a controller or the velocity, with how it is read), what it moves, by how
// much; and what moves that amount (0: nothing) and the transform (0: none, 2: the absolute value).
const mod = (source, dest, amount, by = 0, transform = 0) => record(10, (b) => {
  b.writeUInt16LE(source, 0); b.writeUInt16LE(dest, 2); b.writeInt16LE(amount, 4); b.writeUInt16LE(by, 6); b.writeUInt16LE(transform, 8);
});
const CC2_DOWN_CONCAVE = 2 | 0x80 | 0x100 | (1 << 10), CC2_DOWN = 2 | 0x80 | 0x100, VELOCITY_DOWN = 2 | 0x100;
const VELOCITY_UP = 2, VELOCITY_DOWN_CONCAVE = 2 | 0x100 | (1 << 10);
const sample = (name, start, end, loopStart, loopEnd, pitch) => named(name, 46, (b) => {
  b.writeUInt32LE(start, 20); b.writeUInt32LE(end, 24); b.writeUInt32LE(loopStart, 28); b.writeUInt32LE(loopEnd, 32);
  b.writeUInt32LE(44100, 36); b.writeUInt8(pitch, 40); b.writeInt8(-5, 41); b.writeUInt16LE(1, 44);
});

// A SoundFont file of these lists (each the records made above) and `points` 16-bit points of silence.
function fileOf(lists, points) {
  const body = Buffer.concat([
    Buffer.from('sfbk', 'latin1'),
    list('INFO', chunk('ifil', record(4, (b) => { b.writeUInt16LE(2, 0); b.writeUInt16LE(1, 2); }))),
    list('sdta', chunk('smpl', Buffer.alloc(2 * points))),
    list('pdta', ...['phdr', 'pbag', 'pmod', 'pgen', 'inst', 'ibag', 'imod', 'igen', 'shdr'].map((tag) => chunk(tag, ...lists[tag]))),
  ]);
  const file = chunk('RIFF', body);
  return file.buffer.slice(file.byteOffset, file.byteOffset + file.byteLength);
}

function smallFont() {
  // instrument 0 "soft": a global zone (looping, release), then two key zones; instrument 1 "loud": one zone, no loop
  const igen = [
    index(54, 1), gen(38, 0),                                         // bag 0: global
    range(43, 0, 59), gen(52, 10), index(53, 0),                       // bag 1: keys 0-59, +10 cents, sample 0
    range(43, 60, 127), gen(58, 72), gen(48, 100), index(53, 1),       // bag 2: keys 60-127, root 72, 10 dB down, sample 1
    range(43, 0, 127), gen(34, -1200), gen(17, 250), index(53, 1),     // bag 3 (instrument 1): attack half a second, to the right
  ];
  // (the last instrument's zone has a modulator: the softer a note begins, the slower it comes in, up to an octave of time)
  const imod = [mod(VELOCITY_DOWN, 34, 1200), mod(0, 0, 0)];
  const ibag = [bag(0, 0), bag(2, 0), bag(5, 0), bag(9, 0), bag(13, 1)];
  const inst = [named('soft', 22, (b) => b.writeUInt16LE(0, 20)), named('loud', 22, (b) => b.writeUInt16LE(3, 20)),
                named('EOI', 22, (b) => b.writeUInt16LE(4, 20))];
  // the preset: a global zone (6 dB down for all), "soft" for velocities to 99, "loud" from 100 and an octave up
  const pgen = [gen(48, 150), range(44, 0, 99), index(41, 0), range(44, 100, 127), gen(51, 12), index(41, 1)];
  // (the preset's global zone has the modulators of an "expressive" preset: controller 2 is its loudness and its brightness)
  const pmod = [mod(CC2_DOWN_CONCAVE, 48, 800), mod(CC2_DOWN, 8, -2400), mod(0, 0, 0)];
  const pbag = [bag(0, 0), bag(1, 2), bag(3, 2), bag(6, 2)];
  const phdr = [named('Test Strings', 38, (b) => { b.writeUInt16LE(48, 20); b.writeUInt16LE(0, 22); b.writeUInt16LE(0, 24); }),
                named('EOP', 38, (b) => b.writeUInt16LE(3, 24))];
  const shdr = [sample('low', 0, 1000, 200, 900, 48), sample('high', 1000, 3000, 1500, 2800, 60), sample('EOS', 0, 0, 0, 0, 0)];
  return fileOf({ phdr, pbag, pmod, pgen, inst, ibag, imod, igen, shdr }, 3000);
}

// A SoundFont of one preset (bank 0, program 0) of one instrument of one sample, each of the two with
// a global zone and one zone for every key: the generators and modulators of those four zones as
// given ({ gens, mods }, records made by gen and mod).
function layeredFont({ instrumentGlobal = {}, instrumentZone = {}, presetGlobal = {}, presetZone = {} }) {
  const level = (global, zone, last) => {
    const [globalGens, globalMods, zoneGens, zoneMods] = [global.gens ?? [], global.mods ?? [], zone.gens ?? [], zone.mods ?? []];
    return { gens: [...globalGens, ...zoneGens, last], mods: [...globalMods, ...zoneMods, mod(0, 0, 0)],
             bags: [bag(0, 0), bag(globalGens.length, globalMods.length), bag(globalGens.length + zoneGens.length + 1, globalMods.length + zoneMods.length)] };
  };
  const instrument = level(instrumentGlobal, instrumentZone, index(53, 0)), preset = level(presetGlobal, presetZone, index(41, 0));
  return fileOf({
    phdr: [named('Layers', 38, () => {}), named('EOP', 38, (b) => b.writeUInt16LE(2, 24))], pbag: preset.bags, pmod: preset.mods, pgen: preset.gens,
    inst: [named('Layer', 22, () => {}), named('EOI', 22, (b) => b.writeUInt16LE(2, 20))], ibag: instrument.bags, imod: instrument.mods, igen: instrument.gens,
    shdr: [sample('one', 0, 1000, 200, 900, 60), sample('EOS', 0, 0, 0, 0, 0)],
  }, 1000);
}
const near = (actual, expected) => Math.abs(actual - expected) < 1e-9;

test('a SoundFont is read: its presets, and the samples with where their sound lies', () => {
  const font = parseSoundFont(smallFont());
  assert.equal(font.compressed, false);
  assert.deepEqual([...font.presets.keys()], ['0:48']);
  assert.equal(font.presets.get('0:48').name, 'Test Strings');
  assert.equal(font.samples.length, 2);
  assert.deepEqual({ ...font.samples[1], name: undefined },
                   { name: undefined, start: 1000, end: 3000, loopStart: 500, loopEnd: 1800, rate: 44100, pitch: 60, correction: -5 });
});

test('the voices of a note: the zones its key and velocity fall into, with everything worked out', () => {
  const font = parseSoundFont(smallFont());
  const [low] = voicesFor(font, 0, 48, 50, 64); // a soft note below middle C
  assert.equal(voicesFor(font, 0, 48, 50, 64).length, 1);
  assert.equal(low.sample, 0);
  assert.equal(low.cents, (50 - 48) * 100 + 10 - 5); // from the sample's own pitch, the zone's fine tuning, the sample's correction
  assert.equal(low.loops, true);
  assert.deepEqual([low.loopStart, low.loopEnd], [200, 900]);
  assert.equal(low.release, 1); // 0 timecents is a second: the instrument's global zone
  // the preset's global zone alone (centibels, as FluidSynth scales them), and what the velocity takes
  // by the standard's own modulator (the font switches it off nowhere)
  const velocity64 = 40 * Math.log10(127 / 64);
  assert.ok(Math.abs(low.attenuation - (0.4 * 15 + velocity64)) < 1e-9);

  const [high] = voicesFor(font, 0, 48, 64, 64); // the same velocity, a higher key: the other zone
  assert.equal(high.sample, 1);
  assert.equal(high.cents, (64 - 72) * 100 - 5); // the zone's root key instead of the sample's
  assert.ok(Math.abs(high.attenuation - (0.4 * 25 + velocity64)) < 1e-9); // the zone's and the preset's together

  const [loud] = voicesFor(font, 0, 48, 64, 110); // a loud note: the other instrument
  assert.equal(voicesFor(font, 0, 48, 64, 110).length, 1);
  assert.equal(loud.sample, 1);
  assert.equal(loud.cents, (64 - 60) * 100 + 1200 - 5); // the preset's octave up
  assert.equal(loud.loops, false);
  assert.ok(Math.abs(loud.attack - 0.5 * 2 ** ((127 - 110) / 127)) < 1e-9); // half a second, and slower for not being struck as hard as can be
  assert.ok(voicesFor(font, 0, 48, 64, 127)[0].attack < loud.attack && Math.abs(voicesFor(font, 0, 48, 64, 127)[0].attack - 0.5) < 1e-9);
  assert.equal(loud.pan, 0.5);
  assert.equal(loud.release, 0); // nothing said: at once

  assert.deepEqual(voicesFor(font, 0, 40, 64, 64), []); // a preset the font has not
  assert.deepEqual(samplesOf(font, 0, 48), [0, 1]); // every sample the preset may play
});

test('what a preset does with its controllers is read from it', () => {
  const controls = controlsOf(parseSoundFont(smallFont()), 0, 48);
  // controller 2 is the loudness: nothing taken at the top, 80 dB at the bottom, on the standard's concave curve
  assert.equal(controls.attenuation(127), 0);
  assert.ok(Math.abs(controls.attenuation(64) - (800 / 10) * (40 / 96) * Math.log10(127 / 64)) < 1e-9);
  assert.ok(controls.attenuation(32) > controls.attenuation(64) && controls.attenuation(1) > 60);
  // and the brightness: the filter open at the top, two octaves lower at the bottom
  assert.ok(Math.abs(controls.cutoff(127) - 8.176 * 2 ** (13500 / 1200)) < 1);
  assert.ok(Math.abs(controls.cutoff(0) - controls.cutoff(127) / 4) < 1);
  assert.ok(Math.abs(controls.vibratoHz - 8.176) < 1e-9); // nothing said: the standard's vibrato
  assert.equal(controlsOf(parseSoundFont(smallFont()), 0, 40), null); // a preset the font has not
});

// The attack of the one note of a layered font (key 60, velocity 64): the zone of the instrument says
// half a second (-1200 timecents); a modulator from the velocity, running down, adds its amount times
// 63/127 timecents.
const attackOf = (layers) => voicesFor(parseSoundFont(layeredFont(layers)), 0, 0, 60, 64)[0].attack;
const softer = 63 / 127, concave = (x) => -(40 / 96) * Math.log10(1 - x);
const halfSecond = { gens: [gen(34, -1200)] };
// The layers of a font whose global zone and zone of one level, the instrument's or the preset's,
// have these modulators (the instrument's zone says half a second all the same).
const atLevel = (level, globalMods, zoneMods) => (level === 'instrument'
  ? { instrumentGlobal: { mods: globalMods }, instrumentZone: { ...halfSecond, mods: zoneMods } }
  : { instrumentZone: halfSecond, presetGlobal: { mods: globalMods }, presetZone: { mods: zoneMods } });
const slower = [mod(VELOCITY_DOWN, 34, 1200)]; // an octave of time at the softest

test("a zone's modulator that is the same as one of its global zone's stands instead of it: at amount 0 it switches it off", () => {
  for (const level of ['instrument', 'preset']) {
    assert.ok(near(attackOf(atLevel(level, slower, [])), 0.5 * 2 ** softer), level); // the global zone's alone
    assert.ok(near(attackOf(atLevel(level, slower, [mod(VELOCITY_DOWN, 34, 0)])), 0.5), level);
    assert.ok(near(attackOf(atLevel(level, slower, [mod(VELOCITY_DOWN, 34, 600)])), 0.5 * 2 ** (softer / 2)), level);
  }
});

test("a zone's modulator that differs from its global zone's in the source's direction or curve, the amount's source or the transform is added to it", () => {
  for (const level of ['instrument', 'preset']) {
    const with600 = (source, by = 0, transform = 0) => attackOf(atLevel(level, slower, [mod(source, 34, 600, by, transform)]));
    assert.ok(near(with600(VELOCITY_UP), 0.5 * 2 ** (softer + (64 / 127) / 2)), level); // runs up
    assert.ok(near(with600(VELOCITY_DOWN_CONCAVE), 0.5 * 2 ** (softer + concave(softer) / 2)), level); // another curve
    assert.ok(near(with600(VELOCITY_DOWN, 0, 2), 0.5 * 2 ** (softer * 1.5)), level); // a transform (the absolute value: the same here)
    // an amount that a controller moves (which this reader does not follow, so that it adds nothing) leaves the global zone's be
    assert.ok(near(with600(VELOCITY_DOWN, CC2_DOWN), 0.5 * 2 ** softer), level);
  }
});

test("a preset's modulators are added to its instrument's, the same ones too", () => {
  const instrumentZone = { ...halfSecond, mods: [mod(VELOCITY_DOWN, 34, 1200)] };
  assert.ok(near(attackOf({ instrumentZone, presetZone: { mods: [mod(VELOCITY_DOWN, 34, 600)] } }), 0.5 * 2 ** (softer * 1.5)));
  assert.ok(near(attackOf({ instrumentZone, presetGlobal: { mods: [mod(VELOCITY_DOWN, 34, 600)] } }), 0.5 * 2 ** (softer * 1.5)));
  assert.ok(near(attackOf({ instrumentGlobal: { mods: [mod(VELOCITY_DOWN, 34, 1200)] }, instrumentZone: halfSecond,
                            presetZone: { mods: [mod(VELOCITY_DOWN, 34, -600)] } }), 0.5 * 2 ** (softer / 2)));
});

test("what a preset does with its controllers follows the same rule: a zone's modulator stands instead of its global zone's", () => {
  const controls = (layers) => controlsOf(parseSoundFont(layeredFont(layers)), 0, 0);
  const loud = (amount) => ({ mods: [mod(CC2_DOWN_CONCAVE, 48, amount)] }), down = (value) => concave(1 - value / 127);
  // switched off in the instrument's zone: no controller moves the loudness
  const off = controls({ instrumentGlobal: loud(800), instrumentZone: loud(0) });
  assert.equal(off.controller, null);
  assert.equal(off.attenuation(1), 0);
  // half of it instead, in the instrument's zone or in the preset's
  assert.ok(near(controls({ instrumentGlobal: loud(800), instrumentZone: loud(400) }).attenuation(64), 40 * down(64)));
  assert.ok(near(controls({ presetGlobal: loud(800), presetZone: loud(400) }).attenuation(64), 40 * down(64)));
  // the preset's added to the instrument's
  const added = controls({ instrumentGlobal: loud(800), presetZone: loud(400) });
  assert.equal(added.controller, 2);
  assert.ok(near(added.attenuation(64), 120 * down(64)));
});

// --- the velocity and the loudness ------------------------------------------------------------------

// The attenuation (decibels) of the one note of a layered font, key 60, at a velocity.
const loudnessOf = (layers, velocity) => voicesFor(parseSoundFont(layeredFont(layers)), 0, 0, 60, velocity)[0].attenuation;
// What the standard's own modulator takes at a velocity: 96 dB times the concave curve of the velocity
// running down, 40 * log10(127 / velocity) dB.
const standard = (velocity) => 40 * Math.log10(127 / velocity);
const sameKind = (amount) => [mod(VELOCITY_DOWN_CONCAVE, 48, amount)];

test("a note's velocity takes from its loudness by the standard's own modulator", () => {
  // no modulator in the file at all: the standard's is there all the same
  assert.equal(loudnessOf({}, 127), 0);
  assert.ok(Math.abs(loudnessOf({}, 64) - 11.9) < 0.05, `velocity 64: ${loudnessOf({}, 64)} dB`);
  assert.ok(Math.abs(loudnessOf({}, 32) - 23.9) < 0.05, `velocity 32: ${loudnessOf({}, 32)} dB`);
  for (const velocity of [1, 20, 64, 100, 127]) assert.ok(near(loudnessOf({}, velocity), standard(velocity)), `velocity ${velocity}`);
  // the standard's curve at velocity 1 (at velocity 0, which is no note, it would be the whole 96 dB)
  assert.ok(Math.abs(loudnessOf({}, 1) - 84.15) < 0.01);
  // a zone's own attenuation of 100 centibels is 4 dB (as FluidSynth counts it), added to the velocity's
  const down = { instrumentZone: { gens: [gen(48, 100)] } };
  for (const velocity of [32, 64, 127]) assert.ok(near(loudnessOf(down, velocity), 4 + standard(velocity)), `velocity ${velocity}`);
});

test("an instrument's own modulator of the same kind replaces the standard's", () => {
  for (const where of ['instrumentGlobal', 'instrumentZone']) {
    // at amount 0 the velocity no longer moves the loudness
    for (const velocity of [1, 64, 127]) assert.equal(loudnessOf({ [where]: { mods: sameKind(0) } }, velocity), 0, `${where}, velocity ${velocity}`);
    // at 480 centibels it takes half as much
    for (const velocity of [1, 32, 64]) assert.ok(near(loudnessOf({ [where]: { mods: sameKind(480) } }, velocity), standard(velocity) / 2), `${where}, velocity ${velocity}`);
  }
  // the zone's stands instead of the global zone's, which stood instead of the standard's
  assert.ok(near(loudnessOf({ instrumentGlobal: { mods: sameKind(0) }, instrumentZone: { mods: sameKind(480) } }, 64), standard(64) / 2));
  // one that differs (the velocity read straight, not on the concave curve) is added to the standard's
  assert.ok(near(loudnessOf({ instrumentZone: { mods: [mod(VELOCITY_DOWN, 48, 480)] } }, 64), standard(64) + 48 * (63 / 127)));
});

test("a preset's modulator of the same kind is added", () => {
  for (const where of ['presetGlobal', 'presetZone']) {
    for (const velocity of [1, 32, 64, 127]) {
      assert.ok(near(loudnessOf({ [where]: { mods: sameKind(480) } }, velocity), 1.5 * standard(velocity)), `${where}, velocity ${velocity}`);
    }
  }
  // as MuseScore_General's string presets have it: switched off in the instrument, 800 centibels in the preset
  const theirs = { instrumentGlobal: { mods: sameKind(0) }, presetGlobal: { mods: sameKind(800) } };
  for (const velocity of [20, 64, 100, 127]) assert.ok(near(loudnessOf(theirs, velocity), (800 / 960) * standard(velocity)), `velocity ${velocity}`);
});

test('the attenuation of a note is never below 0 dB nor above the standard\'s 144 dB', () => {
  // a modulator that would give loudness back: as far as nothing taken, no further
  const back = { instrumentZone: { gens: [gen(48, 100)], mods: sameKind(-960) } };
  assert.equal(loudnessOf(back, 64), 0);
  assert.ok(near(loudnessOf(back, 127), 4));
  // 57.6 dB of the zone's own and twice the standard's at velocity 1 would be 226 dB
  const most = { instrumentZone: { gens: [gen(48, 1440)] }, presetZone: { mods: sameKind(960) } };
  assert.equal(loudnessOf(most, 1), 144);
  assert.ok(near(loudnessOf(most, 127), 57.6));
});

// --- the envelope of a sampled note -----------------------------------------------------------------

// The level of a gain driven through these points at a time, as Web Audio works it out: a 'set' stands
// from its time on, a 'line' is reached at its time straight from the point before it, a 'target' goes
// from where it finds the level toward its own, by its time constant.
function levelAt(points, time) {
  let curve = () => 0, last = null;
  for (const [how, level, at, constant] of points) {
    if (at > time) {
      if (how !== 'line') break;
      const from = curve(last);
      return from + ((level - from) * (time - last)) / (at - last);
    }
    const found = curve(at);
    curve = how === 'target' ? (when) => level + (found - level) * Math.exp(-(when - at) / constant) : () => level;
    last = at;
  }
  return curve(time);
}
const samePoints = (actual, expected) => {
  assert.equal(actual.length, expected.length, JSON.stringify(actual));
  actual.forEach((point, place) => {
    assert.equal(point[0], expected[place][0], JSON.stringify(actual));
    point.slice(1).forEach((value, k) => assert.ok(near(value, expected[place][k + 1]), `${JSON.stringify(point)}, not ${JSON.stringify(expected[place])}`));
  });
};
const plain = { delay: 0, attack: 0.01, hold: 0, decay: 0, sustain: 0, release: 0.4 };

test('the envelope of a sampled note: 0 until it begins, the rise, the hold and the fall to the sustain as the SoundFont says, the release when the note ends', () => {
  const voice = { delay: 0.1, attack: 0.2, hold: 0.1, decay: 0.5, sustain: 6, release: 0.4 };
  const { points, stop } = envelopeOf(voice, 0.5, 1, 3);
  samePoints(points, [['set', 0, 1], ['set', 0, 1.1], ['line', 0.5, 1.3], ['set', 0.5, 1.4], ['target', 0.5 * 10 ** (-6 / 20), 1.4, 0.5 / 4],
                      ['target', 0, 3, 0.4 / 4]]);
  assert.ok(near(stop, 3 + 0.4 * 1.5 + 0.05)); // the sample stops once the release has brought it to nothing (52 dB down)
  assert.ok(levelAt(points, stop) < 0.5 * 10 ** (-50 / 20));
  // the release is never shorter than 40 ms (it would click) nor longer than 3 s
  assert.ok(near(envelopeOf({ ...plain, release: 0 }, 0.5, 1, 3).points.at(-1)[3], 0.04 / 4));
  assert.ok(near(envelopeOf({ ...plain, release: 20 }, 0.5, 1, 3).points.at(-1)[3], 3 / 4));
});

test('a note that ends during its attack rises only as far as it got, and falls from there at once', () => {
  const slow = { ...plain, attack: 2 };
  const { points, stop } = envelopeOf(slow, 0.5, 1, 1.5);
  samePoints(points, [['set', 0, 1], ['set', 0, 1], ['line', 0.5 * (0.5 / 2), 1.5], ['target', 0, 1.5, 0.1]]);
  for (let time = 1.5; time < 4; time += 0.01) assert.ok(levelAt(points, time) <= 0.125 + 1e-12, `at ${time}`);
  assert.ok(stop < 1.5 + 0.7);
  // (with a delay, the attack is counted from the end of the delay)
  samePoints(envelopeOf({ ...slow, delay: 0.2 }, 0.5, 1, 1.5).points.slice(1, 3), [['set', 0, 1.2], ['line', 0.5 * (0.3 / 2), 1.5]]);
});

test('a note that ends during its hold or its decay falls from where it is', () => {
  // in the hold: from the top, and the decay that would come after it is not there to undo the release
  const held = envelopeOf({ ...plain, attack: 0.1, hold: 1, decay: 1, sustain: 10 }, 0.5, 0, 0.5);
  samePoints(held.points, [['set', 0, 0], ['set', 0, 0], ['line', 0.5, 0.1], ['target', 0, 0.5, 0.1]]);
  // in the decay: the release goes on from the level the decay has reached
  const voice = { ...plain, attack: 0.1, decay: 2, sustain: 20 };
  const { points } = envelopeOf(voice, 0.5, 0, 0.6);
  samePoints(points, [['set', 0, 0], ['set', 0, 0], ['line', 0.5, 0.1], ['set', 0.5, 0.1], ['target', 0.05, 0.1, 0.5], ['target', 0, 0.6, 0.1]]);
  const there = 0.05 + 0.45 * Math.exp(-0.5 / 0.5);
  assert.ok(near(levelAt(points, 0.6), there) && near(levelAt(points, 0.6 - 1e-9), there));
  for (let time = 0.6; time < 2; time += 0.01) assert.ok(levelAt(points, time) <= there + 1e-12, `at ${time}`);
});

test('a note of a few milliseconds is still heard: it is let go no sooner than 70 ms after it begins to rise', () => {
  samePoints(envelopeOf(plain, 0.5, 1, 1.003).points, [['set', 0, 1], ['set', 0, 1], ['line', 0.5, 1.01], ['target', 0, 1.07, 0.1]]);
  samePoints(envelopeOf({ ...plain, delay: 0.05 }, 0.5, 1, 1.003).points.slice(1), [['set', 0, 1.05], ['line', 0.5, 1.06], ['target', 0, 1.12, 0.1]]);
  // so with a slow attack it gets as far as 70 ms take it
  samePoints(envelopeOf({ ...plain, attack: 0.7 }, 0.5, 1, 1.003).points.slice(2), [['line', 0.05, 1.07], ['target', 0, 1.07, 0.1]]);
});

test('a file that is no SoundFont is refused', () => {
  assert.throws(() => parseSoundFont(new Uint8Array([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14]).buffer), /SoundFont/);
});

// --- the SoundFont that comes with the program ------------------------------------------------------

const shipped = new URL('../soundfonts/MuseScore_General.sf3', import.meta.url);

test('MuseScore_General has the string presets the page plays, compressed', { skip: !fs.existsSync(shipped) }, () => {
  const file = fs.readFileSync(shipped);
  const font = parseSoundFont(file.buffer.slice(file.byteOffset, file.byteOffset + file.byteLength));
  assert.equal(font.compressed, true);
  for (const [program, name] of [[40, 'Violin'], [41, 'Viola'], [42, 'Cello'], [43, 'Contrabass'], [48, 'Strings Fast']]) {
    assert.equal(font.presets.get(`0:${program}`).name, name);
    for (const key of [36, 48, 60, 72, 84]) assert.ok(voicesFor(font, 0, program, key, 64).length >= 1, `${name} plays ${key}`);
    assert.ok(voicesFor(font, 0, program, 120, 64).length >= 1, `${name} plays a note above its highest sample`);
    assert.ok(samplesOf(font, 0, program).length >= 10);
  }
  // the contrabass has samples up to key 81: a higher note is played by the highest of them, tuned up
  const top = voicesFor(font, 0, 43, 81, 64)[0], above = voicesFor(font, 0, 43, 84, 64)[0];
  assert.equal(above.sample, top.sample);
  assert.equal(above.cents, top.cents + 300);
  // the cello has a soft, a middle and a loud layer, chosen by how hard a note begins
  const layer = (velocity) => font.samples[voicesFor(font, 0, 42, 48, velocity)[0].sample].name;
  assert.equal(voicesFor(font, 0, 42, 48, 50).length, 1);
  assert.ok(voicesFor(font, 0, 42, 48, 120).length >= 2); // the loud layer has the bite of the bow as a second sample
  assert.equal(layer(50), layer(120)); // the same recording, begun later for the louder layers
  assert.ok(voicesFor(font, 0, 42, 48, 120)[0].start > voicesFor(font, 0, 42, 48, 50)[0].start);
  // the ensemble is two samples a note, left and right
  const pair = voicesFor(font, 0, 48, 60, 64);
  assert.equal(pair.length, 2);
  assert.deepEqual(pair.map((voice) => voice.pan).sort(), [-1, 1]);
  assert.ok(pair.every((voice) => voice.loops && voice.loopEnd > voice.loopStart));
});

test('the expressive string presets of MuseScore_General: controller 2 is the dynamics, controller 1 the vibrato', { skip: !fs.existsSync(shipped) }, () => {
  const file = fs.readFileSync(shipped);
  const font = parseSoundFont(file.buffer.slice(file.byteOffset, file.byteOffset + file.byteLength));
  // a player alone (bank 17), and the sections each with its own ensemble
  for (const [bank, program, name] of [[17, 40, 'Violin Expr.'], [17, 41, 'Viola Expr.'], [17, 42, 'Cello Expr.'], [17, 43, 'Contrabass Expr.'],
                                       [21, 48, 'Violins Fast Expr.'], [26, 48, 'Violins2 Fast Expr.'], [31, 48, 'Violas Fast Expr.'],
                                       [41, 48, 'Celli Fast Expr.'], [51, 48, 'Basses Fast Expr.']]) {
    assert.equal(font.presets.get(`${bank}:${program}`).name, name);
    const controls = controlsOf(font, bank, program);
    assert.equal(controls.attenuation(127), 0, name);
    assert.ok(Math.abs(controls.attenuation(64) - 9.92) < 0.05, `${name}: half of controller 2 is about 10 dB down`);
    assert.ok(voicesFor(font, bank, program, 60, 64).length >= 1);
  }
  const violin = controlsOf(font, 17, 40), viola = controlsOf(font, 17, 41), cello = controlsOf(font, 17, 42);
  assert.ok(Math.abs(violin.cutoff(127) - 19912) < 5 && Math.abs(violin.cutoff(0) - 4978) < 5); // brighter as it is louder
  assert.equal(viola.cutoff, null); // the viola is only louder
  assert.ok(Math.abs(violin.vibratoHz - 8.18) < 0.01 && Math.abs(cello.vibratoHz - 5.0) < 0.01);
  // a note that begins softly comes in slowly (the velocity moves the attack), one struck hard at once
  const soft = voicesFor(font, 17, 40, 67, 20)[0].attack, hard = voicesFor(font, 17, 40, 67, 127)[0].attack;
  assert.ok(soft > 0.1 && soft < 0.6 && hard < 0.01, `attack ${soft} and ${hard}`);
});

test("MuseScore_General's viola: the zone of keys 63-65 switches its global zone's velocity-to-attack off and has its own, so it comes in at about a tenth of a second", { skip: !fs.existsSync(shipped) }, () => {
  const file = fs.readFileSync(shipped);
  const font = parseSoundFont(file.buffer.slice(file.byteOffset, file.byteOffset + file.byteLength));
  // as the file has it: the instrument's global zone slows a soft note's attack by up to 10758 timecents;
  // the zone of the sample "Viola E3" has an attack of -3821 timecents, the same modulator at amount 0,
  // and one of its own, from the velocity running up on the concave curve, -1586; the preset adds nothing to the attack
  const preset = font.presets.get('0:41'), viola = font.instruments[preset.zones[0].gens[41]];
  const brief = (mod) => [mod.source.general, mod.source.down, mod.source.curve, mod.dest, mod.amount, mod.by, mod.transform];
  const zone = viola.zones.find((one) => font.samples[one.gens[53]].name === 'Viola E3');
  assert.equal(viola.name, 'Viola');
  assert.deepEqual(zone.keys, [63, 65]);
  assert.equal(zone.gens[34], -3821);
  assert.equal(viola.global.gens[34], undefined);
  assert.deepEqual(viola.global.mods.filter((mod) => mod.dest === 34).map(brief), [[2, true, 'linear', 34, 10758, 0, 0]]);
  assert.deepEqual(zone.mods.map(brief), [[2, true, 'linear', 34, 0, 0, 0], [2, false, 'concave', 34, -1586, 0, 0]]);
  assert.deepEqual([preset.zones.length, preset.global.gens[34], preset.zones[0].gens[34]], [1, undefined, undefined]);
  assert.deepEqual([...preset.global.mods, ...preset.zones[0].mods].filter((mod) => mod.dest === 34), []);
  // by the standard: -3821 timecents and -1586 times the velocity on the concave curve, nothing of the
  // global zone's: 0.107, 0.103, 0.093 and 0.079 seconds at velocities 20, 40, 80 and 110
  for (const velocity of [20, 40, 80, 110]) {
    const want = 2 ** ((-3821 - 1586 * concave(velocity / 127)) / 1200);
    for (const key of [63, 64, 65]) {
      const attack = voicesFor(font, 0, 41, key, velocity)[0].attack;
      assert.ok(near(attack, want), `key ${key} at velocity ${velocity}: attack ${attack} s, not ${want}`);
    }
  }
});

test("MuseScore_General's string presets: their instruments switch the standard's velocity-to-loudness off, the presets give 800 centibels of it back", { skip: !fs.existsSync(shipped) }, () => {
  const file = fs.readFileSync(shipped);
  const font = parseSoundFont(file.buffer.slice(file.byteOffset, file.byteOffset + file.byteLength));
  // the programs the targets are played with, each at a key in the middle of its range: the same
  // sample at every velocity, 9.92 dB softer at velocity 64 than at 127, 26.75 dB at 20
  for (const [program, key] of [[40, 76], [41, 67], [42, 55], [43, 43], [48, 60]]) {
    const [top] = voicesFor(font, 0, program, key, 127);
    for (const velocity of [20, 64, 100]) {
      const [voice] = voicesFor(font, 0, program, key, velocity);
      assert.equal(voice.sample, top.sample, `program ${program} at velocity ${velocity}`);
      const want = (800 / 960) * 40 * Math.log10(127 / velocity);
      assert.ok(near(voice.attenuation - top.attenuation, want), `program ${program} at velocity ${velocity}: ${voice.attenuation - top.attenuation} dB softer, not ${want}`);
    }
  }
});

test('no key of the presets the targets are played with comes in slower than a second, from velocity 20 up', { skip: !fs.existsSync(shipped) }, () => {
  const file = fs.readFileSync(shipped);
  const font = parseSoundFont(file.buffer.slice(file.byteOffset, file.byteOffset + file.byteLength));
  // the programs of mix.js (TARGET_PROGRAMS): the violins, the viola, the cello, the contrabass, other's ensemble
  for (const program of [40, 41, 42, 43, 48]) {
    let slowest = { attack: 0 };
    for (let key = 0; key <= 127; key++) {
      for (let velocity = 20; velocity <= 127; velocity++) {
        for (const voice of voicesFor(font, 0, program, key, velocity)) if (voice.attack > slowest.attack) slowest = { attack: voice.attack, key, velocity };
      }
    }
    assert.ok(slowest.attack < 1, `program ${program}: ${JSON.stringify(slowest)}`);
  }
});
