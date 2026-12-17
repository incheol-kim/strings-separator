// The demo GIF (tools/dev/demo_gif.mjs): what of it needs no page. The easing and the camera's way from one box
// to another, the box a camera takes around what it shows, the story's moments as frames with their times, the
// captions in three languages (their length, how long they stay, the page's own words in them), the list the
// encoder is given, and the options. node --test web-tests/
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { test } from 'node:test';

import { TEXT } from '../web/i18n.js';
import { CAPTIONS, FRAME, LANGUAGES, PLACES, PLATES, STORY, VIEW, WINDOW_BOX, between, cameras, caption, concatList, ease,
         framed, outline, said, timeline } from '../tools/dev/demo_gif.mjs';

const tool = fileURLToPath(new URL('../tools/dev/demo_gif.mjs', import.meta.url));
const ASPECT = VIEW.width / VIEW.height;
const close = (a, b, by = 0.06) => Math.abs(a - b) <= by;
const inside = ([x, y, w, h], [X, Y, W, H], by = 0.06) => x >= X - by && y >= Y - by && x + w <= X + W + by && y + h <= Y + H + by;
const hundredths = (seconds) => close(seconds * 100, Math.round(seconds * 100), 1e-6);

test('the easing begins and ends at rest, never goes back, and is the same from either end', () => {
  assert.equal(ease(0), 0);
  assert.equal(ease(1), 1);
  assert.ok(close(ease(0.5), 0.5, 1e-12));
  let last = 0;
  for (let step = 1; step <= 100; step++) {
    const now = ease(step / 100);
    assert.ok(now >= last, `at ${step / 100}`);
    assert.ok(close(ease(1 - step / 100), 1 - now, 1e-9), `symmetry at ${step / 100}`);
    last = now;
  }
  // slow at the ends: the first tenth of the time covers far less than a tenth of the way, but some of it
  assert.ok(ease(0.1) < 0.03 && ease(0.9) > 0.97);
  assert.ok(ease(0.1) > 0.01, 'the first frame of a move of ten moves visibly');
  // outside 0..1 it stays at the ends
  assert.equal(ease(-1), 0);
  assert.equal(ease(2), 1);
});

test('the camera zooms into a box within it about the one point that stays put: the ends are the boxes, the zoom halfway the mean of the two', () => {
  const wide = [0, 0, 1600, 900], near = [400, 225, 400, 225];
  assert.deepEqual(between(wide, near, 0), wide);
  assert.deepEqual(between(wide, near, 1), near);
  const half = between(wide, near, 0.5);
  assert.ok(close(half[2], 800), `halfway it is ${half[2]} wide`); // (the geometric mean of 1600 and 400)
  assert.ok(close(half[2] / half[3], 1600 / 900, 1e-3));
  // the point that is at the same place of the picture in both boxes is there all the way (in and out)
  const fixed = [1600 / 3, 300];
  const placeIn = (box) => [(fixed[0] - box[0]) / box[2], (fixed[1] - box[1]) / box[3]];
  for (const p of [0.2, 0.5, 0.8]) {
    for (const box of [between(wide, near, p), between(near, wide, p)]) {
      assert.ok(close(placeIn(box)[0], 1 / 3, 1e-3) && close(placeIn(box)[1], 1 / 3, 1e-3), `at ${p}: ${box}`);
    }
  }
  // between a box and itself nothing moves
  assert.deepEqual(between(near, near, 0.37), near);
});

test('the camera pans between boxes apart: its middle goes straight, it draws back on a long way, and stays inside the window', () => {
  const left = [0, 500, 480, 270], right = [1100, 0, 480, 270];
  assert.deepEqual(between(left, right, 0), left);
  assert.deepEqual(between(left, right, 1), right);
  let widest = 0;
  for (let step = 1; step < 20; step++) {
    const p = step / 20, box = between(left, right, p);
    assert.ok(inside(box, WINDOW_BOX), `at ${p}: ${box}`);
    assert.ok(close(box[2] / box[3], 480 / 270, 1e-3), `at ${p}: ${box}`);
    widest = Math.max(widest, box[2]);
  }
  // (a way of more than two boxes' widths: half a width more, halfway)
  assert.ok(close(between(left, right, 0.5)[2], 720), `${between(left, right, 0.5)}`);
  assert.equal(widest, between(left, right, 0.5)[2]);
  // the middle goes straight where nothing holds it back (here: halfway, in the window's middle)
  const half = between(left, right, 0.5);
  assert.ok(close(half[0] + half[2] / 2, (240 + 1340) / 2) && close(half[1] + half[3] / 2, (635 + 135) / 2), `${half}`);
  // a short way does not draw back
  const near = [100, 100, 480, 270], next = [300, 120, 480, 270];
  assert.ok(close(between(near, next, 0.5)[2], 480));
});

