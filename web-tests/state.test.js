// The rules of the page's state (web/state.js): node --test web-tests/
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { test } from 'node:test';

import { tempoMap } from '../web/geometry.js';
import { MIX_DEFAULT, keptMix, listenAfterRender } from '../web/mix.js';
import { barsOf, grandStaffOf, spelled, staffOf } from '../web/notation.js';
import { readMidi } from './pieces.js';
import { INSTRUMENTS, TRACK_NAMES, addTarget, copies, hasOwnSettings, instrumentChoices, manualOf, nothingToCompute, openedFacts, pedalIgnored, pitchName, pitchNumber, playing,
         removeTarget, renderDue, renderKey, renderedKey, staleRender, saveBlock, saveFolder, setRange, setSource, setTargetInstrument, targetNames, trackKeys, unplaced,
         withDivisi, withRender, withoutManual, autoNumber,
         HAND_FIELDS, HISTORY_MOST, canRedo, canUndo, fix, keyAction, menuItems, pushed, redone, release, remove, renderCounts, rollNotes, snapshot, undone,
         KINDS, SOUNDING, differing, differsSwitch, divisiNotes, firstKinds, kindsOf, outsideCount,
         TARGET_SETTINGS, divisiChoices, setTargetSetting, settingChoices, targetSetting,
         differsFromFirst, firstPage, keptSession, resumedPage, sessionOf,
         MODEL_PROBLEMS, engineAfter, modelNotice,
         actionOf, engineChangeable, engineShown, engineUsable, escapeTakes, historyKey, menuLine, rowLabel, openingEngine, openingProblem, pieceKey, rememberResult, resultFor, resultsAtOpen, withResult,
         clefAfterPress, clefMode, numberFieldFocus, stepsNumberField, clefOf, clefToggle, keptClefs, namedNotes, withClef, shownTracks, staffList, staffSign } from '../web/state.js';

const track = (id, notes) => ({ id, number: Number(id.split(':')[1]), name: `T${id}`, program: 48, channels: [0], madeHere: false, notes, pedal: [] });
const doc = (tracks) => ({ ppq: 480, length: 1920, seconds: 4, tempo: [[0, 500000]], timeSigs: [[0, 4, 4]], keySigs: [], tracks });
const source = (extra = {}) => ({ removed: false, use: true, instrument: 'vn1', named: true, sift: true, ...extra });
const project = (extra = {}) => ({
  sources: { '1:0': source(), '1:1': source({ instrument: 'va' }) },
  targets: [{ id: 't1', instrument: 'vn1', auto: false }, { id: 't2', instrument: 'va', auto: false }],
  divisi: 1, doubling: false, pedal: false, ranges: { vn1: [55, 103] }, manual: {}, placement: {}, includeDeleted: false, ...extra,
});
const small = doc([track('1:0', [[0, 480, 60, 80], [480, 480, 62, 80], [960, 480, 64, 80]]), track('1:1', [[0, 480, 48, 80]])]);

function freeze(value) {
  if (value && typeof value === 'object') { Object.values(value).forEach(freeze); Object.freeze(value); }
  return value;
}

const changes = {
  divisi: (p) => ({ ...p, divisi: 2 }),
  doubling: (p) => ({ ...p, doubling: true }),
  pedal: (p) => ({ ...p, pedal: true }),
  'one range': (p) => ({ ...p, ranges: { vn1: [55, 100] } }),
  'a target added': (p) => ({ ...p, targets: [...p.targets, { id: 't3', instrument: 'vc', auto: false }] }),
  'targets in another order': (p) => ({ ...p, targets: [...p.targets].reverse() }),
  'a target instrument': (p) => ({ ...p, targets: [{ ...p.targets[0], instrument: 'vn2' }, p.targets[1]] }),
  'a used source instrument': (p) => ({ ...p, sources: { ...p.sources, '1:0': source({ instrument: 'vc' }) } }),
  'a used source sift': (p) => ({ ...p, sources: { ...p.sources, '1:0': source({ sift: false }) } }),
  'a source out of use': (p) => ({ ...p, sources: { ...p.sources, '1:0': source({ use: false }) } }),
  'a source removed': (p) => ({ ...p, sources: { ...p.sources, '1:0': source({ removed: true }) } }),
  'a line of manual': (p) => ({ ...p, manual: { '1:0:0': ['t1'] } }),
};
for (const [what, change] of Object.entries(changes)) {
  test(`the render key changes with what changes a render: ${what}`, () => {
    assert.notEqual(renderKey(small, change(project())), renderKey(small, project()));
  });
}

test('the render key does not change with what changes no render', () => {
  const base = project({ sources: { '1:0': source({ use: false }), '1:1': source({ removed: true }) } });
  const key = renderKey(small, base);
  assert.equal(renderKey(small, { ...base, placement: { '1:0:0': ['t1'] } }), key);
  assert.equal(renderKey(small, { ...base, includeDeleted: true }), key);
  assert.equal(renderKey(small, { ...base, targets: base.targets.map((t) => ({ ...t, auto: true })) }), key);
  const other = { '1:0': source({ use: false, instrument: 'cb', sift: false, named: false }), '1:1': source({ removed: true, instrument: 'vc', sift: false }) };
  assert.equal(renderKey(small, { ...base, sources: other }), key); // out of use: only that it is out counts
  const twisted = { ...base, ranges: { vn1: [55, 103], va: [48, 93] } };
  const reversed = { ...base, ranges: { va: [48, 93], vn1: [55, 103] } };
  assert.equal(renderKey(small, reversed), renderKey(small, twisted)); // the order of keys
  assert.equal(renderKey(small, { ...base, sources: { '1:1': base.sources['1:1'], '1:0': base.sources['1:0'] } }), key);
});

test('a source that is out of the computation is not in the render key at all', () => {
  // the result file of a piece has the result tracks of the save as more sources, removed: the same key
  const saved = doc([...small.tracks, { ...track('1:2', [[0, 480, 72, 80]]), madeHere: true }]);
  const withResult = project({ sources: { ...project().sources, '1:2': source({ removed: true }) } });
  const key = renderKey(small, project());
  assert.equal(renderKey(saved, withResult), key);
  assert.equal(renderKey(saved, { ...withResult, sources: { ...withResult.sources, '1:2': source({ use: false, instrument: 'cb', sift: false }) } }), key);
  // taken into the computation, it counts
  assert.notEqual(renderKey(saved, { ...withResult, sources: { ...withResult.sources, '1:2': source() } }), key);
  // a source out of use: whatever its instrument, the key is the same
  const out = project({ sources: { ...project().sources, '1:1': source({ use: false }) } });
  assert.equal(renderKey(small, { ...out, sources: { ...out.sources, '1:1': source({ use: false, instrument: 'cb', sift: false }) } }), renderKey(small, out));
});

test('a change undone gives the first key again', () => {
  const first = renderKey(small, project());
  const second = renderKey(small, { ...project(), divisi: 2 });
  assert.notEqual(first, second);
  assert.equal(renderKey(small, { ...project(), divisi: 1 }), first);
});

test('a render is laid over the state', () => {
  const was = freeze(project({ placement: { '1:0:0': ['t1'] }, includeDeleted: true }));
  const answer = freeze({ targets: [{ id: 't1', instrument: 'vn1', auto: false }, { id: 't2', instrument: 'other', auto: true }], placement: { '1:0:0': ['t2'] } });
  const made = withRender(was, answer);
  assert.deepEqual(made.targets, answer.targets);
  assert.deepEqual(made.placement, answer.placement);
  assert.equal(made.divisi, was.divisi);
  assert.equal(made.includeDeleted, true);
  assert.deepEqual(was.placement, { '1:0:0': ['t1'] });
  assert.notEqual(made, was);
});

// A target as the server writes it, following the piece's settings (none of its own).
const plain = (id, instrument, auto = false) => ({ id, instrument, auto, divisi: null, doublingMain: null, doublingSub: null });

test('a new target gets the next id', () => {
  const was = freeze(project({ targets: [{ id: 't1', instrument: 'vn1', auto: false }, { id: 't3', instrument: 'va', auto: false }] }));
  const made = addTarget(was, 'vc');
  assert.deepEqual(made.targets.map((t) => t.id), ['t1', 't3', 't4']);
  assert.deepEqual(made.targets[2], plain('t4', 'vc'));
  assert.equal(was.targets.length, 2);
  assert.deepEqual(addTarget(project({ targets: [] }), 'vn1').targets, [plain('t1', 'vn1')]);
  assert.equal(addTarget(project({ targets: [{ id: 't9', instrument: 'vn1', auto: false }] }), 'vc').targets[1].id, 't10');
});

test('a second other is not added', () => {
  const was = freeze(project({ targets: [{ id: 't1', instrument: 'other', auto: true }] }));
  assert.equal(addTarget(was, 'other'), was);
  assert.equal(addTarget(was, 'vc').targets.length, 2);
});

test('removing a target lets go of what was fixed to it', () => {
  const was = freeze(project({
    manual: { a: ['t1'], b: ['t1', 't2'], c: [] },
    placement: { a: ['t1'], b: ['t1', 't2'], c: [], d: ['t2'] },
  }));
  const { project: made, rerender } = removeTarget(was, 't1');
  assert.deepEqual(made.targets.map((t) => t.id), ['t2']);
  assert.deepEqual(made.manual, { b: ['t2'], c: [] });
  assert.deepEqual(made.placement, { b: ['t2'], c: [], d: ['t2'] });
  assert.equal(rerender, true);
  assert.deepEqual(was.manual.a, ['t1']);
});

test('removing an empty target needs no render', () => {
  const was = freeze(project({ placement: { a: ['t1'], b: [] } }));
  const { project: made, rerender } = removeTarget(was, 't2');
  assert.equal(rerender, false);
  assert.deepEqual(made.targets.map((t) => t.id), ['t1']);
  assert.deepEqual(made.placement, { a: ['t1'], b: [] });
});

test('a target instrument is set, and other stays with one target', () => {
  const was = freeze(project({ targets: [{ id: 't1', instrument: 'other', auto: true }, { id: 't2', instrument: 'va', auto: false }] }));
  assert.equal(setTargetInstrument(was, 't2', 'other'), was);
  const made = setTargetInstrument(was, 't2', 'vc');
  assert.deepEqual(made.targets[1], plain('t2', 'vc'));
  assert.equal(setTargetInstrument(was, 't1', 'vn2').targets[0].auto, false);
});

// ---- a target track's own divisi, doubling main and doubling sub ----

const own = (extra = {}) => project({ targets: [{ ...plain('t1', 'vn1'), ...extra }, plain('t2', 'va'), plain('t3', 'other', true)] });

test("a target's own setting is set and set back, and nothing else changes", () => {
  const was = freeze(own());
  for (const [key, value] of [['divisi', 3], ['divisi', 1], ['doublingMain', true], ['doublingMain', false], ['doublingSub', true], ['doublingSub', false]]) {
    const made = setTargetSetting(was, 't1', { [key]: value });
    assert.deepEqual(made.targets[0], { ...was.targets[0], [key]: value }, `${key} ${value}`);
    assert.equal(made.targets[1], was.targets[1]);
    assert.equal(made.targets[2], was.targets[2]);
    assert.deepEqual({ ...made, targets: was.targets }, was);
    assert.equal(targetSetting(made.targets[0], key), value);
    // set back to the piece's setting
    const back = setTargetSetting(made, 't1', { [key]: null });
    assert.deepEqual(back, was, `${key} back`);
    assert.equal(targetSetting(back.targets[0], key), null);
  }
  // what is not taken gives back the project it was given: a value of another kind, a target that is
  // none or is other, a setting that is none, two at once
  const wrong = [['t1', { divisi: 0 }], ['t1', { divisi: 1.5 }], ['t1', { divisi: '2' }], ['t1', { divisi: true }], ['t1', { divisi: -1 }],
                 ['t1', { divisi: NaN }], ['t1', { divisi: Infinity }], ['t1', { doublingMain: 'on' }], ['t1', { doublingMain: 1 }],
                 ['t1', { doublingSub: 0 }], ['t1', { doublingSub: undefined }], ['t1', {}], ['t1', { pedal: true }], ['t1', { divisi: 2, doublingMain: true }],
                 ['t9', { divisi: 2 }], ['t3', { divisi: 2 }], ['t3', { doublingMain: true }], ['t3', { doublingSub: null }]];
  for (const [id, change] of wrong) assert.equal(setTargetSetting(was, id, change), was, `${id} ${JSON.stringify(change)}`);
  // a value it already has: nothing changes
  assert.equal(setTargetSetting(was, 't1', { divisi: null }), was);
  const two = freeze(own({ divisi: 2 }));
  assert.equal(setTargetSetting(two, 't1', { divisi: 2 }), two);
});

test("a target without its own settings' keys has none of its own", () => {
  const bare = freeze(project({ targets: [{ id: 't1', instrument: 'vn1', auto: false }, { id: 't2', instrument: 'va', auto: false }] }));
  for (const key of Object.keys(TARGET_SETTINGS)) assert.equal(targetSetting(bare.targets[0], key), null);
  assert.equal(setTargetSetting(bare, 't1', { doublingSub: null }), bare);
  assert.deepEqual(setTargetSetting(bare, 't1', { divisi: 4 }).targets[0], { id: 't1', instrument: 'vn1', auto: false, divisi: 4 });
  assert.deepEqual(divisiChoices(bare, 't1'), [null, 1, 2, 3, 4, 5, 6]);
  // the render key does not tell a missing key from null: Render does not come on by itself
  assert.equal(renderKey(small, bare), renderKey(small, project({ targets: [plain('t1', 'vn1'), plain('t2', 'va')] })));
  assert.equal(renderKey(small, bare), renderKey(small, withRender(bare, { targets: [plain('t1', 'vn1'), plain('t2', 'va')], placement: {} })));
});

test("the render key follows a target's own settings", () => {
  const was = freeze(own());
  const key = renderKey(small, was);
  for (const [setting, value] of [['divisi', 2], ['divisi', 1], ['doublingMain', true], ['doublingMain', false], ['doublingSub', false]]) {
    const made = setTargetSetting(was, 't1', { [setting]: value });
    assert.notEqual(renderKey(small, made), key, `${setting} ${value}`);
    assert.equal(renderKey(small, setTargetSetting(made, 't1', { [setting]: null })), key, `${setting} back`);
  }
  // the same values on another target are another key
  assert.notEqual(renderKey(small, setTargetSetting(was, 't1', { divisi: 2 })), renderKey(small, setTargetSetting(was, 't2', { divisi: 2 })));
  // the piece's doubling too
  assert.notEqual(renderKey(small, { ...was, doubling: true }), key);
  assert.equal(renderKey(small, { ...was, doubling: false }), key);
});

test('a new target follows the global setting; a target that becomes other loses its own', () => {
  const was = freeze(own({ divisi: 3, doublingMain: false, doublingSub: true }));
  const added = addTarget(was, 'vc').targets[3];
  for (const key of Object.keys(TARGET_SETTINGS)) assert.equal(added[key], null, key);
  // another string keeps them; other has none
  assert.deepEqual(setTargetInstrument(was, 't1', 'vn2').targets[0], { ...was.targets[0], instrument: 'vn2' });
  const freed = freeze(project({ targets: [{ ...plain('t1', 'vn1'), divisi: 3, doublingMain: false, doublingSub: true }, plain('t2', 'va')] }));
  assert.deepEqual(setTargetInstrument(freed, 't1', 'other').targets[0], plain('t1', 'other'));
  // and back to a string, with none of its own
  assert.deepEqual(setTargetInstrument(setTargetInstrument(freed, 't1', 'other'), 't1', 'vn1').targets[0], plain('t1', 'vn1'));
});

test("the choices of a target's divisi, and of its doubling main and sub", () => {
  assert.deepEqual(divisiChoices(own(), 't1'), [null, 1, 2, 3, 4, 5, 6]);
  assert.deepEqual(divisiChoices(own({ divisi: 6 }), 't1'), [null, 1, 2, 3, 4, 5, 6]);
  assert.deepEqual(divisiChoices(own({ divisi: 8 }), 't1'), [null, 1, 2, 3, 4, 5, 6, 8]);
  assert.deepEqual(divisiChoices(own({ divisi: 8 }), 't2'), [null, 1, 2, 3, 4, 5, 6]);
  assert.deepEqual(divisiChoices({ ...own(), divisi: 9 }, 't1'), [null, 1, 2, 3, 4, 5, 6]); // (the piece's is said in the first)
  assert.deepEqual(settingChoices(own({ divisi: 8 }), 't1', 'divisi'), [null, 1, 2, 3, 4, 5, 6, 8]);
  assert.deepEqual(settingChoices(own(), 't1', 'doublingMain'), [null, true, false]);
  assert.deepEqual(settingChoices(own(), 't1', 'doublingSub'), [null, true, false]);
  // the setting of the piece each follows
  assert.deepEqual(TARGET_SETTINGS, { divisi: 'divisi', doublingMain: 'doubling', doublingSub: 'doubling' });
});

test("a source's instrument set by hand is not from the name", () => {
  const was = freeze(project());
  const made = setSource(was, '1:0', { instrument: 'va' });
  assert.deepEqual(made.sources['1:0'], source({ instrument: 'va', named: false }));
  assert.equal(was.sources['1:0'].named, true);
  assert.equal(setSource(was, '1:0', { use: false }).sources['1:0'].named, true);
  assert.equal(setSource(was, '1:0', { use: false }).sources['1:0'].use, false);
  assert.equal(setSource(was, '1:0', { removed: true }).sources['1:0'].removed, true);
  assert.equal(setSource(was, '1:0', { sift: false }).sources['1:0'].sift, false);
  assert.equal(setSource(was, '1:0', { sift: false }).sources['1:1'], was.sources['1:1']);
});

test('other is offered to one target only', () => {
  const p = freeze(project({ targets: [{ id: 't1', instrument: 'other', auto: true }, { id: 't2', instrument: 'va', auto: false }] }));
  assert.ok(!instrumentChoices(p, 't2').includes('other'));
  assert.ok(instrumentChoices(p, 't1').includes('other'));
  assert.deepEqual(instrumentChoices(p, 't2'), ['vn1', 'vn2', 'va', 'vc', 'cb']);
  assert.ok(instrumentChoices(project(), 't1').includes('other'));
});

test('the notes that play', () => {
  const p = project({ sources: { '1:0': source(), '1:1': source({ use: false }) } });
  const played = playing(small, p, { '1:0': [1] });
  assert.deepEqual(played, [
    { id: '1:0:0', track: '1:0', tick: 0, dur: 480, pitch: 60, vel: 80 },
    { id: '1:0:2', track: '1:0', tick: 960, dur: 480, pitch: 64, vel: 80 },
  ]);
  assert.deepEqual(playing(small, project({ sources: { '1:0': source({ removed: true }), '1:1': source() } }), {}).map((n) => n.id), ['1:1:0']);
});

test('the result notes', () => {
  const p = project({ sources: { '1:0': source(), '1:1': source({ use: false }) },
                      placement: { '1:0:0': ['t1', 't2'], '1:0:1': [], '1:0:2': ['t1'], '1:1:0': ['t1'] } });
  const made = copies(small, p, { '1:0': [2] });
  assert.deepEqual(made.map((n) => [n.id, n.target]), [['1:0:0', 't1'], ['1:0:0', 't2'], ['1:0:1', 'deleted']]);
  assert.deepEqual(made[0], { id: '1:0:0', target: 't1', tick: 0, dur: 480, pitch: 60, vel: 80 });
  assert.deepEqual(copies(small, p, {}).map((n) => n.target), ['t1', 't2', 'deleted', 't1']);
});

test('notes without a place are counted', () => {
  const p = project({ placement: { '1:0:0': ['t1'], '1:0:1': [] } });
  assert.equal(unplaced(small, p, {}), 2); // 1:0:2 and 1:1:0
  assert.equal(unplaced(small, p, { '1:1': [0], '1:0': [2] }), 0);
});

