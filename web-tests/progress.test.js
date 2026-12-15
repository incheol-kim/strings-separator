// How far a render is, the time that remains, and cancelling it (web/progress.js): node --test web-tests/
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { answerApplies, cancelOn, jobName, progressView, remaining, stopDue, timed, watched } from '../web/progress.js';

test('a job has a name the server takes', () => {
  assert.match(jobName(new Uint8Array(16).fill(255)), /^[A-Za-z0-9_-]{22}$/);
  assert.notEqual(jobName(new Uint8Array(16).fill(1)), jobName(new Uint8Array(16).fill(2)));
});

test('a job\'s name is its sixteen bytes, every one of them counting', () => {
  const zero = new Uint8Array(16);
  assert.equal(jobName(zero), 'AAAAAAAAAAAAAAAAAAAAAA');
  const names = new Set([jobName(zero)]);
  for (let at = 0; at < 16; at++) {
    const bytes = new Uint8Array(16);
    bytes[at] = 1;
    names.add(jobName(bytes));
  }
  assert.equal(names.size, 17);
  for (const name of names) assert.match(name, /^[A-Za-z0-9_-]{22}$/);
  assert.equal(jobName(Uint8Array.from([0xfb, 0xff, 0xbf, ...new Array(13).fill(0)])), '-_-_AAAAAAAAAAAAAAAAAA'); // (the two signs of a URL's alphabet)
});

test('the time that remains: only when there is something to go by', () => {
  const at = (ms, done) => ({ at: ms, done, total: 1000 });
  assert.equal(remaining([at(0, 0), at(1000, 100)], 1000), null);                 // not yet two seconds
  assert.equal(remaining([at(0, 0), at(4000, 20)], 4000), null);                  // not yet a twentieth
  assert.equal(remaining([at(0, 0), at(4000, 250)], 4000), 12);
  assert.equal(remaining([at(0, 0), at(30000, 250)], 30000), 90);
  assert.equal(remaining([at(0, 0), at(100000, 250)], 100000), 300);
  assert.equal(remaining([{ at: 0, done: 5, total: 50 }, at(4000, 250)], 4000), null);   // another search began
});

test('the time that remains: rounded to a second under 20, to five under two minutes, to thirty above', () => {
  const at = (ms, done) => ({ at: ms, done, total: 1000 });
  assert.equal(remaining([at(0, 0), at(3000, 200)], 3000), 12);       // 12 s
  assert.equal(remaining([at(0, 0), at(2700, 150)], 2700), 15);       // 15.3 s
  assert.equal(remaining([at(0, 0), at(8000, 300)], 8000), 19);       // 18.7 s: to a second under 20
  assert.equal(remaining([at(0, 0), at(6000, 200)], 6000), 25);       // 24 s: five
  assert.equal(remaining([at(0, 0), at(20000, 500)], 20000), 20);     // 20 s
  assert.equal(remaining([at(0, 0), at(30000, 200)], 30000), 120);    // 120 s: thirty
  assert.equal(remaining([at(0, 0), at(40000, 200)], 40000), 150);    // 160 s
  assert.equal(remaining([at(0, 0), at(3000, 999)], 3000), 1);        // nearly done: never "about 0 seconds"
  assert.equal(remaining([at(0, 0), at(3000, 1000)], 3000), 1);
});

test('the time that remains goes by the chords done since the first sample, of the same search only', () => {
  const at = (ms, done, total = 1000) => ({ at: ms, done, total });
  // the first sample came when 100 chords were done: 150 more in 3 s, 750 to go: 15 s
  assert.equal(remaining([at(0, 100), at(1000, 150), at(3000, 250)], 3000), 15);
  // two seconds counted from the first sample of this search, not from one of the search before
  assert.equal(remaining([at(0, 400, 500), at(1000, 0), at(2500, 100)], 2500), null);
  assert.equal(remaining([at(0, 400, 500), at(1000, 0), at(3000, 100)], 3000), 18);
  // a search of the same size begun anew (its count went back) begins the samples anew
  assert.equal(remaining([at(0, 0), at(4000, 900), at(5000, 50)], 5000), null);
  // nothing done since the first sample: nothing to go by
  assert.equal(remaining([at(0, 250), at(4000, 250)], 4000), null);
  assert.equal(remaining([], 4000), null);
  // `now` after the last sample: the time since it is part of the time gone by
  assert.equal(remaining([at(0, 0), at(4000, 250)], 6000), 18);
});

