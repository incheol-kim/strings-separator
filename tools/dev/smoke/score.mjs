// The score pane under the roll: a staff for each track the roll shows, drawn with Bravura on the
// roll's time axis; its border of its own, its own scroll up and down, the playhead through it; what
// is worked out again and when; a music font that does not come; a long piece.

import { WINDOW } from '../browser.mjs';
import { LOOK, language, messageNow, pressed, renderIs, said as wording, themed, typed } from './helpers.mjs';

export default function (step, ctx) {
const { piece } = ctx;
let clefButtonWidth = null; // the clef button's width with the music font there (the step of the font refused compares)

// The panes' heights, the canvases' sizes against their boxes, the kept height, and where the borders are.
const HEIGHTS = `(() => {
  const box = (id) => document.getElementById(id).getBoundingClientRect();
  const off = (id) => { const canvas = document.getElementById(id); return canvas.width / (devicePixelRatio || 1) - canvas.clientWidth + canvas.height / (devicePixelRatio || 1) - canvas.clientHeight; };
  const split = box('split-score'), stage = box('stage');
  return { rows: box('tracks').height, roll: box('roll-row').height, score: box('score-row').height, shown: document.getElementById('score-row').offsetParent !== null,
           kept: localStorage.getItem('strings-separator.score'), off: [off('roll'), off('score'), off('score-gutter')],
           split: { x: split.left + split.width / 2, y: split.top + split.height / 2 }, splitHeight: split.height,
           room: stage.height - box('ruler-row').height - box('scroll-row').height - box('split').height - split.height,
           window: innerHeight };
})()`;

// What the score shows: its staves ({ key, notes, clef, staves }), the bars it drew last ([first, last]),
// how far it is scrolled, how many staves it has worked out so far, what it says over its staves
// (a key of i18n.js, or null while it draws them), and the pane's height.
const SCORE = `({ staves: separator.score.staves(), bars: separator.score.drawnBars(), scroll: separator.score.scroll(),
                 built: separator.score.built(), said: separator.score.said(), height: document.getElementById('score').clientHeight })`;
// Waits until the music font has come (it is loaded as the page begins): the pane then draws its staves, or
// says to zoom in (geometry.scoreReads). What it says then.
const DRAWN = `(async () => { for (let tries = 0; separator.score.said() === 'score.loading' && tries < 100; tries++) await pause(0.1); return separator.score.said(); })()`;
// Whether the score reads at the view's zoom (geometry.scoreReads).
const READS = `(async () => (await import('/geometry.js')).scoreReads(separator.S.view, separator.S.doc.ppq))()`;
// The notes the roll shows by the score's staves: the sources' notes that are music on 'source', a
// result note on each target it is shown on ('t:<id>'), a deleted one on 'deleted'.
const ROLL_COUNTS = `(() => {
  const { sources, results } = separator.roll.shown(), counts = {};
  if (sources.length) counts.source = sources.filter((note) => note.music).length;
  for (const note of results) for (const id of note.targets) { const key = id === 'deleted' ? 'deleted' : 't:' + id; counts[key] = (counts[key] ?? 0) + 1; }
  return counts;
})()`;
// Whether every staff has as many notes as the roll shows on its track (a staff without notes: none
// shown there), and no track of the roll is without its staff. Nothing: [].
async function countsDiffer(page) {
  const [{ staves }, counts] = [await page.evaluate(SCORE), await page.evaluate(ROLL_COUNTS)];
  const wrong = staves.filter((staff) => staff.notes !== (counts[staff.key] ?? 0)).map((staff) => `${staff.key}: ${staff.notes} on the staff, ${counts[staff.key] ?? 0} in the roll`);
  for (const key of Object.keys(counts)) if (!staves.some((staff) => staff.key === key)) wrong.push(`${key}: ${counts[key]} in the roll and no staff`);
  return wrong;
}
// The clef button of a row as it stands: its width, the left edge of the instrument select beside it, and (with
// the music font) where the ink of its glyphs lies against the button's inner box. The ink is measured with a
// canvas at the glyph span's own font (the box the glyphs' outlines fill, from the baseline a probe of no size
// marks), so that a glyph taller or wider than the button shows as lying outside it.
const CLEF_BUTTON = (selector, select) => `(() => {
  const one = document.querySelector(${JSON.stringify(selector)}), glyph = one.querySelector('.glyph'), at = one.getBoundingClientRect();
  const inner = { top: at.top + one.clientTop, bottom: at.bottom - one.clientTop, left: at.left + one.clientLeft, right: at.right - one.clientLeft };
  const out = { width: at.width, selectLeft: document.querySelector(${JSON.stringify(select)}).getBoundingClientRect().left, inner, letters: one.querySelector('.letters').textContent,
                lettersShown: getComputedStyle(one.querySelector('.letters')).display !== 'none', glyphShown: getComputedStyle(glyph).display !== 'none', ink: null };
  if (out.glyphShown) {
    const probe = document.createElement('span');
    probe.style.cssText = 'display:inline-block;width:0;height:0;vertical-align:baseline';
    glyph.append(probe);
    const baseline = probe.getBoundingClientRect().bottom;
    probe.remove();
    const style = getComputedStyle(glyph), context = document.createElement('canvas').getContext('2d');
    context.font = style.fontSize + ' ' + style.fontFamily;
    const measured = context.measureText(glyph.textContent), box = glyph.getBoundingClientRect();
    out.ink = { top: baseline - measured.actualBoundingBoxAscent, bottom: baseline + measured.actualBoundingBoxDescent, left: box.left - measured.actualBoundingBoxLeft, right: box.left + measured.actualBoundingBoxRight };
  }
  return out;
})()`;
// What is wrong with the ink of a clef button's glyphs: [] when it lies inside the button's inner box.
const CLEF_CUT = (seen) => {
  const { ink, inner } = seen, wrong = [];
  if (!ink) return ['no ink measured'];
  if (ink.top < inner.top - 0.5) wrong.push(`the top is cut by ${(inner.top - ink.top).toFixed(1)} px`);
  if (ink.bottom > inner.bottom + 0.5) wrong.push(`the bottom is cut by ${(ink.bottom - inner.bottom).toFixed(1)} px`);
  if (ink.left < inner.left - 0.5 || ink.right > inner.right + 0.5) wrong.push(`the sides: ink ${ink.left.toFixed(1)}..${ink.right.toFixed(1)} against ${inner.left.toFixed(1)}..${inner.right.toFixed(1)}`);
  return wrong;
};
// A colour of the page (style.css) as [red, green, blue].
const RGB = (name) => `(() => {
  const value = getComputedStyle(document.documentElement).getPropertyValue(${JSON.stringify(name)}).trim();
  return [1, 3, 5].map((at) => parseInt(value.slice(at, at + 2), 16));
})()`;
// The columns of #score (its canvas pixels: the window's at a ratio of 1) within the pixels from..to
// where a bar line of the first staff's band stands: inked in the four spaces of the grand staff's
// upper staff, in the gap between its two staves and in the four spaces of its lower staff (y 35 to
// 140), where nothing else stands so far down at once. (The pane must be 141 pixels high at least.)
const BAR_LINES = (from, to) => `(() => {
  const canvas = document.getElementById('score'), ctx = canvas.getContext('2d');
  const value = getComputedStyle(document.documentElement).getPropertyValue('--score-paper').trim();
  const paper = [1, 3, 5].map((at) => parseInt(value.slice(at, at + 2), 16));
  const inked = (x, y) => { const pixel = ctx.getImageData(x, y, 1, 1).data; return Math.abs(pixel[0] - paper[0]) + Math.abs(pixel[1] - paper[1]) + Math.abs(pixel[2] - paper[2]) > 60; };
  const found = [];
  for (let x = Math.max(0, ${Math.floor(from)}); x <= Math.min(canvas.width - 1, ${Math.ceil(to)}); x++) if ([35, 42, 49, 56, 70, 80, 90, 100, 119, 126, 133, 140].every((y) => inked(x, y))) found.push(x);
  return found;
})()`;
// The pixels of #score that have exactly a colour (the page's name for it): how many, the columns of the first and the
// last, and their highest and lowest rows.
const PIXELS_OF = (name) => `(() => {
  const canvas = document.getElementById('score'), data = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data;
  const [r, g, b] = ${RGB(name)};
  let count = 0, low = Infinity, high = -Infinity, top = Infinity, bottom = -Infinity;
  for (let i = 0; i < data.length; i += 4) {
    if (data[i] === r && data[i + 1] === g && data[i + 2] === b) {
      count += 1;
      const x = (i / 4) % canvas.width, y = Math.floor(i / 4 / canvas.width);
      low = Math.min(low, x); high = Math.max(high, x); top = Math.min(top, y); bottom = Math.max(bottom, y);
    }
  }
  return { count, low, high, top, bottom };
})()`;
// The ruler's bar lines in view: the column each is drawn at (draw.grid: a whole pixel and a half), and its bar's index, from 0.
const RULER_BARS = `(() => {
  const S = separator.S, [, numerator, denominator] = S.doc.timeSigs[0], bar = Math.round((S.doc.ppq * 4 * numerator) / denominator);
  const width = document.getElementById('ruler').clientWidth, lines = [];
  for (let index = 0; index * bar < S.doc.length; index++) {
    const x = Math.round((index * bar - S.view.scrollTick) * S.view.pxPerTick);
    if (x >= 0 && x <= width) lines.push({ index, x });
  }
  return lines;
})()`;
const SPACE = 7, BACK = 1.4 * SPACE; // a staff space in pixels; a bar line is drawn 1.4 spaces before its bar (score_view.js)

// The score's border dragged by the real mouse to a height of the window, and the panes' heights then.
async function dragBorder(page, toY) {
  const from = (await page.evaluate(HEIGHTS)).split;
  await page.mouse('down', from.x, from.y);
  for (let move = 1; move <= 5; move++) await page.mouse('move', from.x, from.y + ((toY - from.y) * move) / 5);
  await page.mouse('up', from.x, toY);
  await page.evaluate('pause(0.1)');
  return page.evaluate(HEIGHTS);
}
// The score as high as it goes (its border dragged to the top of the window: the roll keeps its 120 pixels).
const tallScore = (page) => dragBorder(page, 2);

step('with no staff the score pane is not there; the grand staff of the source takes its height from the roll, the three right ends in line', async (page, context) => {
  await page.evaluate('localStorage.clear()');
  await page.go(`${context.base}/`);
  await page.evaluate(themed('dark'));
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  // the roll showing no source (and there is no target yet): no staff
  await page.click('#roll-source');
  const none = await page.evaluate(HEIGHTS);
  if (await page.evaluate("document.getElementById('split-score').offsetParent !== null")) throw new Error('without a staff the second border is still there');
  if (none.shown || none.score !== 0) throw new Error(`without a staff the score pane is ${JSON.stringify(none)}`);
  if ((await page.evaluate(SCORE)).staves.length !== 0) throw new Error(`the roll showing nothing, the score has staves: ${JSON.stringify(await page.evaluate(SCORE))}`);
  const before = none.roll;
  await page.click('#roll-source');
  await page.evaluate(DRAWN);
  const given = await page.evaluate(HEIGHTS), score = await page.evaluate(SCORE);
  if (JSON.stringify(score.staves.map((staff) => [staff.key, staff.staves])) !== '[["source",2]]') throw new Error(`the sketch opened, the score's staves are ${JSON.stringify(score.staves)}`);
  const wanted = Math.min(2 * 12.5 * SPACE, given.room * 0.3);
  if (!given.shown || Math.abs(given.score - wanted) > 1 || given.roll < 119.5 || Math.abs(given.rows + given.roll + given.score - given.room) > 1) throw new Error(`a grand staff of 175 pixels: ${JSON.stringify(given)}`);
  if (given.roll >= before - 1) throw new Error(`the score took nothing from the roll: ${before} -> ${given.roll}`);
  if (given.off.some((off) => off !== 0)) throw new Error(`a canvas is off its box: ${given.off}`);
  const wrong = await page.evaluate(LOOK);
  if (wrong.length) throw new Error(`the page does not hold together: ${wrong.join('; ')}`);
  await context.shot('score-pane');
});

step('auto-arranged, the score has the grand staff and a staff for each target, as many notes on each as the roll shows, the viola in the alto clef; dark and light', async (page, context) => {
  await pressed(page, '#auto');
  // (to be read: zoomed in, from the beginning, the pane as high as it goes)
  for (let times = 0; times < 7; times++) await page.click('#zoom-in');
  await page.evaluate("(async () => { document.getElementById('hscroll').scrollLeft = 0; await pause(0.2); })()");
  await tallScore(page);
  await page.evaluate(DRAWN);
  if (!(await page.evaluate(READS))) throw new Error('zoomed in seven times, the Mozart sketch does not read');
  const { staves, bars, said } = await page.evaluate(SCORE);
  const targets = await page.evaluate("separator.S.project.targets.map((target) => ({ key: 't:' + target.id, instrument: target.instrument }))");
  const keys = ['source', ...targets.map((target) => target.key)];
  if (JSON.stringify(staves.map((staff) => staff.key)) !== JSON.stringify(keys)) throw new Error(`the staves are ${staves.map((staff) => staff.key)}, the tracks ${keys}`);
  if (staves[0].staves !== 2 || staves.slice(1).some((staff) => staff.staves !== 1)) throw new Error(`a grand staff and staves of one: ${JSON.stringify(staves)}`);
  const differ = await countsDiffer(page);
  if (differ.length) throw new Error(`the score and the roll differ: ${differ.join('; ')}`);
  const viola = targets.find((target) => target.instrument === 'va');
  if (!viola) throw new Error(`auto-arrange made no viola: ${JSON.stringify(targets)}`);
  const clefs = Object.fromEntries(staves.map((staff) => [staff.key, staff.clef]));
  const wantClef = { vn1: 'G', vn2: 'G', va: 'C3', vc: 'F', cb: 'F8', other: null };
  for (const target of targets) if (clefs[target.key] !== wantClef[target.instrument]) throw new Error(`the ${target.instrument} staff is in the clef ${clefs[target.key]}`);
  if (said !== null || !(bars[1] >= bars[0])) throw new Error(`the score draws nothing: it says ${said}, bars ${bars}`);
  const drawn = bars, all = await page.evaluate('separator.S.doc.length / (separator.S.doc.ppq * 4)');
  if (drawn[0] !== 0 || drawn[1] - drawn[0] + 1 >= all - 1) throw new Error(`zoomed in at the beginning the score drew bars ${drawn} of ${all}: only those in view and one more`);
  await context.shot('score-mozart-dark');
  await page.evaluate(themed('light'));
  await page.evaluate('pause(0.2)');
  await context.shot('score-mozart-light');
  await page.evaluate(themed('dark'));
});

step('the border of the score is dragged, folded to nothing, kept, and never leaves the roll less than 120 pixels', async (page, context) => {
  // (as high as its staves ask, the border not yet dragged)
  await page.evaluate("localStorage.removeItem('strings-separator.score')");
  await page.go(`${context.base}/`);
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  await pressed(page, '#auto');
  const drag = (from, toY) => dragBorder(page, toY);
  const before = await page.evaluate(HEIGHTS);
  if (before.kept !== null) throw new Error(`before any drag the page keeps the score's height ${before.kept}`);
  const first = await page.evaluate("document.getElementById('split').getBoundingClientRect().height");
  if (Math.abs(before.splitHeight - first) > 0.5) throw new Error(`the second border is ${before.splitHeight} px high, the first ${first}`);
  const taller = await drag(before.split, before.split.y - 40);
  if (Math.abs(taller.score - (before.score + 40)) > 1 || Math.abs(taller.roll - (before.roll - 40)) > 1 || taller.rows !== before.rows) throw new Error(`a drag of 40 up: ${JSON.stringify(before)} -> ${JSON.stringify(taller)}`);
  if (Math.abs(Number(taller.kept) - taller.score) > 1 || taller.off.some((off) => off !== 0)) throw new Error(`after the drag the page keeps ${taller.kept} for a score ${taller.score} high; canvases off ${taller.off}`);
  const top = await drag(taller.split, 2);
  if (top.roll < 119.5 || top.roll > 121 || top.score < taller.score) throw new Error(`dragged to the top of the window the roll is ${top.roll} px high, the score ${top.score}`);
  const folded = await drag(top.split, top.window - 2);
  if (folded.score !== 0 || !folded.shown || folded.kept !== '0' || folded.splitHeight < 1) throw new Error(`dragged to the bottom the score is ${JSON.stringify(folded)}: it folds, the pane and its border stay`);
  if (await page.evaluate(`document.getElementById('score').clientHeight`) !== 0) throw new Error('a folded pane has a canvas with a height');
  await context.shot('score-folded');
  const again = await drag(folded.split, folded.split.y - 90);
  if (Math.abs(again.score - 90) > 1) throw new Error(`a folded pane dragged up by 90 is ${again.score} high`);
  // kept for the next visit
  await page.go(`${context.base}/`);
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  await page.evaluate('pause(0.1)');
  const reloaded = await page.evaluate(HEIGHTS);
  if (Math.abs(reloaded.score - again.score) > 1) throw new Error(`after a reload the score is ${reloaded.score} px high, not ${again.score}`);
  // (the rows' kept height is the first border's own key)
  if (await page.evaluate("localStorage.getItem('strings-separator.split')") !== null) throw new Error('the score border wrote the rows\' key');
});

step("scrolled along and zoomed, the score's bar lines stand 1.4 spaces before the ruler's, to the pixel, and nothing is worked out again", async (page) => {
  await pressed(page, '#auto');
  const pane = (await tallScore(page)).score;
  if (pane < 150) throw new Error(`the score is ${pane} pixels high, too low to find its bar lines in`);
  for (let times = 0; times < 5; times++) await page.click('#zoom-in');
  await page.evaluate("(async () => { document.getElementById('hscroll').scrollLeft = 0; await pause(0.2); })()");
  await page.evaluate(DRAWN);
  const built = (await page.evaluate(SCORE)).built;
  const moves = [
    ['at the beginning', '0'],
    ['scrolled along', "document.getElementById('hscroll').scrollLeft += 700"],
    ['zoomed in', "document.getElementById('zoom-in').click()"],
    ['scrolled along again', "document.getElementById('hscroll').scrollLeft += 1300"],
    ['zoomed out', "document.getElementById('zoom-out').click()"],
  ];
  let checked = 0;
  for (const [what, move] of moves) {
    await page.evaluate(`(async () => { ${move}; await pause(0.2); })()`);
    // the first bar line in view far enough from the edge, not the first bar's (its time signature stands between the staves)
    const line = (await page.evaluate(RULER_BARS)).find((one) => one.index > 0 && one.x >= 40);
    if (!line) throw new Error(`${what}: no bar line of the ruler in view`);
    const found = await page.evaluate(BAR_LINES(line.x - BACK - 3, line.x - BACK + 3));
    if (!found.some((x) => Math.abs(x + BACK - line.x) <= 1)) throw new Error(`${what}: the ruler's bar ${line.index + 1} is at ${line.x}, the score's bar lines near ${(line.x - BACK).toFixed(1)} at ${JSON.stringify(found)}`);
    const now = await page.evaluate(SCORE);
    if (now.built !== built) throw new Error(`${what}: the score worked out ${now.built - built} staves again`);
    if (!(now.bars[0] <= line.index && now.bars[1] >= line.index)) throw new Error(`${what}: bar ${line.index} in view, bars ${now.bars} drawn`);
    checked += 1;
  }
  if (checked !== moves.length) throw new Error('not every view was looked at');
});

step('the playhead runs from the ruler down through the score, above the scroll bar', async (page, context) => {
  await page.click('#ruler');
  const line = await page.evaluate(`(() => {
    const at = document.getElementById('playhead').getBoundingClientRect(), ruler = document.getElementById('ruler').getBoundingClientRect();
    const score = document.getElementById('score-row').getBoundingClientRect(), scroll = document.getElementById('scroll-row').getBoundingClientRect();
    return { shown: getComputedStyle(document.getElementById('playhead')).display !== 'none', top: at.top, bottom: at.bottom, rulerTop: ruler.top, scoreBottom: score.bottom, scoreHeight: score.height, scrollTop: scroll.top };
  })()`);
  if (!line.shown || line.scoreHeight < 20 || line.top > line.rulerTop + 0.5 || line.bottom < line.scoreBottom - 0.5 || line.bottom > line.scrollTop + 0.5) throw new Error(`the playhead: ${JSON.stringify(line)}`);
  await context.shot('score-playhead');
  await page.evaluate("document.getElementById('stop').click()");
});

step('a note chosen in the roll is drawn in the colour of a chosen head in the score, where it stands, in the dark theme and in the light one', async (page, context) => {
  const none = await page.evaluate(PIXELS_OF('--score-chosen'));
  if (none.count !== 0) throw new Error(`with nothing chosen ${none.count} pixels of the score have the colour of what is chosen`);
  // a note in view on the first violin's staff, near the middle of the pane
  const note = await page.evaluate(`(() => {
    const S = separator.S, width = document.getElementById('roll').clientWidth;
    const x = (tick) => (tick - S.view.scrollTick) * S.view.pxPerTick;
    return separator.roll.shown().results.find((one) => one.targets[0] === S.project.targets[0].id && x(one.tick) > width * 0.3 && x(one.tick) < width * 0.7) ?? null;
  })()`);
  if (!note) throw new Error('no note of the first violin in the middle of the view');
  await page.evaluate(`separator.choose([${JSON.stringify(note.id)}])`);
  await page.evaluate('pause(0.1)');
  const x = await page.evaluate(`(${note.tick} - separator.S.view.scrollTick) * separator.S.view.pxPerTick`);
  // (its head where its written place is: moved to the nearest 16th, a head wide, on the other side of its stem when it stands aside)
  const sixteenth = await page.evaluate('separator.S.doc.ppq / 4 * separator.S.view.pxPerTick');
  for (const theme of ['dark', 'light']) {
    await page.evaluate(themed(theme));
    const chosen = await page.evaluate(PIXELS_OF('--score-chosen'));
    if (chosen.count < 20 || chosen.low < x - sixteenth / 2 - 2 * SPACE || chosen.high > x + sixteenth / 2 + 3 * SPACE) throw new Error(`${theme}: the note chosen at x ${x.toFixed(1)}: ${JSON.stringify(chosen)} pixels in the colour of a chosen head`);
    // a close look: about 500 × 220 pixels about the chosen heads, on the grand staff and the first violin's staff
    const at = await page.evaluate("(() => { const box = document.getElementById('score').getBoundingClientRect(); return [box.left, box.top, box.width, box.height]; })()");
    const tall = Math.max(220, chosen.bottom - chosen.top + 60), left = Math.max(0, at[0] + (chosen.low + chosen.high) / 2 - 250);
    const top = Math.max(at[1], at[1] + (chosen.top + chosen.bottom) / 2 - tall / 2);
    await context.shot(`score-chosen-${theme}`, { clip: [left, top, 500, Math.min(tall, at[1] + at[3] - top)] });
  }
  await page.evaluate(themed('dark'));
  await page.evaluate('separator.choose([])');
  await page.evaluate('pause(0.1)');
  if ((await page.evaluate(PIXELS_OF('--score-chosen'))).count !== 0) throw new Error('let go, the note is still drawn as chosen');
});

step('a note fixed by hand to another target works out the two staves it left and went to, and no other', async (page) => {
  const before = await page.evaluate(SCORE);
  const moved = await page.evaluate(`(() => {
    const S = separator.S, [first, second] = S.project.targets.map((target) => target.id);
    const note = separator.roll.shown().results.find((one) => one.targets.length === 1 && one.targets[0] === first && !one.doubled);
    separator.choose([note.id]);
    separator.hand({ kind: 'fix', target: second });
    return { from: 't:' + first, to: 't:' + second };
  })()`);
  const after = await page.evaluate(SCORE);
  if (after.built - before.built !== 2) throw new Error(`a note fixed to another target worked out ${after.built - before.built} staves`);
  const count = (score, key) => score.staves.find((staff) => staff.key === key).notes;
  if (count(after, moved.from) !== count(before, moved.from) - 1 || count(after, moved.to) !== count(before, moved.to) + 1) throw new Error(`the note did not go from ${moved.from} to ${moved.to}: ${JSON.stringify(after.staves)}`);
  const differ = await countsDiffer(page);
  if (differ.length) throw new Error(`the score and the roll differ: ${differ.join('; ')}`);
  await page.evaluate('separator.choose([])');
});

step('a note has one name a file: with the views changed and a staff worked out alone meanwhile, every staff writes its notes as the file names them', async (page) => {
  // What every staff writes against the names of the file (state.namedNotes, what a fresh page names them by):
  // the notes written otherwise, and how many staves and notes were looked at.
  const AGAINST_FILE = `(async () => {
    const { barsOf } = await import('/notation.js'), { namedNotes } = await import('/state.js'), doc = separator.S.doc;
    const { names } = namedNotes(doc, barsOf(doc.timeSigs, doc.keySigs, doc.ppq, doc.length));
    const written = separator.score.names(), wrong = [];
    let notes = 0;
    for (const [key, ofStaff] of Object.entries(written)) {
      for (const [id, name] of Object.entries(ofStaff)) {
        notes += 1;
        const own = names.get(id);
        if (name !== own.step + own.alter) wrong.push(key + ' ' + id + ': ' + name + ', the file ' + own.step + own.alter);
      }
    }
    return { wrong, staves: Object.keys(written).length, notes };
  })()`;
  const targets = await page.evaluate("separator.S.project.targets.map((target) => target.id)");
  // the roll's sources off, every target's view off but the first one's: only the first violin (and the deleted
  // notes) listed; a note of the first violin deleted, so that its staff and the deleted notes' are worked out alone
  await page.click('#roll-source');
  for (const id of targets.slice(1)) await page.click(`[data-key="t:${id}"] button.toggle.view`);
  const alone = await page.evaluate(SCORE);
  const listed = alone.staves.map((staff) => staff.key);
  if (!listed.includes(`t:${targets[0]}`) || listed.some((key) => key === 'source' || (key.startsWith('t:') && key !== `t:${targets[0]}`))) throw new Error(`only the first violin is to be listed: ${listed}`);
  await page.evaluate(`(() => {
    const note = separator.roll.shown().results.find((one) => one.targets.length === 1 && one.targets[0] === ${JSON.stringify(targets[0])} && !one.doubled);
    separator.choose([note.id]);
    separator.hand({ kind: 'delete' });
    separator.choose([]);
  })()`);
  await page.evaluate('pause(0.2)');
  if ((await page.evaluate(SCORE)).built - alone.built < 1) throw new Error('the first violin\'s staff was not worked out alone');
  // everything shown again: the other staves worked out now
  for (const id of targets.slice(1)) await page.click(`[data-key="t:${id}"] button.toggle.view`);
  await page.click('#roll-source');
  await page.evaluate('pause(0.2)');
  const against = await page.evaluate(AGAINST_FILE);
  if (against.staves !== targets.length + 2 || against.notes < 1000) throw new Error(`the names were read of ${against.staves} staves, ${against.notes} notes`);
  if (against.wrong.length) throw new Error(`${against.wrong.length} notes are written otherwise than the file names them: ${against.wrong.slice(0, 5).join('; ')}`);
  const differ = await countsDiffer(page);
  if (differ.length) throw new Error(`the score and the roll differ: ${differ.join('; ')}`);
});

step('the plain wheel moves the staves up and down, with a bar at the right end, and stops at the ends; Shift and Ctrl with it are the stage\'s', async (page, context) => {
  const wheel = (deltaY, more = '') => page.evaluate(`(async () => {
    const canvas = document.getElementById('score'), at = canvas.getBoundingClientRect();
    canvas.dispatchEvent(new WheelEvent('wheel', { deltaY: ${deltaY}, clientX: at.left + 200, clientY: at.top + 40, bubbles: true, cancelable: true ${more} }));
    await pause(0.15);
    return separator.score.scroll();
  })()`);
  const { staves, height } = await page.evaluate(SCORE);
  const content = staves.reduce((sum, staff) => sum + staff.staves, 0) * 12.5 * SPACE, most = content - height;
  if (!(most > 100)) throw new Error(`the staves (${content} px) do not go far beyond the pane (${height} px)`);
  // the bar: at the right end, the longest run of pixels in the colour of its thumb (--line-strong), its first and last row
  const bar = () => page.evaluate(`(() => {
    const canvas = document.getElementById('score'), data = canvas.getContext('2d').getImageData(canvas.width - 5, 0, 1, canvas.height).data;
    const [r, g, b] = ${RGB('--line-strong')};
    let best = null, from = null;
    for (let y = 0; y <= canvas.height; y++) {
      const thumb = y < canvas.height && data[4 * y] === r && data[4 * y + 1] === g && data[4 * y + 2] === b;
      if (thumb && from === null) from = y;
      if (!thumb && from !== null) { if (!best || y - from > best[1] - best[0] + 1) best = [from, y - 1]; from = null; }
    }
    return best;
  })()`);
  const top = await bar();
  if (!top || top[0] > 1 || Math.abs(top[1] - top[0] + 1 - (height * height) / content) > 2) throw new Error(`at the top the bar's thumb is ${JSON.stringify(top)}, for a pane of ${height} and staves of ${content}`);
  if (await wheel(100) !== 100) throw new Error('a notch of the wheel did not move the staves 100 pixels');
  const moved = await bar();
  if (!moved || Math.abs(moved[0] - (100 * height) / content) > 2) throw new Error(`moved 100 pixels the thumb is at ${JSON.stringify(moved)}`);
  if (await wheel(10000) !== most) throw new Error(`a long turn of the wheel did not stop at the end, ${most}`);
  if (await wheel(300) !== most) throw new Error('at the end the wheel moved the staves on');
  await context.shot('score-scrolled');
  if (await wheel(-100000) !== 0) throw new Error('a long turn back did not stop at the top');
  // Shift: along the piece; Ctrl: zoom. The staves stay where they are.
  const view = () => page.evaluate('({ ...separator.S.view })');
  const was = await view();
  if (await wheel(200, ', shiftKey: true') !== 0) throw new Error('Shift+wheel moved the staves up or down');
  const along = await view();
  if (!(along.scrollTick > was.scrollTick)) throw new Error(`Shift+wheel over the score did not scroll along: ${JSON.stringify([was, along])}`);
  if (await wheel(-100, ', ctrlKey: true') !== 0) throw new Error('Ctrl+wheel moved the staves up or down');
  if (!((await view()).pxPerTick > along.pxPerTick)) throw new Error('Ctrl+wheel over the score did not zoom');
  // (the staves fit: no bar, and the wheel moves nothing)
  await page.evaluate("document.getElementById('roll-target').click()");
  await page.evaluate('pause(0.2)');
  if (await bar() !== null || await wheel(100) !== 0) throw new Error('a grand staff alone has a bar, or moves with the wheel');
  await page.evaluate("document.getElementById('roll-target').click()");
  await page.evaluate('pause(0.2)');
});

step('while the score is folded nothing of it is worked out, though notes are fixed by hand; opened again, it works out what changed and draws it', async (page) => {
  const folded = await dragBorder(page, (await page.evaluate('innerHeight')) - 2);
  if (folded.score !== 0) throw new Error(`the score did not fold: ${folded.score}`);
  const before = await page.evaluate(SCORE);
  await page.evaluate(`(() => {
    const S = separator.S, [first, second] = S.project.targets.map((target) => target.id);
    const notes = separator.roll.shown().results.filter((one) => one.targets.length === 1 && one.targets[0] === first && !one.doubled).slice(0, 3);
    separator.choose(notes.map((note) => note.id));
    separator.hand({ kind: 'fix', target: second });
    separator.choose([]);
  })()`);
  await page.evaluate('pause(0.3)');
  const meanwhile = await page.evaluate(SCORE);
  if (meanwhile.built !== before.built) throw new Error(`folded, the score worked out ${meanwhile.built - before.built} staves`);
  const differ = await countsDiffer(page);
  if (differ.length) throw new Error(`folded, the score's list of staves is not the roll's: ${differ.join('; ')}`);
  await dragBorder(page, 300);
  await page.evaluate(DRAWN);
  const opened = await page.evaluate(SCORE);
  if (opened.built - before.built !== 2) throw new Error(`opened again, the score worked out ${opened.built - before.built} staves, not the two that changed`);
  if (!(opened.height > 0 && opened.bars[1] >= opened.bars[0])) throw new Error(`opened again, the score draws ${JSON.stringify(opened)}`);
});

step('at 1,000 pixels in the three languages the page holds together with the score', async (page, context) => {
  await page.size(1000, WINDOW.height);
  await page.evaluate('pause(0.3)');
  for (const code of ['ko', 'en', 'ja']) {
    await page.evaluate(language(code));
    const wrong = await page.evaluate(LOOK);
    if (wrong.length) throw new Error(`${code} at 1,000 pixels: ${wrong.join('; ')}`);
    await context.shot(`score-1000-${code}`);
  }
  await page.evaluate(language('ko'));
  await page.size(WINDOW.width, WINDOW.height);
  await page.evaluate('pause(0.3)');
});

step("a target not viewed takes its staff away, the roll's sources off the grand staff; the notes of a source out of use are not on it; a contrabass's staff in the bass clef with its 8", async (page, context) => {
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketchTwo'))})`);
  await pressed(page, '#auto');
  await page.evaluate(DRAWN);
  const keys = async () => (await page.evaluate(SCORE)).staves.map((staff) => staff.key);
  const all = await keys(), second = all[2];
  await page.click(`[data-key="${second}"] button.toggle.view`);
  if ((await keys()).includes(second) || (await keys()).length !== all.length - 1) throw new Error(`the view of ${second} off, the staves are ${await keys()}`);
  await page.click(`[data-key="${second}"] button.toggle.view`);
  if (JSON.stringify(await keys()) !== JSON.stringify(all)) throw new Error(`the view of ${second} on again, the staves are ${await keys()}`);
  await page.click('#roll-source');
  if ((await keys()).includes('source')) throw new Error('the roll showing no source, the grand staff is still there');
  await page.click('#roll-source');
  if ((await keys())[0] !== 'source') throw new Error('the roll showing the sources again, no grand staff');
  // the second source out of use: its notes are on no staff, the first's still on the grand staff
  const both = (await page.evaluate(SCORE)).staves[0].notes;
  const lower = await page.evaluate("separator.S.doc.tracks[1]");
  await page.click(`[data-key="s:${lower.id}"] button.toggle.use`);
  await page.evaluate('pause(0.3)');
  const upperOnly = (await page.evaluate(SCORE)).staves[0];
  if (upperOnly.key !== 'source' || upperOnly.notes >= both) throw new Error(`the second source out of use, the grand staff has ${upperOnly.notes} notes of ${both}`);
  const differ = await countsDiffer(page);
  if (differ.length) throw new Error(`a source out of use, the score and the roll differ: ${differ.join('; ')}`);
  await page.click(`[data-key="s:${lower.id}"] button.toggle.use`);
  await page.evaluate('pause(0.3)');
  // a target made a contrabass: its staff in the bass clef with its 8 (look at the picture)
  const last = (await keys()).filter((key) => key.startsWith('t:')).at(-1);
  await page.evaluate(typed(`[data-key="${last}"] select.instrument`, 'cb'));
  await page.evaluate('pause(0.2)');
  const clef = (await page.evaluate(SCORE)).staves.find((staff) => staff.key === last).clef;
  if (clef !== 'F8') throw new Error(`a contrabass's staff is in the clef ${clef}`);
  for (let times = 0; times < 7; times++) await page.click('#zoom-in');
  await page.evaluate("(async () => { document.getElementById('hscroll').scrollLeft = 0; await pause(0.2); })()");
  await tallScore(page);
  await page.evaluate(`(async () => { document.getElementById('score').dispatchEvent(new WheelEvent('wheel', { deltaY: 10000, bubbles: true, cancelable: true })); await pause(0.2); })()`);
  await context.shot('score-contrabass');
  const row = await page.evaluate("(() => { const at = document.getElementById('score-row').getBoundingClientRect(); return [at.left, at.top, at.width, at.height]; })()");
  await context.shot('score-contrabass-clefs', { clip: [row[0] + 300, row[1], 400, row[3]] });
});

step("a viola's row alone has the clef button: pressed, its staff goes from the alto clef to treble and bass by its notes, only that staff is worked out again and Render stays off; a cello, a viola again", async (page, context) => {
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  await pressed(page, '#auto');
  await page.evaluate(DRAWN);
  for (let times = 0; times < 7; times++) await page.click('#zoom-in');
  await page.evaluate("(async () => { document.getElementById('hscroll').scrollLeft = 0; await pause(0.2); })()");
  await tallScore(page);
  await page.evaluate(DRAWN);
  const targets = await page.evaluate("separator.S.project.targets.map((target) => ({ id: target.id, instrument: target.instrument }))");
  const violas = targets.filter((target) => target.instrument === 'va');
  if (violas.length !== 1) throw new Error(`auto-arrange made ${violas.length} violas: ${JSON.stringify(targets)}`);
  const [viola] = violas, key = `t:${viola.id}`, button = `[data-key="${key}"] button.clef`;
  const clefOfViola = async () => (await page.evaluate(SCORE)).staves.find((staff) => staff.key === key).clef;
  const whereButtons = await page.evaluate("[...document.querySelectorAll('button.clef')].map((one) => one.closest('.row').dataset.key)");
  if (JSON.stringify(whereButtons) !== JSON.stringify([key])) throw new Error(`the clef buttons are on the rows ${whereButtons}, the viola's is ${key}`);
  if ((await clefOfViola()) !== 'C3' || (await page.evaluate(`document.querySelector('${button}').getAttribute('aria-pressed')`)) !== 'false') throw new Error(`before the press the viola's clef is ${await clefOfViola()}`);
  // what the button is: Bravura's C clef in the row (the font is there), a balloon of its own, no title attribute
  const look = await page.evaluate(`(() => { const one = document.querySelector('${button}'), glyph = one.querySelector('.glyph'); return { glyph: glyph.textContent, shown: getComputedStyle(glyph).display, letters: getComputedStyle(one.querySelector('.letters')).display, tip: one.dataset.tip ?? null, title: one.hasAttribute('title'), font: getComputedStyle(glyph).fontFamily }; })()`);
  if (look.glyph !== '\uE05C' || look.shown === 'none' || look.letters !== 'none' || look.title || !/Bravura/.test(look.font)) throw new Error(`the button before the press: ${JSON.stringify(look)}`);
  const seen = { own: await page.evaluate(CLEF_BUTTON(button, `[data-key="${key}"] select.instrument`)) };
  if (CLEF_CUT(seen.own).length) throw new Error(`the C clef in the button: ${CLEF_CUT(seen.own).join('; ')} (${JSON.stringify(seen.own)})`);
  const seeViola = () => page.evaluate(`(async () => { document.getElementById('score').dispatchEvent(new WheelEvent('wheel', { deltaY: 300, bubbles: true, cancelable: true })); await pause(0.2); })()`);
  await seeViola();
  await page.move(5, 5);
  await context.shot('score-viola-own');
  const before = { render: await renderIs(page), built: (await page.evaluate(SCORE)).built, rendered: await page.evaluate('JSON.stringify(separator.S.rendered)'), message: (await messageNow(page)).text,
                   steps: await page.evaluate('separator.S.history.past.length') };
  await page.click(button);
  await page.evaluate('pause(0.3)');
  const after = { render: await renderIs(page), built: (await page.evaluate(SCORE)).built, rendered: await page.evaluate('JSON.stringify(separator.S.rendered)'), message: (await messageNow(page)).text,
                  steps: await page.evaluate('separator.S.history.past.length') };
  if ((await clefOfViola()) !== null) throw new Error(`pressed, the viola's clef is ${await clefOfViola()}`);
  if (after.built !== before.built + 1) throw new Error(`pressed, ${after.built - before.built} staves were worked out again, not one`);
  if (after.render !== before.render || after.rendered !== before.rendered || after.message !== before.message || after.steps !== before.steps) throw new Error(`pressed, the render, the message or the history changed: ${JSON.stringify(before)} -> ${JSON.stringify(after)}`);
  const state = await page.evaluate(`({ pressed: document.querySelector('${button}').getAttribute('aria-pressed'), glyph: document.querySelector('${button} .glyph').textContent, focus: document.activeElement.tagName, clefs: separator.S.clefs })`);
  if (state.pressed !== 'true' || state.glyph !== '\uE050\uE062' || state.focus === 'BUTTON' || JSON.stringify(state.clefs) !== JSON.stringify({ [viola.id]: 'auto' })) throw new Error(`after the press: ${JSON.stringify(state)}`);
  seen.auto = await page.evaluate(CLEF_BUTTON(button, `[data-key="${key}"] select.instrument`));
  if (CLEF_CUT(seen.auto).length) throw new Error(`the G and F clefs in the button: ${CLEF_CUT(seen.auto).join('; ')} (${JSON.stringify(seen.auto)})`);
  clefButtonWidth = seen.own.width;
  if (seen.auto.width !== seen.own.width || seen.auto.selectLeft !== seen.own.selectLeft) throw new Error(`the press moved the row: the button ${seen.own.width} -> ${seen.auto.width} px wide, the instrument select's left ${seen.own.selectLeft} -> ${seen.auto.selectLeft}`);
  await page.move(5, 5);
  await context.shot('score-viola-auto');
  // the button close up (taken at 6 times), in both states and both themes
  const near = await page.evaluate(`(() => { const at = document.querySelector(${JSON.stringify(button)}).getBoundingClientRect(); return [at.left - 12, at.top - 8, at.width + 24, at.height + 16]; })()`);
  const closeUp = async (state, theme) => { await page.move(5, 5); await context.shot(`score-viola-button-${state}-${theme}`, { clip: near, scale: 6 }); };
  await closeUp('auto', 'dark');
  await page.evaluate(themed('light'));
  await page.evaluate('pause(0.2)');
  await closeUp('auto', 'light');
  await page.click(button);
  await page.evaluate('pause(0.2)');
  await closeUp('own', 'light');
  await page.evaluate(themed('dark'));
  await page.evaluate('pause(0.2)');
  await closeUp('own', 'dark');
  // pressed twice by now: its own clef again; pressed once more it is in treble and bass, which a cello's instrument then drops
  if ((await clefOfViola()) !== 'C3' || Object.keys(await page.evaluate('separator.S.clefs')).length !== 0) throw new Error(`pressed twice, the viola's clef is ${await clefOfViola()}`);
  await page.click(button);
  // the instrument changed to a cello: no button, the bass clef; back to a viola: the button, the staff in its own clef
  await page.evaluate(typed(`[data-key="${key}"] select.instrument`, 'vc'));
  await page.evaluate('pause(0.2)');
  if (await page.evaluate("document.querySelectorAll('button.clef').length") !== 0 || (await clefOfViola()) !== 'F' || Object.keys(await page.evaluate('separator.S.clefs')).length !== 0) {
    throw new Error(`made a cello, the buttons are ${await page.evaluate("document.querySelectorAll('button.clef').length")}, its clef ${await clefOfViola()}, the page's clefs ${JSON.stringify(await page.evaluate('separator.S.clefs'))}`);
  }
  await page.evaluate(typed(`[data-key="${key}"] select.instrument`, 'va'));
  await page.evaluate('pause(0.2)');
  if (await page.evaluate("document.querySelectorAll('button.clef').length") !== 1 || (await clefOfViola()) !== 'C3') throw new Error(`made a viola again, its clef is ${await clefOfViola()}`);
  // the contrabass's clef with its 8 is the picture of the step before; here its clef alone
  const wrong = await page.evaluate(LOOK);
  if (wrong.length) throw new Error(`the page does not hold together: ${wrong.join('; ')}`);
});

step('when the music font cannot come, the score says so and the other panes go on as ever', async (page, context) => {
  const undo = await page.beforeEveryLoad("window.FontFace = class { constructor() {} load() { return Promise.reject(new Error('refused for the smoke test')); } };");
  try {
    await page.go(`${context.base}/`);
    await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
    await page.evaluate('pause(0.3)');
    const { said, staves, height } = await page.evaluate(SCORE);
    if (said !== 'score.failed' || !staves.length || !(height > 0)) throw new Error(`the font refused, the score says ${said} over ${staves.length} staves, ${height} px high`);
    if (!(await page.evaluate('separator.roll.draw()') > 0)) throw new Error('the font refused, the roll draws no note');
    const wrong = await page.evaluate(LOOK);
    if (wrong.length) throw new Error(`the font refused, the page does not hold together: ${wrong.join('; ')}`);
    await context.shot('score-font-failed');
    // the viola's clef button shows its letters, not the glyphs, in both states, as wide as with the font
    await pressed(page, '#auto');
    const viola = await page.evaluate("separator.S.project.targets.find((target) => target.instrument === 'va')?.id ?? null");
    if (!viola) throw new Error('auto-arrange made no viola');
    const button = `[data-key="t:${viola}"] button.clef`, ask = () => page.evaluate(CLEF_BUTTON(button, `[data-key="t:${viola}"] select.instrument`));
    const own = await ask();
    await page.click(button);
    const auto = await ask();
    if (own.glyphShown || !own.lettersShown || auto.glyphShown || !auto.lettersShown) throw new Error(`the font refused, the button shows glyphs, not letters: ${JSON.stringify([own, auto])}`);
    const words = [await wording(page, 'row.clef.own'), await wording(page, 'row.clef.auto')];
    if (own.letters !== words[0] || auto.letters !== words[1] || words.join() !== 'C,G·F') throw new Error(`the letters are "${own.letters}" and "${auto.letters}", the page's words ${words}`);
    if (own.width !== auto.width || own.selectLeft !== auto.selectLeft || (clefButtonWidth !== null && own.width !== clefButtonWidth)) throw new Error(`the letters' button is ${own.width} and ${auto.width} px wide (${clefButtonWidth} with the font), the select's left ${own.selectLeft} and ${auto.selectLeft}`);
    const at = await page.evaluate(`(() => { const box = document.querySelector(${JSON.stringify(button)}).getBoundingClientRect(); return [box.left - 12, box.top - 8, box.width + 24, box.height + 16]; })()`);
    await page.move(5, 5);
    await context.shot('score-viola-button-letters', { clip: at, scale: 6 });
  } finally {
    await undo();
  }
  await page.go(`${context.base}/`);
});

step('the Coriolan sketch as it opens (7,848 notes) is too narrow to read: the pane says so and works out nothing, auto-arranged too; zoomed in until it reads, its score within 3 seconds, a scroll drawn within 100 ms', async (page, context) => {
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('coriolanSketch'))})`);
  await page.evaluate(DRAWN);
  const notes = await page.evaluate('separator.S.doc.tracks.reduce((sum, track) => sum + track.notes.length, 0)');
  if (notes !== 7848) throw new Error(`the Coriolan sketch has ${notes} notes`);
  const opened = await page.evaluate(SCORE);
  if (opened.said !== 'score.zoom' || opened.bars[1] >= opened.bars[0] || await page.evaluate(READS)) throw new Error(`as it opens the score is ${JSON.stringify(opened)}`);
  await page.evaluate('separator.auto()');
  const arranged = await page.evaluate(SCORE);
  if (arranged.said !== 'score.zoom' || arranged.built !== opened.built || arranged.bars[1] >= arranged.bars[0] || arranged.staves.length < 3) throw new Error(`auto-arranged, too narrow to read, the score is ${JSON.stringify(arranged)} (it was ${JSON.stringify(opened)})`);
  await context.shot('score-coriolan');
  // zoomed in a press at a time; at the press that first reads, the time from the press until the staves are worked out and drawn
  let read = null;
  for (let presses = 1; presses <= 20 && !read; presses++) {
    const press = await page.evaluate(`(async () => {
      const began = performance.now();
      document.getElementById('zoom-in').click();
      await new Promise(requestAnimationFrame); // (the drawing asked for comes first in that frame)
      return { took: performance.now() - began, said: separator.score.said() };
    })()`);
    if (press.said === null) read = { ...press, presses };
  }
  if (!read || !(await page.evaluate(READS))) throw new Error('zoomed in twenty times, the score does not read');
  const now = await page.evaluate(SCORE);
  if (now.built - arranged.built !== now.staves.length || !(now.bars[1] >= now.bars[0])) throw new Error(`at the zoom that reads the score is ${JSON.stringify(now)}`);
  if (read.took > 3000) throw new Error(`the score took ${Math.round(read.took)} ms after the press that made it read`);
  await context.shot('score-coriolan-read');
  const drawing = await page.evaluate(`(async () => {
    const { drawScore } = await import('/score.js');
    const times = [], moved = [];
    for (let k = 0; k < 5; k++) {
      const was = separator.S.view.scrollTick;
      document.getElementById('hscroll').scrollLeft += 400;
      separator.S.view.scrollTick = document.getElementById('hscroll').scrollLeft / separator.S.view.pxPerTick;
      moved.push(separator.S.view.scrollTick - was);
      const from = performance.now();
      drawScore();
      times.push(performance.now() - from);
    }
    return { times, moved };
  })()`);
  if (drawing.moved.some((ticks) => !(ticks > 0))) throw new Error(`a scroll did not move the view: ${drawing.moved}`);
  if (Math.max(...drawing.times) > 100) throw new Error(`a scroll drew the score in ${drawing.times.map(Math.round)} ms`);
  if ((await page.evaluate(SCORE)).built !== now.built) throw new Error('a scroll worked out staves again');
  console.log(`  (the Coriolan sketch read after ${read.presses} presses of +; its score ${Math.round(read.took)} ms after that press; a scroll drawn in ${drawing.times.map((ms) => ms.toFixed(1)).join(', ')} ms)`);
  // (back to what a first visit sees)
  await page.evaluate('localStorage.clear()');
  await page.go(`${context.base}/`);
});

step('a fault in the score (its canvas refusing to measure a text) stops nothing else: the pane says so, the roll scrolls and draws, a note is fixed, Space plays, another file opens to its end; the canvas well again, the next change draws the score', async (page, context) => {
  // A sign of what the roll's canvas shows (it changes when the roll is drawn anew elsewhere), and the playhead
  // against where the view puts it.
  const ROLL_SIGN = `(() => {
    const canvas = document.getElementById('roll'), data = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data;
    let sign = 0;
    for (let i = 0; i < data.length; i += 4) sign = (sign * 31 + data[i] + 3 * data[i + 1] + 7 * data[i + 2]) % 1000000007;
    return sign;
  })()`;
  const PLAYHEAD = `(() => {
    const S = separator.S, line = document.getElementById('playhead'), x = Math.round((separator.player.tick() - S.view.scrollTick) * S.view.pxPerTick);
    const want = document.getElementById('ruler').getBoundingClientRect().left - document.getElementById('stage').getBoundingClientRect().left + x;
    return { tick: separator.player.tick(), playing: separator.player.playing, shown: line.style.display === 'block', left: line.style.left, want: want + 'px', x };
  })()`;
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  await pressed(page, '#auto');
  for (let times = 0; times < 7; times++) await page.click('#zoom-in');
  await page.evaluate("(async () => { document.getElementById('hscroll').scrollLeft = 0; await pause(0.2); })()");
  await page.evaluate(DRAWN);
  if ((await page.evaluate(SCORE)).said !== null) throw new Error(`zoomed in seven times, the Mozart sketch's score says ${(await page.evaluate(SCORE)).said}`);
  await page.click('#ruler'); // (the playhead in the middle of the view)
  const complained = page.complaints.length;
  // the score canvas's own context refuses to measure a text (its method replaced for this step)
  await page.evaluate(`(() => { document.getElementById('score').getContext('2d').measureText = () => { throw new Error('refused for the smoke test'); }; })()`);
  try {
    // scrolled along: the pane says its sentence and nothing else; the roll is drawn anew, the playhead placed where the view puts it
    const rollBefore = await page.evaluate(ROLL_SIGN);
    await page.evaluate("(async () => { document.getElementById('hscroll').scrollLeft += 300; await drawn(); })()");
    const faulted = await page.evaluate(SCORE), playhead = await page.evaluate(PLAYHEAD);
    if (faulted.said !== 'score.fault') throw new Error(`the score's canvas refusing, the pane says ${faulted.said}`);
    if ((await page.evaluate(ROLL_SIGN)) === rollBefore) throw new Error('scrolled along, the roll was not drawn anew');
    if (!playhead.shown || playhead.left !== playhead.want) throw new Error(`scrolled along, the playhead is not where the view puts it: ${JSON.stringify(playhead)}`);
    await context.shot('score-fault');
    // a note of the first violin in view chosen and fixed to the second target by its key
    const note = await page.evaluate(`(() => {
      const S = separator.S, width = document.getElementById('roll').clientWidth, x = (tick) => (tick - S.view.scrollTick) * S.view.pxPerTick;
      return separator.roll.shown().results.find((one) => one.targets.length === 1 && one.targets[0] === S.project.targets[0].id && x(one.tick) > 50 && x(one.tick) < width - 50) ?? null;
    })()`);
    if (!note) throw new Error('no note of the first violin in view');
    await page.evaluate(`separator.choose([${JSON.stringify(note.id)}])`);
    await page.key('Digit2');
    const fixed = await page.evaluate(`({ manual: separator.S.project.manual[${JSON.stringify(note.id)}] ?? null, second: separator.S.project.targets[1].id })`);
    const fixedSaid = await wording(page, 'hand.fixed', { notes: await wording(page, 'render.notes.one', { n: 1 }), track: 'T2' });
    const afterFix = await messageNow(page);
    if (JSON.stringify(fixed.manual) !== JSON.stringify([fixed.second]) || !afterFix.text.startsWith(fixedSaid) || afterFix.kind !== 'good') throw new Error(`the note fixed: ${JSON.stringify(fixed)}, the message "${afterFix.text}" (${afterFix.kind})`);
    await page.evaluate('separator.choose([])');
    // Space plays, and the playhead goes along (looked at in the frame that has just placed it: between frames the
    // playing goes on and the place the view gives it is already a pixel further; 0.6 s on: how far it goes is tested)
    await page.key('Space');
    const atFrame = `await new Promise((resolve) => requestAnimationFrame(resolve)); return ${PLAYHEAD};`;
    const playing = await page.evaluate(`(async () => { await until(() => separator.player.playing, 30); await pause(0.2); ${atFrame} })()`);
    const later = await page.evaluate(`(async () => { await pause(0.6); ${atFrame} })()`);
    await page.key('Space');
    await page.click('#stop');
    if (!playing.playing || !(later.tick > playing.tick) || later.left === playing.left || !later.shown || later.left !== later.want) throw new Error(`Space: ${JSON.stringify(playing)} then ${JSON.stringify(later)}`);
    // another file opens to its end: its roll fitted up and down (the pitch axis set anew), its sentence said
    await page.evaluate('separator.S.roll = { top: 30, pxPerKey: 3 }');
    await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketchTwo'))})`);
    const opened = await page.evaluate("({ name: separator.S.file.name, roll: separator.S.roll, busy: separator.S.busy, said: separator.score.said() })");
    const openedSaid = await messageNow(page);
    if (opened.name !== 'mozart-k525-2.two.mid' || opened.busy !== null || (opened.roll.top === 30 && opened.roll.pxPerKey === 3)) throw new Error(`the second file opened: ${JSON.stringify(opened)}`);
    if (!openedSaid.text.startsWith(`${opened.name}:`) || openedSaid.kind !== 'good' || /error/i.test(openedSaid.text)) throw new Error(`the second file opened, the message says "${openedSaid.text}" (${openedSaid.kind})`);
    if (opened.said !== 'score.fault') throw new Error(`the second file opened with the canvas refusing, the pane says ${opened.said}`);
  } finally {
    await page.evaluate(`(() => { delete document.getElementById('score').getContext('2d').measureText; })()`);
  }
  // the canvas well again: the next change of the state (auto-arrange) draws the score, zoomed in its staves
  await pressed(page, '#auto');
  if ((await page.evaluate(SCORE)).said === 'score.fault') throw new Error('the canvas well again and the state changed, the pane still says the fault');
  for (let times = 0; times < 7; times++) await page.click('#zoom-in');
  await page.evaluate(DRAWN);
  const again = await page.evaluate(SCORE);
  if (again.said !== null || !(again.bars[1] >= again.bars[0])) throw new Error(`the canvas well again, the score is ${JSON.stringify(again)}`);
  // what the page complained of meanwhile: the fault, written once, and nothing else
  const added = page.complaints.splice(complained);
  const fault = added.filter((complaint) => /^console\.error: the score cannot be shown: .*refused for the smoke test/s.test(complaint));
  if (fault.length !== 1 || added.length !== 1) throw new Error(`the page complained, in turn:\n  ${added.join('\n  ')}`);
  await page.evaluate('localStorage.clear()');
  await page.go(`${context.base}/`);
});
}