test('the rows of the page', () => {
  const p = project({ sources: { '1:0': source({ removed: true }), '1:1': source({ use: false }) } });
  assert.deepEqual(trackKeys(small, p, {}), ['s:1:1', 't:t1', 't:t2']);
  const q = { ...p, placement: { '1:1:0': [] } };
  assert.deepEqual(trackKeys(small, q, {}), ['s:1:1', 't:t1', 't:t2']); // out of use: its notes are not computed
  const r = project({ placement: { '1:0:0': [] } });
  assert.deepEqual(trackKeys(small, r, {}), ['s:1:0', 's:1:1', 't:t1', 't:t2', 'deleted']);
});

test("a render's key is that of the state sent with the answer laid over it", () => {
  const sent = freeze(project({ targets: [] }));
  // the render made an other: Render is not due again for that
  const answer = freeze({ targets: [{ id: 't1', instrument: 'other', auto: true }], placement: { '1:0:0': ['t1'] } });
  const key = renderedKey(small, sent, answer);
  assert.equal(renderKey(small, withRender(sent, answer)), key);
  assert.notEqual(renderKey(small, sent), key);
  // a change made while the request ran is not in it: Render is due after the answer
  const changed = { ...sent, divisi: 3 };
  assert.notEqual(renderKey(small, withRender(changed, answer)), key);
});

test("Render is due while the state is not what the last render saw, or that render was another engine's", () => {
  const now = freeze(project());
  const key = renderKey(small, now);
  // the same state, rendered by the program's engine: not due
  assert.equal(renderDue(small, now, { key, overflow: null, engine: 'rules' }, 'rules'), false);
  // a setting changed since: due
  assert.equal(renderDue(small, { ...now, divisi: 2 }, { key, overflow: null, engine: 'rules' }, 'rules'), true);
  // rendered by another engine (work kept from an earlier version of the program): due, though nothing changed
  assert.equal(renderDue(small, now, { key, overflow: null, engine: 'deal' }, 'rules'), true);
  // a kept render that does not name its engine counts as another's
  assert.equal(renderDue(small, now, { key, overflow: null, engine: null }, 'rules'), true);
  assert.equal(renderDue(small, now, { key, overflow: null }, 'rules'), true);
  // no render at all: due, as ever
  assert.equal(renderDue(small, now, null, 'rules'), true);
  // while the server has not said its engine only the key counts
  assert.equal(renderDue(small, now, { key, overflow: null, engine: 'deal' }, null), false);
  assert.equal(renderDue(small, { ...now, divisi: 2 }, { key, overflow: null, engine: 'rules' }, null), true);
});

test('Render is due while a note that is computed has no place, though the state is what the last render saw (a change took places away, and its render was cancelled)', () => {
  const placed = freeze(project({ placement: { '1:0:0': ['t1'], '1:0:1': ['t1'], '1:0:2': ['t1'], '1:1:0': ['t2'] } }));
  const rendered = freeze({ key: renderKey(small, placed), overflow: null, engine: 'rules' });
  assert.equal(renderDue(small, placed, rendered, 'rules', {}), false);
  // notes deleted after that render let go again (reset deleted, restore): their records as the render saw them, no place
  const { '1:0:1': gone, ...rest } = placed.placement;
  const left = freeze({ ...placed, placement: rest });
  assert.equal(renderKey(small, left), rendered.key);
  assert.equal(renderDue(small, left, rendered, 'rules', {}), true);
  assert.equal(renderDue(small, left, rendered, null, {}), true);
  // a note that is no music needs no place; a deleted note has its own (none)
  assert.equal(renderDue(small, left, rendered, 'rules', { '1:0': [1] }), false);
  assert.equal(renderDue(small, freeze({ ...left, placement: { ...rest, '1:0:1': [] } }), rendered, 'rules', {}), false);
  assert.deepEqual(gone, ['t1']);
});

test('a render that followed a change and laid nothing leaves the last render stale: Render due whatever the key until a render is laid; kept and taken up so; Ctrl+Z gives the render of before', () => {
  const placed = freeze(project({ placement: { '1:0:0': ['t1'], '1:0:1': ['t1'], '1:0:2': ['t1'], '1:1:0': ['t2'] } }));
  const rendered = freeze({ key: renderKey(small, placed), overflow: { short: 0 }, engine: 'rules' });
  assert.equal(renderDue(small, placed, rendered, 'rules', {}), false);
  // (a note fixed since that render, released again, its render cancelled: the records, so the key, are the render's)
  const stale = staleRender(rendered);
  assert.equal(renderDue(small, placed, stale, 'rules', {}), true);
  assert.equal(renderDue(small, placed, stale, null), true);
  assert.deepEqual({ ...stale, key: rendered.key }, rendered); // (its engine and overflow stay)
  assert.equal(staleRender(null), null);
  // no engine's remembered result; what is listened to after the next render as after any render
  assert.deepEqual(resultsAtOpen(small, placed, stale), {});
  assert.deepEqual(listenAfterRender({ source: true, target: true }, stale), { source: true, target: true });
  // kept with the work and taken up again as it is: Render on as the file opens
  const taken = resumedPage(JSON.parse(JSON.stringify({ rendered: stale })), placed).rendered;
  assert.deepEqual(taken, stale);
  assert.equal(renderDue(small, placed, taken, 'rules', {}), true);
  // the step taken before the change gives back the render as it was; done again, the stale one
  const changed = freeze({ ...placed, manual: { '1:0:0': ['t1'] } });
  const back = undone(pushed({ past: [], future: [] }, snapshot(placed, rendered)), changed, stale);
  assert.equal(back.rendered, rendered);
  assert.deepEqual(redone(back.history, back.project, back.rendered).rendered, stale);
});

test("after a render the program's engine is the one the answer names: a model that failed while it ran leaves Render off", () => {
  const now = freeze(project());
  const key = renderKey(small, now);
  // the server renders with the model; this render's model failed while it scored the piece, and the rules ran
  const answer = freeze({ engine: 'rules', modelProblem: 'runtime' });
  const engine = engineAfter('model', answer);
  assert.equal(engine, 'rules');
  assert.equal(renderDue(small, now, { key, overflow: null, engine: answer.engine }, engine), false);
  // (kept as the program's, Render would stay on for ever)
  assert.equal(renderDue(small, now, { key, overflow: null, engine: answer.engine }, 'model'), true);
  // the next render ran with the model again: it is the program's again
  assert.equal(engineAfter(engine, { engine: 'model', modelProblem: null }), 'model');
  // an answer as every render gives it: the program's own engine
  assert.equal(engineAfter('rules', { engine: 'rules', modelProblem: null }), 'rules');
  assert.equal(engineAfter('deal', { engine: 'deal' }), 'deal');
  // an answer that names no engine leaves the one known, also when none is known yet
  assert.equal(engineAfter('model', {}), 'model');
  assert.equal(engineAfter(null, { engine: null }), null);
});

test("the page says once a visit that the program's model cannot be used, and why; after a render that asked for it and was answered by the rules, every time", () => {
  assert.deepEqual(MODEL_PROBLEMS, ['missing', 'broken', 'version', 'runtime']);
  // as the page starts (the status) or as a file opens whose kept engine is the model: the problem named, when
  // nothing was said yet
  for (const problem of MODEL_PROBLEMS) {
    assert.equal(modelNotice(problem, false), problem);
    assert.equal(modelNotice(problem, true), null); // said already: not again
    // a render or auto-arrange that asked for the model and was answered by the rules: it answers what the person
    // just did, said every time
    assert.equal(modelNotice(problem, true, true), problem);
    assert.equal(modelNotice(problem, false, true), problem);
  }
  // no problem named (a request not for the model, or one the model answered), or one the page does not know
  for (const none of [null, undefined, '', 'other', 'MISSING']) {
    assert.equal(modelNotice(none, false), null);
    assert.equal(modelNotice(none, false, true), null);
  }
});

test('the notes handled by hand: fixed to a target, or deleted', () => {
  const was = freeze(project({ manual: { a: ['t1'], b: [], c: ['t1', 't2'], d: [] } }));
  assert.deepEqual(manualOf(was, 'fixed'), ['a', 'c']);
  assert.deepEqual(manualOf(was, 'deleted'), ['b', 'd']);
  assert.deepEqual(manualOf(project(), 'fixed'), []);
  assert.deepEqual(withoutManual(was, 'fixed').manual, { b: [], d: [] });
  assert.deepEqual(withoutManual(was, 'deleted').manual, { a: ['t1'], c: ['t1', 't2'] });
  assert.equal(withoutManual(was, 'deleted').divisi, was.divisi);
});

test('divisi is a whole number, 1 at least', () => {
  const was = freeze(project());
  assert.equal(withDivisi(was, '3').divisi, 3);
  assert.equal(withDivisi(was, 2).divisi, 2);
  assert.equal(withDivisi(was, '2.7').divisi, 2);
  for (const value of ['0', '-4', '', 'two', null, undefined, NaN, Infinity]) assert.equal(withDivisi(was, value).divisi, 1, String(value));
  assert.equal(was.divisi, 1);
});

test("auto-arrange's two numbers are whole numbers from 0: divisi extend to no more than 6, track extend to without a limit", () => {
  for (const [value, divisiTo, tracksTo] of [['2', 2, 2], [3, 3, 3], ['6', 6, 6], ['7', 6, 7], ['40', 6, 40], ['1000', 6, 1000],
                                             ['2.9', 2, 2], [' 5 ', 5, 5], ['1e3', 6, 1000]]) {
    assert.equal(autoNumber('divisiTo', value), divisiTo, `divisi extend to ${value}`);
    assert.equal(autoNumber('tracksTo', value), tracksTo, `track extend to ${value}`);
  }
  // empty (a number field holding what is no number gives that), no number, or below 0: 0, which is off
  for (const key of ['divisiTo', 'tracksTo']) {
    for (const value of ['', '0', '-3', '-0.5', 'e', 'two', null, undefined, NaN]) assert.ok(Object.is(autoNumber(key, value), 0), `${key} ${value}`);
  }
  // a number too large to be sent as a whole number exactly is the largest that is
  assert.equal(autoNumber('tracksTo', '1e30'), Number.MAX_SAFE_INTEGER);
  assert.equal(autoNumber('tracksTo', Infinity), Number.MAX_SAFE_INTEGER);
  assert.equal(autoNumber('divisiTo', Infinity), 6);
});

test('pitch names, as the program writes and reads them', () => {
  assert.equal(pitchNumber('C4'), 60);
  assert.equal(pitchNumber('G3'), 55);
  assert.equal(pitchNumber('F#6'), 90);
  assert.equal(pitchNumber('Bb2'), 46);
  assert.equal(pitchNumber(' c5 '), 72);
  assert.equal(pitchNumber('C-1'), 0);
  assert.equal(pitchNumber('48'), 48);
  assert.equal(pitchNumber('G9'), 127);
  for (const text of ['', 'H2', 'C', 'C#', 'C##4', 'BB2', 'G#9', 'C-2', '128', '-1', '6.5', 'C 4', null]) assert.equal(pitchNumber(text), null, String(text));
  assert.equal(pitchName(60), 'C4');
  assert.equal(pitchName(61), 'C#4');
  assert.equal(pitchName(0), 'C-1');
  assert.equal(pitchName(103), 'G7');
  for (let pitch = 0; pitch < 128; pitch++) assert.equal(pitchNumber(pitchName(pitch)), pitch);
});

test('a range is taken only when it is one: lowest first, within 0..127', () => {
  const was = freeze(project({ ranges: { vn1: [55, 103], va: [48, 93] } }));
  const made = setRange(was, 'vn1', 55, 72);
  assert.deepEqual(made.ranges, { vn1: [55, 72], va: [48, 93] });
  assert.deepEqual(setRange(was, 'vn1', 60, 60).ranges.vn1, [60, 60]);
  assert.equal(setRange(was, 'vn1', 84, 72), was);
  assert.equal(setRange(was, 'vn1', null, 72), was);
  assert.equal(setRange(was, 'vn1', -1, 72), was);
  assert.equal(setRange(was, 'vn1', 55, 128), was);
  assert.equal(setRange(was, 'other', 55, 72), was);
  assert.deepEqual(was.ranges.vn1, [55, 103]);
});

test('the sustain pedal is unheard when a source in the computation has it and pedal is off', () => {
  const pedalled = doc([{ ...track('1:0', [[0, 480, 60, 80]]), pedal: [[0, 127], [960, 0]] }, track('1:1', [[0, 480, 48, 80]])]);
  assert.equal(pedalIgnored(pedalled, project()), true);
  assert.equal(pedalIgnored(pedalled, project({ pedal: true })), false);
  assert.equal(pedalIgnored(small, project()), false);
  assert.equal(pedalIgnored(pedalled, project({ sources: { '1:0': source({ use: false }), '1:1': source() } })), false);
  assert.equal(pedalIgnored(pedalled, project({ sources: { '1:0': source({ removed: true }), '1:1': source() } })), false);
});

test('nothing given is changed', () => {
  const was = freeze(project({ manual: { a: ['t1'] }, placement: { a: ['t1'] } }));
  const answer = freeze({ targets: [], placement: {} });
  withRender(was, answer); addTarget(was, 'vc'); removeTarget(was, 't1'); setSource(was, '1:0', { use: false });
  setSource(was, '1:0', { instrument: 'cb' }); setTargetInstrument(was, 't1', 'cb'); renderKey(small, was);
  renderedKey(small, was, answer); withoutManual(was, 'fixed'); withDivisi(was, 4); setRange(was, 'vn1', 60, 70);
  setTargetSetting(was, 't1', { divisi: 2 }); setTargetSetting(was, 't2', { doublingSub: true }); divisiChoices(was, 't1');
});

test('why a save is not possible: busy, no file, no target, notes without a place; what is shown is what is saved', () => {
  const placed = project({ placement: { '1:0:0': ['t1'], '1:0:1': ['t1'], '1:0:2': [], '1:1:0': ['t2'] } });
  assert.equal(saveBlock(small, placed, {}, null), null);
  assert.equal(saveBlock(small, placed, {}, 'save'), 'busy');
  assert.equal(saveBlock(small, placed, {}, 'render'), 'busy');
  assert.equal(saveBlock(null, null, {}, null), 'open');
  assert.equal(saveBlock(small, { ...placed, targets: [] }, {}, null), 'targets');
  assert.equal(saveBlock(small, project(), {}, null), 'render');
  // a setting changed after the render does not switch it off
  assert.equal(saveBlock(small, { ...placed, divisi: 2, doubling: true, pedal: true }, {}, null), null);
  // a source taken out and brought back leaves notes with no place
  const without = project({ sources: { '1:0': source(), '1:1': source({ removed: true }) }, placement: { '1:0:0': ['t1'], '1:0:1': ['t1'], '1:0:2': ['t1'] } });
  assert.equal(saveBlock(small, without, {}, null), null);
  assert.equal(saveBlock(small, setSource(without, '1:1', { removed: false }), {}, null), 'render');
});

test('nothing to compute: every source out of use or removed, or every note of those in use no music', () => {
  assert.equal(nothingToCompute(small, project(), {}), false);
  assert.equal(nothingToCompute(small, project({ sources: { '1:0': source({ use: false }), '1:1': source({ use: false }) } }), {}), true);
  assert.equal(nothingToCompute(small, project({ sources: { '1:0': source({ removed: true }), '1:1': source({ use: false }) } }), {}), true);
  assert.equal(nothingToCompute(small, project({ sources: { '1:0': source({ removed: true }), '1:1': source() } }), {}), false);
  assert.equal(nothingToCompute(small, project(), { '1:0': [0, 1, 2], '1:1': [0] }), true); // (everything sifted out)
  assert.equal(nothingToCompute(small, project(), { '1:0': [0, 1, 2] }), false);
});

test('with nothing to compute Save is off and says so, before it says there is no target', () => {
  const off = { '1:0': source({ use: false }), '1:1': source({ removed: true }) };
  const placed = project({ sources: off, placement: { '1:0:0': ['t1'], '1:0:1': ['t1'], '1:0:2': ['t1'], '1:1:0': ['t2'] } });
  assert.equal(saveBlock(small, placed, {}, null), 'nothing');
  assert.equal(saveBlock(small, { ...placed, targets: [] }, {}, null), 'nothing');
  assert.equal(saveBlock(small, placed, {}, 'render'), 'busy');
});

test('what the opening sentence says of a file just opened: its rows, the earlier results left out, whether anything is computed, the pedal, its targets', () => {
  assert.deepEqual(openedFacts(small, project(), {}), { tracks: 2, earlier: 0, nothing: false, pedal: false, targets: 2 });
  const drums = project({ sources: { '1:0': source({ use: false }), '1:1': source({ use: false }) } });
  assert.deepEqual(openedFacts(small, drums, {}), { tracks: 2, earlier: 0, nothing: true, pedal: false, targets: 2 });
  const pedalled = doc([{ ...track('1:0', [[0, 480, 60, 80]]), pedal: [[0, 127]] }, track('1:1', [[0, 480, 48, 80]])]);
  assert.deepEqual(openedFacts(pedalled, project(), {}), { tracks: 2, earlier: 0, nothing: false, pedal: true, targets: 2 });
  // a result track this program saved earlier opens removed: not a row, and said apart
  const saved = doc([track('1:0', [[0, 480, 60, 80]]), { ...track('1:1', [[0, 480, 72, 80]]), madeHere: true }, { ...track('1:2', [[0, 480, 48, 80]]), madeHere: true }]);
  const opened = project({ sources: { '1:0': source(), '1:1': source({ removed: true }), '1:2': source({ removed: true }) } });
  assert.deepEqual(openedFacts(saved, opened, {}), { tracks: 1, earlier: 2, nothing: false, pedal: false, targets: 2 });
  const removedByHand = project({ sources: { '1:0': source(), '1:1': source({ removed: true }), '1:2': source() } });
  assert.deepEqual(openedFacts(saved, removedByHand, {}), { tracks: 2, earlier: 1, nothing: false, pedal: false, targets: 2 });
  // a file as it first opens has no target; one taken up again may have them
  assert.equal(openedFacts(small, project({ targets: [] }), {}).targets, 0);
});

// A piece this program saved: its own track '1', and the result track '5' of that save, which was
// taken back into the work by hand (in use, with records of the hand and places of its own).
const savedPiece = doc([{ ...track('1:0', [[0, 480, 60, 80], [480, 480, 62, 80]]), id: '1' },
                        { ...track('1:0', [[0, 480, 72, 80], [480, 480, 74, 80]]), id: '5', madeHere: true }]);

test('the work state that is kept leaves out the result tracks of an earlier save', () => {
  const was = freeze(project({
    sources: { 1: source(), 5: source({ instrument: 'cb' }) },
    manual: { '1:0': ['t1'], '5:1': [] },
    placement: { '1:0': ['t1'], '1:1': ['t2'], '5:0': ['t2'], '5:1': [] },
  }));
  const copy = JSON.parse(JSON.stringify(was));
  const kept = sessionOf(savedPiece, was);
  assert.deepEqual(Object.keys(kept.sources), ['1']);
  assert.deepEqual(kept.sources['1'], was.sources['1']);
  assert.deepEqual(kept.manual, { '1:0': ['t1'] });
  assert.deepEqual(kept.placement, { '1:0': ['t1'], '1:1': ['t2'] });
  const rest = (state) => Object.fromEntries(Object.entries(state).filter(([key]) => !['sources', 'manual', 'placement'].includes(key)));
  assert.deepEqual(rest(kept), rest(was));
  assert.deepEqual(was, copy); // (the state given is left as it was)
  // a piece without such tracks is kept as it is
  assert.deepEqual(sessionOf(small, project({ placement: { '1:0:0': ['t1'] } })), project({ placement: { '1:0:0': ['t1'] } }));
});

