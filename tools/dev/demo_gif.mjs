// Makes the animated GIF that introduces the program (for the top of a README), from the page itself in a headless
// browser (Edge or Chrome): a sketch opened, the parts made with one button, a few notes fixed to another part by
// hand, Render again, and what that changed.
//
//   node tools/dev/demo_gif.mjs [--lang=ko|en|ja|all] [--out=temp/demo] [--reuse] [--list]
//
//   --lang   the language of the page and of the captions (ko when not given); all: the three, one after the other
//   --out    where everything goes: <out>/demo.<lang>.gif, and beside it <out>/<lang>/ with what it was made from:
//            plates/ (the pictures of the page, with places.json: where things are in them), frames/ (the frames,
//            with frames.txt, the list the encoder reads), stills/ (a frame of the finished GIF for each moment:
//            the one the story names, else the moment's longest); temp/demo of the repository when not given
//   --reuse  the frames and the GIF made again from the plates of an earlier run in <out> (no server is started;
//            the cameras worked out anew): for work on the story's times, captions, cameras and marks
//   --list   the story's moments in their order, each with its seconds and its caption in the language, then the
//            length of the whole; nothing is started
//
// How it is made. The page is driven as the manual's pictures are (tools/dev/manual_shots.mjs: a server of the
// program of its own on a free port of 127.0.0.1, a user's folder and copies of the sample pieces in a temporary
// folder, a window of 1600 x 900 in the dark theme), with twice the pixels, and a picture of the whole window (a
// plate) is taken at each state the story needs, together with the places of what the story points at (buttons,
// rows, notes, the menu), read from the page. The frames are then drawn on a stage (demo_stage.html, shown in
// the same browser): a plate under a camera that eases from one part of the window to another (into a part within
// it about the point that stays put; across a long way drawing back a little, so that the eye follows), with the
// pointer, arrows, rings and tags drawn over it and a caption in a bar below. Every moving frame is taken as a
// picture, ten a second; a frame in which nothing moves is taken once and held. ffmpeg (which must be on the
// PATH) makes the GIF in two passes, a palette of the frames and then the frames in that palette, each frame with
// its own time in hundredths of a second.
//
// What a plate shows is what the program did: the targets are auto-arrange's, the notes are chosen with the real
// mouse and fixed with the menu's own line, and the notes that change their part afterwards are those Render moved
// (the tool stops when Render moved none: the story would not be true). Only the layout is arranged between the
// plates, with the page's own borders (the score folded while the roll is looked at, and opened for its own
// moment), and the pointer, which a headless browser does not draw, is drawn by the stage where the real one was.
// The story's times are its own: a result is laid at once after its button is pressed, and the render's only
// when the camera is back on the roll, so that the same notes are seen before it and after it.
//
// No path of this computer is in a plate (the save folder's field is written as the manual's pictures write it,
// and a plate whose page still shows a path of the home folder, the temporary folder or the repository is not
// taken). Nor is the program's version: the label at the window's top right is the page's own, its words hidden
// for the picture only, its place kept so that nothing else moves (UNVERSIONED), so that a GIF does not look out
// of date at the next version. Every wait is for a condition, with a bound, ffmpeg's runs included; ffmpeg is
// looked for before anything is started. What the program's page complains of while the plates are taken, and
// what the stage complains of, each stops the run, said as whose it is. The server is ended at the end (also
// after a failure or Ctrl+C), and its port is asked whether anything still answers there. A GIF larger than
// LARGEST is said so, and the tool ends with status 1.

import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { TEXT } from '../../web/i18n.js';

// --- the picture ------------------------------------------------------------------------------------

// The window of the page (as the manual's pictures), the picture the camera fills, the caption's bar under it (the
// GIF is VIEW.width wide and VIEW.height + BAR high), and the seconds of a frame while something moves (a GIF
// counts hundredths of a second: 10 frames a second; every frame of a move redraws the whole picture, and the
// moves are most of the GIF's bytes).
export const WINDOW_BOX = Object.freeze([0, 0, 1600, 900]);
export const VIEW = Object.freeze({ width: 1000, height: 562 });
export const BAR = 54;
export const FRAME = 0.1;
export const LANGUAGES = ['ko', 'en', 'ja'];
// The largest GIF, in bytes: a page that shows it loads it whole.
export const LARGEST = 5 * 1024 * 1024;
const ASPECT = VIEW.width / VIEW.height;
const USAGE = 'usage: node tools/dev/demo_gif.mjs [--lang=ko|en|ja|all] [--out=temp/demo] [--reuse] [--list]';

const round = (value, digits = 2) => Math.round(value * 10 ** digits) / 10 ** digits;

// How far a move is after the part `p` (0..1) of its time: slow, fast, slow (half a cosine: gentle enough at the
// ends that each of a move's few frames moves visibly), the same from either end.
export function ease(p) {
  if (p <= 0) return 0;
  if (p >= 1) return 1;
  return (1 - Math.cos(Math.PI * p)) / 2;
}

// The camera's box the part `p` of the way from one box to another of the same shape ([x, y, width, height]):
//   - its width by equal ratios (so that a zoom looks even);
//   - where one box lies within the other, a zoom about the one point of the window that stays where it is on
//     the picture (the camera seems to move straight in or out, nothing drifts);
//   - else its middle goes straight from one middle to the other, and when the way is long beside the boxes the
//     camera draws back on the way (by up to half its width), so that the eye sees where it goes;
//   - kept within the window.
export function between(from, to, p) {
  if (p <= 0) return [...from];
  if (p >= 1) return [...to];
  const ratio = from[3] / from[2];
  const inside = (a, b) => a[0] >= b[0] - 0.5 && a[1] >= b[1] - 0.5 && a[0] + a[2] <= b[0] + b[2] + 0.5 && a[1] + a[3] <= b[1] + b[3] + 0.5;
  let width = from[2] * (to[2] / from[2]) ** p, x, y;
  if (Math.abs(to[2] - from[2]) > 1 && (inside(from, to) || inside(to, from))) {
    // (the point f with (f - from) / from's width = (f - to) / to's width)
    const fx = (from[0] * to[2] - to[0] * from[2]) / (to[2] - from[2]), fy = (from[1] * to[2] - to[1] * from[2]) / (to[2] - from[2]);
    x = fx - (fx - from[0]) * (width / from[2]);
    y = fy - (fy - from[1]) * (width / from[2]);
  } else {
    const way = Math.hypot(to[0] + to[2] / 2 - from[0] - from[2] / 2, to[1] + to[3] / 2 - from[1] - from[3] / 2);
    width *= 1 + Math.min(0.5, Math.max(0, way / Math.max(from[2], to[2]) - 0.5)) * Math.sin(Math.PI * p);
    width = Math.min(width, WINDOW_BOX[2], WINDOW_BOX[3] / ratio);
    x = from[0] + from[2] / 2 + (to[0] + to[2] / 2 - from[0] - from[2] / 2) * p - width / 2;
    y = from[1] + from[3] / 2 + (to[1] + to[3] / 2 - from[1] - from[3] / 2) * p - width * ratio / 2;
  }
  const height = width * ratio;
  x = Math.min(Math.max(x, WINDOW_BOX[0]), WINDOW_BOX[0] + WINDOW_BOX[2] - width);
  y = Math.min(Math.max(y, WINDOW_BOX[1]), WINDOW_BOX[1] + WINDOW_BOX[3] - height);
  return [round(x), round(y), round(width), round(height)];
}

