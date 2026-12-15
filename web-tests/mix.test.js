// What sounds (web/mix.js): node --test web-tests/
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { MIX_DEFAULT, faded, firstSound, keptMix, leftOut, listenAfterRender, mixOf, paleResult, soundTracks, sounding } from '../web/mix.js';

const project = { sources: { 1: { removed: false, use: true }, 2: { removed: false, use: true }, 3: { removed: false, use: false } } };
const keys = ['s:1', 's:2', 's:3', 't:t1', 'deleted'];
const both = { source: true, target: true };
const track = (extra = {}) => ({ mute: false, solo: false, volume: 1, view: false, ...extra });

test('without solo every track that is not muted sounds at its volume', () => {
  const mix = { 's:1': track({ volume: 0.5 }), 's:2': track({ mute: true }), 't:t1': track({ volume: 0.25 }) };
  assert.deepEqual(sounding(keys, mix, both, project), { 's:1': 0.5, 't:t1': 0.25 });
  assert.deepEqual(sounding(['s:1', 't:t1'], {}, both, project), { 's:1': 1, 't:t1': 1 }); // no setting yet: full
});

test('a solo silences the others, also across source and target', () => {
  assert.deepEqual(sounding(keys, { 't:t1': track({ solo: true }) }, both, project), { 't:t1': 1 });
  assert.deepEqual(sounding(keys, { 's:2': track({ solo: true, volume: 0.4 }), 't:t1': track({ solo: true }) }, both, project), { 's:2': 0.4, 't:t1': 1 });
});

test('a muted solo track is silent', () => {
  assert.deepEqual(sounding(keys, { 's:1': track({ solo: true, mute: true }) }, both, project), {});
});

test('a source that is out of use never sounds', () => {
  assert.deepEqual(sounding(keys, { 's:3': track({ solo: true }) }, both, project)['s:3'], undefined);
  assert.ok(!('s:3' in sounding(keys, {}, both, project)));
  const removed = { sources: { ...project.sources, 2: { removed: true, use: true } } };
  assert.ok(!('s:2' in sounding(keys, {}, both, removed)));
});

test('listening to sources only, to targets only, to both, to neither', () => {
  const names = (listen) => Object.keys(sounding(keys, {}, listen, project));
  assert.deepEqual(names({ source: true, target: false }), ['s:1', 's:2']);
  assert.deepEqual(names({ source: false, target: true }), ['t:t1']);
  assert.deepEqual(names(both), ['s:1', 's:2', 't:t1']);
  assert.deepEqual(names({ source: false, target: false }), []);
});

// Mute, solo and volume work within what is listened to: a solo counts only on a side that is listened to.
test('a solo on a source, the targets alone listened to: every target sounds', () => {
  const keys = ['s:1', 's:2', 't:t1', 't:t2'];
  assert.deepEqual(sounding(keys, { 's:1': track({ solo: true }) }, { source: false, target: true }, project), { 't:t1': 1, 't:t2': 1 });
});

test('a solo on a source, both sides listened to: that source alone sounds', () => {
  const keys = ['s:1', 's:2', 't:t1', 't:t2'];
  assert.deepEqual(sounding(keys, { 's:1': track({ solo: true }) }, both, project), { 's:1': 1 });
});

test('a solo on a target, the sources alone listened to: every source in use sounds', () => {
  assert.deepEqual(sounding(keys, { 't:t1': track({ solo: true }) }, { source: true, target: false }, project), { 's:1': 1, 's:2': 1 });
});

test('solos on both sides, one side listened to: the solo of that side alone sounds', () => {
  const keys = ['s:1', 's:2', 't:t1', 't:t2'];
  const mix = { 's:2': track({ solo: true }), 't:t1': track({ solo: true }) };
  assert.deepEqual(sounding(keys, mix, { source: true, target: false }, project), { 's:2': 1 });
  assert.deepEqual(sounding(keys, mix, { source: false, target: true }, project), { 't:t1': 1 });
  assert.deepEqual(sounding(keys, mix, both, project), { 's:2': 1, 't:t1': 1 });
});

test('after the first render of a file the targets alone are listened to; a later render leaves the toggles as they are', () => {
  assert.deepEqual(listenAfterRender({ source: true, target: false }, null), { source: false, target: true });
  assert.deepEqual(listenAfterRender({ source: true, target: true }, null), { source: false, target: true });
  const listen = Object.freeze({ source: true, target: true });
  assert.equal(listenAfterRender(listen, { key: 'k', overflow: null, engine: 'deal' }), listen);
});