test('what the page keeps of the work on a file an open answered: its key, the count a save builds on, whether what was kept did not fit; nothing for a newer version', () => {
  const opened = freeze({ key: 'k'.repeat(32), kept: 4, sessionLost: false, sessionNewer: false, state: project() });
  assert.deepEqual(keptSession(opened), { key: 'k'.repeat(32), count: 4, lost: false });
  assert.deepEqual(keptSession({ ...opened, kept: 0, sessionLost: true }), { key: 'k'.repeat(32), count: 0, lost: true });
  // what is kept was written by a newer version of the program: nothing is kept for the file
  assert.equal(keptSession({ ...opened, kept: 0, sessionNewer: true }), null);
  // a count that is not one (an older server says none) is 0, a lost that is not true is not lost
  for (const kept of [undefined, null, -1, 1.5, '2']) assert.equal(keptSession({ ...opened, kept }).count, 0, String(kept));
  assert.equal(keptSession({ ...opened, sessionLost: 'yes' }).lost, false);
});

test("the page's own part of a kept work is taken where it has the right shape, the mix of a target that is gone left out", () => {
  const page = freeze({
    mix: { 's:1:0': { mute: true }, 't:t1': { solo: true, volume: 0.5 }, 't:t9': { mute: true }, deleted: { view: false } },
    listen: { source: false, target: true }, rollView: { source: false, target: true },
    rendered: { key: '{"divisi":1}', overflow: null, engine: 'deal' }, engine: 'model',
  });
  assert.deepEqual(resumedPage(page, project()), {
    mix: { 's:1:0': { mute: true }, 't:t1': { solo: true, volume: 0.5 }, deleted: { view: false } },
    listen: { source: false, target: true }, rollView: { source: false, target: true },
    rendered: { key: '{"divisi":1}', overflow: null, engine: 'deal' }, engine: 'model', clefs: {},
  });
  const none = { mix: {}, listen: null, rollView: null, rendered: null, engine: null, clefs: {} };
  assert.deepEqual(resumedPage({}, project()), none);
  for (const wrong of [null, undefined, 7, 'page', []]) assert.deepEqual(resumedPage(wrong, project()), none, String(wrong));
  for (const wrong of [null, 3, 'x', [], [true, false]]) {
    const parts = { mix: wrong, listen: wrong, rollView: wrong, rendered: wrong, engine: typeof wrong === 'string' ? '' : wrong };
    assert.deepEqual(resumedPage(parts, project()), none, JSON.stringify(wrong));
  }
  // the engine chosen for the file: a name, whichever (the page judges it as the file opens: openingEngine)
  assert.equal(resumedPage({ engine: 'deal' }, project()).engine, 'deal');
  for (const wrong of [0, true, {}, ['model'], '']) assert.equal(resumedPage({ engine: wrong }, project()).engine, null, JSON.stringify(wrong));
  assert.deepEqual(resumedPage({ listen: { source: 'yes', target: true }, rollView: { source: true }, rendered: { key: 3 } }, project()), none);
  // the clefs of the targets: only a viola's, only as 'auto', and only of a target the state has (work kept by version 2 has none)
  assert.deepEqual(resumedPage({ clefs: { t2: 'auto' } }, project()).clefs, { t2: 'auto' });
  assert.deepEqual(resumedPage({ clefs: { t2: 'auto', t1: 'auto', t9: 'auto' } }, project()).clefs, { t2: 'auto' }); // a violin has no toggle; t9 is no target
  assert.deepEqual(resumedPage({ clefs: { t2: 'own' } }, project()).clefs, {});
  for (const wrong of [null, 3, 'auto', ['auto'], { t2: true }]) assert.deepEqual(resumedPage({ clefs: wrong }, project()).clefs, {}, JSON.stringify(wrong));
  // a setting of a row that is not one is left out (the row then has the default)
  const odd = resumedPage({ mix: { 's:1:0': 'loud', 't:t1': { mute: 'yes', volume: 2, view: false }, 't:t2': { volume: -1 } } }, project());
  assert.deepEqual(odd.mix, { 't:t1': { view: false } });
});

test("the targets' names, as a save writes them (midi_io.write_midi): a second target of an instrument is numbered", () => {
  const targets = freeze([{ id: 't1', instrument: 'vn1' }, { id: 't2', instrument: 'vc' }, { id: 't4', instrument: 'vn1' }, { id: 't3', instrument: 'other' },
                          { id: 't5', instrument: 'vn1' }, { id: 't6', instrument: 'vc' }]);
  assert.deepEqual(targetNames(targets), { t1: 'Violin 1', t2: 'Cello', t4: 'Violin 1 (2)', t3: 'Other', t5: 'Violin 1 (3)', t6: 'Cello (2)' });
  assert.deepEqual(targetNames([]), {});
  assert.equal(TRACK_NAMES.deleted, 'Deleted');
});

test("the folder a save goes into at first: the file's own, else the one a save was last made into, else Downloads", () => {
  assert.equal(saveFolder('C:/music', 'D:/out', 'C:/Users/me/Downloads'), 'C:/music');
  assert.equal(saveFolder(null, 'D:/out', 'C:/Users/me/Downloads'), 'D:/out');
  assert.equal(saveFolder(null, null, 'C:/Users/me/Downloads'), 'C:/Users/me/Downloads');
});

// The notes handled by hand: what the roll shows, what each action does, the menu, undo.
const hand = {
  doc: { tracks: [{ id: '1', number: 1, name: 'Piano', madeHere: false, pedal: [],
                    notes: [[0, 480, 76, 80], [0, 480, 60, 80], [480, 480, 74, 80], [960, 480, 30, 80]] }] },
  project: {
    sources: { 1: { removed: false, use: true, instrument: 'other', named: false, sift: true } },
    targets: [{ id: 't1', instrument: 'vn1', auto: false }, { id: 't2', instrument: 'vc', auto: false }, { id: 't3', instrument: 'other', auto: true }],
    divisi: 1, doubling: false, pedal: false, ranges: { vn1: [55, 103], vn2: [55, 103], va: [48, 91], vc: [36, 76], cb: [28, 67] },
    manual: {}, placement: { '1:0': ['t1'], '1:1': ['t2'], '1:2': ['t1', 't2'], '1:3': ['t3'] }, includeDeleted: false,
  },
};
const all = { source: true, target: true };
const one = (id, ...targets) => ({ id, targets });
const withHand = (manual, placement) => ({ ...hand.project, manual, placement: { ...hand.project.placement, ...placement } });
const ids = (shown) => shown.results.map((note) => note.id);
const resultOf = (shown, id) => shown.results.find((note) => note.id === id);

test("what the roll shows: the sources' notes behind, the result notes by note, lower tracks first", () => {
  const shown = rollNotes(hand.doc, hand.project, {}, {}, all);
  assert.equal(shown.sources.length, 4);
  assert.ok(shown.sources.every((note) => note.music === true));
  assert.deepEqual(ids(shown), ['1:3', '1:1', '1:0', '1:2']);
  assert.deepEqual(resultOf(shown, '1:2').targets, ['t1', 't2']);
  assert.equal(resultOf(shown, '1:2').doubled, true);
  for (const id of ['1:3', '1:1', '1:0']) assert.equal(resultOf(shown, id).doubled, false);
  for (const note of shown.results) { assert.equal(note.fixed, false); assert.equal(note.outside, false); }
});

test('the roll marks a note on two tracks as doubled', () => {
  const shown = rollNotes(hand.doc, hand.project, {}, {}, all);
  assert.deepEqual(shown.results.filter((note) => note.doubled).map((note) => note.id), ['1:2']);
  assert.ok(shown.results.every((note) => typeof note.doubled === 'boolean' && !('unison' in note)));
  // one of its sides deleted by hand: on one track, no longer doubled
  const half = remove(hand.project, [one('1:2', 't1')]);
  assert.equal(resultOf(rollNotes(hand.doc, half, {}, {}, all), '1:2').doubled, false);
});

test('a row that is not viewed takes its notes out of the roll, and a doubled note stays by its other side', () => {
  const noT1 = rollNotes(hand.doc, hand.project, {}, { 't:t1': { view: false } }, all);
  assert.deepEqual(ids(noT1), ['1:3', '1:1', '1:2']);
  assert.deepEqual(resultOf(noT1, '1:2').targets, ['t2']);
  assert.equal(resultOf(noT1, '1:2').doubled, true);
  const noMix = { 's:1': { view: false } };
  assert.equal(rollNotes(hand.doc, hand.project, {}, noMix, all).sources.length, 0);
  assert.equal(rollNotes(hand.doc, hand.project, {}, {}, { source: false, target: true }).sources.length, 0);
  assert.equal(rollNotes(hand.doc, hand.project, {}, {}, { source: true, target: false }).results.length, 0);
  const unused = { ...hand.project, sources: { 1: { ...hand.project.sources[1], use: false } } };
  const none = rollNotes(hand.doc, unused, {}, {}, all);
  assert.equal(none.sources.length, 0);
  assert.equal(none.results.length, 0);
});

test('a source out of use takes its notes and their results out of the roll, and the hand\'s records stay for when it is used again', () => {
  const handled = withHand({ '1:0': [], '1:1': ['t2'] }, { '1:0': [] });
  const off = { ...handled, sources: { 1: { ...handled.sources[1], use: false } } };
  const gone = rollNotes(hand.doc, off, {}, {}, all);
  assert.equal(gone.sources.length, 0);
  assert.equal(gone.results.length, 0);
  assert.ok(!trackKeys(hand.doc, off, {}).includes('deleted'));
  assert.deepEqual(off.manual, { '1:0': [], '1:1': ['t2'] });
  const back = rollNotes(hand.doc, { ...off, sources: handled.sources }, {}, {}, all);
  assert.deepEqual(resultOf(back, '1:0').targets, ['deleted']);
  assert.equal(resultOf(back, '1:1').fixed, true);
});

test('a note that is no music is shown grey with its source and has no result', () => {
  const shown = rollNotes(hand.doc, hand.project, { 1: [3] }, {}, all);
  assert.equal(shown.sources[3].music, false);
  assert.ok(!ids(shown).includes('1:3'));
});

test("a deleted note is shown first, on the deleted row's view", () => {
  const deleted = withHand({ '1:0': [] }, { '1:0': [] });
  const shown = rollNotes(hand.doc, deleted, {}, {}, all);
  assert.equal(shown.results[0].id, '1:0');
  assert.deepEqual(shown.results[0].targets, ['deleted']);
  assert.equal(shown.results[0].fixed, false);
  assert.ok(!ids(rollNotes(hand.doc, deleted, {}, { deleted: { view: false } }, all)).includes('1:0'));
});

test("a fixed note is marked, and warned of when it lies outside its track's range", () => {
  const fixedCello = withHand({ '1:0': ['t2'] }, { '1:0': ['t2'] });
  const inside = resultOf(rollNotes(hand.doc, fixedCello, {}, {}, all), '1:0');
  assert.equal(inside.fixed, true);
  assert.equal(inside.outside, false);
  const narrow = { ...fixedCello, ranges: { ...fixedCello.ranges, vc: [36, 70] } };
  assert.equal(resultOf(rollNotes(hand.doc, narrow, {}, {}, all), '1:0').outside, true);
  const other = resultOf(rollNotes(hand.doc, withHand({ '1:3': ['t3'] }, {}), {}, {}, all), '1:3');
  assert.equal(other.outside, false);
});

// The kinds of the result notes the roll shows. One note of each: 1:0 on violin 1 as a render put it
// (normal), 1:1 fixed on the cello within its range (fixed), 1:3 (pitch 30) fixed on violin 1 below
// its range (fixed and out), 1:2 deleted.
const oneOfEach = withHand({ '1:1': ['t2'], '1:3': ['t1'], '1:2': [] }, { '1:1': ['t2'], '1:3': ['t1'], '1:2': [] });
const KINDS_OF = { '1:0': ['normal'], '1:1': ['fixed'], '1:3': ['fixed', 'out'], '1:2': ['deleted'] };
const switches = (on) => Object.fromEntries(KINDS.map((kind) => [kind, on.includes(kind)]));

test('the kinds of a result note: deleted alone, else divisi, doubled, fixed and out as it is, else normal', () => {
  assert.deepEqual(KINDS, ['normal', 'divisi', 'doubled', 'fixed', 'out', 'deleted', 'differs']);
  const shown = rollNotes(hand.doc, oneOfEach, {}, {}, all);
  assert.deepEqual(Object.fromEntries(shown.results.map((note) => [note.id, kindsOf(note)])), KINDS_OF);
  assert.deepEqual(firstKinds(), { normal: true, divisi: true, doubled: true, fixed: true, out: true, deleted: true, differs: true });
  assert.notEqual(firstKinds(), firstKinds());
});

test('a result note is shown when one of its kinds is on', () => {
  const every = rollNotes(hand.doc, oneOfEach, {}, {}, all);
  for (let bits = 0; bits < 2 ** KINDS.length; bits++) {
    const on = KINDS.filter((kind, place) => bits & (1 << place));
    const want = every.results.filter((note) => KINDS_OF[note.id].some((kind) => on.includes(kind)));
    const shown = rollNotes(hand.doc, oneOfEach, {}, {}, all, switches(on));
    assert.deepEqual(shown.results, want, `on: ${on.join(', ') || 'none'}`);
  }
});

test('a note that is fixed and out is shown by either switch alone', () => {
  assert.deepEqual(ids(rollNotes(hand.doc, oneOfEach, {}, {}, all, switches(['fixed']))), ['1:1', '1:3']);
  assert.deepEqual(ids(rollNotes(hand.doc, oneOfEach, {}, {}, all, switches(['out']))), ['1:3']);
  assert.ok(!ids(rollNotes(hand.doc, oneOfEach, {}, {}, all, switches(['normal', 'deleted']))).includes('1:3'));
});

test('with every kind on the roll shows what it showed before', () => {
  const mixes = [{}, { 't:t1': { view: false } }, { deleted: { view: false } }, { 's:1': { view: false } }];
  for (const project of [hand.project, oneOfEach, withHand({ '1:2': ['t1', 't2'] }, {})]) {
    for (const mix of mixes) {
      for (const view of [all, { source: true, target: false }, { source: false, target: true }]) {
        const before = rollNotes(hand.doc, project, {}, mix, view);
        assert.deepEqual(rollNotes(hand.doc, project, {}, mix, view, firstKinds()), before);
        assert.deepEqual(rollNotes(hand.doc, project, {}, mix, view, undefined), before);
      }
    }
  }
});

test('the kinds come after the rows: a deleted note is not shown while the deleted row is not viewed', () => {
  const noDeletedRow = { deleted: { view: false } };
  for (const on of [KINDS, ['deleted']]) assert.ok(!ids(rollNotes(hand.doc, oneOfEach, {}, noDeletedRow, all, switches(on))).includes('1:2'));
  // the same with a target's row: a fixed note on the cello alone, the cello's row not viewed
  assert.deepEqual(ids(rollNotes(hand.doc, oneOfEach, {}, { 't:t2': { view: false } }, all, switches(['fixed']))), ['1:3']);
  assert.deepEqual(rollNotes(hand.doc, oneOfEach, {}, {}, { source: true, target: false }, switches(KINDS)).results, []);
});

test('a note outside the range of its track is out whether it is fixed or not', () => {
  // placed by a render on violin 1 (1:0, pitch 76), then that range narrowed without a render
  const narrow = { ...hand.project, ranges: { ...hand.project.ranges, vn1: [55, 72] } };
  const placed = resultOf(rollNotes(hand.doc, narrow, {}, {}, all), '1:0');
  assert.equal(placed.fixed, false);
  assert.equal(placed.outside, true);
  assert.deepEqual(kindsOf(placed), ['out']);
  assert.deepEqual(ids(rollNotes(hand.doc, narrow, {}, {}, all, switches(['out']))), ['1:0', '1:2']);
  // or T1's instrument changed to the contrabass (28..67) without a render: 1:0 and the doubled 1:2
  // (74) are out by T1; the doubled note is in by its other side, so with T1 not viewed it is not
  const lower = setTargetInstrument(hand.project, 't1', 'cb');
  const shown = rollNotes(hand.doc, lower, {}, {}, all);
  assert.deepEqual(shown.results.filter((note) => note.outside).map((note) => note.id), ['1:0', '1:2']);
  assert.equal(resultOf(rollNotes(hand.doc, lower, {}, { 't:t1': { view: false } }, all), '1:2').outside, false);
  // a note on other has no range
  assert.equal(resultOf(shown, '1:3').outside, false);
});

test('the source notes are not sifted by kind', () => {
  const every = rollNotes(hand.doc, oneOfEach, {}, {}, all);
  const none = rollNotes(hand.doc, oneOfEach, {}, {}, all, switches([]));
  assert.deepEqual(none.sources, every.sources);
  assert.equal(none.sources.length, 4);
  assert.deepEqual(none.results, []);
});

test('the notes fixed outside their range are counted by the rule the roll draws by', () => {
  const ids4 = ['1:0', '1:1', '1:2', '1:3'];
  const outOf = (project, noteIds) => rollNotes(hand.doc, project, {}, {}, all).results.filter((note) => noteIds.includes(note.id) && note.outside).length;
  assert.equal(outsideCount(hand.doc, oneOfEach, ids4), 1);
  assert.equal(outsideCount(hand.doc, oneOfEach, ids4), outOf(oneOfEach, ids4));
  assert.equal(outsideCount(hand.doc, oneOfEach, ['1:1', '1:2']), 0); // (in range; deleted)
  assert.equal(outsideCount(hand.doc, oneOfEach, ['1:3', '1:3', '9:9']), 1); // (a note named twice is one; a note that is not there, none)
  assert.equal(outsideCount(hand.doc, oneOfEach, []), 0);
  // T1 made a contrabass (28..67): 1:0 (76) and the doubled 1:2 (74) are out, fixed or not
  const lower = setTargetInstrument(hand.project, 't1', 'cb');
  assert.equal(outsideCount(hand.doc, lower, ids4), 2);
  assert.equal(outsideCount(hand.doc, lower, ids4), outOf(lower, ids4));
  // a note fixed onto the cello: in its range (76 in 36..76), then out when that range is narrowed
  const fixedHigh = fix(hand.project, [one('1:0', 't1')], 't2');
  assert.equal(outsideCount(hand.doc, fixedHigh, ['1:0']), 0);
  assert.equal(outsideCount(hand.doc, { ...fixedHigh, ranges: { ...fixedHigh.ranges, vc: [36, 70] } }, ['1:0']), 1);
});

// Divisi: a note that sounds with another note on a string target it is on, as the rules engine counts
// what sounds on a track. One track of notes (start beat, length in beats, pitch; a beat is 480 ticks
// and half a second), placed as `placement` says (a note's place → its targets: t1 violin 1, t2 violin
// 2, t3 other); the sustain pedal's events as [beat, value].
function placedNotes(notes, placement, { pedal = [], pedalOn = false, manual = {} } = {}) {
  const ticks = (beat) => Math.round(beat * 480);
  const made = notes.map(([start, length, pitch]) => [ticks(start), ticks(start + length) - ticks(start), pitch, 80]);
  const doc = { ppq: 480, length: Math.max(0, ...made.map(([tick, dur]) => tick + dur), ...pedal.map(([beat]) => ticks(beat))),
                tempo: [[0, 500000]], timeSigs: [[0, 4, 4]], keySigs: [],
                tracks: [{ id: '1', number: 1, name: 'Sketch', program: null, channels: [0], madeHere: false, notes: made, pedal: pedal.map(([beat, value]) => [ticks(beat), value]) }] };
  const ids = (record) => Object.fromEntries(Object.entries(record).map(([place, targets]) => [`1:${place}`, targets]));
  const project = {
    sources: { 1: { removed: false, use: true, instrument: 'other', named: false, sift: false } },
    targets: [{ id: 't1', instrument: 'vn1', auto: false }, { id: 't2', instrument: 'vn2', auto: false }, { id: 't3', instrument: 'other', auto: true }],
    divisi: 2, doubling: false, pedal: pedalOn, ranges: { vn1: [55, 103], vn2: [55, 103], va: [48, 91], vc: [36, 76], cb: [28, 67] },
    manual: ids(manual), placement: ids(placement), includeDeleted: false,
  };
  return { doc, project };
}
const divisiOf = (notes, placement, options) => {
  const { doc, project } = placedNotes(notes, placement, options);
  return [...divisiNotes(doc, project, {}, ['t1', 't2', 't3'])].sort();
};