// The box around some boxes (one box: itself).
export function around(boxes) {
  const list = typeof boxes[0] === 'number' ? [boxes] : boxes;
  const left = Math.min(...list.map((box) => box[0])), top = Math.min(...list.map((box) => box[1]));
  return [left, top, Math.max(...list.map((box) => box[0] + box[2])) - left, Math.max(...list.map((box) => box[1] + box[3])) - top];
}

// The camera's box for a thing (a box, or several): the smallest box of the picture's shape that holds it with
// `pad` pixels of room on every side, at least `least` wide, pushed back into the window where it would leave it;
// the window when it would be larger.
export function framed(target, { pad = 0, least = 0 } = {}) {
  const [x, y, w, h] = around(target);
  const width = Math.max(w + 2 * pad, (h + 2 * pad) * ASPECT, least);
  if (width >= WINDOW_BOX[2]) return [...WINDOW_BOX];
  const height = width / ASPECT;
  const left = Math.min(Math.max(0, x + w / 2 - width / 2), WINDOW_BOX[2] - width);
  const top = Math.min(Math.max(0, y + h / 2 - height / 2), WINDOW_BOX[3] - height);
  return [round(left, 1), round(top, 1), round(width, 1), round(height, 1)];
}

// --- the words --------------------------------------------------------------------------------------

// The captions, a line a moment, in the three languages, each written as that language is written. A word in
// braces is a control of the page, said as the page says it in that language (web/i18n.js) and drawn as a key.
// `title` and `line` are the last picture's.
export const CAPTIONS = {
  ko: {
    sketch: '모든 음이 트랙 하나에 뭉친 현악 스케치.',
    button: '{auto} 버튼을 한 번 누르면',
    parts: '악기를 고르고, 음을 파트별 트랙으로 나눕니다.',
    roll: '피아노 롤에서는 파트마다 색이 다릅니다.',
    hand: '고치고 싶은 곳은, 음 몇 개만 골라 다른 파트에 고정합니다.',
    render: '그리고 다시 {render}.',
    changed: '고정한 음은 그대로 있고, 앞뒤의 음들도 그 파트로 따라갑니다.',
    score: '나눈 결과는 악보로도 봅니다.',
    title: 'Strings Separator',
    line: 'MIDI 현악 스케치를 파트별 트랙으로. 내 컴퓨터에서, 브라우저로.',
  },
  en: {
    sketch: 'A string sketch with every note on one track.',
    button: 'Press {auto} once.',
    parts: 'It chooses the instruments and gives each part its own track.',
    roll: 'In the piano roll, each part has its own colour.',
    hand: 'To change something, choose a few notes and fix them to another part.',
    render: 'Then {render} again.',
    changed: 'The fixed notes stay put, and the notes around them follow them there.',
    score: 'The result can be read as a score too.',
    title: 'Strings Separator',
    line: 'From a MIDI string sketch to a track for each part. On your computer, in your browser.',
  },
  ja: {
    sketch: 'すべての音が1つのトラックにまとまった弦楽スケッチ。',
    button: '{auto} を1回押すと、',
    parts: '楽器を選び、ノートをパートごとのトラックに分けます。',
    roll: 'ピアノロールでは、パートごとに色が違います。',
    hand: '直したいところは、ノートをいくつか選んで別のパートに固定します。',
    render: 'そして、もう一度 {render}。',
    changed: '固定したノートはそのまま。前後のノートも、そのパートに移ります。',
    score: '結果は楽譜でも確認できます。',
    title: 'Strings Separator',
    line: 'MIDIの弦楽スケッチを、パートごとのトラックに。自分のPCで、ブラウザで。',
  },
};

// The controls a caption may name, by the page's keys.
const CONTROLS = { auto: 'auto', render: 'render' };

// A caption in a language as its parts: plain words, and { word } for a control's name as the page says it.
export function caption(language, key) {
  if (!CAPTIONS[language]) throw new Error(`no captions in ${language}`);
  const line = CAPTIONS[language][key];
  if (line === undefined) throw new Error(`no caption ${key} in ${language}`);
  return line.split(/(\{\w+\})/).filter((part) => part !== '').map((part) => {
    const named = /^\{(\w+)\}$/.exec(part);
    if (!named) return part;
    const word = TEXT[language][CONTROLS[named[1]]];
    if (word === undefined) throw new Error(`the caption ${key} in ${language} names {${named[1]}}, which is no control`);
    return { word };
  });
}

// A caption's parts as one line, a control's name in square brackets.
export const said = (parts) => parts.map((part) => (typeof part === 'string' ? part : `[${part.word}]`)).join('');

// --- the story --------------------------------------------------------------------------------------

// The notes fixed by hand: those the engine put on the viola alone that begin in this span of the first bar (in
// quarter notes from the piece's beginning), fixed to the second violin. And how many pictures the box drawn
// around them is seen in (one a frame of the drag).
export const PICK = Object.freeze({ from: 2, to: 3.5, on: 'va', onto: 'vn2' });
const DRAG = 6;

// The plates: the page's pictures the story is told with, by name.
export const PLATES = Object.freeze(['open', 'parts', ...Array.from({ length: DRAG }, (_, place) => `drag-${place + 1}`),
                                     'menu', 'menu-hover', 'fixed', 'rendered', 'score', 'end']);

// The places the story may name, in the window's pixels: a box [x, y, width, height], several boxes (a ring around
// each), or a point (a box without a size). The cameras (cam:…) are worked out from the others (cameras). The
// pointer comes into a picture at from:… and presses a button at press:…, near its lower right corner, where it
// hides none of the button's words; menu-point is where it presses the menu's line, at its left end.
export const PLACES = Object.freeze([
  'window', 'source', 'auto', 'from:auto', 'press:auto', 'rows', 'part:1', 'part:2', 'part:3', 'part:4', 'roll', 'keys',
  'tag:vn1', 'tag:va', 'tag:vc', 'drag:from', 'drag:to', 'chosen', 'menu', 'menu-line', 'menu-point', 'fixed', 'tag:fixed',
  'render', 'from:render', 'press:render', 'moved', 'tag:moved', 'score',
  'cam:press', 'cam:rows', 'cam:roll', 'cam:menu', 'cam:render', 'cam:score',
]);

// The camera's box of the picture's shape, `width` wide, from that left and top, pushed back into the window.
function at(left, top, width) {
  const height = width / ASPECT;
  return [round(Math.min(Math.max(0, left), WINDOW_BOX[2] - width), 1), round(Math.min(Math.max(0, top), WINDOW_BOX[3] - height), 1),
          round(width, 1), round(height, 1)];
}