test("the sound at first: the owner's last choice, else the SoundFont; never a SoundFont the server has said it has not", () => {
  assert.equal(firstSound(null, null), 'soundfont'); // (before the server has said)
  assert.equal(firstSound('synth', null), 'synth');
  assert.equal(firstSound('soundfont', null), 'soundfont');
  assert.equal(firstSound(null, true), 'soundfont');
  assert.equal(firstSound('synth', true), 'synth');
  assert.equal(firstSound(null, false), 'synth');
  assert.equal(firstSound('soundfont', false), 'synth');
});

test('the deleted track never sounds', () => {
  assert.ok(!('deleted' in sounding(keys, { deleted: track({ solo: true }) }, both, project)));
  assert.deepEqual(sounding(['deleted'], {}, both, project), {});
});

test("a track's mix before anything is changed: heard, at full volume, shown", () => {
  assert.deepEqual(MIX_DEFAULT, { mute: false, solo: false, volume: 1, view: true });
  assert.deepEqual(mixOf({}, 't:t1'), MIX_DEFAULT);
  assert.deepEqual(mixOf({ 't:t1': { mute: true } }, 't:t1'), { ...MIX_DEFAULT, mute: true });
  assert.deepEqual(sounding(['t:t1'], { 't:t1': { mute: false } }, both, project), { 't:t1': MIX_DEFAULT.volume });
});

test('the settings of a target that is gone go; all others stay as they are', () => {
  const mix = Object.freeze({
    's:1': track({ mute: true }), 's:2': track({ solo: true }), deleted: track({ view: false }),
    't:t1': track({ mute: true }), 't:t5': track({ mute: true }), 't:t7': track({ volume: 0.2 }),
  });
  const targets = { ...project, sources: { ...project.sources, 2: { removed: true, use: true } }, targets: [{ id: 't1' }, { id: 't7' }] };
  const kept = keptMix(mix, targets);
  assert.deepEqual(Object.keys(kept).sort(), ['deleted', 's:1', 's:2', 't:t1', 't:t7']); // (a removed source may come back)
  for (const key of Object.keys(kept)) assert.equal(kept[key], mix[key]);
  assert.ok('t:t5' in mix);
  assert.deepEqual(keptMix(mix, { ...project, targets: [] }), { 's:1': mix['s:1'], 's:2': mix['s:2'], deleted: mix.deleted });
});

// --- what each row plays (soundTracks) -------------------------------------------------------------

// 480 ticks a quarter; 120 a minute for the first bar (a tick is 1/960 s), then 60 (1/480 s).
const piece = Object.freeze({
  ppq: 480,
  tempo: [[0, 500000], [1920, 1000000]],
  tracks: [
    { id: '1', program: null, notes: [[0, 480, 60, 80], [480, 480, 62, 90], [1920, 960, 64, 100], [0, 960, 100, 1]] }, // (the last: a key switch)
    { id: '2', program: 42, notes: [[240, 240, 48, 70], [2400, 480, 50, 70]] },
    { id: '3', program: 0, notes: [[0, 480, 30, 50]] },
    { id: '4', program: 0, notes: [[0, 480, 31, 50]] },
  ],
});
const work = Object.freeze({
  sources: { 1: { removed: false, use: true }, 2: { removed: false, use: true }, 3: { removed: false, use: false }, 4: { removed: true, use: true } },
  targets: [{ id: 't1', instrument: 'vn1' }, { id: 't2', instrument: 'vc' }, { id: 't3', instrument: 'other' }, { id: 't4', instrument: 'va' }],
  placement: { '1:0': ['t1'], '1:1': ['t1', 't3'], '1:2': [], '2:0': ['t1'], '2:1': ['t2'], '3:0': ['t2'] },
});
const aside = Object.freeze({ 1: [3] });

test('a source in use plays its notes that are music, in seconds, with its own program (none: the piano)', () => {
  const tracks = soundTracks(piece, work, aside);
  assert.deepEqual(tracks[0], { key: 's:1', program: 0, notes: [[0, 0.5, 60, 80], [0.5, 1, 62, 90], [2, 4, 64, 100]] });
  assert.deepEqual(tracks[1], { key: 's:2', program: 42, notes: [[0.25, 0.5, 48, 70], [3, 4, 50, 70]] });
});