test('two notes that sound together on one target are both divisi', () => {
  assert.deepEqual(divisiOf([[0, 2, 60], [1, 2, 64], [2, 1, 67]], { 0: ['t1'], 1: ['t1'], 2: ['t1'] }), ['1:0', '1:1', '1:2']);
  assert.deepEqual(divisiOf([[0, 2, 60], [1, 2, 64], [3, 1, 67]], { 0: ['t1'], 1: ['t1'], 2: ['t1'] }), ['1:0', '1:1']);
  // a chord's notes that begin together; one after the other, none
  assert.deepEqual(divisiOf([[0, 1, 60], [0, 1, 64]], { 0: ['t1'], 1: ['t1'] }), ['1:0', '1:1']);
  assert.deepEqual(divisiOf([[0, 1, 60], [1, 1, 64]], { 0: ['t1'], 1: ['t1'] }), []);
});

test('a legato pair on one target is not divisi: the later note ends the earlier by the two-note legato rule', () => {
  // a slight overlap (0.05 s), and one of 0.2 s that the later note outlasts
  assert.deepEqual(divisiOf([[0, 1.1, 60], [1, 1, 62]], { 0: ['t1'], 1: ['t1'] }), []);
  assert.deepEqual(divisiOf([[0, 4, 60], [3.6, 1, 64]], { 0: ['t1'], 1: ['t1'] }), []);
  // an overlap of 0.2 s that the later note does not outlast, and one of exactly 0.25 s: not legato
  assert.deepEqual(divisiOf([[0, 4, 60], [3.6, 0.4, 64]], { 0: ['t1'], 1: ['t1'] }), ['1:0', '1:1']);
  assert.deepEqual(divisiOf([[0, 4, 60], [3.5, 2, 64]], { 0: ['t1'], 1: ['t1'] }), ['1:0', '1:1']);
  // beginning before half the earlier note's length: not legato
  assert.deepEqual(divisiOf([[0, 0.15, 60], [0.05, 1, 64]], { 0: ['t1'], 1: ['t1'] }), ['1:0', '1:1']);
});

test('legato is taken only between notes of one target', () => {
  // on t1 a note held to beat 2 and one that begins at 1.7 and ends with it (not legato); a note of t2
  // at 1.6 that the first would be legato with does not end it on t1
  assert.deepEqual(divisiOf([[0, 2, 60], [1.6, 1, 62], [1.7, 0.3, 64]], { 0: ['t1'], 1: ['t2'], 2: ['t1'] }), ['1:0', '1:2']);
});

test('notes on two targets, on other, deleted or with no placement are not divisi; a doubled note is by the target where another sounds', () => {
  const overlapping = [[0, 2, 60], [1, 2, 64]];
  assert.deepEqual(divisiOf(overlapping, { 0: ['t1'], 1: ['t2'] }), []);
  assert.deepEqual(divisiOf(overlapping, { 0: ['t3'], 1: ['t3'] }), []);
  assert.deepEqual(divisiOf(overlapping, { 0: ['t1'], 1: [] }), []);
  assert.deepEqual(divisiOf(overlapping, { 0: ['t1'] }), []);
  assert.deepEqual(divisiOf(overlapping, { 0: ['t1', 't2'], 1: ['t2'] }), ['1:0', '1:1']);
});

test('with the pedal on a note sounds until the pedal is lifted, or until its key is struck again', () => {
  const pedal = [[0.5, 127], [3, 0]];
  const placement = { 0: ['t1'], 1: ['t1'] };
  assert.deepEqual(divisiOf([[0, 1, 60], [1, 1, 64]], placement, { pedal }), []);
  assert.deepEqual(divisiOf([[0, 1, 60], [1, 1, 64]], placement, { pedal, pedalOn: true }), ['1:0', '1:1']);
  assert.deepEqual(divisiOf([[0, 1, 60], [1, 1, 60]], placement, { pedal, pedalOn: true }), []);
  // a pedal pressed again while down, lifted at 63, and never lifted after: held to the end of the piece
  assert.deepEqual(divisiOf([[0, 1, 60], [1, 1, 64]], placement, { pedal: [[0.5, 64], [0.7, 127], [0.9, 63]], pedalOn: true }), []);
  assert.deepEqual(divisiOf([[0, 1, 60], [1, 1, 64], [4, 1, 50]], { ...placement, 2: ['t2'] }, { pedal: [[0.5, 100], [4, 64]], pedalOn: true }), ['1:0', '1:1']);
});

test('a pedal never lifted holds to the end of the piece exactly', () => {
  // the second note begins 0.2 s before the first ends and ends under a pedal pressed at 4.1 and never
  // lifted: held to the end of the piece at 4.4 (a note of no target ends there), it outlasts the
  // overlap by exactly as much, which is not legato; held a tick longer, it would be
  const notes = [[0, 4, 60], [3.6, 0.6, 64], [4.3, 0.1, 40]];
  assert.deepEqual(divisiOf(notes, { 0: ['t1'], 1: ['t1'] }, { pedal: [[4.1, 127]], pedalOn: true }), ['1:0', '1:1']);
});

test('the roll marks a divisi note by the viewed targets, and its kinds as they are', () => {
  // 1:0 alone on t1 (normal); 1:1 and 1:2 sound together on t1, 1:2 fixed there; 1:3 doubled on t1 and
  // t2; 1:4 doubled and sounding with 1:5 on t2; 1:6 fixed on t1 below its range; 1:7 deleted; 1:8 on other
  const notes = [[0, 1, 76], [2, 2, 72], [3, 2, 74], [6, 1, 60], [8, 2, 64], [9, 2, 67], [12, 1, 30], [14, 1, 62], [16, 1, 65]];
  const placement = { 0: ['t1'], 1: ['t1'], 2: ['t1'], 3: ['t1', 't2'], 4: ['t1', 't2'], 5: ['t2'], 6: ['t1'], 7: [], 8: ['t3'] };
  const { doc, project } = placedNotes(notes, placement, { manual: { 2: ['t1'], 6: ['t1'], 7: [] } });
  const kindsAre = { '1:0': ['normal'], '1:1': ['divisi'], '1:2': ['divisi', 'fixed'], '1:3': ['doubled'], '1:4': ['divisi', 'doubled'],
                     '1:5': ['divisi'], '1:6': ['fixed', 'out'], '1:7': ['deleted'], '1:8': ['normal'] };
  const every = rollNotes(doc, project, {}, {}, all);
  assert.deepEqual(Object.fromEntries(every.results.map((note) => [note.id, kindsOf(note)])), kindsAre);
  assert.ok(every.results.every((note) => typeof note.divisi === 'boolean'));
  // a note is shown while any of its kinds is on
  for (let bits = 0; bits < 2 ** KINDS.length; bits++) {
    const on = KINDS.filter((kind, place) => bits & (1 << place));
    const want = every.results.filter((note) => kindsAre[note.id].some((kind) => on.includes(kind)));
    assert.deepEqual(rollNotes(doc, project, {}, {}, all, switches(on)).results, want, `on: ${on.join(', ') || 'none'}`);
  }
  assert.deepEqual(ids(rollNotes(doc, project, {}, {}, all, switches(['divisi']))).sort(), ['1:1', '1:2', '1:4', '1:5']);
  assert.deepEqual(ids(rollNotes(doc, project, {}, {}, all, switches(['doubled']))).sort(), ['1:3', '1:4']);
  assert.deepEqual(ids(rollNotes(doc, project, {}, {}, all, switches(['normal']))).sort(), ['1:0', '1:8']);
  // t2's row not viewed: 1:4 is shown by t1, where nothing sounds with it, and is no longer divisi;
  // still doubled (its other side counts, viewed or not)
  const noT2 = rollNotes(doc, project, {}, { 't:t2': { view: false } }, all);
  assert.deepEqual(kindsOf(resultOf(noT2, '1:4')), ['doubled']);
  assert.equal(resultOf(noT2, '1:5'), undefined);
  // t1's row not viewed: the pair of t1 is no longer divisi (1:1 is not shown, 1:2 neither: on t1 alone)
  const noT1 = rollNotes(doc, project, {}, { 't:t1': { view: false } }, all);
  assert.deepEqual(Object.fromEntries(noT1.results.map((note) => [note.id, kindsOf(note)])),
                   { '1:3': ['doubled'], '1:4': ['divisi', 'doubled'], '1:5': ['divisi'], '1:7': ['deleted'], '1:8': ['normal'] });
});

// What the rules engine counts as divisi, pinned on four cases by tools/dev/pin_divisi.py (which
// tests/test_divisi_pinned.py checks against the engine): a sketch rendered at divisi 2 with doubling,
// one played by hand, the same under a sustain pedal, and figures on every bound of the legato rule;
// with the bounds of the rule as the engine has them. A case's document may name another case's, with
// a pedal laid over its every track.
const PINNED = JSON.parse(fs.readFileSync(new URL('../tests/pinned/divisi.json', import.meta.url), 'utf8'));
const pinnedDoc = (name) => {
  const { doc } = PINNED.cases[name];
  if (!doc.of) return doc;
  const like = PINNED.cases[doc.of].doc;
  return { ...like, tracks: like.tracks.map((track) => ({ ...track, pedal: doc.pedal })) };
};

test("the page's bounds of what sounds together are the rules engine's", () => {
  assert.deepEqual(SOUNDING, PINNED.constants);
  assert.ok(Object.isFrozen(SOUNDING));
});

test('the page counts divisi as the rules engine does, on the pinned cases', () => {
  assert.deepEqual(Object.keys(PINNED.cases).sort(), ['edges', 'mozart-k525-2.one', 'tchaikovsky-quartet-1.human', 'tchaikovsky-quartet-1.human+pedal']);
  assert.ok(pinnedDoc('tchaikovsky-quartet-1.human+pedal').tracks.every((track) => track.pedal.length > 0));
  for (const [name, { state, aside, divisi }] of Object.entries(PINNED.cases)) {
    const doc = pinnedDoc(name);
    assert.ok(divisi.length > 0, name);
    assert.deepEqual([...divisiNotes(doc, state, aside, state.targets.map((target) => target.id))].sort(), divisi, name);
    const marked = rollNotes(doc, state, aside, {}, { source: false, target: true }).results.filter((note) => note.divisi);
    assert.deepEqual(marked.map((note) => note.id).sort(), divisi, `${name}: the roll`);
  }
});

test('fix moves the shown side of a chosen note to a track and pins the note where it now is', () => {
  const fixed = fix(hand.project, [one('1:0', 't1')], 't2');
  assert.deepEqual(fixed.manual['1:0'], ['t2']);
  assert.deepEqual(fixed.placement['1:0'], ['t2']);
  assert.deepEqual(fixed.placement['1:1'], ['t2']);
  assert.deepEqual(hand.project.manual, {});
  const same = fix(hand.project, [one('1:1', 't2')], 't2');
  assert.deepEqual(same.manual['1:1'], ['t2']);
  assert.deepEqual(same.placement['1:1'], ['t2']);
  assert.equal(fix(hand.project, [one('1:0', 't1')], 't9'), hand.project);
  assert.deepEqual(hand.project.placement['1:0'], ['t1']);
});

test('a doubled note: one side fixed elsewhere keeps the other side pinned; onto the other side it is one note; both sides go together', () => {
  assert.deepEqual(fix(hand.project, [one('1:2', 't1')], 't3').manual['1:2'], ['t2', 't3']);
  assert.deepEqual(fix(hand.project, [one('1:2', 't1')], 't2').manual['1:2'], ['t2']);
  assert.deepEqual(fix(hand.project, [one('1:2', 't1', 't2')], 't3').manual['1:2'], ['t3']);
});

test('a deleted note that is fixed comes back on that track', () => {
  const back = fix(withHand({ '1:0': [] }, { '1:0': [] }), [one('1:0', 'deleted')], 't1');
  assert.deepEqual(back.manual['1:0'], ['t1']);
  assert.deepEqual(back.placement['1:0'], ['t1']);
});

test('delete takes the shown side away: the note is deleted when no side is left, else pinned on the rest', () => {
  const gone = remove(hand.project, [one('1:0', 't1')]);
  assert.deepEqual(gone.manual['1:0'], []);
  assert.deepEqual(gone.placement['1:0'], []);
  const half = remove(hand.project, [one('1:2', 't1')]);
  assert.deepEqual(half.manual['1:2'], ['t2']);
  assert.deepEqual(half.placement['1:2'], ['t2']);
  const none = remove(half, [one('1:2', 't2')]);
  assert.deepEqual(none.manual['1:2'], []);
  assert.deepEqual(none.placement['1:2'], []);
  const again = remove(gone, [one('1:0', 'deleted')]);
  assert.deepEqual(again.manual, gone.manual);
  assert.deepEqual(again.placement, gone.placement);
});

test('a fix or a delete that changes nothing gives back the project it was given', () => {
  // a note pinned on t2, fixed to t2 again
  const onT2 = withHand({ '1:0': ['t2'] }, { '1:0': ['t2'] });
  assert.equal(fix(onT2, [one('1:0', 't2')], 't2'), onT2);
  // a doubled note pinned on t1 and t2, t2 not in view, fixed to t1: it stays on both
  const both = withHand({ '1:2': ['t1', 't2'] }, {});
  assert.equal(fix(both, [one('1:2', 't1')], 't1'), both);
  // placed on t2 by a render but not pinned: fixing it there records the hand, so it changes
  assert.notEqual(fix(hand.project, [one('1:1', 't2')], 't2'), hand.project);
  // a deleted note deleted again; with one note that does change among them, a new project
  const deleted = withHand({ '1:0': [] }, { '1:0': [] });
  assert.equal(remove(deleted, [one('1:0', 'deleted')]), deleted);
  const mixed = fix(onT2, [one('1:0', 't2'), one('1:3', 't3')], 't2');
  assert.notEqual(mixed, onT2);
  assert.deepEqual(mixed.manual, { '1:0': ['t2'], '1:3': ['t2'] });
  // a note with no placement at all is passed over: nothing changes
  const unplaced = { ...hand.project, placement: {} };
  assert.equal(fix(unplaced, [one('1:0', 't1')], 't2'), unplaced);
});

test('release forgets the hand: a pinned note stays where it is until the render, a deleted one has no place', () => {
  const pinned = release(withHand({ '1:0': ['t2'] }, { '1:0': ['t2'] }), ['1:0']);
  assert.equal(pinned.rerender, true);
  assert.ok(!('1:0' in pinned.project.manual));
  assert.deepEqual(pinned.project.placement['1:0'], ['t2']);
  const deleted = release(withHand({ '1:0': [] }, { '1:0': [] }), ['1:0']);
  assert.equal(deleted.rerender, true);
  assert.ok(!('1:0' in deleted.project.manual));
  assert.ok(!('1:0' in deleted.project.placement));
  const nothing = release(hand.project, ['1:0']);
  assert.equal(nothing.rerender, false);
  assert.equal(nothing.project, hand.project);
});

test('reset deleted leaves the notes it lets go without a place', () => {
  const handled = withHand({ '1:0': [], '1:1': ['t2'] }, { '1:0': [] });
  const reset = withoutManual(handled, 'deleted');
  assert.deepEqual(reset.manual, { '1:1': ['t2'] });
  assert.ok(!('1:0' in reset.placement));
  const kept = withoutManual(handled, 'fixed');
  assert.deepEqual(kept.manual, { '1:0': [] });
  assert.deepEqual(kept.placement, handled.placement);
});

test('the menu offers every track, release when a chosen note was handled, delete; restore alone for deleted notes', () => {
  const tracks = [{ kind: 'fix', target: 't1', number: 1, instrument: 'vn1' }, { kind: 'fix', target: 't2', number: 2, instrument: 'vc' },
                  { kind: 'fix', target: 't3', number: 3, instrument: 'other' }];
  assert.deepEqual(menuItems(hand.project, []), []);
  assert.deepEqual(menuItems(hand.project, [one('1:0', 't1')]), [...tracks, { kind: 'delete' }]);
  const pinned = withHand({ '1:1': ['t2'] }, {});
  assert.deepEqual(menuItems(pinned, [one('1:0', 't1'), one('1:1', 't2')]), [...tracks, { kind: 'release' }, { kind: 'delete' }]);
  const deleted = withHand({ '1:0': [] }, { '1:0': [] });
  assert.deepEqual(menuItems(deleted, [one('1:0', 'deleted')]), [{ kind: 'restore' }]);
  assert.deepEqual(menuItems(deleted, [one('1:0', 'deleted'), one('1:1', 't2')]), [...tracks, { kind: 'release' }, { kind: 'delete' }]);
});

test('a key does what the menu offers: a digit fixes to that track, Delete deletes, R releases or restores', () => {
  const chosen = [one('1:0', 't1')];
  assert.deepEqual(keyAction('Digit2', hand.project, chosen), { kind: 'fix', target: 't2' });
  assert.deepEqual(keyAction('Numpad3', hand.project, chosen), { kind: 'fix', target: 't3' });
  for (const code of ['Digit4', 'Digit0', 'KeyR', 'KeyA']) assert.equal(keyAction(code, hand.project, chosen), null);
  assert.deepEqual(keyAction('Delete', hand.project, chosen), { kind: 'delete' });
  const pinned = withHand({ '1:0': ['t1'] }, {});
  assert.deepEqual(keyAction('KeyR', pinned, chosen), { kind: 'release' });
  const deleted = withHand({ '1:0': [] }, { '1:0': [] });
  const gone = [one('1:0', 'deleted')];
  assert.deepEqual(keyAction('KeyR', deleted, gone), { kind: 'restore' });
  assert.equal(keyAction('Digit1', deleted, gone), null);
  assert.equal(keyAction('Delete', deleted, gone), null);
  for (const code of ['Digit1', 'Delete', 'KeyR']) assert.equal(keyAction(code, hand.project, []), null);
});

test('undo gives back the tracks, the hand and the placement of before; the settings stay as they are now', () => {
  const h = pushed({ past: [], future: [] }, snapshot(hand.project, { key: 'k1' }));
  const moved = { ...fix(hand.project, [one('1:0', 't1')], 't2'), divisi: 3 };
  const back = undone(h, moved, { key: 'k2' });
  assert.deepEqual(back.project.placement, hand.project.placement);
  assert.deepEqual(back.project.manual, hand.project.manual);
  assert.deepEqual(back.project.targets, hand.project.targets);
  assert.equal(back.project.divisi, 3);
  assert.deepEqual(back.rendered, { key: 'k1' });
  assert.equal(back.history.past.length, 0);
  assert.equal(back.history.future.length, 1);
  const again = redone(back.history, back.project, back.rendered);
  assert.deepEqual(again.project.placement['1:0'], ['t2']);
  assert.deepEqual(again.rendered, { key: 'k2' });
  assert.equal(undone({ past: [], future: [] }, moved, null), null);
  assert.equal(redone({ past: [], future: [] }, moved, null), null);
});

// The hand's project with own settings on its string targets: t1 vn1, t2 vc, t3 other.
const withOwn = (own = {}) => ({ ...hand.project, targets: hand.project.targets.map((target) => ({ ...plain(target.id, target.instrument, target.auto), ...own[target.id] })) });
const ownOf = (project, id) => Object.fromEntries(Object.keys(TARGET_SETTINGS).map((key) => [key, targetSetting(project.targets.find((target) => target.id === id), key)]));
const NONE = { divisi: null, doublingMain: null, doublingSub: null };