// The cameras' boxes, from the places the page gave: auto-arrange's button, with the tracks' lanes under it that
// fill when it is pressed; the rows from the ruler down, with the first bars of their lanes; the roll from its
// keys on, as high as it is; the chosen notes with their menu; Render; the score from its left edge on, as high
// as it is.
export function cameras(places) {
  const { auto, rows, roll, keys, chosen, menu, render, score } = places;
  return {
    // (the button at three fifths of the way across: the pointer comes from its lower right)
    'cam:press': at(auto[0] + auto[2] / 2 - 680 * 0.6, 0, 680),
    'cam:rows': at(rows[0], rows[1] - 2, 880),
    'cam:roll': framed([keys[0], roll[1], roll[3] * ASPECT, roll[3]]),
    'cam:menu': framed([chosen, menu], { pad: 34, least: 470 }),
    'cam:render': framed(render, { pad: 20, least: 540 }),
    'cam:score': framed([score[0], score[1], score[3] * ASPECT, score[3]]),
  };
}

// The story: its moments in order, each with the key of its caption (null: none) and its steps. A step lasts
// `seconds` (none: it only sets things) and may say:
//   plate      the plate shown from now on
//   plates     the plates shown one after the other, evenly, while the step lasts
//   camera     the place the camera eases to (without seconds: is at)
//   fade       { plate, camera, title }: the picture fades to another plate under another camera (title: the
//              last picture's name and line come with it)
//   marks      what is drawn over the picture from now on, instead of what was: { ring: place, pad } a frame
//              around a place (around each box of several), { arrow: place, from } an arrow at a place from a side
//              (t, b, l, r, tl, tr, bl, br), { label: place, text, track } a tag in a track's colour (text: the
//              instrument whose row's name it says)
//   pointer    the place the pointer eases to (its middle), or is put at; null: no pointer
//   press      the pointer presses, while the step lasts
//   still      the moment's still is the frame that comes next (without it: the moment's longest frame)
// A step with seconds in which nothing of this moves is a hold: one frame.
const PARTS = ['part:1', 'part:2', 'part:3', 'part:4'];
export const STORY = [
  { name: 'sketch', caption: 'sketch', steps: [
    { plate: 'open', camera: 'window' },
    { seconds: 0.9 },
    { marks: [{ ring: 'source' }], still: true },
    { seconds: 2.9 },
  ] },
  { name: 'button', caption: 'button', steps: [
    { marks: [] },
    { seconds: 0.7, camera: 'cam:press' },
    { marks: [{ arrow: 'auto', from: 'br' }], still: true },
    { seconds: 0.7 },
    { marks: [], pointer: 'from:auto' },
    { seconds: 0.5, pointer: 'press:auto' },
    { seconds: 0.2 },
    { seconds: 0.3, press: true },
    { plate: 'parts', pointer: null },
    { seconds: 1.2 },
  ] },
  { name: 'parts', caption: 'parts', steps: [
    { seconds: 0.7, camera: 'cam:rows' },
    { seconds: 0.2 },
    ...PARTS.flatMap((_, place) => [{ marks: PARTS.slice(0, place + 1).map((part) => ({ ring: part })) }, { seconds: 0.35 }]),
    { still: true },
    { seconds: 1.4 },
  ] },
  { name: 'roll', caption: 'roll', steps: [
    { marks: [] },
    { seconds: 0.7, camera: 'cam:roll' },
    { seconds: 0.2 },
    { marks: [{ label: 'tag:vn1', text: 'vn1', track: 1 }, { label: 'tag:va', text: 'va', track: 3 }, { label: 'tag:vc', text: 'vc', track: 4 }] },
    { seconds: 2.3 },
  ] },
  { name: 'hand', caption: 'hand', steps: [
    { marks: [], pointer: 'cam:menu' },
    { seconds: 0.6, camera: 'cam:menu', pointer: 'drag:from' },
    { seconds: FRAME * DRAG, pointer: 'drag:to', plates: PLATES.filter((name) => name.startsWith('drag-')) },
    { plate: 'menu' },
    { seconds: 0.6 },
    { seconds: 0.5, pointer: 'menu-point' },
    { plate: 'menu-hover', marks: [{ arrow: 'menu-line', from: 'r' }], still: true },
    { seconds: 0.9 },
    { seconds: 0.3, press: true },
    { plate: 'fixed', marks: [{ ring: 'fixed', pad: 3 }, { label: 'tag:fixed', text: 'vn2', track: 2 }], pointer: null },
    { seconds: 1.5 },
  ] },
  { name: 'render', caption: 'render', steps: [
    { marks: [] },
    { seconds: 0.7, camera: 'cam:render' },
    { marks: [{ arrow: 'render', from: 'br' }], still: true },
    { seconds: 0.6 },
    { marks: [], pointer: 'from:render' },
    { seconds: 0.5, pointer: 'press:render' },
    { seconds: 0.2 },
    { seconds: 0.3, press: true },
    { pointer: null },
  ] },
  // (the camera comes back to the roll before the render's result is laid: the same notes before and after)
  { name: 'changed', caption: 'changed', steps: [
    { seconds: 0.7, camera: 'cam:roll' },
    { marks: [{ ring: 'fixed', pad: 3 }] },
    { seconds: 0.7 },
    { seconds: 0.3, fade: { plate: 'rendered', camera: 'cam:roll' } },
    { marks: [{ ring: 'moved', pad: 2 }, { label: 'tag:moved', text: 'vn2', track: 2 }], still: true },
    { seconds: 2 },
    { marks: [{ label: 'tag:moved', text: 'vn2', track: 2 }] },
    { seconds: 0.8 },
  ] },
  { name: 'score', caption: 'score', steps: [
    { marks: [] },
    { seconds: 0.3, fade: { plate: 'score', camera: 'cam:score' } },
    { seconds: 2.4 },
  ] },
  { name: 'end', caption: null, steps: [
    { seconds: 0.3, fade: { plate: 'end', camera: 'window', title: true } },
    { seconds: 3.2 },
  ] },
];

// How many frames a step has and how long each is: a step in which something moves has a frame every FRAME
// seconds, any other is one frame of its seconds (in hundredths, as a GIF counts them); a step without seconds
// has none.
const moves = (step) => step.camera !== undefined || step.pointer !== undefined || step.press || step.plates || step.fade;
function framesOf(step) {
  const seconds = step.seconds ?? 0;
  if (seconds <= 0) return { count: 0, each: 0 };
  return moves(step) ? { count: Math.max(1, Math.round(seconds / FRAME)), each: FRAME } : { count: 1, each: round(seconds) };
}

// The story's moments without their frames: [{ name, caption, seconds }] (what --list prints).
export function outline(story) {
  return story.map(({ name, caption: key = null, steps }) => ({
    name, caption: key,
    seconds: steps.reduce((sum, step) => { const { count, each } = framesOf(step); return sum + count * each; }, 0),
  }));
}