test('a source out of use or removed plays nothing, and neither do its copies; a deleted note is not played', () => {
  const keys = soundTracks(piece, work, aside).map((track) => track.key);
  assert.deepEqual(keys, ['s:1', 's:2', 't:t1', 't:t2', 't:t3', 't:t4']);
  const t2 = soundTracks(piece, work, aside).find((track) => track.key === 't:t2');
  assert.deepEqual(t2.notes, [[3, 4, 50, 70]]); // (not the note of source 3, which is placed there too)
  const targets = soundTracks(piece, work, aside).filter((track) => track.key.startsWith('t:'));
  assert.ok(!targets.some((track) => track.notes.some((note) => note[2] === 64))); // (1:2 is deleted: its source plays it, no target does)
});

test('a target plays the notes placed on it, in the order of their starts; a note on two targets plays on both', () => {
  const byKey = Object.fromEntries(soundTracks(piece, work, aside).map((track) => [track.key, track]));
  assert.deepEqual(byKey['t:t1'].notes, [[0, 0.5, 60, 80], [0.25, 0.5, 48, 70], [0.5, 1, 62, 90]]);
  assert.deepEqual(byKey['t:t3'].notes, [[0.5, 1, 62, 90]]);
  assert.deepEqual(byKey['t:t4'].notes, []); // (an empty target is a track all the same: it may get notes)
});

test("a target is played with its instrument's General MIDI program: the violins 40, viola 41, cello 42, contrabass 43, other 48", () => {
  const instruments = ['vn1', 'vn2', 'va', 'vc', 'cb', 'other'];
  const strings = { ...work, targets: instruments.map((instrument, place) => ({ id: `t${place + 1}`, instrument })), placement: {} };
  const programs = soundTracks(piece, strings, aside).filter((track) => track.key.startsWith('t:')).map((track) => track.program);
  assert.deepEqual(programs, [40, 40, 41, 42, 43, 48]);
});

test('what each row plays: nothing given is changed', () => {
  const before = JSON.stringify([piece, work, aside]);
  soundTracks(piece, work, aside);
  assert.equal(JSON.stringify([piece, work, aside]), before);
});

test('the rows drawn pale: muted, or left out by a solo among what sounds; never the deleted row', () => {
  const rows = ['s:1', 't:t1', 't:t2', 'deleted'];
  const there = { sources: { 1: { removed: false, use: true } } };
  const targetsOnly = { source: false, target: true };
  assert.deepEqual(faded(rows, { 't:t1': { mute: true } }, targetsOnly, there), ['t:t1']);
  assert.deepEqual(faded(rows, { 't:t2': { solo: true } }, targetsOnly, there), ['s:1', 't:t1']);
  assert.deepEqual(faded(rows, { 't:t2': { solo: true } }, { source: true, target: false }, there), []);
  assert.deepEqual(faded(rows, {}, targetsOnly, there), []);
});

test('a row is left out when it is muted, or when a solo is on among what sounds and it is not one', () => {
  const mix = { 't:t1': { mute: true }, 't:t2': { solo: true }, 't:t3': {} };
  assert.equal(leftOut(mix, 't:t1', false), true);
  assert.equal(leftOut(mix, 't:t1', true), true);
  assert.equal(leftOut(mix, 't:t2', true), false);
  assert.equal(leftOut(mix, 't:t3', true), true);
  assert.equal(leftOut(mix, 't:t3', false), false);
  assert.equal(leftOut(mix, 't:t9', false), false);
  assert.equal(leftOut({ 't:t1': { mute: true, solo: true } }, 't:t1', true), true);
});

test('a result note is pale when every target it is shown on is pale; a deleted one never', () => {
  assert.equal(paleResult(['t1', 't2'], new Set(['t:t1'])), false);
  assert.equal(paleResult(['t1', 't2'], new Set(['t:t1', 't:t2'])), true);
  assert.equal(paleResult(['t1'], new Set(['t:t1', 't:t2'])), true);
  assert.equal(paleResult(['t1'], new Set()), false);
  assert.equal(paleResult(['t1'], new Set(['s:t1'])), false);
  assert.equal(paleResult(['deleted'], new Set(['t:deleted', 'deleted'])), false);
});