test('what the page says of a progress', () => {
  assert.deepEqual(progressView({ running: true, part: 'render', step: 0, steps: 0, phase: 'search', done: 120, total: 480 }),
    { name: 'search', values: { done: 120, total: 480 }, fraction: 0.25 });
  assert.deepEqual(progressView({ running: true, part: 'extend', step: 3, steps: 8, phase: 'search', done: 1, total: 4 }),
    { name: 'extend', values: { step: 3, steps: 8 }, fraction: 0.25 });
  assert.equal(progressView({ running: false }), null);
});

test('what the page says of each part and phase', () => {
  const said = (part, phase, done = 3, total = 12, step = 0, steps = 0) => progressView({ running: true, part, step, steps, phase, done, total });
  assert.deepEqual(said('render', 'scores', 30, 40), { name: 'scores', values: { done: 30, total: 40 }, fraction: 0.75 });
  assert.deepEqual(said('render', 'hint', 6, 12), { name: 'hint', values: { done: 6, total: 12 }, fraction: 0.5 });
  assert.equal(said('render', ''), null, 'a render that has not begun to count: the sentence it began with');
  assert.deepEqual(said('choice', 'search', 2, 8, 3, 26), { name: 'choice', values: { step: 3, steps: 26 }, fraction: 0.25 });
  assert.deepEqual(said('choice', '', 0, 0, 0, 26), { name: 'choice', values: { step: 0, steps: 26 }, fraction: null }, 'preparing, or the dealing engine');
  assert.deepEqual(said('extend', '', 0, 0, 0, 8), { name: 'extend', values: { step: 0, steps: 8 }, fraction: null });
  assert.deepEqual(said('extend', 'scores', 5, 10, 2, 8), { name: 'extend', values: { step: 2, steps: 8 }, fraction: 0.5 });
  assert.deepEqual(said('extend', 'hint', 5, 10, 2, 8), { name: 'extend', values: { step: 2, steps: 8 }, fraction: 0.5 });
  assert.equal(progressView(null), null);
  assert.equal(progressView(undefined), null);
});

test('the bar never goes below empty nor beyond full, and stands empty when nothing is counted', () => {
  const fraction = (done, total) => progressView({ running: true, part: 'render', step: 0, steps: 0, phase: 'search', done, total }).fraction;
  assert.equal(fraction(0, 0), null);
  assert.equal(fraction(5, 0), null);
  assert.equal(fraction(0, 10), 0);
  assert.equal(fraction(10, 10), 1);
  assert.equal(fraction(12, 10), 1);
  assert.equal(fraction(-1, 10), 0);
});

test('only a render\'s search is timed: its answers are the samples of the time that remains', () => {
  const said = (part, phase) => ({ running: true, part, step: 0, steps: 0, phase, done: 3, total: 12 });
  assert.equal(timed(said('render', 'search')), true);
  for (const [part, phase] of [['render', 'scores'], ['render', 'hint'], ['render', ''], ['choice', 'search'], ['extend', 'search']]) {
    assert.equal(timed(said(part, phase)), false, `${part} ${phase}`);
  }
  assert.equal(timed({ running: false }), false);
  assert.equal(timed(null), false);
});

test('the bar and Cancel are there while a render or auto-arrange runs; Cancel only until it is pressed', () => {
  assert.equal(watched('render'), true);
  assert.equal(watched('auto'), true);
  for (const busy of [null, 'open', 'save']) assert.equal(watched(busy), false, busy);
  assert.equal(cancelOn('render', false), true);
  assert.equal(cancelOn('auto', false), true);
  assert.equal(cancelOn('render', true), false);
  assert.equal(cancelOn('auto', true), false);
  for (const busy of [null, 'open', 'save']) assert.equal(cancelOn(busy, false), false, busy);
});

test('an answer of the progress applies only to the job that runs now', () => {
  assert.equal(answerApplies('job-one-abc', 'job-one-abc'), true);
  assert.equal(answerApplies('job-one-abc', 'job-two-abc'), false, 'asked for a job before this one');
  assert.equal(answerApplies('job-one-abc', null), false, 'nothing runs now: the request has ended');
});

test('a press of Cancel is kept until the server has taken it: a stop is due while pressed, not taken and none waits for its answer', () => {
  assert.equal(stopDue(true, false, false), true, 'pressed, nothing asked yet, or asked and not taken (asked: false, or it failed)');
  assert.equal(stopDue(true, false, true), false, 'a stop waits for its answer');
  assert.equal(stopDue(true, true, false), false, 'the server took it (asked: true)');
  assert.equal(stopDue(true, true, true), false);
  assert.equal(stopDue(false, false, false), false, 'not pressed');
  assert.equal(stopDue(false, false, true), false);
});