// The story as frames, with the places it names (name -> box, boxes or point):
//   frames   [{ seconds, moment, caption, layers: [{ plate, camera, opacity }], marks, pointer: { at, down } | null,
//            title }]: what the stage draws and for how long; layers: the plate under its camera, and over it,
//            while the picture fades, the next under its own; title: how much of the last picture's name shows (0..1).
//            Frames that follow each other and show the same are one.
//   moments  [{ name, caption, from, seconds, still }]: `from` its first frame, `still` the frame its still is
//            taken of
//   seconds  of the whole
// It throws on a place the story names and `places` has not, by its name.
export function timeline(story, places) {
  const placeOf = (key) => {
    if (places[key] === undefined) throw new Error(`the story names the place ${key}, which nobody gave`);
    return places[key];
  };
  const boxOf = (key) => around(placeOf(key));
  const middle = (key) => { const [x, y, w, h] = boxOf(key); return [round(x + w / 2), round(y + h / 2)]; };
  const marked = (mark) => {
    if (mark.ring !== undefined) {
      const at = placeOf(mark.ring);
      return (typeof at[0] === 'number' ? [at] : at).map((box) => ({ kind: 'ring', at: [...box], pad: mark.pad ?? 4 }));
    }
    if (mark.arrow !== undefined) return [{ kind: 'arrow', at: boxOf(mark.arrow), from: mark.from ?? 'br' }];
    if (mark.label !== undefined) return [{ kind: 'label', at: boxOf(mark.label), text: mark.text, track: mark.track }];
    throw new Error(`a mark is a ring, an arrow or a label, not ${JSON.stringify(mark)}`);
  };

  const frames = [], moments = [];
  const now = { plate: null, camera: null, marks: [], pointer: null, title: 0 };
  const push = (moment, key, seconds, more = {}) => {
    if (now.plate === null || now.camera === null) throw new Error(`the moment ${moment} has no picture or no camera yet`);
    const frame = { seconds, moment, caption: key, layers: [{ plate: now.plate, camera: [...now.camera], opacity: 1 }],
                    marks: now.marks, pointer: now.pointer && { at: [...now.pointer], down: 0 }, title: now.title, ...more };
    const last = frames.at(-1);
    const same = last && JSON.stringify({ ...last, seconds: 0 }) === JSON.stringify({ ...frame, seconds: 0 });
    if (same) last.seconds = round(last.seconds + seconds);
    else frames.push(frame);
  };

  for (const { name, caption: key = null, steps } of story) {
    const from = frames.length, before = frames.reduce((sum, frame) => sum + frame.seconds, 0);
    // (a moment whose first frame is one with the last of the moment before begins at the next frame)
    let first = null, still = null, stillNext = false;
    for (const step of steps) {
      if (step.still) stillNext = true;
      if (step.plate !== undefined) now.plate = step.plate;
      if (step.marks !== undefined) now.marks = step.marks.flatMap(marked);
      const { count, each } = framesOf(step);
      const camera = step.camera === undefined ? null : [...placeOf(step.camera)];
      const pointer = step.pointer === undefined || step.pointer === null ? null : middle(step.pointer);
      const fade = step.fade ? { plate: step.fade.plate, camera: [...placeOf(step.fade.camera)], title: step.fade.title ? 1 : 0 } : null;
      const began = { camera: now.camera, pointer: now.pointer, title: now.title };
      for (let at = 1; at <= count; at++) {
        const p = ease(at / count);
        const more = {};
        if (camera) now.camera = began.camera ? between(began.camera, camera, p) : camera;
        if (pointer) now.pointer = began.pointer ? [round(began.pointer[0] + (pointer[0] - began.pointer[0]) * p), round(began.pointer[1] + (pointer[1] - began.pointer[1]) * p)] : pointer;
        if (step.plates) now.plate = step.plates[Math.min(step.plates.length - 1, Math.floor(((at - 1) * step.plates.length) / count))];
        if (step.press && now.pointer) more.pointer = { at: [...now.pointer], down: round(1 - at / count) };
        if (fade && at < count) {
          more.layers = [{ plate: now.plate, camera: [...now.camera], opacity: 1 }, { plate: fade.plate, camera: fade.camera, opacity: round(p, 3) }];
          more.marks = [];
          more.pointer = null;
          more.title = round(began.title + (fade.title - began.title) * p, 3);
        }
        if (fade && at === count) Object.assign(now, { plate: fade.plate, camera: fade.camera, marks: [], pointer: null, title: fade.title });
        if (first === null) first = frames.length;
        push(name, key, each, more);
        if (stillNext) [still, stillNext] = [frames.length - 1, false];
      }
      // (what a step without frames sets, or leaves at its end)
      if (count === 0) {
        if (camera) now.camera = camera;
        if (fade) Object.assign(now, { plate: fade.plate, camera: fade.camera, marks: [], pointer: null, title: fade.title });
      }
      if (step.pointer !== undefined && (count === 0 || step.pointer === null)) now.pointer = pointer;
    }
    const after = frames.reduce((sum, frame) => sum + frame.seconds, 0);
    const begins = Math.min(from, frames.length - 1);
    if (still === null) {
      still = begins;
      for (let place = begins; place < frames.length; place++) if (frames[place].seconds > frames[still].seconds) still = place;
    }
    moments.push({ name, caption: key, from: begins, seconds: round(after - before), still });
  }
  return { frames, moments, seconds: round(frames.reduce((sum, frame) => sum + frame.seconds, 0)) };
}

// The list ffmpeg's concat reader is given: every frame's file (fileOf(place)) with its seconds, and the last
// file once more (the reader gives the last entry no time of its own). Each picture is read at 100 frames a
// second, so that its times are kept in hundredths, as a GIF keeps them (at the reader's own 25 a second, a
// frame of a tenth of a second became 0.08 or 0.12 by turns: a move jittered).
export function concatList(frames, fileOf) {
  const lines = ['ffconcat version 1.0'];
  const file = (place) => [`file '${fileOf(place)}'`, 'option framerate 100'];
  frames.forEach((frame, place) => lines.push(...file(place), `duration ${frame.seconds.toFixed(2)}`));
  lines.push(...file(frames.length - 1));
  return `${lines.join('\n')}\n`;
}

// Where a tag goes: above or below the first of the part's own notes (`own`, boxes in the order they are tried)
// where a box of `size` ([width, height]), `gap` pixels from the note, lies inside `room` and over none of `taken`
// (every note's box). The tag's box; null when there is no such place.
export function tagSpot(own, taken, size, room, gap = 7) {
  const over = (a, b) => a[0] < b[0] + b[2] + 3 && b[0] < a[0] + a[2] + 3 && a[1] < b[1] + b[3] + 3 && b[1] < a[1] + a[3] + 3;
  for (const note of own) {
    const x = note[0] + note[2] / 2 - size[0] / 2;
    for (const y of [note[1] - gap - size[1], note[1] + note[3] + gap]) {
      const spot = [round(x, 1), round(y, 1), size[0], size[1]];
      const inside = spot[0] >= room[0] && spot[1] >= room[1] && spot[0] + spot[2] <= room[0] + room[2] && spot[1] + spot[3] <= room[1] + room[3];
      if (inside && !taken.some((box) => over(spot, box))) return spot;
    }
  }
  return null;
}

// --- the page: the plates and the places ------------------------------------------------------------