test('a camera box holds what it shows with its room, has the picture\'s shape, and stays inside the window', () => {
  const button = [802, 7, 76, 25];
  const tight = framed(button, { pad: 20, least: 400 });
  assert.ok(inside(button, tight));
  assert.ok(close(tight[2] / tight[3], ASPECT, 1e-3));
  assert.ok(inside(tight, WINDOW_BOX));
  assert.ok(close(tight[2], 400), `least 400 wide, it is ${tight[2]}`);
  assert.equal(tight[1], 0); // (a thing at the window's top: the box is pushed down into the window)
  // a tall thing decides by its height
  const tall = framed([100, 100, 50, 400], { pad: 10 });
  assert.ok(close(tall[3], 420) && close(tall[2], 420 * ASPECT));
  // at the window's right and bottom edge the box is pushed back in
  assert.ok(inside(framed([1500, 850, 90, 40], { pad: 30, least: 500 }), WINDOW_BOX));
  // what is larger than the window: the window
  assert.deepEqual(framed([0, 0, 1600, 900], { pad: 50 }), WINDOW_BOX);
  // several things: the box around them
  const both = framed([[0, 100, 100, 50], [700, 400, 100, 50]]);
  assert.ok(inside([0, 100, 100, 50], both) && inside([700, 400, 100, 50], both));
});

// A story of two moments on stand-in places: a hold, a move, a run of pictures under a moving pointer, a press,
// and a fade to another picture.
const places = { all: [0, 0, 1600, 900], near: [400, 225, 400, 225], far: [800, 450, 800, 450], thing: [500, 300, 40, 20],
                 dots: [[10, 10, 5, 5], [30, 10, 5, 5]], from: [450, 250, 0, 0], to: [550, 350, 0, 0] };
const small = [
  { name: 'first', caption: 'sketch', steps: [
    { plate: 'a', camera: 'all' },
    { seconds: 1 },
    { seconds: 0.4, camera: 'near' },
    { marks: [{ ring: 'thing' }, { ring: 'dots', pad: 2 }, { arrow: 'thing', from: 'tl' }, { label: 'thing', text: 'vn2', track: 2 }], pointer: 'from' },
    { seconds: 0.5 },
    { seconds: 0.5 },
  ] },
  { name: 'second', caption: 'button', steps: [
    { marks: [] },
    { seconds: 0.4, pointer: 'to', plates: ['b', 'c'] },
    { seconds: 0.3, press: true },
    { plate: 'd', pointer: null, still: true },
    { seconds: 0.4, fade: { plate: 'e', camera: 'far' } },
    { seconds: 2 },
  ] },
];

