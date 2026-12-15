// The staves drawn (web/score_view.js), on a context that keeps what is written and draws nothing: the
// drawer touches only the context it is given. node --test web-tests/
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { staffPos } from '../web/engrave.js';
import { SCORE_SPACE, STAFF_ROOM, scoreBands } from '../web/geometry.js';
import { setLanguage, t } from '../web/i18n.js';
import { barsOf, spelled, staffOf, toFile } from '../web/notation.js';
import { drawGutter, drawStaves, fontIs } from '../web/score_view.js';

// A 2D context that keeps every text written (fillText: the text, where, in which font) and does nothing else.
function recorder() {
  const texts = [];
  const nothing = () => {};
  return {
    texts, font: '10px sans-serif', fillStyle: '#000', strokeStyle: '#000', globalAlpha: 1, lineWidth: 1, textAlign: 'start', textBaseline: 'alphabetic',
    fillText(text, x, y) { texts.push({ text, x, y, font: this.font }); },
    measureText: (text) => ({ width: String(text).length * 8 }),
    strokeText: nothing, fillRect: nothing, strokeRect: nothing, beginPath: nothing, rect: nothing, clip: nothing, save: nothing, restore: nothing,
    moveTo: nothing, lineTo: nothing, quadraticCurveTo: nothing, fill: nothing, stroke: nothing,
  };
}

const bars = barsOf([[0, 4, 4]], [], 480, 2 * 1920);
// The score of one staff: a quarter note of that pitch on the first beat, in that clef, and rests.
function staffOfOne(pitch, clef) {
  const notes = [{ id: `n${pitch}`, tick: 0, dur: 480, pitch, seconds: 0 }];
  return { key: `t:${pitch}`, name: `T ${pitch}`, staves: 1, score: staffOf(notes, bars, spelled(notes, bars), clef), drawn: [] };
}
const colours = { paper: '#fff', ink: '#000', muted: '#888', line: '#ccc', chosen: '#e0a458', font: 'sans-serif' };
const xOf = (tick) => tick / 2;
const paneOf = (staves) => ({ y: 0, h: 600, width: 800, bands: scoreBands(staves.map((staff) => staff.staves), 0) });
const glyphs = (ctx) => ctx.texts.filter((text) => text.font.includes('Bravura'));
const QUARTER = String.fromCodePoint(0xE0A4); // the head of a quarter note
const inBand = (pane, k) => (text) => text.y >= pane.bands[k].y && text.y < pane.bands[k].y + pane.bands[k].h;
// where a staff's top line lies in its band, and a place on it (half spaces up from its bottom line)
const topOf = (band) => band.y + 4.5 * SCORE_SPACE;
const yOf = (band, pos) => topOf(band) + 4 * SCORE_SPACE - (pos * SCORE_SPACE) / 2;

test('of three staves the second cannot be written: its band says so, and the first and the third are drawn', () => {
  setLanguage('en');
  fontIs('ready');
  const staves = [staffOfOne(67, 'G'), { key: 't:x', name: 'T x', staves: 1, score: null, drawn: [] }, staffOfOne(48, 'C3')];
  const pane = paneOf(staves), ctx = recorder();
  const drawn = drawStaves(ctx, pane, xOf, staves, colours, {});
  assert.deepEqual(drawn, { first: 0, last: 1 });
  assert.equal(STAFF_ROOM * SCORE_SPACE, 87.5);
  assert.ok(glyphs(ctx).some(inBand(pane, 0)), 'nothing drawn in the first band');
  assert.ok(glyphs(ctx).some(inBand(pane, 2)), 'nothing drawn in the third band');
  assert.deepEqual(glyphs(ctx).filter(inBand(pane, 1)), []);
  const said = ctx.texts.filter((text) => text.text === t('score.unwritable'));
  assert.equal(said.length, 1);
  assert.ok(inBand(pane, 1)(said[0]), `the sentence at y ${said[0].y}`);
});