test("undo and redo leave a row's own settings chosen after the step as they are, and the piece's", () => {
  const before = withOwn();
  const h = pushed({ past: [], future: [] }, snapshot(before, { key: renderKey(hand.doc, before) }));
  const fixed = fix(before, [one('1:0', 't1')], 't2');
  const now = { ...setTargetSetting(fixed, 't1', { divisi: 2 }), divisi: 3 };
  const back = undone(h, now, { key: renderKey(hand.doc, now) });
  assert.deepEqual(back.project.placement, before.placement);
  assert.deepEqual(back.project.manual, before.manual);
  assert.deepEqual(back.project.targets.map((target) => [target.id, target.instrument, target.auto]), before.targets.map((target) => [target.id, target.instrument, target.auto]));
  assert.equal(back.project.divisi, 3);
  assert.deepEqual(ownOf(back.project, 't1'), { ...NONE, divisi: 2 });
  const again = redone(back.history, back.project, back.rendered);
  assert.deepEqual(again.project.placement['1:0'], ['t2']);
  assert.deepEqual(ownOf(again.project, 't1'), { ...NONE, divisi: 2 });
  assert.equal(again.project.divisi, 3);
  // changed again between undo and redo: redo leaves the new value too
  const changed = setTargetSetting(back.project, 't1', { divisi: 4 });
  assert.equal(ownOf(redone(back.history, changed, back.rendered).project, 't1').divisi, 4);
});

test("after undo Render is due exactly when a row's own setting kept differs from what the step's render saw", () => {
  const before = withOwn();
  const rendered = { key: renderKey(hand.doc, before) };
  const h = pushed({ past: [], future: [] }, snapshot(before, rendered));
  const fixed = fix(before, [one('1:0', 't1')], 't2');
  // nothing but the hand changed: the step's render is the one shown again, Render off
  const plainBack = undone(h, fixed, { key: renderKey(hand.doc, fixed) });
  assert.equal(plainBack.rendered, rendered);
  assert.equal(renderKey(hand.doc, plainBack.project), plainBack.rendered.key);
  // T1's own divisi chosen after the step: kept, so that render is not what a render would give now
  const own = setTargetSetting(fixed, 't1', { divisi: 2 });
  const ownBack = undone(h, own, { key: renderKey(hand.doc, own) });
  assert.equal(ownBack.rendered, rendered);
  assert.notEqual(renderKey(hand.doc, ownBack.project), ownBack.rendered.key);
  // set back to the piece's: Render off again
  assert.equal(renderKey(hand.doc, setTargetSetting(ownBack.project, 't1', { divisi: null })), rendered.key);
});

test("a row's setting chosen before a step stays through its undo", () => {
  const set = setTargetSetting(withOwn(), 't2', { doublingSub: true });
  const h = pushed({ past: [], future: [] }, snapshot(set, null));
  const back = undone(h, fix(set, [one('1:0', 't1')], 't2'), null);
  assert.deepEqual(ownOf(back.project, 't2'), { ...NONE, doublingSub: true });
});

test("a target brought back by undo has its own values of then; the others keep their new ones", () => {
  const before = withOwn({ t2: { divisi: 4, doublingMain: false } });
  const h = pushed({ past: [], future: [] }, snapshot(before, null));
  const removed = removeTarget(before, 't2').project;
  const now = setTargetSetting(removed, 't1', { doublingSub: true });
  const back = undone(h, now, null);
  assert.deepEqual(back.project.targets.map((target) => target.id), ['t1', 't2', 't3']);
  assert.deepEqual(ownOf(back.project, 't2'), { divisi: 4, doublingMain: false, doublingSub: null });
  assert.deepEqual(ownOf(back.project, 't1'), { ...NONE, doublingSub: true });
  // and redo takes it away again, t1 as it is
  const again = redone(back.history, back.project, null);
  assert.deepEqual(again.project.targets.map((target) => target.id), ['t1', 't3']);
  assert.deepEqual(ownOf(again.project, 't1'), { ...NONE, doublingSub: true });
});

test('a target that is other on one side of an undo has no settings of its own after it', () => {
  // (no other target besides: t1 may become other)
  const strings = (own) => ({ ...withOwn(own), targets: withOwn(own).targets.filter((target) => target.instrument !== 'other') });
  // other in the step, a string with values of its own now: back as other, with none
  const wasOther = setTargetInstrument(strings(), 't1', 'other');
  const h = pushed({ past: [], future: [] }, snapshot(wasOther, null));
  const nowString = setTargetSetting(setTargetInstrument(fix(wasOther, [one('1:0', 't1')], 't2'), 't1', 'vn1'), 't1', { divisi: 2 });
  const back = undone(h, nowString, null);
  assert.equal(back.project.targets[0].instrument, 'other');
  assert.deepEqual(ownOf(back.project, 't1'), NONE);
  // a string with values in the step, other now: back as the string, with what it has now (none)
  const wasString = strings({ t1: { divisi: 3, doublingMain: true } });
  const h2 = pushed({ past: [], future: [] }, snapshot(wasString, null));
  const nowOther = setTargetInstrument(fix(wasString, [one('1:0', 't1')], 't2'), 't1', 'other');
  const back2 = undone(h2, nowOther, null);
  assert.equal(back2.project.targets[0].instrument, 'vn1');
  assert.deepEqual(ownOf(back2.project, 't1'), NONE);
  // redo: other again, with none
  const again = redone(back2.history, setTargetSetting(back2.project, 't1', { divisi: 5 }), null);
  assert.equal(again.project.targets[0].instrument, 'other');
  assert.deepEqual(ownOf(again.project, 't1'), NONE);
});

test('the counts of a render are those of the answer', () => {
  const targets = [{ id: 't1', instrument: 'vn1', auto: true }, { id: 't2', instrument: 'vc', auto: true }, { id: 't3', instrument: 'other', auto: true }];
  // a note on two tracks (doubled) is one note; a note on none was deleted by hand and stays deleted
  const answer = { targets, placement: { '1:0': ['t1'], '1:1': ['t1', 't2'], '1:2': [], '1:3': ['t3'], '1:4': [] }, overflow: null };
  assert.deepEqual(renderCounts(answer), { notes: 3, tracks: 3, deleted: 2 });
  // every target is counted, a note on it or not; nothing placed is nothing counted
  assert.deepEqual(renderCounts({ targets, placement: { '1:0': [] } }), { notes: 0, tracks: 3, deleted: 1 });
  assert.deepEqual(renderCounts({ targets: [], placement: {} }), { notes: 0, tracks: 0, deleted: 0 });
});

test('whether there is a step to take back, or one to do again, is told without taking it', () => {
  const empty = { past: [], future: [] };
  assert.deepEqual([canUndo(empty), canRedo(empty)], [false, false]);
  const one = pushed(empty, snapshot(hand.project, null));
  assert.deepEqual([canUndo(one), canRedo(one)], [true, false]);
  const back = undone(one, hand.project, null).history;
  assert.deepEqual([canUndo(back), canRedo(back)], [false, true]);
  const both = pushed(redone(back, hand.project, null).history, snapshot(hand.project, null));
  const middle = undone(both, hand.project, null).history;
  assert.deepEqual([canUndo(middle), canRedo(middle)], [true, true]);
});

test('a new step forgets what was taken back, and the oldest step goes after 200', () => {
  const taken = pushed({ past: [], future: [] }, snapshot(hand.project, 'a'));
  const forgot = pushed({ past: taken.past, future: [snapshot(hand.project, 'b')] }, snapshot(hand.project, 'c'));
  assert.deepEqual(forgot.future, []);
  let history = { past: [], future: [] };
  for (let n = 0; n < 205; n += 1) history = pushed(history, snapshot(hand.project, n));
  assert.equal(HISTORY_MOST, 200);
  assert.equal(history.past.length, 200);
  assert.equal(history.past[0].rendered, 5);
});

test('a snapshot of every field takes the whole state back', () => {
  const h = pushed({ past: [], future: [] }, snapshot(hand.project, null, Object.keys(hand.project)));
  assert.deepEqual(HAND_FIELDS, ['targets', 'manual', 'placement']);
  const back = undone(h, { ...hand.project, divisi: 4 }, null);
  assert.equal(back.project.divisi, 1);
});

test("a snapshot of every field is a whole state: the targets' own settings come back as it has them, and go again with redo", () => {
  const before = freeze(setTargetSetting(setTargetSetting(withOwn(), 't1', { divisi: 2 }), 't2', { doublingSub: true }));
  const h = pushed({ past: [], future: [] }, snapshot(before, { key: 'k1' }, Object.keys(before)));
  // the same targets with other own settings of their own, and the piece's divisi changed
  const now = freeze({ ...setTargetSetting(setTargetSetting(before, 't1', { divisi: 4 }), 't2', { doublingSub: null }), divisi: 3 });
  const back = undone(h, now, null);
  assert.deepEqual(back.project, before);
  assert.deepEqual(back.rendered, { key: 'k1' });
  const again = redone(back.history, back.project, back.rendered);
  assert.deepEqual(again.project, now);
  // the state as a file first opens (no target) laid back over the work, and taken back
  const fresh = freeze({ ...before, targets: [], manual: {}, placement: {} });
  const h2 = pushed({ past: [], future: [] }, snapshot(before, null, Object.keys(before)));
  assert.deepEqual(undone(h2, fresh, null).project, before);
});

// A long piece as the page has it after a render: 8,525 notes of twelve source tracks placed on six
// targets (every fiftieth on two), nothing handled by hand.
function longPiece() {
  const targets = ['vn1', 'vn2', 'va', 'vc', 'cb', 'other'].map((instrument, place) => ({ id: `t${place + 1}`, instrument, auto: true, ...NONE }));
  const placement = {};
  for (let n = 0; n < 8525; n += 1) {
    placement[`${1 + (n % 12)}:${Math.floor(n / 12)}`] = n % 50 === 0 ? [targets[n % 5].id, targets[(n + 1) % 5].id] : [targets[n % 6].id];
  }
  const sources = Object.fromEntries(Array.from({ length: 12 }, (_, place) => [String(place + 1), source({ instrument: 'other' })]));
  return { sources, targets, divisi: 1, doubling: false, pedal: false, ranges: hand.project.ranges, manual: {}, placement, includeDeleted: false };
}

test('a step of the history holds only what the action changed', () => {
  const first = longPiece();
  const rendered = { key: renderKey(hand.doc, first), overflow: null, engine: 'deal' };
  const ids = Object.keys(first.placement);
  let project = first;
  let history = { past: [], future: [] };
  // 200 notes, each fixed by hand to a track it is not on, a step before each (as the page takes them)
  for (let n = 0; n < 200; n += 1) {
    const id = ids[(n * 37) % ids.length];
    const on = project.placement[id];
    history = pushed(history, snapshot(project, rendered));
    project = fix(project, [one(id, ...on)], project.targets.find((target) => !on.includes(target.id)).id);
  }
  const size = () => JSON.stringify(history).length;
  assert.equal(history.past.length, 200);
  assert.ok(size() < 2_000_000, `200 one-note fixes are held in ${size()} characters`);
  // half of them taken back and a few done again: the steps to do again are held as little
  for (let n = 0; n < 100; n += 1) ({ history, project } = undone(history, project, rendered));
  for (let n = 0; n < 10; n += 1) ({ history, project } = redone(history, project, rendered));
  assert.deepEqual([history.past.length, history.future.length], [110, 90]);
  assert.ok(size() < 2_000_000, `after 100 undone and 10 redone the history is held in ${size()} characters`);
  // and taken back to the first step, the piece is as it was before the first fix
  while (history.past.length > 0) ({ history, project } = undone(history, project, rendered));
  assert.equal(JSON.stringify(project), JSON.stringify(first));
  // 2,000 notes fixed by hand, then 200 of them let go one after the other, each from among the
  // others: a step holds the note let go, not the hand's records whole (the render that follows a
  // release is left out here: it brings a key of its own, which the step holds as it is)
  let handled = fix(first, ids.slice(0, 2000).map((id) => one(id, ...first.placement[id])), 't1');
  let releases = { past: [], future: [] };
  for (let n = 0; n < 200; n += 1) {
    releases = pushed(releases, snapshot(handled, rendered));
    handled = release(handled, [ids[(n * 7) % 2000]]).project;
  }
  assert.ok(JSON.stringify(releases).length < 2_000_000, `200 releases are held in ${JSON.stringify(releases).length} characters`);
  while (releases.past.length > 0) ({ history: releases, project: handled } = undone(releases, handled, rendered));
  assert.equal(Object.keys(handled.manual).join(), ids.slice(0, 2000).join());
});

// The undo history as it was first made, every step a snapshot held whole, with the rule laidOver
// has: the reference the history is held to.
const wholeSteps = {
  snapshot: (project, rendered, fields = HAND_FIELDS) => ({ fields: Object.fromEntries(fields.map((field) => [field, project[field]])), rendered }),
  pushed: (history, shot) => ({ past: [...history.past, shot].slice(-HISTORY_MOST), future: [] }),
  undone(history, project, rendered) {
    if (history.past.length === 0) return null;
    const shot = history.past[history.past.length - 1];
    const now = wholeSteps.snapshot(project, rendered, Object.keys(shot.fields));
    return { history: { past: history.past.slice(0, -1), future: [...history.future, now] }, project: wholeLaidOver(project, shot.fields), rendered: shot.rendered };
  },
  redone(history, project, rendered) {
    if (history.future.length === 0) return null;
    const shot = history.future[history.future.length - 1];
    const now = wholeSteps.snapshot(project, rendered, Object.keys(shot.fields));
    return { history: { past: [...history.past, now].slice(-HISTORY_MOST), future: history.future.slice(0, -1) }, project: wholeLaidOver(project, shot.fields), rendered: shot.rendered };
  },
};
function wholeLaidOver(project, fields) {
  const whole = Object.keys(fields).some((field) => !HAND_FIELDS.includes(field));
  if (whole || !('targets' in fields)) return { ...project, ...fields };
  const present = new Map(project.targets.map((target) => [target.id, target]));
  const targets = fields.targets.map((target) => {
    const now = present.get(target.id);
    if (!now) return target;
    const made = { ...target };
    for (const key of Object.keys(TARGET_SETTINGS)) {
      const value = hasOwnSettings(target) && hasOwnSettings(now) ? targetSetting(now, key) : null;
      if (value !== null || key in made) made[key] = value;
    }
    return made;
  });
  return { ...project, ...fields, targets };
}

// Numbers that look random from a seed (mulberry32): the walk is the same at every run.
function seeded(seed) {
  let state = seed >>> 0;
  return () => {
    state = (state + 0x6d2b79f5) >>> 0;
    let mixed = Math.imul(state ^ (state >>> 15), state | 1);
    mixed ^= mixed + Math.imul(mixed ^ (mixed >>> 7), mixed | 61);
    return ((mixed ^ (mixed >>> 14)) >>> 0) / 4294967296;
  };
}

// The piece of the walk: thirty notes on two source tracks, as a file first opens (no target).
const walkDoc = { tracks: ['1', '2'].map((id) => ({ id, number: Number(id), name: `T${id}`, madeHere: false, pedal: [],
                                                   notes: Array.from({ length: 15 }, (_, index) => [index * 240, 240, 40 + ((index * 7 + Number(id) * 11) % 50), 80]) })) };
const walkIds = walkDoc.tracks.flatMap((track) => track.notes.map((_, index) => `${track.id}:${index}`));
const walkFirst = () => ({ sources: { 1: source(), 2: source({ instrument: 'vc' }) }, targets: [], divisi: 1, doubling: false, pedal: false,
                           ranges: hand.project.ranges, manual: {}, placement: {}, includeDeleted: false });

// What a render answers in the walk: the targets sent (or, for auto-arrange, those given), a note the
// hand pinned where it is pinned, every other on a target the seed picks (now and then on two); the
// notes in their order, or now and then in another (so that the order of keys changes too).
function walkAnswer(project, seed, targets = project.targets) {
  const random = seeded(seed);
  const ids = targets.map((target) => target.id);
  const order = [...walkIds];
  if (random() < 0.5) {
    for (let place = order.length - 1; place > 0; place -= 1) {
      const other = Math.floor(random() * (place + 1));
      [order[place], order[other]] = [order[other], order[place]];
    }
  }
  const placement = {};
  for (const id of order) {
    const pinned = project.manual[id];
    if (pinned) placement[id] = pinned.filter((target) => ids.includes(target));
    else if (ids.length > 1 && random() < 0.15) placement[id] = ids.filter((_, place) => place === 0 || random() < 0.5).slice(-2);
    else if (ids.length > 0) placement[id] = [ids[Math.floor(random() * ids.length)]];
  }
  return { targets: structuredClone(targets), placement };
}

// The moves of the walk and how often each comes: what the page does with a step before it (fix,
// delete, release and restore, the two resets, adding and removing a target, start over), what it
// does with none (Render, auto-arrange, the settings of the piece and of a row), undo and redo.
const MOVES = { fix: 18, delete: 8, release: 8, reset: 4, add: 4, removeTarget: 4, startOver: 2, render: 6, auto: 3, setting: 8, undo: 16, redo: 9 };

function walkMove(random, project, weights) {
  const pick = (list) => list[Math.floor(random() * list.length)];
  let roll = random() * Object.values(weights).reduce((sum, weight) => sum + weight, 0);
  const kind = Object.keys(weights).find((name) => (roll -= weights[name]) < 0);
  const targetIds = project.targets.map((target) => target.id);
  const placed = walkIds.filter((id) => id in project.placement);
  // chosen notes as the roll gives them: of a note on two tracks, now and then one side alone
  const chosen = () => [...new Set(Array.from({ length: 1 + Math.floor(random() * 3) }, () => pick(placed)))].map((id) => {
    const on = project.placement[id];
    return one(id, ...(on.length === 0 ? ['deleted'] : on.length > 1 && random() < 0.5 ? [pick(on)] : on));
  });
  const seed = Math.floor(random() * 2 ** 31);
  const nothing = { kind: 'nothing' };
  switch (kind) {
    case 'fix': return placed.length > 0 && targetIds.length > 0 ? { kind, chosen: chosen(), target: pick(targetIds) } : nothing;
    case 'delete': return placed.length > 0 ? { kind, chosen: chosen() } : nothing;
    case 'release': {
      const handled = Object.keys(project.manual);
      return { kind, seed, ids: Array.from({ length: 1 + Math.floor(random() * 2) }, () => (handled.length > 0 && random() < 0.8 ? pick(handled) : pick(walkIds))) };
    }
    case 'reset': {
      const which = random() < 0.5 ? 'fixed' : 'deleted';
      return manualOf(project, which).length > 0 ? { kind, which, seed } : nothing;
    }
    case 'add': return { kind, instrument: pick(INSTRUMENTS) };
    case 'removeTarget': return targetIds.length > 0 ? { kind, target: pick(targetIds), seed } : nothing;
    case 'auto': {
      const strings = Array.from({ length: 1 + Math.floor(random() * 4) }, () => pick(INSTRUMENTS.slice(0, 5)));
      const instruments = random() < 0.5 ? [...strings, 'other'] : strings;
      return { kind, seed, targets: instruments.map((instrument, place) => ({ id: `t${place + 1}`, instrument, auto: true, ...NONE })) };
    }
    case 'setting': {
      const key = pick(Object.keys(TARGET_SETTINGS));
      return { kind, what: pick(['own', 'own', 'divisi', 'doubling', 'instrument']), target: targetIds.length > 0 ? pick(targetIds) : null, key,
               value: key === 'divisi' ? pick([null, 1, 2, 3]) : pick([null, true, false]), divisi: 1 + Math.floor(random() * 3), instrument: pick(INSTRUMENTS) };
    }
    default: return { kind, seed };
  }
}