// (what follows is loaded only when the tool runs: the tests of the story need no browser)
let tools = null;
async function loadTools() {
  const [browser, machinery, shots] = await Promise.all([import('./browser.mjs'), import('./smoke/machinery.mjs'), import('./manual_shots.mjs')]);
  tools = { ...browser, ...machinery, CONCEAL: shots.CONCEAL };
}

const SIZE = Object.freeze({ width: WINDOW_BOX[2], height: WINDOW_BOX[3] });
// How many of the picture's pixels a pixel of the page (and of the stage) is drawn with: the plates are enlarged
// by the camera, and the frames are made smaller by the encoder, which smooths them.
const DENSITY = 2;
// How many bars lie across the roll in the plates.
const BARS = 8;

let page = null; // the page (browser.mjs)
let server = null; // the server the page works with ({ base, stop, said })

const run = (expression) => page.evaluate(expression);
async function waitFor(condition, seconds, what) {
  if (!(await run(`until(() => (${condition}), ${seconds})`))) throw new Error(`${what} (waited ${seconds} s)`);
}
const message = () => run(`({ text: document.getElementById('message').textContent, kind: document.getElementById('message').className })`);
// An element's box in the window, or the box around several; `inside`: only what is seen of it within that element.
const boxOf = (selectors, inside = null) => run(`(() => {
  const boxes = ${JSON.stringify([selectors].flat())}.map((selector) => {
    const element = document.querySelector(selector);
    if (!element) throw new Error('the page has no ' + selector);
    return element.getBoundingClientRect();
  });
  let left = Math.min(...boxes.map((b) => b.left)), top = Math.min(...boxes.map((b) => b.top));
  let right = Math.max(...boxes.map((b) => b.right)), bottom = Math.max(...boxes.map((b) => b.bottom));
  const within = ${JSON.stringify(inside)} && document.querySelector(${JSON.stringify(inside)}).getBoundingClientRect();
  if (within) [left, top, right, bottom] = [Math.max(left, within.left), Math.max(top, within.top), Math.min(right, within.right), Math.min(bottom, within.bottom)];
  return [left, top, right - left, bottom - top].map((value) => Math.round(value * 10) / 10);
})()`);
// The result notes the roll shows that begin before `ticks`, each with its box in the window:
// [{ id, tick, dur, pitch, targets, box }], in the order of their ticks and pitches.
const rollNotes = (ticks) => run(`(async () => {
  const { noteBox } = await import('/geometry.js');
  const S = separator.S, at = document.getElementById('roll').getBoundingClientRect();
  return separator.roll.shown().results.filter((note) => note.tick < ${ticks}).map((note) => {
    const box = noteBox(note, S.view, S.roll);
    return { id: note.id, tick: note.tick, dur: note.dur, pitch: note.pitch, targets: note.targets,
             box: [at.left + box.x, at.top + box.y, box.w, box.h].map((value) => Math.round(value * 10) / 10) };
  }).sort((a, b) => a.tick - b.tick || a.pitch - b.pitch);
})()`);
// The roll and the rows showing BARS bars from the piece's beginning; with `low` and `high`, those pitches up and down.
const showBars = (low = null, high = null) => run(`(async () => {
  const { fitPitch } = await import('/geometry.js'), { scrollToTick } = await import('/app.js');
  const S = separator.S, roll = document.getElementById('roll');
  S.view.pxPerTick = roll.clientWidth / (S.doc.ppq * 4 * ${BARS});
  if (${low} !== null) S.roll = fitPitch(${low}, ${high}, roll.clientHeight);
  scrollToTick(0);
  await drawn();
  separator.roll.draw();
  await drawn();
})()`);
// A border between the panes dragged by the mouse as a hand drags it (as the manual's pictures do): #split sizes
// the rows, #split-score the score (0 folds it).
async function paneTo(border, height) {
  const pane = border === 'split' ? 'tracks' : 'score-row', sign = border === 'split' ? 1 : -1;
  const at = await run(`(() => { const split = document.getElementById(${JSON.stringify(border)}).getBoundingClientRect(), pane = document.getElementById(${JSON.stringify(pane)});
    return { x: split.left + split.width / 2, y: split.top + split.height / 2, height: pane.hidden ? 0 : pane.getBoundingClientRect().height }; })()`);
  const toY = Math.max(1, Math.min(SIZE.height - 1, at.y + sign * (height - at.height)));
  await page.mouse('down', at.x, at.y);
  for (let move = 1; move <= 5; move++) await page.mouse('move', at.x, at.y + ((toY - at.y) * move) / 5);
  await page.mouse('up', at.x, toY);
  await run('(async () => { await drawn(); await drawn(); })()');
}
// The pointer put where it shows nothing, and no help balloon left.
async function away() {
  await page.move(SIZE.width - 5, SIZE.height - 5);
  await waitFor("document.getElementById('balloon').hidden", 3, 'a help balloon stays');
}
// The element `selector` pressed with the real mouse at the point [x, y] of the window, where the stage draws the
// pointer pressing it (it throws, pressing nothing, when the point is not on it).
async function pressHere(selector, [x, y]) {
  const on = await run(`(() => { const top = document.elementFromPoint(${x}, ${y}), it = document.querySelector(${JSON.stringify(selector)}); return !!top && it.contains(top); })()`);
  if (!on) throw new Error(`the point ${x}, ${y} is not on ${selector}`);
  await page.move(x, y);
  await page.mouse('down', x, y);
  await page.mouse('up', x, y);
}

// The program's version label (top right of the window) blanked for the picture: its words hidden, its place kept,
// so that nothing else of the window moves. Whether it is hidden now.
const UNVERSIONED = `(() => {
  const label = document.getElementById('version');
  label.style.visibility = 'hidden';
  return getComputedStyle(label).visibility === 'hidden';
})()`;