test("a note's head on its staff: G4 on the treble clef's second line from the bottom, C4 on the alto clef's middle line, the contrabass's note where staffPos writes it", () => {
  fontIs('ready');
  const staves = [staffOfOne(67, 'G'), staffOfOne(60, 'C3'), staffOfOne(43, 'F8')];
  const pane = paneOf(staves), ctx = recorder();
  drawStaves(ctx, pane, xOf, staves, colours, {});
  const head = (k) => {
    const found = ctx.texts.filter((text) => text.text === QUARTER && inBand(pane, k)(text));
    assert.equal(found.length, 1, `band ${k}`);
    return found[0];
  };
  const [treble, alto, bass] = pane.bands;
  assert.equal(head(0).y, topOf(treble) + 3 * SCORE_SPACE); // the second line from the bottom
  assert.equal(head(0).x, xOf(0));
  assert.equal(head(1).y, topOf(alto) + 2 * SCORE_SPACE); // the middle line
  // the contrabass's G2 is written G3, in the top space of the bass clef
  assert.equal(staffPos({ step: 'G', octave: 3 }, 'F8'), 7);
  assert.equal(head(2).y, yOf(bass, 7));
  assert.equal(head(2).y, topOf(bass) + 0.5 * SCORE_SPACE);
});

test('too narrow to read, the staves are their lines and one sentence: nothing engraved, no bar drawn, the gutter their names alone', () => {
  setLanguage('en');
  fontIs('ready');
  const staves = [staffOfOne(67, 'G'), staffOfOne(60, 'C3')];
  const pane = paneOf(staves), ctx = recorder();
  const drawn = drawStaves(ctx, pane, xOf, staves, colours, { said: 'score.zoom' });
  assert.ok(drawn.first > drawn.last);
  assert.deepEqual(glyphs(ctx), []);
  assert.deepEqual(ctx.texts.map((text) => text.text), [t('score.zoom')]);
  assert.deepEqual(staves.map((staff) => staff.drawn.length), [0, 0]); // (no bar engraved)
  const gutter = recorder();
  drawGutter(gutter, { ...pane, width: 400 }, staves, colours, 0, 'score.zoom');
  assert.deepEqual(gutter.texts.map((text) => text.text), ['T 67', 'T 60']);
  // with a score to read, the gutter has the clefs and the time signature too
  const full = recorder();
  drawGutter(full, { ...pane, width: 400 }, staves, colours, 0, null);
  assert.ok(glyphs(full).length >= 2 * 3);
});

test("an octave line over 600 bars, drawn at the page's largest zoom, is drawn as far as the pane goes: its dashes within it, the calls of a frame what its width holds", () => {
  fontIs('ready');
  // a violin above C7 for 600 bars of 4/4: one 8va over them all
  const long = barsOf([[0, 4, 4]], [], 480, 600 * 1920);
  const notes = [];
  for (let bar = 0; bar < 600; bar++) for (let beat = 0; beat < 4; beat++) notes.push({ id: `1:${notes.length}`, tick: bar * 1920 + beat * 480, dur: 480, pitch: 96 + (beat % 3), seconds: bar * 2 + beat / 2 });
  const score = staffOf(notes, long, spelled(notes, long), 'G');
  assert.deepEqual(score.ottavas.map((one) => [one.from, one.to]), [[0, 599]]);
  const staves = [{ key: 't:1', name: 'T1', staves: 1, score, drawn: [] }];
  const pane = { y: 0, h: 200, width: 1200, bands: scoreBands([1], 0) };
  const rects = [];
  const ctx = { ...recorder(), fillRect: (x, y, w, h) => rects.push({ x, y, w, h }) };
  const px = 0.9; // (pixels a tick: the most the page zooms in to; scrolled to the beginning)
  drawStaves(ctx, pane, (tick) => toFile(long, tick) * px, staves, colours, { from: 0, to: pane.width / px });
  const dashes = rects.filter((one) => one.w === 4 && one.h === 1);
  assert.ok(dashes.length > 100, `${dashes.length} dashes`);
  const right = dashes.reduce((most, one) => Math.max(most, one.x), -Infinity);
  assert.ok(right < pane.width, `a dash at ${right}, the pane ${pane.width} wide`);
  assert.ok(rects.length < pane.width, `${rects.length} rectangles drawn for a pane ${pane.width} pixels wide`);
});

test('a music font that failed or is still loading: its sentence alone, in staves and gutter alike', () => {
  setLanguage('en');
  const staves = [staffOfOne(67, 'G')];
  const pane = paneOf(staves);
  for (const said of ['score.failed', 'score.loading']) {
    fontIs(said === 'score.failed' ? 'failed' : 'loading');
    const ctx = recorder(), gutter = recorder();
    const drawn = drawStaves(ctx, pane, xOf, staves, colours, { said });
    assert.ok(drawn.first > drawn.last, said);
    assert.deepEqual(ctx.texts.map((text) => text.text), [t(said)], said);
    drawGutter(gutter, { ...pane, width: 400 }, staves, colours, 0, said);
    assert.deepEqual(gutter.texts, [], said);
  }
  fontIs('ready');
});