test('the story as frames: a hold is one frame, a move is a frame every FRAME seconds and ends where it goes', () => {
  const { frames, moments, seconds } = timeline(small, places);
  // first: the hold (1 s), the move (4 frames), the marks' hold (the two holds are one frame: nothing differs)
  assert.equal(FRAME, 0.1);
  const first = frames.filter((frame) => frame.moment === 'first');
  assert.deepEqual(first.map((frame) => frame.seconds), [1, 0.1, 0.1, 0.1, 0.1, 1]);
  assert.deepEqual(first[0].layers, [{ plate: 'a', camera: [0, 0, 1600, 900], opacity: 1 }]);
  assert.deepEqual(first[4].layers[0].camera, places.near);
  assert.ok(first[1].layers[0].camera[2] < 1600 && first[1].layers[0].camera[2] > first[2].layers[0].camera[2]);
  assert.equal(first[0].caption, 'sketch');
  // the marks: a ring for a box, one for each box of a list, an arrow, a label with its words' key and its track
  assert.deepEqual(first[4].marks, []);
  assert.deepEqual(first[5].marks, [
    { kind: 'ring', at: [500, 300, 40, 20], pad: 4 }, { kind: 'ring', at: [10, 10, 5, 5], pad: 2 }, { kind: 'ring', at: [30, 10, 5, 5], pad: 2 },
    { kind: 'arrow', at: [500, 300, 40, 20], from: 'tl' }, { kind: 'label', at: [500, 300, 40, 20], text: 'vn2', track: 2 },
  ]);
  assert.deepEqual(first[5].pointer, { at: [450, 250], down: 0 });

  const second = frames.filter((frame) => frame.moment === 'second');
  // the pointer's way under two pictures (4 frames), the press (3), the picture d is never held (the fade begins
  // at once: 4 frames, the last of them the hold's), the hold
  assert.deepEqual(second.map((frame) => frame.seconds), [0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 2.1]);
  assert.deepEqual(second.slice(0, 4).map((frame) => frame.layers[0].plate), ['b', 'b', 'c', 'c']);
  assert.deepEqual(second[3].pointer.at, [550, 350]);
  assert.ok(second[0].pointer.at[0] > 450 && second[0].pointer.at[0] < second[1].pointer.at[0]);
  // the press: the pointer down, let go by its end
  assert.ok(second[4].pointer.down > 0 && second[5].pointer.down > 0);
  assert.equal(second[6].pointer.down, 0);
  // the fade: two pictures, each with its own camera, their weights adding to one; then the new one alone
  const fading = second[7];
  assert.deepEqual(fading.layers.map((layer) => layer.plate), ['d', 'e']);
  assert.deepEqual(fading.layers.map((layer) => layer.camera), [places.near, places.far]);
  assert.ok(close(fading.layers[0].opacity, 1) && fading.layers[1].opacity > 0 && fading.layers[1].opacity < 0.5);
  assert.equal(fading.pointer, null);
  assert.deepEqual(second[10].layers, [{ plate: 'e', camera: places.far, opacity: 1 }]);

  // the moments, with where they begin and their stills (the longest frame, or the one the story names); the
  // whole, as long as its frames
  assert.deepEqual(moments.map((moment) => [moment.name, moment.from, moment.still]), [['first', 0, 0], ['second', 6, 13]]);
  assert.ok(close(moments[0].seconds, 2.4, 1e-9) && close(moments[1].seconds, 0.4 + 0.3 + 0.4 + 2, 1e-9));
  assert.ok(close(seconds, frames.reduce((sum, frame) => sum + frame.seconds, 0), 1e-9));
  for (const frame of frames) assert.ok(hundredths(frame.seconds) && frame.seconds >= 0.06, `a frame of ${frame.seconds} s`);
});

test('a place or a picture the story names and nobody has stops the timeline, by name', () => {
  assert.throws(() => timeline([{ name: 'x', steps: [{ plate: 'a', camera: 'nowhere' }, { seconds: 1 }] }], places), /nowhere/);
  assert.throws(() => timeline([{ name: 'x', steps: [{ plate: 'a', camera: 'all' }, { seconds: 1, marks: [{ ring: 'gone' }] }] }], places), /gone/);
  assert.throws(() => timeline([{ name: 'x', steps: [{ seconds: 1 }] }], places), /no picture/);
});

// Stand-ins for what the page is asked: every place the story may name that is no camera, as a box (the notes
// that moved as two), then the cameras worked out from them.
function standIns() {
  const asked = {};
  PLACES.filter((name) => !name.startsWith('cam:')).forEach((name, place) => {
    asked[name] = [40 + place * 30, 60 + place * 20, 120, 40];
  });
  asked.window = [...WINDOW_BOX];
  asked.moved = [[500, 600, 20, 8], [560, 620, 20, 8]];
  asked.fixed = [[440, 640, 20, 8], [470, 660, 20, 8]];
  return { ...asked, ...cameras(asked) };
}