// A move done on a page ({ project, rendered, history }) with the history of `model`, as app.js does it.
function walkStep(page, model, move) {
  const step = (fields) => { page.history = model.pushed(page.history, model.snapshot(page.project, page.rendered, fields)); };
  const render = (targets) => {
    const sent = page.project, answer = walkAnswer(sent, move.seed, targets);
    page.project = withRender(sent, answer);
    page.rendered = { key: renderedKey(walkDoc, sent, answer), overflow: null, engine: 'deal' };
  };
  switch (move.kind) {
    case 'fix': case 'delete': {
      const made = move.kind === 'fix' ? fix(page.project, move.chosen, move.target) : remove(page.project, move.chosen);
      if (made !== page.project) {
        step();
        page.project = made;
      }
      break;
    }
    case 'release': {
      const { project, rerender } = release(page.project, move.ids);
      if (rerender) {
        step();
        page.project = project;
        render();
      }
      break;
    }
    case 'reset':
      step();
      page.project = withoutManual(page.project, move.which);
      render();
      break;
    case 'add':
      step();
      page.project = addTarget(page.project, move.instrument);
      break;
    case 'removeTarget': {
      step();
      const { project, rerender } = removeTarget(page.project, move.target);
      page.project = project;
      if (rerender) render();
      break;
    }
    case 'startOver':
      step(Object.keys(page.project));
      page.project = walkFirst();
      page.rendered = null;
      break;
    case 'render': render(); break;
    case 'auto': render(move.targets); break;
    case 'setting':
      if (move.what === 'own' && move.target) page.project = setTargetSetting(page.project, move.target, { [move.key]: move.value });
      else if (move.what === 'instrument' && move.target) page.project = setTargetInstrument(page.project, move.target, move.instrument);
      else if (move.what === 'divisi') page.project = withDivisi(page.project, move.divisi);
      else if (move.what === 'doubling') page.project = { ...page.project, doubling: !page.project.doubling };
      break;
    case 'undo': case 'redo': {
      const went = (move.kind === 'undo' ? model.undone : model.redone)(page.history, page.project, page.rendered);
      if (went) ({ history: page.history, project: page.project, rendered: page.rendered } = went);
      break;
    }
    default: break;
  }
}

// The same moves on two pages, one with the reference's history and one with state.js's; after every
// move both have the same project (to the order of its keys), the same render and as many steps to
// take back and to do again. Gives the steps to take back at the end of each phase ([moves, weights]).
function walk(seed, phases) {
  const random = seeded(seed);
  const reference = { project: walkFirst(), rendered: null, history: { past: [], future: [] } };
  const page = { project: walkFirst(), rendered: null, history: { past: [], future: [] } };
  const ends = [];
  let count = 0;
  for (const [moves, weights] of phases) {
    for (let n = 0; n < moves; n += 1, count += 1) {
      const move = walkMove(random, reference.project, weights);
      walkStep(reference, wholeSteps, move);
      walkStep(page, { snapshot, pushed, undone, redone }, move);
      const where = `seed ${seed}, move ${count} (${move.kind})`;
      assert.equal(JSON.stringify(page.project), JSON.stringify(reference.project), where);
      assert.deepEqual(page.project, reference.project, where);
      assert.deepEqual(page.rendered, reference.rendered, where);
      assert.deepEqual([page.history.past.length, page.history.future.length], [reference.history.past.length, reference.history.future.length], where);
      assert.deepEqual([canUndo(page.history), canRedo(page.history)],
                       [wholeSteps.undone(reference.history, reference.project, reference.rendered) !== null,
                        wholeSteps.redone(reference.history, reference.project, reference.rendered) !== null], where);
    }
    ends.push(reference.history.past.length);
  }
  return ends;
}

test('undo and redo give back exactly what a whole snapshot gave', () => {
  for (const seed of [1, 2, 3, 4]) walk(seed, [[300, MOVES]]);
  // past the most steps that are kept, back to the oldest one kept, forward again, then anything
  const acting = { fix: 12, delete: 4, release: 2, add: 1, render: 1 };
  assert.deepEqual(walk(5, [[300, acting], [210, { undo: 1 }], [120, { redo: 1 }], [200, MOVES]]).slice(0, 3), [HISTORY_MOST, 0, 120]);
});

test('what the hand does to a project leaves the project it was given as it was', () => {
  const before = JSON.parse(JSON.stringify(hand.project));
  const handled = withHand({ '1:0': [] }, { '1:0': [] });
  const copy = JSON.parse(JSON.stringify(handled));
  fix(hand.project, [one('1:2', 't1')], 't3'); remove(hand.project, [one('1:0', 't1')]); release(handled, ['1:0']); withoutManual(handled, 'deleted');
  assert.deepEqual(hand.project, before);
  assert.deepEqual(handled, copy);
});

test('release handles a note given twice once', () => {
  const handled = freeze(withHand({ '1:0': ['t2'], '1:1': [] }, { '1:0': ['t2'], '1:1': [] }));
  const twice = release(handled, ['1:0', '1:1', '1:0', '1:1']);
  assert.deepEqual(twice, release(handled, ['1:0', '1:1']));
  assert.deepEqual(twice.project.manual, {});
  assert.deepEqual(twice.project.placement['1:0'], ['t2']);
  assert.ok(!('1:1' in twice.project.placement));
});

test('the page\'s own part as a file first opens: no mix, the sources listened to, both sides of the roll, no render, no engine of its own', () => {
  assert.deepEqual(firstPage(), { mix: {}, listen: { source: true, target: false }, rollView: { source: true, target: true }, rendered: null, engine: null, clefs: {} });
  const one = firstPage();
  one.listen.source = false;
  assert.equal(firstPage().listen.source, true); // (a new object every time)
});

test('the work kept for a file is taken up again only when it differs from the file as it first opens', () => {
  const first = freeze(project({ targets: [] }));
  const plain = freeze(resumedPage({}, first));
  // what a start over, or an unfit state replaced, leaves kept: the file as it first opens
  assert.equal(differsFromFirst(small, first, first, plain), false);
  assert.equal(differsFromFirst(small, structuredClone(first), first, resumedPage(firstPage(), first)), false);
  // the order of the keys makes no difference
  const reordered = Object.fromEntries(Object.entries(first).reverse());
  assert.equal(differsFromFirst(small, reordered, first, plain), false);
  // a row's mix that is all the defaults is as a file first opens; one that is not is work
  assert.equal(differsFromFirst(small, first, first, { ...plain, mix: { 's:1:0': { mute: false, volume: 1 } } }), false);
  assert.equal(differsFromFirst(small, first, first, { ...plain, mix: { 's:1:0': { mute: true } } }), true);
  // what is listened to, the roll's view, a render
  assert.equal(differsFromFirst(small, first, first, { ...plain, listen: { source: false, target: true } }), true);
  assert.equal(differsFromFirst(small, first, first, { ...plain, listen: { source: true, target: false } }), false);
  assert.equal(differsFromFirst(small, first, first, { ...plain, rollView: { source: false, target: true } }), true);
  assert.equal(differsFromFirst(small, first, first, { ...plain, rendered: { key: 'k', overflow: null, engine: 'deal' } }), true);
  // the state: a target, a note handled, a setting
  for (const kept of [project(), project({ targets: [], divisi: 2 }), project({ targets: [], manual: { '1:0:0': [] } })]) {
    assert.equal(differsFromFirst(small, kept, first, plain), true, JSON.stringify(kept));
  }
  // of a result file, the result tracks of an earlier save are left out on both sides (sessionOf)
  const firstSaved = freeze(project({ targets: [], sources: { 1: source(), 5: source({ removed: true }) } }));
  const keptSaved = { ...firstSaved, sources: { 1: source() } };
  assert.equal(differsFromFirst(savedPiece, keptSaved, firstSaved, plain), false);
});

test('a clef set for a target alone makes the work taken up again', () => {
  const first = freeze(project({ targets: [] }));
  const withViola = freeze(project());
  const plain = freeze(resumedPage({}, withViola));
  assert.equal(differsFromFirst(small, withViola, withViola, plain), false);
  assert.equal(differsFromFirst(small, withViola, withViola, { ...plain, clefs: { t2: 'auto' } }), true);
  assert.equal(differsFromFirst(small, first, first, { ...plain, clefs: {} }), false);
});

test('a kept engine alone makes the work taken up again when it is not the engine the file would open with when nothing is kept', () => {
  const first = freeze(project({ targets: [] }));
  const plain = freeze(resumedPage({}, first));
  // the server's engine is the rules: a file kept with the model is work, one kept with the rules is not
  assert.equal(differsFromFirst(small, first, first, { ...plain, engine: 'model' }, 'rules'), true);
  assert.equal(differsFromFirst(small, first, first, { ...plain, engine: 'rules' }, 'rules'), false);
  // a server started for the model
  assert.equal(differsFromFirst(small, first, first, { ...plain, engine: 'model' }, 'model'), false);
  assert.equal(differsFromFirst(small, first, first, { ...plain, engine: 'rules' }, 'model'), true);
  // nothing kept (work kept by an earlier version): as the file first opens
  assert.equal(differsFromFirst(small, first, first, plain, 'rules'), false);
  assert.equal(differsFromFirst(small, first, first, resumedPage(firstPage(), first), 'model'), false);
});

// ---- the engine chosen on the page, and each engine's last result ---------------------------------

// The server's status as the page reads it: its engine and the engines the page offers, each with why it cannot be
// used (null: it can).
const status = (model = null, engine = 'rules', more = []) => ({ engine, engines: [{ name: 'rules', problem: null }, { name: 'model', problem: model }, ...more] });
const usable = freeze(status());
const missing = freeze(status('missing'));
const dealing = freeze(status(null, 'deal', [{ name: 'deal', problem: null }]));

test('an engine can be chosen when the server offers it and can use it', () => {
  assert.equal(engineUsable(usable, 'rules'), true);
  assert.equal(engineUsable(usable, 'model'), true);
  for (const problem of MODEL_PROBLEMS) assert.equal(engineUsable(status(problem), 'model'), false, problem);
  assert.equal(engineUsable(missing, 'rules'), true);
  // deal only where the server offers it (one started with --engine deal)
  assert.equal(engineUsable(usable, 'deal'), false);
  assert.equal(engineUsable(dealing, 'deal'), true);
  // no status yet, an older one without the list, a name of no engine
  assert.equal(engineUsable(null, 'rules'), false);
  assert.equal(engineUsable({ engine: 'rules' }, 'rules'), false);
  for (const name of ['net', null, undefined, '']) assert.equal(engineUsable(usable, name), false, String(name));
});

test("the engine a file opens with: the one kept for it, when the server offers it and can use it; else the server's", () => {
  // kept, offered and usable
  assert.equal(openingEngine('model', usable), 'model');
  assert.equal(openingEngine('rules', usable), 'rules');
  assert.equal(openingEngine('rules', { ...usable, engine: 'model' }), 'rules');
  assert.equal(openingEngine('deal', dealing), 'deal');
  assert.equal(openingEngine('model', dealing), 'model');
  // kept, but the model cannot be used now: the server's
  assert.equal(openingEngine('model', missing), 'rules');
  for (const problem of MODEL_PROBLEMS) assert.equal(openingEngine('model', status(problem)), 'rules', problem);
  // kept, but not offered: deal on a server that was not started with it, a name of no engine
  assert.equal(openingEngine('deal', usable), 'rules');
  assert.equal(openingEngine('deal', { ...usable, engine: 'model' }), 'model');
  assert.equal(openingEngine('net', usable), 'rules');
  // nothing kept (work kept by an earlier version, or none at all)
  assert.equal(openingEngine(null, usable), 'rules');
  assert.equal(openingEngine(null, { ...usable, engine: 'model' }), 'model');
  assert.equal(openingEngine(null, dealing), 'deal');
  // no status yet: the one kept (judged again by this rule when the status comes), else none
  assert.equal(openingEngine('model', null), 'model');
  assert.equal(openingEngine(null, null), null);
  // the status said again over the engine a file opened with before it came
  assert.equal(openingEngine(openingEngine('model', null), missing), 'rules');
  assert.equal(openingEngine(openingEngine(null, null), usable), 'rules');
});

test('why a file does not open with the engine kept for it: the model, which the server cannot use now', () => {
  assert.equal(openingProblem('model', missing), 'missing');
  for (const problem of MODEL_PROBLEMS) assert.equal(openingProblem('model', status(problem)), problem);
  // it opens with the one kept, or nothing of the model was kept, or nothing is known yet
  assert.equal(openingProblem('model', usable), null);
  assert.equal(openingProblem('rules', missing), null);
  assert.equal(openingProblem(null, missing), null);
  assert.equal(openingProblem('deal', missing), null);
  assert.equal(openingProblem('model', null), null);
});

// A render's answer as the server gives it: the targets (with an other the engine made), the placement, the overflow
// and the engine that ran.
const answered = (sent, engine, placement, other = false) => freeze({
  targets: [...sent.targets, ...(other ? [plain('t9', 'other', true)] : [])], placement,
  overflow: { short: other ? 1 : 0, missing: other ? 1 : 0, outOfRange: 0, pinned: 0, divisiHint: null }, engine, modelProblem: null, aside: {},
});
const sentState = freeze(project({ targets: [plain('t1', 'vn1', true), plain('t2', 'va', true)] }));
const byRules = { '1:0:0': ['t1'], '1:0:1': ['t1'], '1:0:2': ['t9'], '1:1:0': ['t2'] };
const byModel = { '1:0:0': ['t1'], '1:0:1': ['t2'], '1:0:2': ['t1'], '1:1:0': ['t2'] };

test('the piece as it stands: what a render reads, but for an other track the engine made', () => {
  const base = freeze(project());
  const withOther = { ...base, targets: [...base.targets, plain('t3', 'other', true)] };
  assert.equal(pieceKey(small, withOther), pieceKey(small, base));
  assert.notEqual(renderKey(small, withOther), renderKey(small, base)); // (the render key tells them apart)
  // an other made by hand is a target as any other
  assert.notEqual(pieceKey(small, { ...base, targets: [...base.targets, plain('t3', 'other', false)] }), pieceKey(small, base));
  // whatever changes a render changes it
  for (const [what, change] of Object.entries(changes)) assert.notEqual(pieceKey(small, change(base)), pieceKey(small, base), what);
  // what changes no render does not: the placement, the labels
  assert.equal(pieceKey(small, { ...base, placement: { '1:0:0': ['t1'] } }), pieceKey(small, base));
  assert.equal(pieceKey(small, { ...base, targets: base.targets.map((target) => ({ ...target, auto: true })) }), pieceKey(small, base));
  // a result file: its result tracks, removed, are not in it (renderKey), so it is the piece's
  const saved = doc([...small.tracks, { ...track('1:2', [[0, 480, 72, 80]]), madeHere: true }]);
  const withResultTrack = { ...base, sources: { ...base.sources, '1:2': source({ removed: true, instrument: 'cb' }) } };
  assert.equal(pieceKey(saved, withResultTrack), pieceKey(small, base));
  assert.notEqual(pieceKey(saved, { ...withResultTrack, sources: { ...withResultTrack.sources, '1:2': source() } }), pieceKey(small, base));
});

test("each engine's last result is remembered under the engine that ran, for the state as it was sent with the answer laid over", () => {
  const answer = answered(sentState, 'rules', byRules, true);
  const results = rememberResult({}, small, sentState, answer, false);
  assert.deepEqual(Object.keys(results), ['rules']);
  assert.deepEqual(results.rules, {
    piece: pieceKey(small, withRender(sentState, answer)), key: renderedKey(small, sentState, answer),
    targets: answer.targets, placement: answer.placement, overflow: answer.overflow, engine: 'rules', bare: false,
  });
  // another engine's beside it, each by note id (so that the two can be compared)
  const both = rememberResult(results, small, sentState, answered(sentState, 'model', byModel), false);
  assert.deepEqual(Object.keys(both).sort(), ['model', 'rules']);
  assert.deepEqual(both.model.placement, byModel);
  assert.equal(both.rules, results.rules);
  assert.deepEqual(Object.keys(results), ['rules']); // (the results given are left as they were)
  // the same engine's last result takes the place of its earlier one
  const again = rememberResult(both, small, { ...sentState, divisi: 2 }, answered(sentState, 'rules', byModel), false);
  assert.deepEqual(again.rules.placement, byModel);
  assert.notEqual(again.rules.piece, both.rules.piece);
  // asked for the model and answered by the rules (it failed, or could not be used after all): the rules' result
  const fellBack = rememberResult({}, small, sentState, { ...answered(sentState, 'rules', byRules, true), modelProblem: 'runtime' }, false);
  assert.deepEqual(Object.keys(fellBack), ['rules']);
  // a render with no targets says how to make them when its result is shown again
  assert.equal(rememberResult({}, small, sentState, answer, true).rules.bare, true);
  // an answer that names no engine is remembered as no engine's
  assert.deepEqual(rememberResult(results, small, sentState, { ...answer, engine: undefined }, false), results);
});

test('a remembered result fits the piece as it stands: the same sources in use, targets, settings, ranges and records of the hand as when it was made', () => {
  const answer = answered(sentState, 'rules', byRules, true);
  const result = rememberResult({}, small, sentState, answer, false).rules;
  const now = freeze(withRender(sentState, answer));
  // unchanged
  assert.equal(resultFor(small, now, { rules: result }, 'rules'), result);
  // none remembered for that engine, or none at all
  assert.equal(resultFor(small, now, { rules: result }, 'model'), null);
  assert.equal(resultFor(small, now, {}, 'rules'), null);
  // a setting changed, a target or a source: it no longer fits
  for (const [what, change] of Object.entries(changes)) assert.equal(resultFor(small, change(now), { rules: result }, 'rules'), null, what);
  // a record of the hand changed
  assert.equal(resultFor(small, { ...now, manual: { '1:0:1': ['t2'] }, placement: { ...now.placement, '1:0:1': ['t2'] } }, { rules: result }, 'rules'), null);
  assert.equal(resultFor(small, { ...now, manual: { '1:0:1': [] } }, { rules: result }, 'rules'), null);
  // the placement alone (another engine's laid over the same piece) and the other track that engine made or took
  // away: the same piece
  const byOther = freeze({ ...sentState, placement: byModel });
  assert.equal(resultFor(small, byOther, { rules: result }, 'rules'), result);
  const modelResult = rememberResult({}, small, now, answered(sentState, 'model', byModel), false).model;
  assert.equal(resultFor(small, now, { model: modelResult }, 'model'), modelResult);
  // a label changed since (a target's instrument set by hand to the one it had, a source's instrument no longer
  // from its name): it still fits (withResult keeps the label)
  const relabelled = { ...now, targets: now.targets.map((target) => (target.id === 't2' ? { ...target, auto: false } : target)),
                       sources: { ...now.sources, '1:1': { ...now.sources['1:1'], named: false } } };
  assert.equal(resultFor(small, relabelled, { rules: result }, 'rules'), result);
  // a setting changed while the request ran: the result is of the state that was sent, not of the state now
  const changedMeanwhile = withRender({ ...sentState, divisi: 3 }, answer);
  assert.equal(resultFor(small, changedMeanwhile, { rules: result }, 'rules'), null);
  assert.equal(resultFor(small, { ...changedMeanwhile, divisi: 1 }, { rules: result }, 'rules'), result);
});