// The page's plates taken into `folder` in a language, and what the story needs of them:
// { places, names, facts }: the places (PLACES), the names of the targets' rows by instrument, and what was fixed
// and what the render moved (for whoever reads the run).
async function capture(language, folder) {
  const { firstVisit, freshScratch, piece, CONCEAL } = tools;
  fs.rmSync(folder, { recursive: true, force: true });
  fs.mkdirSync(folder, { recursive: true });
  const places = { window: [...WINDOW_BOX] };
  const heard = page.complaints.length; // (what the page complained of before: not this language's)
  const plate = async (name) => {
    const leaked = await run(CONCEAL());
    if (leaked) throw new Error(`the page shows a path of this computer (${leaked})`);
    if (!(await run(UNVERSIONED))) throw new Error(`the version label could not be blanked for the plate ${name}`);
    if (!(await run("document.getElementById('balloon').hidden"))) throw new Error(`a help balloon shows in the plate ${name}`);
    await page.shot(path.join(folder, `${name}.png`));
  };

  // a first visit: nothing kept, the copies of the pieces and nothing else, the page in the language, dark
  await run('window.separator?.keeping?.quiet()').catch(() => {});
  freshScratch();
  await page.size(SIZE.width, SIZE.height, { scale: DENSITY });
  await firstVisit(page, server.base, { language, ...SIZE });
  await waitFor("document.getElementById('engine').options.length > 0 && document.documentElement.dataset.musicFont !== undefined", 30, 'the page did not hear from its server, or the music font did not come');
  for (const [control, key] of Object.entries(CONTROLS)) {
    const shown = await run(`document.getElementById(${JSON.stringify(control)}).textContent`);
    if (shown !== TEXT[language][key]) throw new Error(`the page names #${control} "${shown}", the captions "${TEXT[language][key]}"`);
  }

  // the sketch, opened by the copy's path
  await run(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  if ((await run('separator.S.file?.name ?? null')) !== path.basename(piece('sketch'))) throw new Error(`the sketch did not open: ${JSON.stringify(await message())}`);
  await showBars();
  await waitFor('separator.score.said() === null', 20, 'the score of the sketch does not read');
  await away();
  await plate('open');
  places.auto = await boxOf('#auto');
  // (the source's row, with its lane: every note is there)
  places.source = await boxOf('#tracks .row.source', '#tracks');
  // (the pointer near the lower right corner of a button, and coming to it from below on the right)
  const pressAt = ([x, y, w, h]) => [round(x + w - 9, 1), round(y + h - 7, 1), 0, 0];
  places['press:auto'] = pressAt(places.auto);
  places['from:auto'] = [places.auto[0] + places.auto[2] + 110, places.auto[1] + 170, 0, 0];

  // auto-arrange; then the score folded, so that the roll is high, and the pitches of the first bars up and down
  await pressHere('#auto', places['press:auto']);
  await waitFor('separator.S.busy === null', 240, 'auto-arrange did not end');
  if ((await message()).kind !== 'good') throw new Error(`after auto-arrange the message line says "${(await message()).text}"`);
  const targets = await run('separator.S.project.targets.map((target) => ({ id: target.id, instrument: target.instrument }))');
  if (targets.slice(0, 4).map((one) => one.instrument).join() !== 'vn1,vn2,va,vc') throw new Error(`auto-arrange made ${targets.map((one) => one.instrument).join()}, not the quartet the story tells of`);
  const idOf = Object.fromEntries(targets.map((one) => [one.instrument, one.id]));
  const names = Object.fromEntries(await Promise.all(targets.map(async (one) => [one.instrument, await run(`document.querySelector('#tracks .row[data-key="t:${one.id}"] .name').textContent`)])));
  await paneTo('split-score', 0);
  const ppq = await run('separator.S.doc.ppq'), bar = ppq * 4;
  const early = (await rollNotes(bar * 5)).map((note) => note.pitch);
  await showBars(Math.min(...early), Math.max(...early));
  await away();
  await plate('parts');
  // (the ruler's left part and the rows under it, as wide as that left part: the rows' names and controls)
  const [rowsFrom, rowsTop, , rowsHigh] = await boxOf(['#ruler-row .left', '#tracks']);
  places.rows = [rowsFrom, rowsTop, (await boxOf('#ruler-row .left'))[2], rowsHigh];
  for (const [place, instrument] of ['vn1', 'vn2', 'va', 'vc'].entries()) {
    const row = `#tracks .row[data-key="t:${idOf[instrument]}"]`;
    places[`part:${place + 1}`] = await boxOf([`${row} .number`, `${row} .name`], '#tracks');
  }
  places.roll = await boxOf('#roll');
  places.keys = await boxOf('#keys');

  // the notes to fix: the viola's own in the span of PICK; the box that chooses them and no other
  const before = await rollNotes(bar * BARS);
  const alone = (note, instrument) => note.targets.length === 1 && note.targets[0] === idOf[instrument];
  const picked = before.filter((note) => alone(note, PICK.on) && note.tick >= ppq * PICK.from && note.tick < ppq * PICK.to);
  if (picked.length < 2) throw new Error(`only ${picked.length} notes of the ${PICK.on} begin in the span the story fixes`);
  const chosen = around(picked.map((note) => note.box));
  const from = [Math.round(chosen[0] - 11), Math.round(chosen[1] - 13)], to = [Math.round(chosen[0] + chosen[2] + 7), Math.round(chosen[1] + chosen[3] + 13)];
  places.chosen = chosen;
  places['drag:from'] = [...from, 0, 0];
  places['drag:to'] = [...to, 0, 0];
  await page.mouse('down', from[0], from[1]);
  for (let step = 1; step <= DRAG; step++) {
    const p = ease(step / DRAG);
    await page.mouse('move', Math.round(from[0] + (to[0] - from[0]) * p), Math.round(from[1] + (to[1] - from[1]) * p));
    await run('drawn()');
    await plate(`drag-${step}`);
  }
  await page.mouse('up', to[0], to[1]);
  await waitFor("separator.S.box === null && !document.getElementById('menu').hidden", 3, 'the menu of the chosen notes did not come');
  const ids = picked.map((note) => note.id);
  const got = await run('[...separator.S.chosen]');
  if ([...got].sort().join() !== [...ids].sort().join()) throw new Error(`the box chose ${got.join(', ')}, not ${ids.join(', ')}`);
  await plate('menu');
  places.menu = await boxOf('#menu');

  // the menu's line that fixes them to the second violin: the pointer on it, then pressed
  const line = await run(`[...document.querySelectorAll('#menu button')].findIndex((button) => button.textContent === ${JSON.stringify(TEXT[language]['menu.fix'])}.replace('{track}', ${JSON.stringify(`T${targets.findIndex((one) => one.instrument === PICK.onto) + 1}`)}).replace('{instrument}', ${JSON.stringify(TEXT[language][`instrument.${PICK.onto}`])}))`);
  if (line < 0) throw new Error(`the menu has no line that fixes to the ${PICK.onto}`);
  const lineIs = `#menu button:nth-child(${line + 1})`;
  places['menu-line'] = await boxOf(lineIs);
  // (the pointer on the line's left end, over its colour, where it hides none of its words; pressed there)
  const point = [Math.round(places['menu-line'][0] + 9), Math.round(places['menu-line'][1] + places['menu-line'][3] / 2)];
  places['menu-point'] = [...point, 0, 0];
  await page.move(...point);
  await run('drawn()');
  if (!(await run(`document.elementFromPoint(${point[0]}, ${point[1]})?.closest('#menu button') === document.querySelector(${JSON.stringify(lineIs)})`))) throw new Error('the pointer is not on the menu\'s line');
  await plate('menu-hover');
  const fixWords = await run(`document.querySelector(${JSON.stringify(lineIs)}).textContent`);
  await pressHere(lineIs, point);
  await waitFor(`${JSON.stringify(ids)}.every((id) => (separator.S.project.manual[id] ?? []).join() === ${JSON.stringify(idOf[PICK.onto])})`, 5, 'the notes were not fixed');
  await page.key('Escape');
  await away();
  await run('drawn()');
  await plate('fixed');
  places.fixed = (await rollNotes(bar * BARS)).filter((note) => ids.includes(note.id)).map((note) => note.box);
  places.render = await boxOf('#render');
  places['press:render'] = pressAt(places.render);
  places['from:render'] = [places.render[0] + places.render[2] + 150, places.render[1] + 150, 0, 0];
  if (await run("document.getElementById('render').disabled")) throw new Error('Render is off after the notes were fixed');
  const placedBefore = await run('JSON.parse(JSON.stringify(separator.S.project.placement))');

  // Render: the notes it moves besides those fixed
  await pressHere('#render', places['press:render']);
  await waitFor('separator.S.busy === null', 240, 'the render did not end');
  if ((await message()).kind !== 'good') throw new Error(`after Render the message line says "${(await message()).text}"`);
  await away();
  await run('drawn()');
  await plate('rendered');
  const placedAfter = await run('JSON.parse(JSON.stringify(separator.S.project.placement))');
  const movedIds = Object.keys(placedAfter).filter((id) => !ids.includes(id) && JSON.stringify(placedAfter[id]) !== JSON.stringify(placedBefore[id]));
  const after = await rollNotes(bar * BARS);
  const cameraRoll = cameras({ ...places, menu: places.menu, score: [0, 0, 1, 1] })['cam:roll'];
  const seen = (box) => box[0] >= cameraRoll[0] && box[0] + box[2] <= cameraRoll[0] + cameraRoll[2];
  const moved = after.filter((note) => movedIds.includes(note.id) && seen(note.box));
  if (moved.length === 0) throw new Error(`Render moved ${movedIds.length} other notes, none of them where the story looks: its moment "changed" would not be true`);
  const ways = [...new Set(movedIds.map((id) => `${placedBefore[id].join('+')} to ${placedAfter[id].join('+')}`))];
  places.moved = moved.map((note) => note.box);

  // the tags: each above or below a note of its part where it covers no note (their size is the stage's, in the
  // window's pixels under the camera they are seen with)
  const tag = (label, camera) => [(label.length * 9.5 + 22) * (camera[2] / VIEW.width), 27 * (camera[2] / VIEW.width)];
  const longest = (notes) => [...notes].sort((a, b) => b.dur - a.dur || a.tick - b.tick).map((note) => note.box);
  const room = [cameraRoll[0] + 60, cameraRoll[1] + 6, cameraRoll[2] - 70, cameraRoll[3] - 12];
  const beforeIn = before.filter((note) => seen(note.box)), afterIn = after.filter((note) => seen(note.box));
  for (const instrument of ['vn1', 'va', 'vc']) {
    // (not among the notes the hand will choose: the tag is gone by then, but the eye is led there)
    const own = beforeIn.filter((note) => alone(note, instrument) && note.tick >= bar);
    places[`tag:${instrument}`] = tagSpot(longest(own), beforeIn.map((note) => note.box), tag(names[instrument], cameraRoll), room);
  }
  places['tag:moved'] = tagSpot(longest(moved.filter((note) => note.tick >= bar)), afterIn.map((note) => note.box), tag(names[PICK.onto], cameraRoll), room);
  const cameraMenu = cameras({ ...places, score: [0, 0, 1, 1] })['cam:menu'];
  places['tag:fixed'] = tagSpot([chosen], beforeIn.map((note) => note.box), tag(names[PICK.onto], cameraMenu), cameraMenu);
  for (const name of ['tag:vn1', 'tag:va', 'tag:vc', 'tag:moved', 'tag:fixed']) if (!places[name]) throw new Error(`no free place for the ${name}`);

  // the score, as high as it can be (the rows at one row's height, the roll at its least)
  await paneTo('split', 90);
  await paneTo('split-score', SIZE.height);
  await showBars();
  await waitFor('separator.score.said() === null', 20, 'the score does not read');
  await away();
  await plate('score');
  places.score = await boxOf('#score-row');

  // the last picture: the panes as the page lays them out by itself after auto-arrange
  await paneTo('split', 336);
  await paneTo('split-score', 224);
  await showBars(Math.min(...early), Math.max(...early));
  await waitFor('separator.score.said() === null', 20, 'the score does not read');
  await away();
  await plate('end');

  const complained = page.complaints.slice(heard);
  if (complained.length) throw new Error(`the program's page complained while its plates were taken: ${complained.join('; ')}`);
  Object.assign(places, cameras(places));
  const missing = PLACES.filter((name) => places[name] === undefined);
  if (missing.length) throw new Error(`the places ${missing.join(', ')} were not found`);
  const facts = { piece: path.basename(piece('sketch')), targets: targets.map((one) => `${names[one.instrument] ?? one.instrument} (${one.instrument})`),
                  fixed: picked.map((note) => ({ id: note.id, beat: note.tick / ppq, pitch: note.pitch })), fixedWith: fixWords,
                  moved: movedIds.length, movedInView: moved.length, ways,
                  movedNotes: after.filter((note) => movedIds.includes(note.id)).map((note) => ({ id: note.id, beat: note.tick / ppq, pitch: note.pitch })) };
  fs.writeFileSync(path.join(folder, 'places.json'), `${JSON.stringify({ language, places, names, facts }, null, 1)}\n`);
  return { places, names, facts };
}

// --- the stage: the frames, and the GIF -------------------------------------------------------------

const stageFile = fileURLToPath(new URL('./demo_stage.html', import.meta.url));

// The longest an ffmpeg run may take, in seconds (a GIF is made in a few).
const FFMPEG_SECONDS = 300;

// ffmpeg run with these words (ended when it takes longer than `seconds`); what it said when it failed.
function ffmpeg(words, cwd, seconds = FFMPEG_SECONDS) {
  const ran = spawnSync('ffmpeg', ['-hide_banner', '-loglevel', 'error', '-y', ...words], { cwd, encoding: 'utf8', timeout: seconds * 1000 });
  if (ran.error?.code === 'ETIMEDOUT') throw new Error(`ffmpeg did not end within ${seconds} s, and was ended: ffmpeg ${words.join(' ')}`);
  if (ran.error) throw new Error(`ffmpeg could not be started (${ran.error.code ?? ran.error.message}): it must be on the PATH`);
  if (ran.status !== 0) throw new Error(`ffmpeg ${words.join(' ')}:\n${ran.stderr.slice(-800)}`);
}

// The frames of the story drawn on the stage from the plates in <folder>/plates and taken into <folder>/frames;
// the GIF made of them into `gif`; a still of each moment into <folder>/stills. Gives back what was made.
async function compose(language, folder, gif, { places, names }) {
  const { frames, moments, seconds } = timeline(STORY, places);
  const framesFolder = path.join(folder, 'frames'), stills = path.join(folder, 'stills');
  for (const made of [framesFolder, stills]) {
    fs.rmSync(made, { recursive: true, force: true });
    fs.mkdirSync(made, { recursive: true });
  }
  const plates = Object.fromEntries(PLATES.map((name) => [name, pathToFileURL(path.join(folder, 'plates', `${name}.png`)).href]));
  for (const name of PLATES) if (!fs.existsSync(path.join(folder, 'plates', `${name}.png`))) throw new Error(`the plate ${name} is not in ${path.join(folder, 'plates')}`);

  await page.size(VIEW.width, VIEW.height + BAR, { scale: DENSITY });
  const heard = page.complaints.length; // (what was complained of before: the program's page's, not the stage's)
  await page.go(pathToFileURL(stageFile).href, 0.3);
  await run(`stage.begin(${JSON.stringify({ view: VIEW, bar: BAR, window: WINDOW_BOX, language, plates })})`);
  const fileOf = (place) => `f${String(place + 1).padStart(4, '0')}.png`;
  for (const [place, frame] of frames.entries()) {
    const drawn = { ...frame, caption: frame.caption === null ? null : caption(language, frame.caption),
                    marks: frame.marks.map((mark) => (mark.kind === 'label' ? { ...mark, text: names[mark.text] } : mark)),
                    title: frame.title > 0 ? { show: frame.title, name: said(caption(language, 'title')), line: said(caption(language, 'line')) } : null };
    await run(`stage.show(${JSON.stringify(drawn)})`);
    await page.shot(path.join(framesFolder, fileOf(place)));
  }
  const complained = page.complaints.slice(heard);
  if (complained.length) throw new Error(`the stage complained: ${complained.join('; ')}`);
  fs.writeFileSync(path.join(framesFolder, 'frames.txt'), concatList(frames, fileOf));

  // two passes: the palette of all the frames, then the frames in it, each with its own time
  const scale = `scale=${VIEW.width}:${VIEW.height + BAR}:flags=lanczos`;
  ffmpeg(['-f', 'concat', '-safe', '0', '-i', 'frames.txt', '-vf', `${scale},palettegen=stats_mode=full:max_colors=256`, '-update', '1', 'palette.png'], framesFolder);
  ffmpeg(['-f', 'concat', '-safe', '0', '-i', 'frames.txt', '-i', 'palette.png', '-lavfi', `${scale}[frames];[frames][1:v]paletteuse=dither=none:diff_mode=rectangle`,
          '-fps_mode', 'passthrough', '-loop', '0', path.resolve(gif)], framesFolder);

  // a still of each moment, from the GIF itself: the moment's still frame, by its number (the GIF has a frame for
  // each of the list's; a seek by time lands on the frame after a held one)
  for (const [number, moment] of moments.entries()) {
    ffmpeg(['-i', path.resolve(gif), '-vf', `select=eq(n\\,${moment.still})`, '-frames:v', '1', '-update', '1', path.join(stills, `${number + 1}-${moment.name}.png`)], folder);
  }
  return { frames: frames.length, seconds, bytes: fs.statSync(gif).size, moments };
}

// --- the run -----------------------------------------------------------------------------------------

async function main() {
  const words = process.argv.slice(2);
  const valueOf = (name) => words.find((word) => word.startsWith(`--${name}=`))?.slice(name.length + 3) ?? null;
  const unknown = words.filter((word) => !['--list', '--reuse'].includes(word) && !/^--(lang|out)=./.test(word));
  const language = valueOf('lang') ?? 'ko';
  if (unknown.length || ![...LANGUAGES, 'all'].includes(language)) {
    console.log(unknown.length ? `unknown: ${unknown.join(' ')}` : `no language ${language}`);
    console.log(USAGE);
    process.exit(1);
  }
  const languages = language === 'all' ? LANGUAGES : [language];
  if (words.includes('--list')) {
    for (const one of languages) {
      const moments = outline(STORY);
      for (const moment of moments) console.log(`${moment.name} ${moment.seconds.toFixed(2)} s  ${moment.caption === null ? `${said(caption(one, 'title'))}: ${said(caption(one, 'line'))}` : said(caption(one, moment.caption))}`);
      console.log(`${round(moments.reduce((sum, moment) => sum + moment.seconds, 0))} s in all`);
    }
    process.exit(0);
  }

  // (ffmpeg looked for before anything is started)
  try {
    ffmpeg(['-version'], process.cwd(), 30);
  } catch (error) {
    console.log(`FAILED: ${error.message}`);
    process.exit(1);
  }

  await loadTools();
  const { closeAll, openPage, ended, freePort, freshScratch, makeScratch, root, spawnServer } = tools;
  const out = path.resolve(valueOf('out') ?? `${root}/temp/demo`);
  const reuse = words.includes('--reuse');
  let status = 0;
  const servers = new Set();
  let finishing = null;
  // The browser and the server ended, once; nothing may answer on the server's port afterwards.
  const finish = () => finishing ??= (async () => {
    const { scratch } = await import('./smoke/machinery.mjs');
    await closeAll().catch(() => {});
    for (const started of servers) {
      if (await ended(started)) console.log(`the server on ${started.base} is ended: nothing answers there`);
      else {
        console.log(`! something still answers on ${started.base}`);
        status = 1;
      }
    }
    if (scratch) fs.rmSync(scratch, { recursive: true, force: true });
  })();
  for (const signal of ['SIGINT', 'SIGTERM']) {
    process.on(signal, () => {
      console.log(`${signal}: ending the server and the browser`);
      finish().finally(() => process.exit(1));
    });
  }

  const began = Date.now();
  try {
    if (!reuse) {
      makeScratch('separator-demo-');
      freshScratch();
      server = await spawnServer(await freePort(), {}, (started) => servers.add(started));
    }
    page = await openPage(reuse ? 'about:blank' : `${server.base}/`, { ...SIZE, scale: DENSITY, wait: reuse ? 0.2 : 2 });
    for (const one of languages) {
      const folder = path.join(out, one), gif = path.join(out, `demo.${one}.gif`);
      const from = Date.now();
      let told;
      if (reuse) {
        try {
          told = JSON.parse(fs.readFileSync(path.join(folder, 'plates', 'places.json'), 'utf8'));
        } catch (error) {
          throw new Error(`no plates of an earlier run in ${path.join(folder, 'plates')} (${error.code ?? error.message}): run without --reuse first`);
        }
        // (the cameras worked out anew: they are the story's, not the page's)
        Object.assign(told.places, cameras(told.places));
      } else {
        told = await capture(one, path.join(folder, 'plates'));
        const { facts } = told;
        console.log(`${one}: ${facts.piece}, the targets ${facts.targets.join(', ')}`);
        console.log(`${one}: fixed with "${facts.fixedWith}": ${facts.fixed.map((note) => `${note.id} (beat ${note.beat}, pitch ${note.pitch})`).join(', ')}`);
        console.log(`${one}: Render moved ${facts.moved} other notes (${facts.ways.join('; ')}), ${facts.movedInView} of them in the picture`);
      }
      const made = await compose(one, folder, gif, told);
      console.log(`${one}: ${gif}: ${(made.bytes / 1024 / 1024).toFixed(2)} MB, ${VIEW.width} x ${VIEW.height + BAR}, ${made.frames} frames, ${made.seconds} s (${Math.round((Date.now() - from) / 1000)} s to make)`);
      if (made.bytes > LARGEST) {
        console.log(`! ${one}: the GIF is larger than ${LARGEST / 1024 / 1024} MB`);
        status = 1;
      }
    }
  } catch (error) {
    console.log(`FAILED: ${error.message}`);
    if (server) console.log(`  (the server then: ${JSON.stringify(server.said().slice(-400))})`);
    status = 1;
  }
  await finish();
  console.log(`${status === 0 ? 'ok' : 'FAILED'} (${Math.round((Date.now() - began) / 1000)} s)`);
  process.exit(status);
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) await main();