test('the cameras: each has the picture\'s shape, lies inside the window, and is one of the places', () => {
  const found = cameras(standIns());
  const names = Object.keys(found);
  assert.ok(names.length >= 5);
  assert.deepEqual(names.sort(), PLACES.filter((name) => name.startsWith('cam:')).sort());
  for (const [name, box] of Object.entries(found)) {
    assert.ok(inside(box, WINDOW_BOX), `${name}: ${box}`);
    assert.ok(close(box[2] / box[3], ASPECT, 2e-3), `${name}: ${box}`);
  }
});

test('the story: its moments have names of their own, and it names only places and pictures the tool gives', () => {
  const names = STORY.map((moment) => moment.name);
  assert.equal(new Set(names).size, names.length);
  assert.ok(new Set(PLATES).size === PLATES.length && new Set(PLACES).size === PLACES.length);
  const { frames } = timeline(STORY, standIns());
  for (const frame of frames) for (const layer of frame.layers) assert.ok(PLATES.includes(layer.plate), layer.plate);
  // every picture is shown, and every place is used (none is asked of the page for nothing)
  assert.deepEqual([...new Set(frames.flatMap((frame) => frame.layers.map((layer) => layer.plate)))].sort(), [...PLATES].sort());
  const used = new Set();
  for (const moment of STORY) for (const step of moment.steps) {
    for (const key of [step.camera, step.fade?.camera, step.pointer]) if (typeof key === 'string') used.add(key);
    for (const mark of step.marks ?? []) used.add(mark.ring ?? mark.arrow ?? mark.label);
  }
  // (the places the cameras are worked out from are used through them)
  const through = new Set(['window', 'rows', 'roll', 'keys', 'chosen', 'menu', 'score']);
  assert.deepEqual(PLACES.filter((name) => !used.has(name) && !through.has(name)), []);
});

test('each moment\'s still is one of its own frames, and shows what the moment points at', () => {
  const { frames, moments } = timeline(STORY, standIns());
  moments.forEach((moment, place) => {
    const next = moments[place + 1]?.from ?? frames.length;
    assert.ok(moment.still >= moment.from && moment.still < next, `${moment.name}: ${moment.still} not in ${moment.from}..${next - 1}`);
    assert.equal(frames[moment.still].moment, moment.name);
  });
  const still = (name) => frames[moments.find((moment) => moment.name === name).still];
  // (the button and Render with their arrows, the menu's line with its arrow and the pointer on it, the notes that
  // moved with their rings, the last picture with its name)
  assert.ok(still('button').marks.some((mark) => mark.kind === 'arrow'));
  assert.ok(still('render').marks.some((mark) => mark.kind === 'arrow'));
  assert.ok(still('hand').marks.some((mark) => mark.kind === 'arrow') && still('hand').pointer !== null);
  assert.equal(still('hand').layers[0].plate, 'menu-hover');
  assert.ok(still('changed').marks.filter((mark) => mark.kind === 'ring').length >= 2);
  assert.equal(still('changed').layers[0].plate, 'rendered');
  assert.equal(still('end').title, 1);
});

test('the story is 25 to 36 seconds, begins and ends on the whole window, and names no moment twice in --list', () => {
  const { frames, moments, seconds } = timeline(STORY, standIns());
  assert.ok(seconds >= 25 && seconds <= 36, `${seconds} s`);
  assert.deepEqual(frames[0].layers[0].camera, WINDOW_BOX);
  assert.deepEqual(frames.at(-1).layers.at(-1).camera, WINDOW_BOX);
  assert.ok(frames.length < 260, `${frames.length} frames`);
  // the outline (what --list prints) is the moments of the timeline, without any place
  const listed = outline(STORY);
  assert.deepEqual(listed.map((one) => one.name), moments.map((moment) => moment.name));
  listed.forEach((one, place) => assert.ok(close(one.seconds, moments[place].seconds, 1e-9), one.name));
});