test("a remembered result laid over the state: its placement and the targets it left, the labels and the rest as they are now; Render off", () => {
  const rules = rememberResult({}, small, sentState, answered(sentState, 'rules', byRules, true), false).rules;
  const model = rememberResult({}, small, sentState, answered(sentState, 'model', byModel), false).model;
  // the model's result shown, its t2 relabelled since by hand (auto: false), divisi and includeDeleted as they are
  const now = freeze({ ...sentState, placement: byModel, includeDeleted: true,
                       targets: sentState.targets.map((target) => (target.id === 't2' ? { ...target, auto: false } : target)) });
  const { project: laid, rendered } = withResult(small, now, rules);
  assert.deepEqual(laid.placement, byRules);
  // the other track the rules made comes with it; the label set since stays
  assert.deepEqual(laid.targets.map((target) => [target.id, target.instrument, target.auto]), [['t1', 'vn1', true], ['t2', 'va', false], ['t9', 'other', true]]);
  assert.equal(laid.targets[1], now.targets[1]);
  assert.equal(laid.includeDeleted, true);
  assert.equal(laid.sources, now.sources);
  assert.equal(laid.manual, now.manual);
  assert.deepEqual(rendered, { key: renderKey(small, laid), overflow: rules.overflow, engine: 'rules' });
  // Render is off with the rules chosen, on with another
  assert.equal(renderDue(small, laid, rendered, 'rules'), false);
  assert.equal(renderDue(small, laid, rendered, 'model'), true);
  // and back: the other track the rules made is taken away again
  const back = withResult(small, laid, model);
  assert.deepEqual(back.project.targets.map((target) => target.id), ['t1', 't2']);
  assert.deepEqual(back.project.placement, byModel);
  assert.equal(back.project.targets[1].auto, false);
  assert.equal(renderDue(small, back.project, back.rendered, 'model'), false);
  assert.deepEqual(now.placement, byModel); // (the state given is left as it was)
});

test('what is remembered as a file opens: its kept placement, as the result of the engine that made it, when it is still that render', () => {
  const now = freeze(withRender(sentState, answered(sentState, 'model', byModel)));
  const rendered = freeze({ key: renderKey(small, now), overflow: { short: 0 }, engine: 'model' });
  assert.deepEqual(resultsAtOpen(small, now, rendered), {
    model: { piece: pieceKey(small, now), key: rendered.key, targets: now.targets, placement: now.placement, overflow: rendered.overflow, engine: 'model', bare: false },
  });
  // shown again on a switch, it gives the state as it is, Render off
  const shown = withResult(small, now, resultFor(small, now, resultsAtOpen(small, now, rendered), 'model'));
  assert.deepEqual(shown.project, now);
  assert.equal(renderDue(small, shown.project, shown.rendered, 'model'), false);
  // the state is no longer that render's (a setting changed since): nothing
  assert.deepEqual(resultsAtOpen(small, { ...now, divisi: 2 }, rendered), {});
  // no render, or one that names no engine (kept by an earlier version of the program): nothing
  assert.deepEqual(resultsAtOpen(small, now, null), {});
  assert.deepEqual(resultsAtOpen(small, now, { ...rendered, engine: null }), {});
  // a render that had no target but the other it made
  const bare = withRender({ ...sentState, targets: [] }, { targets: [plain('t1', 'other', true)], placement: { '1:0:0': ['t1'] } });
  assert.equal(resultsAtOpen(small, bare, { key: renderKey(small, bare), overflow: null, engine: 'rules' }).rules.bare, true);
});

test('escapeTakes: one Escape does one thing, the first of balloon, box, panel, chosen', () => {
  const none = { balloon: false, box: false, panel: false, chosen: 0, anchor: null, repeat: false, typed: false, open: true };
  assert.equal(escapeTakes({ ...none, balloon: true, panel: true, chosen: 3 }), 'balloon');
  assert.equal(escapeTakes({ ...none, balloon: true, box: true, panel: true, chosen: 3 }), 'balloon');
  assert.equal(escapeTakes({ ...none, box: true, panel: true, chosen: 3 }), 'box');
  assert.equal(escapeTakes({ ...none, panel: true, chosen: 3 }), 'panel');
  assert.equal(escapeTakes({ ...none, chosen: 3 }), 'chosen');
  assert.equal(escapeTakes(none), null);
  // an anchor with nothing chosen is still let go
  assert.equal(escapeTakes({ ...none, anchor: 'n1' }), 'chosen');
});

test('escapeTakes: a key held down or a field typed in takes a balloon, a box and a panel, but lets no note go; with no file none is let go', () => {
  const none = { balloon: false, box: false, panel: false, chosen: 2, anchor: 'n1', repeat: false, typed: false, open: true };
  for (const held of [{ repeat: true }, { typed: true }, { open: false }]) {
    assert.equal(escapeTakes({ ...none, ...held }), null);
    assert.equal(escapeTakes({ ...none, ...held, balloon: true }), 'balloon');
    assert.equal(escapeTakes({ ...none, ...held, box: true }), 'box');
    assert.equal(escapeTakes({ ...none, ...held, panel: true }), 'panel');
  }
});

test('historyKey: Ctrl+Z is undo, Ctrl+Shift+Z and Ctrl+Y are redo; nothing with Alt or Meta, without Ctrl, or for other keys', () => {
  assert.equal(historyKey('KeyZ', { ctrl: true }), 'undo');
  assert.equal(historyKey('KeyZ', { ctrl: true, shift: true }), 'redo');
  assert.equal(historyKey('KeyY', { ctrl: true }), 'redo');
  assert.equal(historyKey('KeyY', { ctrl: true, shift: true }), null);
  assert.equal(historyKey('KeyZ', {}), null);
  assert.equal(historyKey('KeyZ', { ctrl: true, alt: true }), null);
  assert.equal(historyKey('KeyZ', { ctrl: true, meta: true }), null);
  assert.equal(historyKey('KeyX', { ctrl: true }), null);
});

test('menuLine: the line of the menu an action asks for, or null when the menu does not offer it', () => {
  const chosen = [one('1:0', 't1')];
  assert.deepEqual(menuLine(hand.project, chosen, { kind: 'fix', target: 't2' }), { kind: 'fix', target: 't2', number: 2, instrument: 'vc' });
  assert.deepEqual(menuLine(hand.project, chosen, { kind: 'delete' }), { kind: 'delete' });
  assert.equal(menuLine(hand.project, chosen, { kind: 'fix', target: 'nope' }), null);
  assert.equal(menuLine(hand.project, chosen, { kind: 'release' }), null); // (no chosen note was handled)
  assert.equal(menuLine(hand.project, chosen, { kind: 'restore' }), null);
  assert.equal(menuLine(hand.project, [], { kind: 'delete' }), null);
});

test('a row\'s label: S and its track number, T and its place among the targets, T alone for the deleted row', () => {
  const some = project();
  const numbered = doc([{ ...track('1:0', []), number: 3 }, { ...track('1:1', []), number: 7 }]);
  assert.equal(rowLabel('s:1:0', numbered, some), 'S3');
  assert.equal(rowLabel('s:1:1', numbered, some), 'S7');
  assert.equal(rowLabel('t:t1', small, some), 'T1');
  assert.equal(rowLabel('t:t2', small, some), 'T2');
  assert.equal(rowLabel('deleted', small, some), 'T');
  assert.equal(rowLabel('t:t2', small, { ...some, targets: [some.targets[1]] }), 'T1');
});

test('a line of the menu is the hand\'s action: a fix names its track, the rest only their kind', () => {
  assert.deepEqual(actionOf({ kind: 'fix', target: 't2', number: 2, instrument: 'va' }), { kind: 'fix', target: 't2' });
  for (const kind of ['delete', 'release', 'restore']) assert.deepEqual(actionOf({ kind }), { kind });
});

test('the engine shown: the file\'s, else the server\'s, else none', () => {
  assert.equal(engineShown('model', { engine: 'rules' }), 'model');
  assert.equal(engineShown(null, { engine: 'rules' }), 'rules');
  assert.equal(engineShown(undefined, { engine: 'model' }), 'model');
  assert.equal(engineShown(null, null), '');
  assert.equal(engineShown('', { engine: 'rules' }), '');
  assert.equal(engineShown(null, {}), '');
});

test('the engine may be changed with a file open, no request running, another engine the server can use', () => {
  const status = { engine: 'rules', engines: [{ name: 'rules', problem: null }, { name: 'model', problem: 'missing' }, { name: 'deal', problem: null }] };
  assert.equal(engineChangeable({}, null, 'rules', 'deal', status), true);
  assert.equal(engineChangeable({}, false, null, 'deal', status), true);
  assert.equal(engineChangeable(null, null, 'rules', 'deal', status), false);
  assert.equal(engineChangeable({}, 'render', 'rules', 'deal', status), false);
  assert.equal(engineChangeable({}, null, 'deal', 'deal', status), false);
  assert.equal(engineChangeable({}, null, 'rules', 'model', status), false);
  assert.equal(engineChangeable({}, null, 'rules', 'deal', null), false);
});

// A project whose targets are t1 (vn1), t2 (va) and t3 (vc), for what undo gives back of the mixer.
const threeTargets = () => project({ targets: [...project().targets, { id: 't3', instrument: 'vc', auto: false }] });
const MIXED = { mute: true, solo: false, volume: 0.5, view: false };

test('undo of a target removed gives its mixer back, redo takes it away again and undo gives it back once more', () => {
  const before = threeTargets();
  const mix = { 't:t2': MIXED, 't:t1': { volume: 0.8 } };
  const h = pushed({ past: [], future: [] }, snapshot(before, null, HAND_FIELDS, mix));
  const gone = removeTarget(before, 't2').project;
  const back = undone(h, gone, null, keptMix(mix, gone));
  assert.deepEqual(back.mix, { 't:t2': MIXED });
  assert.deepEqual(back.project.targets.map((one) => one.id), ['t1', 't2', 't3']);
  const again = redone(back.history, back.project, back.rendered, { ...keptMix(mix, gone), ...back.mix });
  assert.deepEqual(again.mix, {});
  assert.deepEqual(again.project.targets.map((one) => one.id), ['t1', 't3']);
  const once = undone(again.history, again.project, again.rendered, keptMix(mix, again.project));
  assert.deepEqual(once.mix, { 't:t2': MIXED });
});

test('a target whose mixer is the first one adds nothing to a step; a step that holds no targets holds no mixer', () => {
  const before = threeTargets();
  const plain = snapshot(before, null, HAND_FIELDS, { 't:t2': { ...MIX_DEFAULT }, 't:t3': {}, 's:1:0': { mute: true } });
  assert.equal('mix' in plain, false);
  assert.deepEqual(snapshot(before, null, HAND_FIELDS, { 't:t2': { mute: true } }).mix, { 't:t2': { mute: true, solo: false, volume: 1, view: true } });
  assert.equal('mix' in snapshot(before, null, ['manual'], { 't:t2': MIXED }), false);
  const h = pushed({ past: [], future: [] }, plain);
  const back = undone(h, removeTarget(before, 't2').project, null, {});
  assert.deepEqual(back.mix, {});
});

test('a step that holds the targets holds the mixers of its targets even when it removes none, and keeps them when reduced', () => {
  const before = threeTargets();
  const mix = { 't:t2': MIXED };
  const first = snapshot(before, null, HAND_FIELDS, mix);
  assert.deepEqual(first.mix, { 't:t2': MIXED });
  assert.equal('mix' in snapshot(before, null, ['manual', 'placement'], mix), false);
  const h = pushed(pushed({ past: [], future: [] }, first), snapshot(fix(before, [one('1:0', 't1')], 't3'), null, HAND_FIELDS, mix));
  assert.deepEqual(h.past[0].mix, { 't:t2': MIXED }); // (reduced against the step above: its mix stays)
  assert.equal('kept' in h.past[0], true);
});

test('a mixer survives the reduction of a step against its neighbour', () => {
  const before = threeTargets();
  const mix = { 't:t3': MIXED };
  let h = pushed({ past: [], future: [] }, snapshot(before, null, HAND_FIELDS, mix));
  h = pushed(h, snapshot(removeTarget(before, 't3').project, null, HAND_FIELDS, {}));
  assert.equal(h.past.length, 2);
  const newest = undone(h, removeTarget(before, 't3').project, null, {});
  const oldest = undone(newest.history, newest.project, newest.rendered, {});
  assert.deepEqual(oldest.mix, { 't:t3': MIXED });
});

// ---- the staves of the score under the roll -------------------------------------------------------------

// Two sources (the second's last note is no music), three targets (the third without notes), a note on two
// targets and a deleted note.
const staffed = {
  doc: doc([track('1:0', [[0, 480, 76, 80], [0, 480, 60, 80], [480, 480, 74, 80], [960, 480, 30, 80]]),
            track('1:1', [[0, 960, 50, 80], [960, 960, 52, 80], [1440, 240, 53, 80]])]),
  project: project({
    sources: { '1:0': source(), '1:1': source({ instrument: 'vc' }) },
    targets: [{ id: 't1', instrument: 'vn1', auto: false }, { id: 't2', instrument: 'va', auto: false }, { id: 't3', instrument: 'cb', auto: false }],
    placement: { '1:0:0': ['t1'], '1:0:1': ['t2'], '1:0:2': ['t1', 't2'], '1:0:3': [], '1:1:0': ['t2'], '1:1:1': ['t1'] },
  }),
  aside: { '1:1': [2] },
};
const useOff = (id) => ({ ...staffed.project, sources: { ...staffed.project.sources, [id]: source({ use: false }) } });
// The ways a track is shown or not: a source out of use, a row's view off, a side of the roll off.
const SHOWN = {
  'everything': [staffed.project, {}, all, { sources: ['1:0', '1:1'], targets: ['t1', 't2', 't3'], deleted: true }],
  'one of two sources out of use': [useOff('1:1'), {}, all, { sources: ['1:0'], targets: ['t1', 't2', 't3'], deleted: true }],
  'one of three targets not viewed': [staffed.project, { 't:t2': { view: false } }, all, { sources: ['1:0', '1:1'], targets: ['t1', 't3'], deleted: true }],
  'a source not viewed': [staffed.project, { 's:1:0': { view: false } }, all, { sources: ['1:1'], targets: ['t1', 't2', 't3'], deleted: true }],
  'the deleted row not viewed': [staffed.project, { deleted: { view: false } }, all, { sources: ['1:0', '1:1'], targets: ['t1', 't2', 't3'], deleted: false }],
  'the roll not showing the targets': [staffed.project, {}, { source: true, target: false }, { sources: ['1:0', '1:1'], targets: [], deleted: false }],
  'the roll not showing the sources': [staffed.project, {}, { source: false, target: true }, { sources: [], targets: ['t1', 't2', 't3'], deleted: true }],
  'no note deleted': [{ ...staffed.project, placement: { ...staffed.project.placement, '1:0:3': ['t1'] } }, {}, all, { sources: ['1:0', '1:1'], targets: ['t1', 't2', 't3'], deleted: false }],
  'the source of the deleted note out of use': [useOff('1:0'), {}, all, { sources: ['1:1'], targets: ['t1', 't2', 't3'], deleted: false }],
};

test('the tracks the roll shows: the notes of the roll lie on them, and a target shown without notes is among them', () => {
  for (const [what, [state, mix, view, want]] of Object.entries(SHOWN)) {
    const shown = shownTracks(staffed.doc, state, staffed.aside, mix, view);
    assert.deepEqual(shown, want, what);
    const notes = rollNotes(staffed.doc, state, staffed.aside, mix, view);
    for (const note of notes.sources) assert.ok(shown.sources.includes(note.track), `${what}: ${note.track}`);
    for (const note of notes.results) {
      for (const id of note.targets) assert.ok(id === 'deleted' ? shown.deleted : shown.targets.includes(id), `${what}: ${note.id} on ${id}`);
    }
    // (t3 has no note: shown all the same while it is viewed and the roll shows the targets)
    assert.ok(!notes.results.some((note) => note.targets.includes('t3')), what);
    assert.equal(shown.targets.includes('t3'), view.target && !mix['t:t3'], what);
  }
});

test("the staves of the score: the sources' notes that are music on a grand staff, a staff for each target in the rows' order, the deleted notes' last", () => {
  const list = staffList(staffed.doc, staffed.project, staffed.aside, {}, all, {});
  assert.deepEqual(list.map((staff) => [staff.key, staff.name, staff.staves, staff.clef]),
                   [['source', null, 2, null], ['t:t1', 'T1 Violin 1', 1, 'G'], ['t:t2', 'T2 Viola', 1, 'C3'], ['t:t3', 'T3 Contrabass', 1, 'F8'], ['deleted', null, 1, null]]);
  const ids = (key, of = list) => of.find((staff) => staff.key === key).notes.map((note) => note.id);
  assert.deepEqual(ids('source'), ['1:0:0', '1:0:1', '1:0:2', '1:0:3', '1:1:0', '1:1:1']); // (1:1:2 is no music)
  assert.deepEqual(list[0].notes[0], { id: '1:0:0', tick: 0, dur: 480, pitch: 76 });
  assert.deepEqual(ids('t:t1'), ['1:0:0', '1:0:2', '1:1:1']); // a note on two targets is on both staves
  assert.deepEqual(ids('t:t2'), ['1:0:1', '1:0:2', '1:1:0']);
  assert.deepEqual(ids('t:t3'), []);
  assert.deepEqual(ids('deleted'), ['1:0:3']); // a deleted note on its staff alone
  // a source out of use: none of its notes, on any staff
  const out = staffList(staffed.doc, useOff('1:1'), staffed.aside, {}, all, {});
  assert.deepEqual(ids('source', out), ['1:0:0', '1:0:1', '1:0:2', '1:0:3']);
  assert.deepEqual(ids('t:t1', out), ['1:0:0', '1:0:2']);
  // the targets in another order: the staves in that order
  const turned = { ...staffed.project, targets: [...staffed.project.targets].reverse() };
  assert.deepEqual(staffList(staffed.doc, turned, staffed.aside, {}, all, {}).map((staff) => [staff.key, staff.name]),
                   [['source', null], ['t:t3', 'T1 Contrabass'], ['t:t2', 'T2 Viola'], ['t:t1', 'T3 Violin 1'], ['deleted', null]]);
  // the staves follow the tracks shown: a target not viewed, no sources, no deleted row
  assert.deepEqual(staffList(staffed.doc, staffed.project, staffed.aside, { 't:t2': { view: false }, deleted: { view: false } }, { source: false, target: true }, {}).map((staff) => staff.key),
                   ['t:t1', 't:t3']);
  assert.deepEqual(staffList(staffed.doc, staffed.project, staffed.aside, {}, { source: false, target: false }, {}), []);
});

test("the staves of the score show every kind of result note: the roll's switches of kinds are the roll's alone", () => {
  // (staffList takes no switches of kinds: with every one off the roll shows no result note, the score all of them)
  const handled = { ...staffed.project, manual: { '1:0:0': ['t1'] } };
  const none = Object.fromEntries(KINDS.map((kind) => [kind, false]));
  assert.deepEqual(rollNotes(staffed.doc, handled, staffed.aside, {}, all, none).results, []);
  const list = staffList(staffed.doc, handled, staffed.aside, {}, all, {});
  assert.deepEqual(list.map((staff) => staff.notes.length), [6, 3, 3, 0, 1]);
});

test('the clef of a target: the violins treble, the viola alto, the cello bass, the contrabass bass an octave up, other by its notes', () => {
  assert.equal(clefOf({ id: 't2', instrument: 'va' }, {}), 'C3');
  assert.equal(clefOf({ id: 't5', instrument: 'cb' }, {}), 'F8');
  assert.equal(clefOf({ id: 't6', instrument: 'other' }, {}), null);
  assert.deepEqual(['vn1', 'vn2', 'vc'].map((instrument) => clefOf({ id: 't1', instrument }, {})), ['G', 'G', 'F']);
});

