// The manual's pictures: the tool that takes them (tools/dev/manual_shots.mjs) and the list the manual is written
// around (docs/manual-source/shots.json) name the same pictures. node --test web-tests/
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import { fileURLToPath } from 'node:url';
import { test } from 'node:test';

import { SHOTS, UNVERSIONED, indexAfter, stopped } from '../tools/dev/manual_shots.mjs';

const named = JSON.parse(fs.readFileSync(new URL('../docs/manual-source/shots.json', import.meta.url), 'utf8'));

test('the tool takes every picture shots.json names, and no other, each once', () => {
  assert.ok(Array.isArray(SHOTS) && SHOTS.length > 0);
  assert.equal(new Set(SHOTS).size, SHOTS.length);
  assert.deepEqual([...SHOTS].sort(), Object.keys(named).sort());
});

test('every picture has a name of letters, digits and dashes, and a line of what it shows', () => {
  for (const [name, says] of Object.entries(named)) {
    assert.match(name, /^[\w-]+$/, name);
    assert.equal(typeof says, 'string', name);
    assert.ok(says.trim().length >= 12 && !says.includes('\n'), `${name}: "${says}"`);
  }
});

test('--list names the pictures in their order and starts nothing', () => {
  const tool = fileURLToPath(new URL('../tools/dev/manual_shots.mjs', import.meta.url));
  const listed = spawnSync(process.execPath, [tool, '--list'], { encoding: 'utf8', timeout: 20000 });
  assert.equal(listed.status, 0, listed.stderr);
  assert.deepEqual(listed.stdout.trim().split(/\r?\n/), SHOTS);
});

// A scene of four pictures; `taken` the names it was done with when it stopped (each pushed once its picture is
// written, or passed by when it was not asked for).
const SCENE = ['qs-5', 'saving', 'incremental', 'message'];
const all = new Set(SCENE);

test('a scene that stops names the picture under way, not the one after it', () => {
  // stopped inside the first picture (its path guard, its wait for the balloon, the picture itself): nothing taken yet
  assert.deepEqual(stopped(SCENE, [], all), { at: 'qs-5', after: ['saving', 'incremental', 'message'], missing: ['qs-5', 'saving', 'incremental', 'message'] });
  // stopped while the third is reached or taken: the two before are done
  assert.deepEqual(stopped(SCENE, ['qs-5', 'saving'], all), { at: 'incremental', after: ['message'], missing: ['incremental', 'message'] });
  // stopped after its last picture (the scene's own check of what it took): nothing is missing
  assert.deepEqual(stopped(SCENE, [...SCENE], all), { at: null, after: [], missing: [] });
});

test('of a scene that stops, only the pictures asked for are named as not taken', () => {
  // --only=incremental: stopped on the way, at saving, which was not asked for
  assert.deepEqual(stopped(SCENE, ['qs-5'], new Set(['incremental'])), { at: 'saving', after: ['incremental', 'message'], missing: ['incremental'] });
  // --only=qs-5,message: stopped at incremental, after qs-5 was taken
  assert.deepEqual(stopped(SCENE, ['qs-5', 'saving'], new Set(['qs-5', 'message'])).missing, ['message']);
  // --only=saving: stopped after it was taken
  assert.deepEqual(stopped(SCENE, ['qs-5', 'saving'], new Set(['saving'])).missing, []);
});

test('index.json after a run: the pictures taken now, the others it held that were not asked for; what was asked for and not taken goes, file and line', () => {
  const had = { 'qs-5': [1600, 104], saving: [527, 58], incremental: [1600, 104], message: [1600, 136], gone: [1, 1] };
  // everything asked for, saving failed (and incremental not taken either): neither keeps its old size, both files go
  assert.deepEqual(indexAfter(SCENE, had, { 'qs-5': [1600, 110], message: [1600, 140] }, all),
    { index: [['qs-5', [1600, 110]], ['message', [1600, 140]]], gone: ['saving', 'incremental'] });
  // --only=saving taken again: the others keep what they had; a name no longer in the list is dropped
  assert.deepEqual(indexAfter(SCENE, had, { saving: [530, 58] }, new Set(['saving'])),
    { index: [['qs-5', [1600, 104]], ['saving', [530, 58]], ['incremental', [1600, 104]], ['message', [1600, 136]]], gone: [] });
  // --only=saving failed: its old size and file go, the others stay
  assert.deepEqual(indexAfter(SCENE, had, {}, new Set(['saving'])),
    { index: [['qs-5', [1600, 104]], ['incremental', [1600, 104]], ['message', [1600, 136]]], gone: ['saving'] });
  // nothing held before
  assert.deepEqual(indexAfter(SCENE, {}, { 'qs-5': [1600, 104] }, all), { index: [['qs-5', [1600, 104]]], gone: ['saving', 'incremental', 'message'] });
});

test('UNVERSIONED blanks the version label\'s words and keeps its place, and both picture tools use it', () => {
  const label = { style: {} };
  globalThis.document = { getElementById: (id) => (id === 'version' ? label : null) };
  globalThis.getComputedStyle = (element) => ({ visibility: element.style.visibility });
  try {
    assert.equal((0, eval)(UNVERSIONED), true);
    assert.equal(label.style.visibility, 'hidden'); // (hidden, not removed: nothing else of the window moves)
  } finally {
    delete globalThis.document;
    delete globalThis.getComputedStyle;
  }
  const source = (name) => fs.readFileSync(new URL(`../tools/dev/${name}`, import.meta.url), 'utf8');
  assert.match(source('manual_shots.mjs'), /run\(UNVERSIONED\)/);
  assert.doesNotMatch(source('demo_gif.mjs'), /const UNVERSIONED/);
});

test('an unknown picture or option is refused with the usage, and nothing is started', () => {
  const tool = fileURLToPath(new URL('../tools/dev/manual_shots.mjs', import.meta.url));
  for (const words of [['--only=no-such-picture'], ['--lang=fr'], ['--shots=x']]) {
    const refused = spawnSync(process.execPath, [tool, ...words], { encoding: 'utf8', timeout: 20000 });
    assert.equal(refused.status, 1, words.join(' '));
    assert.match(refused.stdout + refused.stderr, /usage: node tools\/dev\/manual_shots\.mjs/, words.join(' '));
  }
});