test('the captions: every moment\'s in the three languages, one line each, staying long enough to be read', () => {
  assert.deepEqual(LANGUAGES, ['ko', 'en', 'ja']);
  const listed = outline(STORY);
  for (const language of LANGUAGES) {
    for (const { name, caption: key, seconds } of listed) {
      if (key === null) continue;
      const parts = caption(language, key), line = said(parts);
      assert.ok(line.length > 0 && !line.includes('\n'), `${language}/${name}`);
      // (a line of the bar: Korean and Japanese letters are about twice as wide as Latin ones)
      const width = [...line].reduce((sum, letter) => sum + (letter.charCodeAt(0) > 0x2e7f ? 2 : 1), 0);
      assert.ok(width <= 76, `${language}/${name}: "${line}" is ${width} wide`);
      // at least two seconds, and a second and a half more for every 40 of its width beyond 20
      assert.ok(seconds >= 2 && seconds >= 2 + (1.5 * (width - 20)) / 40 - 1e-9, `${language}/${name}: "${line}" (${width}) stays ${seconds} s`);
    }
    // the last picture's name and line
    assert.equal(said(caption(language, 'title')), 'Strings Separator');
    assert.ok(said(caption(language, 'line')).length > 10);
  }
  assert.throws(() => caption('ko', 'no-such-caption'), /no-such-caption/);
  assert.throws(() => caption('fr', 'sketch'), /fr/);
});

test('a caption names a control as the page names it in that language', () => {
  for (const language of LANGUAGES) {
    const words = (key) => caption(language, key).filter((part) => typeof part !== 'string').map((part) => part.word);
    assert.deepEqual(words('button'), [TEXT[language].auto], language);
    assert.deepEqual(words('render'), [TEXT[language].render], language);
    // --list writes such a word in square brackets
    assert.ok(said(caption(language, 'button')).includes(`[${TEXT[language].auto}]`), language);
    // no caption holds a field that was not filled in
    for (const key of Object.keys(CAPTIONS[language])) assert.doesNotMatch(said(caption(language, key)), /[{}]/, `${language}/${key}`);
  }
  // the three languages have the same captions
  assert.deepEqual(Object.keys(CAPTIONS.en).sort(), Object.keys(CAPTIONS.ko).sort());
  assert.deepEqual(Object.keys(CAPTIONS.ja).sort(), Object.keys(CAPTIONS.ko).sort());
});

test('the list the encoder is given: every frame with its time, read in hundredths, the last once more', () => {
  const { frames, seconds } = timeline(small, places);
  const list = concatList(frames, (place) => `f${String(place + 1).padStart(4, '0')}.png`);
  const lines = list.trim().split('\n');
  assert.equal(lines[0], 'ffconcat version 1.0');
  assert.equal(lines.length, 1 + 3 * frames.length + 2);
  assert.deepEqual(lines.slice(1, 4), ["file 'f0001.png'", 'option framerate 100', 'duration 1.00']);
  assert.deepEqual(lines.slice(-2), [`file 'f${String(frames.length).padStart(4, '0')}.png'`, 'option framerate 100']);
  assert.equal(lines.filter((line) => line.startsWith('file ')).length, lines.filter((line) => line === 'option framerate 100').length);
  const told = lines.filter((line) => line.startsWith('duration ')).reduce((sum, line) => sum + Number(line.slice(9)), 0);
  assert.ok(close(told, seconds, 1e-6));
});

test('--list names the moments in their order with their captions and starts nothing', () => {
  for (const language of LANGUAGES) {
    const listed = spawnSync(process.execPath, [tool, '--list', `--lang=${language}`], { encoding: 'utf8', timeout: 20000 });
    assert.equal(listed.status, 0, listed.stderr);
    const lines = listed.stdout.trim().split(/\r?\n/);
    const moments = outline(STORY);
    assert.equal(lines.length, moments.length + 1);
    moments.forEach((moment, place) => {
      assert.ok(lines[place].startsWith(`${moment.name} `), lines[place]);
      if (moment.caption !== null) assert.ok(lines[place].endsWith(said(caption(language, moment.caption))), lines[place]);
    });
    assert.match(lines.at(-1), /^\d+(\.\d+)? s in all$/);
  }
});

test('an unknown option or language is refused with the usage, and nothing is started', () => {
  for (const words of [['--lang=fr'], ['--shots=x'], ['--only=sketch'], ['extra']]) {
    const refused = spawnSync(process.execPath, [tool, ...words], { encoding: 'utf8', timeout: 20000 });
    assert.equal(refused.status, 1, words.join(' '));
    assert.match(refused.stdout + refused.stderr, /usage: node tools\/dev\/demo_gif\.mjs/, words.join(' '));
  }
});