test("a viola's clef toggle: only the viola has one, 'auto' gives a staff of no clef (treble and bass by its notes), the clef of another instrument is its own whatever is set", () => {
  assert.deepEqual(['vn1', 'vn2', 'va', 'vc', 'cb', 'other'].map(clefToggle), [false, false, true, false, false, false]);
  assert.equal(clefOf({ id: 't3', instrument: 'va' }, { t3: 'auto' }), null);
  assert.equal(clefOf({ id: 't3', instrument: 'va' }, { t4: 'auto' }), 'C3'); // the key of another target
  assert.equal(clefOf({ id: 't3', instrument: 'va' }, {}), 'C3');
  assert.equal(clefOf({ id: 't3', instrument: 'vc' }, { t3: 'auto' }), 'F'); // a stale key puts no cello in treble and bass
  assert.equal(clefOf({ id: 't3', instrument: 'other' }, { t3: 'auto' }), null);
});

test("a press of the clef button: 'auto' sets the key, 'own' erases it, the others stay, and the clefs given are not changed", () => {
  const clefs = freeze({ t3: 'auto' });
  assert.deepEqual(withClef({}, 't3', 'auto'), { t3: 'auto' });
  assert.deepEqual(withClef(clefs, 't3', 'own'), {});
  assert.deepEqual(withClef({ t3: 'auto', t4: 'auto' }, 't3', 'own'), { t4: 'auto' });
  assert.deepEqual(withClef(clefs, 't4', 'auto'), { t3: 'auto', t4: 'auto' });
  assert.deepEqual(clefs, { t3: 'auto' });
  assert.deepEqual([clefMode(clefs, 't3'), clefMode(clefs, 't4'), clefMode({}, 't3')], ['auto', 'own', 'own']); // what the button shows
  assert.deepEqual(clefAfterPress({}, 't3'), { t3: 'auto' }); // a press turns the mode over
  assert.deepEqual(clefAfterPress(clefs, 't3'), {});
  assert.deepEqual(clefAfterPress(clefs, 't4'), { t3: 'auto', t4: 'auto' });
});

test("the clefs kept: a key lives while its target is there and is a viola (a removed target, or one made another instrument, drops it)", () => {
  const clefs = freeze({ t2: 'auto', t1: 'auto', t9: 'auto' });
  const kept = keptClefs(clefs, project());
  assert.deepEqual(kept, { t2: 'auto' });
  assert.deepEqual(keptClefs({ t2: 'auto' }, project({ targets: [{ id: 't2', instrument: 'vc', auto: false }] })), {}); // a cello now: back to a viola it is in its own clef
  assert.deepEqual(keptClefs({ t2: 'auto' }, project({ targets: [] })), {});
  assert.deepEqual(keptClefs({}, project()), {});
});

test('a change of clef puts the staff of the viola apart by its sign, and no other staff', () => {
  const own = staffList(staffed.doc, staffed.project, staffed.aside, {}, all, {});
  const auto = staffList(staffed.doc, staffed.project, staffed.aside, {}, all, { t2: 'auto' });
  const same = [];
  own.forEach((staff, k) => { if (staffSign(staff) === staffSign(auto[k])) same.push(staff.key); });
  assert.deepEqual(own.map((staff) => staff.key).filter((key) => !same.includes(key)), ['t:t2']); // the viola's staff alone is worked out again
  assert.equal(auto.find((staff) => staff.key === 't:t2').clef, null);
});

test("a staff's sign is the same exactly while its notes, their places and its clef are", () => {
  const list = staffList(staffed.doc, staffed.project, staffed.aside, {}, all, {});
  const t1 = list.find((staff) => staff.key === 't:t1');
  assert.equal(staffSign(t1), staffSign(staffList(staffed.doc, staffed.project, staffed.aside, {}, all, {})[1])); // made anew: the same
  assert.equal(staffSign(t1), staffSign({ ...t1, name: 'T9 Something' })); // (its name is not its notes)
  assert.notEqual(staffSign(t1), staffSign({ ...t1, clef: 'F' }));
  assert.notEqual(staffSign(t1), staffSign({ ...t1, notes: t1.notes.slice(1) }));
  assert.notEqual(staffSign(t1), staffSign({ ...t1, notes: t1.notes.map((note, k) => (k === 0 ? { ...note, tick: note.tick + 1 } : note)) }));
  assert.notEqual(staffSign(t1), staffSign({ ...t1, notes: t1.notes.map((note, k) => (k === 0 ? { ...note, dur: note.dur + 1 } : note)) }));
  assert.notEqual(staffSign(t1), staffSign({ ...t1, notes: t1.notes.map((note, k) => (k === 0 ? { ...note, id: '1:0:1' } : note)) }));
  assert.notEqual(staffSign({ ...t1, clef: null }), staffSign({ ...t1, clef: 'G' }));
});

test('a long piece of 60,000 notes (the Coriolan overture seven times over) has its staves listed and written in under ten seconds', () => {
  // As the score pane works them out (score.js): the staves listed, the notes timed and named all at once,
  // each staff written. Measured 845 to 884 ms on the computer this was written on, in its balanced power
  // mode (2026-12-15); its quiet mode is about 2.5 times slower, which the bound leaves room for.
  const once = readMidi(fs.readFileSync(new URL('../samples/beethoven-coriolan.mid', import.meta.url)));
  const length = once.length + once.ppq * 4;
  const tracks = once.tracks.map((one) => ({ ...one, program: 48, channels: [0], madeHere: false, pedal: [],
    notes: Array.from({ length: 7 }, (_, time) => one.notes.map(([tick, dur, pitch, vel]) => [tick + time * length, dur, pitch, vel])).flat() }));
  const long = { ppq: once.ppq, length: 7 * length, seconds: 0, tempo: once.tempo, timeSigs: once.timeSigs, keySigs: once.keySigs, tracks };
  const instruments = ['vn1', 'vn2', 'va', 'vc', 'cb', 'other'];
  const targets = instruments.map((instrument, k) => ({ id: `t${k + 1}`, instrument, auto: false }));
  const placement = {}; // by pitch, a note in a hundred deleted and one in fifty doubled on other
  tracks.forEach((one) => one.notes.forEach(([, , pitch], index) => {
    const id = `${one.id}:${index}`, on = pitch >= 76 ? 't1' : pitch >= 67 ? 't2' : pitch >= 55 ? 't3' : pitch >= 43 ? 't4' : 't5';
    placement[id] = index % 100 === 0 ? [] : index % 50 === 25 ? [on, 't6'] : [on];
  }));
  const state = project({ sources: Object.fromEntries(tracks.map((one) => [one.id, source()])), targets, placement });
  const notes = tracks.reduce((sum, one) => sum + one.notes.length, 0);
  assert.ok(notes > 59000, `${notes} notes`);
  const from = performance.now();
  const list = staffList(long, state, {}, {}, all, {});
  const bars = barsOf(long.timeSigs, long.keySigs, long.ppq, long.length), tempo = tempoMap(long.tempo, long.ppq);
  const timed = new Map();
  for (const staff of list) for (const note of staff.notes) if (!timed.has(note.id)) timed.set(note.id, { ...note, seconds: tempo.seconds(note.tick) });
  const names = spelled([...timed.values()], bars);
  const scores = list.map((staff) => {
    const given = staff.notes.map((note) => timed.get(note.id));
    return staff.staves === 2 ? grandStaffOf(given, bars, names) : staffOf(given, bars, names, staff.clef);
  });
  const took = performance.now() - from;
  assert.deepEqual(list.map((staff) => staff.key), ['source', 't:t1', 't:t2', 't:t3', 't:t4', 't:t5', 't:t6', 'deleted']);
  assert.equal(list[0].notes.length, notes);
  assert.deepEqual(scores.filter((score) => score.error).map((score) => score.cause.message), []);
  assert.ok(took < 10000, `${Math.round(took)} ms`);
});

test("the notes are named once a file: every note of every track, whatever is used, viewed or no music, timed by the file's tempo map", () => {
  // (notes of two tracks, black keys among them, and a change of tempo)
  const named = doc([track('1:0', [[0, 480, 61, 80], [1920, 480, 61, 80], [3840, 240, 53, 80]]),
                     track('1:1', [[0, 480, 70, 80], [480, 480, 63, 80], [1920, 480, 66, 80], [2400, 480, 68, 80]])]);
  named.tempo = [[0, 500000], [1920, 1000000]];
  named.length = 4800;
  const bars = barsOf(named.timeSigs, named.keySigs, named.ppq, named.length);
  const { seconds, names } = namedNotes(named, bars);
  const ids = named.tracks.flatMap((one) => one.notes.map((_, index) => `${one.id}:${index}`));
  assert.deepEqual([...names.keys()].sort(), [...ids].sort());
  assert.deepEqual([...seconds.keys()].sort(), [...ids].sort());
  assert.equal(seconds.get('1:0:1'), 2); // the tempo halves at tick 1920: two seconds there
  assert.equal(seconds.get('1:0:2'), 6);
  // the names spelled gives all the file's notes at once
  const all = named.tracks.flatMap((one) => one.notes.map(([tick, dur, pitch], index) => ({ id: `${one.id}:${index}`, tick, dur, pitch, seconds: seconds.get(`${one.id}:${index}`) })));
  assert.deepEqual(names, spelled(all, bars));
  // made of the file alone: the same for every state of the work (it takes none)
  assert.equal(namedNotes.length, 2);
});

// ---- Where the two engines place a note differently --------------------------------------------------

// A render's answer of one engine on the piece `sent`, with the targets it left (an other track it made: `auto`).
const placedBy = (sent, engine, placement, targets = sent.targets) => ({ ...answered(sent, engine, placement), targets });
const bothRendered = (sent, rulesAnswer, modelAnswer) => {
  const first = rememberResult({}, small, sent, rulesAnswer, false);
  return rememberResult(first, small, sent, modelAnswer, false);
};
const stands = (sent, answer) => freeze(withRender(sent, answer));

test('the notes the two engines place differently: those whose target ids differ, as a set', () => {
  const rules = placedBy(sentState, 'rules', { '1:0:0': ['t1'], '1:0:1': ['t1'], '1:0:2': ['t1'], '1:1:0': ['t2'] });
  const model = placedBy(sentState, 'model', { '1:0:0': ['t1'], '1:0:1': ['t2'], '1:0:2': ['t1'], '1:1:0': ['t2'] });
  const results = bothRendered(sentState, rules, model);
  const differs = differing(small, stands(sentState, model), results);
  assert.deepEqual([...differs], ['1:0:1']);
  assert.ok(differs instanceof Set);
  // the same from the state either engine's render left
  assert.deepEqual([...differing(small, stands(sentState, rules), results)], ['1:0:1']);
  // the order of the list does not count; a note on two targets in one and on one of them in the other does
  const doubledA = placedBy(sentState, 'rules', { ...rules.placement, '1:0:0': ['t1', 't2'], '1:0:2': ['t1', 't2'] });
  const doubledB = placedBy(sentState, 'model', { ...model.placement, '1:0:0': ['t2', 't1'], '1:0:2': ['t1'] });
  assert.deepEqual([...differing(small, stands(sentState, doubledB), bothRendered(sentState, doubledA, doubledB))].sort(), ['1:0:1', '1:0:2']);
  // the results given are left as they were
  assert.deepEqual(Object.keys(results).sort(), ['model', 'rules']);
});

test('an other track an engine made is the same place whatever its id: t6 in one and t7 in the other', () => {
  const rules = placedBy(sentState, 'rules', { '1:0:0': ['t1'], '1:0:1': ['t6'], '1:0:2': ['t1'], '1:1:0': ['t2'] }, [...sentState.targets, plain('t6', 'other', true)]);
  const model = placedBy(sentState, 'model', { '1:0:0': ['t1'], '1:0:1': ['t7'], '1:0:2': ['t2'], '1:1:0': ['t2'] }, [...sentState.targets, plain('t7', 'other', true)]);
  const results = bothRendered(sentState, rules, model);
  assert.deepEqual([...differing(small, stands(sentState, model), results)], ['1:0:2']);
  // an other made by hand (not auto) is a target as any: it is no 'other' to be read as the engines' own
  const byHand = [...sentState.targets, plain('t6', 'other', false)];
  const handed = { ...sentState, targets: byHand };
  const ruleHand = placedBy(handed, 'rules', { '1:0:0': ['t1'], '1:0:1': ['t6'], '1:0:2': ['t1'], '1:1:0': ['t2'] });
  const modelAuto = placedBy(handed, 'model', { '1:0:0': ['t1'], '1:0:1': ['t7'], '1:0:2': ['t1'], '1:1:0': ['t2'] }, [...byHand, plain('t7', 'other', true)]);
  assert.deepEqual([...differing(small, stands(handed, ruleHand), bothRendered(handed, ruleHand, modelAuto))], ['1:0:1']);
});

test('a note one placement holds and the other does not differs; one neither holds, or both hold deleted, does not', () => {
  const rules = placedBy(sentState, 'rules', { '1:0:0': ['t1'], '1:0:1': [], '1:0:2': ['t1'] });
  const model = placedBy(sentState, 'model', { '1:0:0': ['t1'], '1:0:1': [], '1:1:0': ['t2'] });
  const results = bothRendered(sentState, rules, model);
  assert.deepEqual([...differing(small, stands(sentState, model), results)].sort(), ['1:0:2', '1:1:0']);
});

test('without both results fitting the piece as it stands there is no comparison: null', () => {
  const rules = placedBy(sentState, 'rules', byRules), model = placedBy(sentState, 'model', byModel);
  const results = bothRendered(sentState, rules, model);
  const now = stands(sentState, model);
  assert.ok(differing(small, now, results) instanceof Set);
  // one engine has not rendered, or none has
  assert.equal(differing(small, now, { rules: results.rules }), null);
  assert.equal(differing(small, now, { model: results.model }), null);
  assert.equal(differing(small, now, {}), null);
  // the targets, a range, a setting or a note handled by hand changed since: neither fits
  const changed = { targets: { ...now, targets: now.targets.slice(0, 1) }, range: { ...now, ranges: { ...now.ranges, vn1: [60, 90] } },
                    divisi: { ...now, divisi: 2 }, hand: { ...now, manual: { '1:0:1': ['t2'] } } };
  for (const [what, project] of Object.entries(changed)) assert.equal(differing(small, freeze(project), results), null, what);
  // one result that no longer fits is enough
  const older = rememberResult({}, small, { ...sentState, divisi: 3 }, placedBy({ ...sentState, divisi: 3 }, 'rules', byRules), false);
  assert.equal(differing(small, now, { ...results, rules: older.rules }), null);
});

test('a note fixed by hand is not among those that differ: both engines keep it where it was fixed', () => {
  const fixed = freeze({ ...sentState, manual: { '1:0:0': ['t1'] } });
  const rules = placedBy(fixed, 'rules', { '1:0:0': ['t1'], '1:0:1': ['t1'], '1:0:2': ['t1'], '1:1:0': ['t2'] });
  const model = placedBy(fixed, 'model', { '1:0:0': ['t1'], '1:0:1': ['t2'], '1:0:2': ['t2'], '1:1:0': ['t2'] });
  const differs = differing(small, stands(fixed, model), bothRendered(fixed, rules, model));
  assert.deepEqual([...differs].sort(), ['1:0:1', '1:0:2']);
  assert.ok(!differs.has('1:0:0'));
});

test('the seventh kind: a note that differs is not normal, shown by its own switch alone', () => {
  assert.deepEqual(KINDS, ['normal', 'divisi', 'doubled', 'fixed', 'out', 'deleted', 'differs']);
  const base = { id: 'x', targets: ['t1'], divisi: false, doubled: false, fixed: false, outside: false };
  assert.deepEqual(kindsOf({ ...base, differs: true }), ['differs']);
  assert.deepEqual(kindsOf({ ...base, differs: false }), ['normal']);
  assert.deepEqual(kindsOf(base), ['normal']);
  assert.deepEqual(kindsOf({ ...base, differs: true, fixed: true, outside: true }), ['fixed', 'out', 'differs']);
  assert.deepEqual(kindsOf({ ...base, differs: true, targets: ['deleted'] }), ['deleted']);
  assert.deepEqual(firstKinds(), { normal: true, divisi: true, doubled: true, fixed: true, out: true, deleted: true, differs: true });
});

test("the roll's notes carry whether they differ, from the set it is given, and a switch of its own hides or shows them", () => {
  const set = new Set(['1:0', '1:3']);
  const shown = rollNotes(hand.doc, oneOfEach, {}, {}, all, undefined, set);
  assert.deepEqual(Object.fromEntries(shown.results.map((note) => [note.id, note.differs])), { '1:0': true, '1:1': false, '1:2': false, '1:3': true });
  for (const none of [null, undefined]) assert.ok(rollNotes(hand.doc, oneOfEach, {}, {}, all, undefined, none).results.every((note) => note.differs === false));
  // with only differs on, the notes of the set; the others are hidden
  assert.deepEqual(ids(rollNotes(hand.doc, oneOfEach, {}, {}, all, switches(['differs']), set)).sort(), ['1:0', '1:3']);
  assert.deepEqual(ids(rollNotes(hand.doc, oneOfEach, {}, {}, all, switches(['differs']), null)), []);
  // a note that differs and is normal is shown by either; one that is nothing but differing, not by normal
  assert.deepEqual(ids(rollNotes(hand.doc, oneOfEach, {}, {}, all, switches(['normal']), set)), []);
  assert.deepEqual(ids(rollNotes(hand.doc, oneOfEach, {}, {}, all, switches(['normal']), null)), ['1:0']);
  // the rows' view comes first
  assert.deepEqual(ids(rollNotes(hand.doc, oneOfEach, {}, { 't:t2': { view: false } }, all, switches(['differs']), new Set(['1:0', '1:1']))), ['1:0']);
  // the set changes no other kind's reading, nor the notes the roll shows when every kind is on
  const plainly = rollNotes(hand.doc, oneOfEach, {}, {}, all, firstKinds());
  assert.deepEqual(rollNotes(hand.doc, oneOfEach, {}, {}, all, firstKinds(), set).results.map(({ differs, ...rest }) => rest), plainly.results.map(({ differs, ...rest }) => rest));
});

test('the switch of differs: unusable and unchecked while there is no comparison, else as it was left', () => {
  // (tip: which balloon: 'none' says why it cannot be used; null the usable one's, whose key stands in the page)
  assert.deepEqual(differsSwitch(null, true), { usable: false, checked: false, tip: 'none' });
  assert.deepEqual(differsSwitch(null, false), { usable: false, checked: false, tip: 'none' });
  assert.deepEqual(differsSwitch(new Set(), true), { usable: true, checked: true, tip: null });
  assert.deepEqual(differsSwitch(new Set(['1:0']), false), { usable: true, checked: false, tip: null });
});

test("a number field lets go of the focus at once, except for a change that comes while a pointer or an arrow key is held on it; the let-go drops it only after such a change", () => {
  // a change with nothing held (a number typed, then a press elsewhere or Tab), and Enter
  assert.equal(numberFieldFocus('change', false), 'drop');
  assert.equal(numberFieldFocus('enter', false), 'drop');
  // a change while a pointer or an arrow key is held: the value is taken and the field stays, so that the next step comes
  assert.equal(numberFieldFocus('change', true), 'keep');
  // the hold ended (pointer let go, press broken off, key let go): the field lets go if it changed while held;
  // a press that only put the cursor in the text, or a key at its limit (no change), leaves the field as it was
  assert.equal(numberFieldFocus('release', true, true), 'drop');
  assert.equal(numberFieldFocus('release', true, false), 'keep');
  assert.equal(numberFieldFocus('release', false, true), 'drop');
  // Enter lets go even if something is somehow still held
  assert.equal(numberFieldFocus('enter', true), 'drop');
  assert.throws(() => numberFieldFocus('hover', false));
});

test("the keys that step a number field are the up and down arrows, by their codes", () => {
  for (const code of ['ArrowUp', 'ArrowDown']) assert.equal(stepsNumberField(code), true, code);
  for (const code of ['ArrowLeft', 'ArrowRight', 'Enter', 'Space', 'Digit1', 'Tab', 'KeyE', '', undefined]) assert.equal(stepsNumberField(code), false, String(code));
});
