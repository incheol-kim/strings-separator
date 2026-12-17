// The notes the two engines place differently: the seventh switch of the roll's kinds, the mark at the corner of
// those notes, the sentence after a render, and when the comparison cannot be made.

import { CORNER, settled, typed, COUNT_REQUESTS, UNKEPT, sentence, said, themed, language, messageNow, balloonOf, pressed } from './helpers.mjs';
import { same } from './helpers_roll.mjs';

export default function (step, ctx) {
const { piece, scratch, startExtra, endExtra } = ctx;

const OTHERS = ['normal', 'divisi', 'doubled', 'fixed', 'out', 'deleted'];
// An engine chosen as a person does: the select taken (it has the focus), set, then its change.
const chosenBy = (name) => `(() => {
  const select = document.getElementById('engine');
  select.focus();
  select.value = ${JSON.stringify(name)};
  select.dispatchEvent(new Event('change', { bubbles: true }));
})()`;
// The ids of the notes the two engines' last results place differently, worked out here from the results
// themselves (the page's own rule is state.differing): a note's place is the sorted list of its targets, each
// other track an engine made read as 'other'; null when one engine has no result.
const COMPARED = `(() => {
  const { rules, model } = separator.S.results;
  if (!rules || !model) return null;
  const place = (found, id) => {
    const made = found.targets.filter((target) => target.instrument === 'other' && target.auto === true).map((target) => target.id);
    const list = found.placement[id];
    return list === undefined ? null : list.map((target) => (made.includes(target) ? 'other' : target)).sort().join('|');
  };
  const ids = [...new Set([...Object.keys(rules.placement), ...Object.keys(model.placement)])];
  return ids.filter((id) => place(rules, id) !== place(model, id)).sort();
})()`;
// The switch as the page shows it, and the roll's notes that carry the mark.
const SWITCH = `(() => {
  const box = document.getElementById('roll-kind-differs');
  return { found: Boolean(box), off: box?.disabled, checked: box?.checked, state: separator.S.rollKinds.differs,
           tip: box?.closest('label').dataset.tipText ?? null, tipKey: box?.closest('label').dataset.tip ?? null,
           focused: document.activeElement === document.body ? '' : document.activeElement.id || document.activeElement.tagName,
           marked: separator.roll.shown().results.filter((note) => note.differs).map((note) => note.id).sort() };
})()`;
// What the pixels of the roll hold of --note-differs: the colour as a theme has it, a count of the pixels of that
// colour in a part of the canvas, a note's rectangle on whole pixels as the roll draws it, and the notes of the
// roll that lie plainly in view (no other note over the place asked about).
const TOOLS = `
  const { fitPitch, noteAt, noteBox, pitchToY } = await import('/geometry.js'), { scrollToTick } = await import('/app.js');
  const S = separator.S, canvas = document.getElementById('roll'), ctx = canvas.getContext('2d'), ratio = devicePixelRatio || 1;
  const hex = getComputedStyle(document.documentElement).getPropertyValue('--note-differs').trim();
  if (!/^#[0-9a-f]{6}$/i.test(hex)) throw new Error('--note-differs is "' + hex + '", not a colour');
  const colour = [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16));
  const countIn = (x, y, w, h) => {
    const left = Math.max(0, x), top = Math.max(0, y), right = Math.min(canvas.clientWidth, x + w), bottom = Math.min(canvas.clientHeight, y + h);
    if (right <= left || bottom <= top) return 0;
    const data = ctx.getImageData(Math.floor(left * ratio), Math.floor(top * ratio), Math.ceil((right - left) * ratio), Math.ceil((bottom - top) * ratio)).data;
    let count = 0;
    for (let at = 0; at < data.length; at += 4) if (data[at + 3] === 255 && colour.every((value, k) => Math.abs(data[at + k] - value) <= 6)) count++;
    return count;
  };
  const rectOf = (note) => {
    const box = noteBox(note, S.view, S.roll), x = Math.round(box.x), y = Math.round(pitchToY(note.pitch, S.roll));
    return { x, y, w: Math.max(1, Math.round(box.x + box.w) - x), h: Math.round(pitchToY(note.pitch - 1, S.roll)) - y };
  };
  // whole in view, and the note itself over its corner (no note drawn later covers the place just inside it)
  const plain = (note) => {
    const r = rectOf(note);
    if (r.x < 0 || r.y < 0 || r.x + r.w > canvas.clientWidth || r.y + r.h > canvas.clientHeight) return null;
    const results = separator.roll.shown().results;
    const top = noteAt(results, r.x + r.w - 1.5, r.y + 1.5, S.view, S.roll);
    return top?.id === note.id ? r : null;
  };
`;
// The roll zoomed onto a window of 4 bars from `from` ticks, the pitches `low`..`high` filling its height; drawn at once.
const ZOOM = (from, low, high) => `(async () => {
  ${TOOLS}
  S.view.pxPerTick = (canvas.clientWidth - 40) / (S.doc.ppq * 16);
  S.roll = fitPitch(${low}, ${high}, canvas.clientHeight);
  scrollToTick(Math.max(0, ${from} - 20 / S.view.pxPerTick));
  await pause(0.2);
  separator.roll.draw();
  return { pxPerKey: S.roll.pxPerKey, pxPerTick: S.view.pxPerTick };
})()`;
// The window of 4 bars and 22 semitones in which the notes that differ have the most colours of targets (the
// first target of each); gives back its start tick, its lowest pitch and the colours there.
const BEST_WINDOW = `(async () => {
  const S = separator.S, span = S.doc.ppq * 16, marked = separator.roll.shown().results.filter((note) => note.differs && note.targets[0] !== 'deleted');
  let best = null;
  for (const start of new Set(marked.map((note) => Math.floor(note.tick / (S.doc.ppq * 4)) * S.doc.ppq * 4))) {
    const within = marked.filter((note) => note.tick >= start && note.tick + note.dur <= start + span);
    for (const low of new Set(within.map((note) => note.pitch))) {
      const here = within.filter((note) => note.pitch >= low && note.pitch < low + 22);
      const colours = new Set(here.map((note) => note.targets[0]));
      if (!best || colours.size > best.colours.length || (colours.size === best.colours.length && here.length > best.count)) {
        best = { start, low, colours: [...colours], count: here.length };
      }
    }
  }
  return best;
})()`;
// Of the notes of the roll in view with the mark: for each that lies plainly in view, its size and how many pixels
// of --note-differs lie at its top right corner (a square of 5 pixels), over its whole right end (2 pixels wide)
// and in all of it; and the same of notes without the mark (`unmarked`).
const MARKS = `(async () => {
  ${TOOLS}
  const read = (note) => {
    const r = plain(note);
    if (!r) return null;
    return { id: note.id, target: note.targets[0], w: r.w, h: r.h, corner: countIn(r.x + r.w - 5, r.y, 5, 5), end: countIn(r.x + r.w - 2, r.y, 2, r.h),
             whole: countIn(r.x, r.y, r.w, r.h), left: countIn(r.x, r.y, Math.min(r.w, 5), 5),
             // the corner of the 5-pixel square opposite the triangle's right angle: the note's own colour, not the mark's
             opposite: countIn(r.x + r.w - 5, r.y + 4, 1, 1) };
  };
  const results = separator.roll.shown().results;
  return { marked: results.filter((note) => note.differs).map(read).filter(Boolean), unmarked: results.filter((note) => !note.differs).map(read).filter(Boolean),
           anywhere: countIn(0, 0, canvas.clientWidth, canvas.clientHeight) };
})()`;
const MESSAGE = "document.getElementById('message').textContent";
const countSaid = (page, number) => said(page, 'engines.differ', { count: number.toLocaleString('ko-KR') });
const hovered = async (page) => {
  await page.hover('label[data-tip="tip.roll.kind.differs"]');
  return balloonOf(page);
};
step('before both engines have rendered the piece, the differs switch is off and unchecked and its balloon says why; after the rules and the neural network have rendered it is on, and the message line says how many notes they place differently, as many as the two results differ by', async (page, context) => {
  await page.evaluate(themed('dark'));
  await page.evaluate(language('ko'));
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  // as the file opens: no result of either engine to compare
  const none = await page.evaluate(SWITCH);
  if (!none.found || !none.off || none.checked || none.state !== true || none.marked.length) throw new Error(`as the file opens: ${JSON.stringify(none)}`);
  const why = await sentence(page, 'tip.roll.kind.differs.none');
  if (none.tip !== why) throw new Error(`the switch's balloon as the file opens is ${JSON.stringify(none.tip)}, not ${JSON.stringify(why)}`);
  await page.hover('label[data-tip="tip.roll.kind.differs"]');
  const told = await balloonOf(page);
  if (told !== why) throw new Error(`the balloon of the switch says ${JSON.stringify(told)}, not ${JSON.stringify(why)}`);
  // one engine's result is not enough
  await page.evaluate('separator.auto()');
  await page.evaluate(`(async () => { ${settled} })()`);
  const one = await page.evaluate(SWITCH);
  if (!one.off || one.checked || one.marked.length || one.tip !== why) throw new Error(`with the rules' result alone: ${JSON.stringify(one)}`);
  // the neural network chosen and rendered: both have one
  await page.evaluate(chosenBy('model'));
  const chosen = await page.evaluate(SWITCH);
  if (!chosen.off || chosen.checked) throw new Error(`the neural network chosen and not yet rendered: ${JSON.stringify(chosen)}`);
  await pressed(page, '#render');
  const compared = await page.evaluate(COMPARED);
  if (!compared || compared.length === 0) throw new Error(`the two engines placed the sketch alike (${compared?.length} notes differ): the marks cannot be seen`);
  const both = await page.evaluate(SWITCH);
  const useful = await sentence(page, 'tip.roll.kind.differs');
  if (both.off || !both.checked || both.state !== true || both.tip !== null || both.tipKey !== 'tip.roll.kind.differs' || !same(both.marked.filter((id) => compared.includes(id)), both.marked)) {
    throw new Error(`with both engines rendered: ${JSON.stringify({ ...both, marked: both.marked.length })}`);
  }
  // the notes the roll marks are those of the comparison that the roll shows
  const shownIds = await page.evaluate('separator.roll.shown().results.map((note) => note.id)');
  const wanted = compared.filter((id) => shownIds.includes(id));
  if (!same(both.marked, wanted)) throw new Error(`the roll marks ${both.marked.length} notes, the two results differ in ${compared.length} of which it shows ${wanted.length}`);
  // the sentence: the render's, ending with the count
  const message = await messageNow(page), ending = await countSaid(page, compared.length);
  console.log(`  ("${message.text}")`);
  if (!message.text.endsWith(ending) || message.kind !== 'good') throw new Error(`the sentence after the neural network's render is "${message.text}" (${message.kind}), not one ending "${ending}"`);
  // a switch of engine that shows the other's last result says it too, with the same count
  await page.evaluate(COUNT_REQUESTS);
  await page.evaluate(chosenBy('rules'));
  const back = await page.evaluate(`({ message: ${MESSAGE}, switch: ${SWITCH}, asked: ${UNKEPT}.length })`);
  if (!back.message.endsWith(ending) || back.asked !== 0 || back.switch.off || !back.switch.checked || back.switch.marked.length !== both.marked.length) {
    throw new Error(`back to the rules: ${JSON.stringify({ ...back, switch: { ...back.switch, marked: back.switch.marked.length } })}`);
  }
  // the balloon of a switch that can be used
  const balloon = await hovered(page);
  if (balloon !== useful) throw new Error(`the balloon of the switch in use says ${JSON.stringify(balloon)}, not ${JSON.stringify(useful)}`);
  // said again, and in the language that is set, when the language changes
  for (const code of ['en', 'ja', 'ko']) {
    await page.evaluate(language(code));
    const again = await page.evaluate(`({ message: ${MESSAGE}, switch: ${SWITCH} })`);
    const want = await said(page, 'engines.differ', { count: compared.length.toLocaleString({ ko: 'ko-KR', en: 'en-US', ja: 'ja-JP' }[code]) });
    if (!again.message.endsWith(want) || again.switch.off || !again.switch.checked) throw new Error(`in ${code} the message line says "${again.message}", not one ending "${want}"`);
  }
  // the switch used: it goes off and on, the focus let go, the other six as they were
  await page.click('#roll-kind-differs');
  const off = await page.evaluate(SWITCH);
  if (off.checked || off.state !== false || off.focused.startsWith("roll-kind") || off.marked.length >= both.marked.length) throw new Error(`the switch pressed: ${JSON.stringify({ ...off, marked: off.marked.length })}`);
  await page.click('#roll-kind-differs');
  const on = await page.evaluate(SWITCH);
  if (!on.checked || on.state !== true || on.focused.startsWith('roll-kind')) throw new Error(`the switch pressed again: ${JSON.stringify({ ...on, marked: on.marked.length })}`);
  const sixOn = await page.evaluate(`${JSON.stringify(OTHERS)}.map((kind) => document.getElementById('roll-kind-' + kind).checked)`);
  if (sixOn.some((one) => !one)) throw new Error(`the other six kinds after the switch of differs: ${sixOn}`);
  // (the sketch's first bars nearest the left edge show the count of the notes at hand)
  console.log(`  (the two engines place ${compared.length} of ${Object.keys(await page.evaluate('separator.S.project.placement')).length} notes differently)`);
});

step('the mark: a triangle of 5 pixels at the top right corner of a note the two engines place differently, in --note-differs, over the note, on the tracks of at least three colours; none at a note they place alike; a thin bar at the end of a note too small for it, in both themes', async (page, context) => {
  const window = await page.evaluate(BEST_WINDOW);
  if (!window || window.colours.length < 3) throw new Error(`no window of 4 bars and 22 semitones holds marked notes of three track colours: ${JSON.stringify(window)}`);
  const seen = await page.evaluate(ZOOM(window.start, window.low, window.low + 21));
  if (seen.pxPerKey < 6.5) throw new Error(`the zoom gives rows of ${seen.pxPerKey} pixels: no room for a triangle`);
  const marks = {};
  for (const theme of ['dark', 'light']) {
    await page.evaluate(themed(theme));
    await page.evaluate('separator.roll.draw()');
    const read = await page.evaluate(MARKS);
    // wide enough: 6 pixels across and up (the triangle's 5 pixels at a corner square hold at least 8 of it plain)
    const triangles = read.marked.filter((note) => note.w >= 6 && note.h >= 6);
    const wrong = triangles.filter((note) => note.corner < 8 || note.corner > 18 || note.opposite > 0 || note.left > 0 && note.w > 11);
    if (triangles.length < 6 || wrong.length) throw new Error(`in the ${theme} theme ${triangles.length} marked notes are wide enough, of them without a triangle: ${JSON.stringify(wrong.slice(0, 4))}`);
    // the colours of the tracks: the mark is on notes of several
    const targets = new Set(triangles.map((note) => note.target));
    if (targets.size < 3) throw new Error(`in the ${theme} theme the triangles are seen on notes of ${targets.size} tracks: ${[...targets]}`);
    // the triangle is a triangle: about half of its 5-pixel square (a filled square is 25 pixels), all of it at the corner
    const spread = triangles.filter((note) => note.whole > 18 || note.whole !== note.corner);
    if (spread.length) throw new Error(`in the ${theme} theme a mark covers more than a triangle at the corner: ${JSON.stringify(spread.slice(0, 3))}`);
    // notes the engines place alike have none at their corner, nor anywhere in them
    const alike = read.unmarked.filter((note) => note.w >= 6 && note.h >= 6);
    if (alike.length < 6 || alike.some((note) => note.corner > 0 || note.whole > 0)) {
      throw new Error(`in the ${theme} theme, of ${alike.length} notes placed alike some have the mark: ${JSON.stringify(alike.filter((note) => note.corner > 0 || note.whole > 0).slice(0, 4))}`);
    }
    marks[theme] = { triangles: triangles.length, targets: targets.size, alike: alike.length, widths: [Math.min(...triangles.map((note) => note.w)), Math.max(...triangles.map((note) => note.w))] };
    await page.move(...CORNER);
    const at = await page.evaluate(`(() => { const box = document.getElementById('roll').getBoundingClientRect(); return [Math.round(box.left), Math.round(box.top), 420, Math.round(box.height)]; })()`);
    await context.shot(`differs-marks-${theme}`, { clip: at, scale: 3 });
    if (theme === 'dark') await context.shot('differs');
  }
  console.log(`  (the triangles: ${JSON.stringify(marks)})`);
  await page.evaluate(themed('dark'));
  // a note too small for the triangle: a bar 2 pixels wide over its whole height at its right end; the roll
  // zoomed out far enough that a note of the set is under 6 pixels across
  const narrow = await page.evaluate(`(async () => {
    ${TOOLS}
    const marked = separator.roll.shown().results.filter((note) => note.differs && note.targets[0] !== 'deleted');
    for (const note of marked) {
      S.view.pxPerTick = 4 / note.dur;
      S.roll = fitPitch(note.pitch - 8, note.pitch + 8, canvas.clientHeight);
      scrollToTick(Math.max(0, note.tick - 60 / S.view.pxPerTick));
      await pause(0.1);
      separator.roll.draw();
      const r = plain(note);
      if (!r || r.w >= 6 || r.h < 6) continue;
      return { id: note.id, w: r.w, h: r.h, end: countIn(r.x + r.w - 2, r.y, 2, r.h), corner: countIn(r.x + r.w - 5, r.y, 5, 5), whole: countIn(r.x, r.y, r.w, r.h) };
    }
    return null;
  })()`);
  if (!narrow) throw new Error('no note of the set can be seen plainly at a width under 6 pixels');
  // the bar is 2 pixels wide over the note's whole height and the mark lies nowhere else in the note
  if (narrow.end < 2 * narrow.h - 2 || narrow.whole !== narrow.end) throw new Error(`a note ${narrow.w} pixels wide: the bar at its end is ${narrow.end} pixels of ${2 * narrow.h}: ${JSON.stringify(narrow)}`);
  console.log(`  (a note ${narrow.w} pixels across and ${narrow.h} up has the bar: ${narrow.end} pixels of ${2 * narrow.h})`);
  await page.evaluate(`(async () => { ${TOOLS} separator.roll.draw(); })()`);
  // the same of a note low in the roll: too low for a triangle (under 6 pixels), the bar again
  const low = await page.evaluate(`(async () => {
    ${TOOLS}
    const marked = separator.roll.shown().results.filter((note) => note.differs && note.targets[0] !== 'deleted');
    const note = marked[Math.floor(marked.length / 2)];
    S.view.pxPerTick = 0.3;
    S.roll = fitPitch(note.pitch - 40, note.pitch + 40, canvas.clientHeight);
    scrollToTick(Math.max(0, note.tick - 60 / S.view.pxPerTick));
    await pause(0.1);
    separator.roll.draw();
    const r = plain(note);
    return r && { id: note.id, w: r.w, h: r.h, end: countIn(r.x + r.w - 2, r.y, 2, r.h), corner: countIn(r.x + r.w - 5, r.y, 5, 5) };
  })()`);
  if (!low || low.h >= 6 || low.w < 6 || low.end < 2 * low.h - 2) throw new Error(`a wide note with rows under 6 pixels high has no bar at its end: ${JSON.stringify(low)}`);
  console.log(`  (a note ${low.w} pixels across and ${low.h} up has the bar: ${low.end} pixels of ${2 * low.h})`);
});

step('the legend: the sample of differs shows the mark on a note, and no other sample has it, in both themes', async (page, context) => {
  const SAMPLES = `(async () => {
    const rgb = (hex) => [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16));
    const mark = rgb(getComputedStyle(document.documentElement).getPropertyValue('--note-differs').trim());
    const found = {};
    for (const kind of ${JSON.stringify([...OTHERS, 'differs'])}) {
      const canvas = document.querySelector('#roll-kind-' + kind + ' + .sample');
      const data = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data;
      let count = 0;
      for (let at = 0; at < data.length; at += 4) if (data[at + 3] === 255 && mark.every((value, k) => Math.abs(data[at + k] - value) <= 6)) count++;
      found[kind] = count;
    }
    return found;
  })()`;
  for (const theme of ['dark', 'light']) {
    await page.evaluate(themed(theme));
    const found = await page.evaluate(SAMPLES);
    if (!(found.differs >= 8) || OTHERS.some((kind) => found[kind] > 0)) throw new Error(`in the ${theme} theme the samples hold these pixels of the mark: ${JSON.stringify(found)}`);
    await page.move(...CORNER);
    await context.shot(`differs-legend-${theme}`, { clip: await page.evaluate(`(() => { const at = document.getElementById('roll-row').getBoundingClientRect(); return [at.left, at.top, 760, 150]; })()`) });
  }
  await page.evaluate(themed('dark'));
});

step('the mark is told from the note on every colour of the tracks and from the ground, in both themes: its colour lies far from each of the twelve in the way the eye reads colour (CIE Lab), and a sheet of notes in every colour shows it', async (page, context) => {
  const SHEET = (theme) => `(async () => {
    const { trackColor } = await import('/geometry.js');
    const light = ${theme === 'light'};
    const rgb = (hex) => [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16));
    const lab = ([r, g, b]) => {
      const c = [r, g, b].map((v) => v / 255).map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
      const x = (0.4124 * c[0] + 0.3576 * c[1] + 0.1805 * c[2]) / 0.95047, y = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2], z = (0.0193 * c[0] + 0.1192 * c[1] + 0.9505 * c[2]) / 1.08883;
      const f = (v) => (v > 0.008856 ? Math.cbrt(v) : 7.787 * v + 16 / 116);
      return [116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z))];
    };
    const far = (a, b) => Math.hypot(...lab(a).map((v, k) => v - lab(b)[k]));
    const style = getComputedStyle(document.documentElement), token = (name) => style.getPropertyValue(name).trim();
    const mark = token('--note-differs'), ground = [token('--roll-black'), token('--key-white'), token('--bg')].filter((one) => /^#[0-9a-f]{6}$/i.test(one));
    const roll = document.getElementById('roll').getContext('2d'), seen = (x, y) => [...roll.getImageData(x, y, 1, 1).data].slice(0, 3);
    const colours = Array.from({ length: 12 }, (_, place) => trackColor(place + 1, light));
    const fromTracks = colours.map((colour) => far(rgb(mark), rgb(colour)));
    const fromGround = ground.map((colour) => far(rgb(mark), rgb(colour)));
    // the sheet: a note of each colour with the mark at its corner (the roll's own shapes: 36 x 12 pixels, a triangle of 5)
    const sheet = document.createElement('canvas');
    sheet.id = 'differs-sheet';
    sheet.width = 12 * 44 + 8; sheet.height = 30;
    sheet.style.cssText = 'position:fixed;left:0;top:0;z-index:99;background:' + token('--roll-black');
    document.body.append(sheet);
    const ctx = sheet.getContext('2d');
    colours.forEach((colour, place) => {
      const x = 8 + place * 44, y = 9;
      ctx.fillStyle = colour; ctx.fillRect(x, y, 36, 12);
      ctx.fillStyle = mark; ctx.beginPath(); ctx.moveTo(x + 36, y); ctx.lineTo(x + 31, y); ctx.lineTo(x + 36, y + 5); ctx.closePath(); ctx.fill();
    });
    return { fromTracks: fromTracks.map((value) => Math.round(value)), fromGround: fromGround.map((value) => Math.round(value)) };
  })()`;
  for (const theme of ['dark', 'light']) {
    await page.evaluate(themed(theme));
    const far = await page.evaluate(SHEET(theme));
    await page.move(...CORNER);
    await context.shot(`differs-palette-${theme}`, { clip: [0, 0, 540, 30], scale: 3 });
    await page.evaluate("document.getElementById('differs-sheet').remove()");
    const nearest = Math.min(...far.fromTracks), nearestGround = Math.min(...far.fromGround);
    console.log(`  (${theme}: the mark lies ${nearest} from the nearest of the twelve track colours and ${nearestGround} from the ground; from each track ${far.fromTracks})`);
    if (nearest < 45 || nearestGround < 80) throw new Error(`in the ${theme} theme the mark is too near a colour of the tracks (${far.fromTracks}) or of the ground (${far.fromGround})`);
  }
  await page.evaluate(themed('dark'));
});

step('with only differs on the roll shows the notes the engines place differently that the rows show: those of the two results, and with a row not viewed, those that lie on the rows viewed', async (page, context) => {
  const compared = await page.evaluate(COMPARED);
  const every = await page.evaluate("separator.S.project.targets.map((target) => target.id)");
  // (differs alone: the other six off)
  for (const kind of OTHERS) await page.click(`#roll-kind-${kind}`);
  const alone = await page.evaluate(`({ checked: ['${[...OTHERS, 'differs'].join("','")}'].map((kind) => document.getElementById('roll-kind-' + kind).checked),
    shown: separator.roll.shown().results.map((note) => note.id).sort(), placed: separator.S.project.placement })`);
  if (!same(alone.checked, [false, false, false, false, false, false, true])) throw new Error(`the switches: ${alone.checked}`);
  const want = compared.filter((id) => alone.placed[id]?.length > 0);
  if (!same(alone.shown, want)) throw new Error(`differs alone: the roll shows ${alone.shown.length} notes, the step's comparison gives ${want.length} (of ${compared.length})`);
  // the roll zoomed so that a triangle has room (rows of 8 pixels or more) and several notes of the set are in view
  const window = await page.evaluate(BEST_WINDOW);
  const seen = await page.evaluate(ZOOM(window.start, window.low, window.low + 15));
  const triangles = (await page.evaluate(MARKS)).marked.filter((note) => note.w >= 6 && note.h >= 6 && note.corner > 0);
  if (seen.pxPerKey < 8 || triangles.length < 3) throw new Error(`differs alone, zoomed: rows of ${seen.pxPerKey} pixels, ${triangles.length} notes with a triangle in view`);
  await page.move(...CORNER);
  await context.shot('differs-only');
  // a row not viewed: the notes of the set that lie on the rows viewed
  const row = every[0];
  await page.click(`[data-key="t:${row}"] .view`);
  const fewer = await page.evaluate(`separator.roll.shown().results.map((note) => note.id).sort()`);
  const left = want.filter((id) => alone.placed[id].some((target) => target !== row));
  if (!same(fewer, left) || fewer.length >= want.length) throw new Error(`with the row ${row} not viewed the roll shows ${fewer.length} notes, not ${left.length} (of ${want.length})`);
  await page.click(`[data-key="t:${row}"] .view`);
  // the sources and every other kind back on
  for (const kind of OTHERS) await page.click(`#roll-kind-${kind}`);
  const all = await page.evaluate(`['${[...OTHERS, 'differs'].join("','")}'].map((kind) => document.getElementById('roll-kind-' + kind).checked)`);
  if (all.some((one) => !one)) throw new Error(`the switches after the six are on again: ${all}`);
});

step('a range changed ends the comparison: the switch is off and unchecked, its balloon says why, the marks are gone; both engines rendered again, it comes back on as it was left', async (page, context) => {
  const results = await page.evaluate(MARKS);
  if (!results.marked.length) throw new Error('no marked note in view before the range is changed (the step with differs alone leaves the roll zoomed on them)');
  const violin = await page.evaluate(`(() => { const target = separator.S.project.targets.find((one) => one.instrument === 'vn1'); return target ? [target.instrument, separator.S.project.ranges.vn1] : null; })()`);
  if (!violin) throw new Error('the sketch has no violin 1 target');
  // the violin's highest typed as C5 in the ranges panel
  await page.click('#ranges');
  await page.evaluate(typed('#ranges-panel input[data-instrument="vn1"][data-end="high"]', 'C5'));
  await page.key('Escape');
  const range = await page.evaluate("separator.S.project.ranges.vn1.join('-')");
  if (range !== `${violin[1][0]}-72`) throw new Error(`the violin's range after C5 was typed: ${range}, was ${violin[1]}`);
  const none = await page.evaluate(SWITCH);
  const why = await sentence(page, 'tip.roll.kind.differs.none');
  if (!none.off || none.checked || none.state !== true || none.tip !== why || none.marked.length) throw new Error(`after the range changed: ${JSON.stringify({ ...none, marked: none.marked.length })}`);
  await page.hover('label[data-tip="tip.roll.kind.differs"]');
  const balloon = await balloonOf(page);
  if (balloon !== why) throw new Error(`the balloon says ${JSON.stringify(balloon)}, not ${JSON.stringify(why)}`);
  const gone = await page.evaluate(MARKS);
  if (gone.anywhere !== 0 || gone.marked.length) throw new Error(`after the range changed ${gone.anywhere} pixels of the mark are in the roll`);
  // only the rules render: still one engine alone
  await pressed(page, '#render');
  const rules = await page.evaluate(SWITCH);
  if (!rules.off || rules.checked || rules.marked.length) throw new Error(`with the rules rendered alone: ${JSON.stringify({ ...rules, marked: rules.marked.length })}`);
  const said1 = await page.evaluate(MESSAGE);
  if (said1.includes((await sentence(page, 'engines.differ')).split('{')[0])) throw new Error(`a render with one result to compare says how many differ: "${said1}"`);
  // the neural network chosen: its result is of the range before; Render comes on, the switch stays off
  await page.evaluate(chosenBy('model'));
  const waiting = await page.evaluate(SWITCH);
  if (!waiting.off || waiting.checked || waiting.marked.length) throw new Error(`the neural network chosen, its result not of this range: ${JSON.stringify({ ...waiting, marked: waiting.marked.length })}`);
  await pressed(page, '#render');
  const compared = await page.evaluate(COMPARED);
  const back = await page.evaluate(SWITCH);
  if (!compared || back.off || !back.checked || back.state !== true || back.tip !== null || back.marked.length === 0) throw new Error(`both rendered again: ${JSON.stringify({ ...back, marked: back.marked.length })}`);
  const ending = await countSaid(page, compared.length);
  if (!(await page.evaluate(MESSAGE)).endsWith(ending)) throw new Error(`the sentence after the second render does not end "${ending}": "${await page.evaluate(MESSAGE)}"`);
  console.log(`  (with the violin to C5 the two engines place ${compared.length} notes differently)`);
  // the switch left off stays off through the comparison going and coming
  await page.click('#roll-kind-differs');
  await page.click('#ranges');
  await page.evaluate(typed('#ranges-panel input[data-instrument="vn1"][data-end="high"]', 'C6'));
  await page.key('Escape');
  const off = await page.evaluate(SWITCH);
  if (!off.off || off.checked || off.state !== false) throw new Error(`the switch left off, the range changed: ${JSON.stringify({ ...off, marked: off.marked.length })}`);
  await page.click('#ranges');
  await page.click('#ranges-panel button.default');
  await page.key('Escape');
  await pressed(page, '#render');
  await page.evaluate(chosenBy('rules'));
  await pressed(page, '#render');
  const again = await page.evaluate(SWITCH);
  if (again.off || again.checked || again.state !== false || again.marked.length) throw new Error(`both rendered again with the switch left off: ${JSON.stringify({ ...again, marked: again.marked.length })}`);
  await page.click('#roll-kind-differs');
  if (!(await page.evaluate(SWITCH)).checked) throw new Error('the switch does not come on');
});

step('auto-arrange ends in a render: the sentence ends with the count exactly when the switch can be used, and then the count is the two results\' own; when the settings came out changed so that the other engine\'s result no longer fits, the switch is off and the sentence holds no count', async (page) => {
  const before = await page.evaluate(SWITCH);
  if (before.off || !before.checked) throw new Error(`before auto-arrange both engines have rendered: ${JSON.stringify({ ...before, marked: before.marked.length })}`);
  await page.evaluate('separator.auto()');
  await page.evaluate(`(async () => { ${settled} })()`);
  const after = await page.evaluate(`({ switch: ${SWITCH}, message: ${MESSAGE}, kind: document.getElementById('message').className, compared: ${COMPARED} })`);
  const lead = (await sentence(page, 'engines.differ')).split('{')[0];
  const counted = after.message.includes(lead);
  if (counted !== !after.switch.off) throw new Error(`after auto-arrange the switch is ${after.switch.off ? 'off' : 'on'} and the sentence ${counted ? 'has' : 'has no'} count: "${after.message}"`);
  if (counted) {
    const ending = await countSaid(page, after.compared.length);
    if (!after.message.endsWith(ending) || !after.switch.checked) throw new Error(`after auto-arrange the sentence is "${after.message}", not one ending "${ending}"`);
  } else if (after.switch.checked || after.switch.marked.length || after.switch.tip === null) {
    throw new Error(`after auto-arrange without a comparison: ${JSON.stringify({ ...after.switch, marked: after.switch.marked.length })}`);
  }
  console.log(`  (after auto-arrange the two results ${counted ? `still fit: "${after.message}"` : 'no longer fit: no count said'})`);
});

step('a server whose model is missing: the switch is off from the start and stays off after a render, its balloon says why', async (page, context) => {
  const extra = await startExtra('differs-missing', [piece('sketch'), '--engine', 'model'], { STRINGS_SEPARATOR_MODEL: `${scratch}/no-model/separator.onnx` });
  try {
    await page.go(`${extra.base}/`);
    await page.evaluate('(async () => { for (let tries = 0; !separator.S.doc && tries < 100; tries++) await pause(0.1); })()');
    await page.evaluate(`(async () => { ${settled} })()`);
    const start = await page.evaluate(SWITCH);
    const why = await sentence(page, 'tip.roll.kind.differs.none');
    if (!start.found || !start.off || start.checked || start.tip !== why) throw new Error(`as the page starts: ${JSON.stringify({ ...start, marked: start.marked.length })}`);
    await page.evaluate('separator.auto()');
    await page.evaluate(`(async () => { ${settled} })()`);
    const after = await page.evaluate(`({ switch: ${SWITCH}, message: ${MESSAGE}, engine: separator.S.rendered?.engine, results: Object.keys(separator.S.results) })`);
    const said2 = await sentence(page, 'engines.differ');
    if (!after.switch.off || after.switch.checked || after.switch.marked.length || after.engine !== 'rules' || after.message.includes(said2.split('{')[0])) {
      throw new Error(`after a render: ${JSON.stringify({ ...after, switch: { ...after.switch, marked: after.switch.marked.length } })}`);
    }
    await pressed(page, '#render');
    const again = await page.evaluate(SWITCH);
    if (!again.off || again.checked) throw new Error(`after Render: ${JSON.stringify({ ...again, marked: again.marked.length })}`);
  } finally {
    await page.go(`${context.base}/`).catch(() => {});
    await endExtra(extra);
  }
});

step('with differs, still no element has a title attribute, and the page has complained of nothing', async (page) => {
  const titled = await page.evaluate('document.querySelectorAll("[title]").length');
  if (titled !== 0) throw new Error(`${titled} elements have a title attribute`);
  const others = page.complaints.filter((complaint) => !/status of 400/.test(complaint));
  if (others.length) throw new Error(`the page complained:\n  ${others.join('\n  ')}`);
});
}
