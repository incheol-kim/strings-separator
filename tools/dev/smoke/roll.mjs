// The piano roll under the rows, and choosing result notes on it.

import { WINDOW } from '../browser.mjs';
import { CORNER, LOOK, renderIs, COUNT_REQUESTS, UNKEPT, themed } from './helpers.mjs';
import { CHOSEN, chosenIs, pressAt, PRESSABLE, ROLL_THERE } from './helpers_roll.mjs';

export default function (step, ctx) {
const { piece } = ctx;

// How many pixels of #roll, along the middle of the seven rows of pitches about its middle, have the
// colour of one of the target tracks: result notes drawn there, not only the ground. Counted with
// the sources' outlines out of the roll (its toggle, switched back after), since a source's colour
// may be a target's (S1 and T1 share theirs).
const ROLL_COLOURED = `(async () => {
  const { trackColor, pitchToY, yToPitch } = await import('/geometry.js');
  const S = separator.S, light = document.documentElement.dataset.theme === 'light';
  const sources = document.getElementById('roll-source'), shown = sources.checked;
  if (shown) sources.click();
  const want = S.project.targets.map((target, place) => trackColor(place + 1, light)).map((hex) => [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16)));
  const canvas = document.getElementById('roll'), ratio = devicePixelRatio || 1, ctx = canvas.getContext('2d');
  const middle = yToPitch(canvas.clientHeight / 2, S.roll);
  let count = 0;
  for (let pitch = middle - 3; pitch <= middle + 3; pitch++) {
    const y = Math.round((pitchToY(pitch, S.roll) + S.roll.pxPerKey / 2) * ratio);
    if (y < 0 || y >= canvas.height) continue;
    const line = ctx.getImageData(0, y, canvas.width, 1).data;
    for (let at = 0; at < line.length; at += 4) {
      if (line[at + 3] === 255 && want.some((rgb) => rgb.every((value, k) => Math.abs(line[at + k] - value) <= 6))) count++;
    }
  }
  const sourcesOff = separator.S.rollView.source === false;
  if (shown) sources.click();
  return sourcesOff || !shown ? count : -1; // (-1: the sources could not be taken out of the roll)
})()`;

step("the roll shows the sources' notes of a file just opened, and the result notes after auto-arrange", async (page, context) => {
  await page.evaluate('localStorage.clear()');
  await page.go(`${context.base}/`);
  await page.evaluate(themed('dark'));
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  const opened = await page.evaluate(`(() => {
    const shown = separator.roll.shown(), left = document.querySelector('#roll-row > .left').getBoundingClientRect(), keys = document.getElementById('keys').getBoundingClientRect();
    return { sources: shown.sources.length, results: shown.results.length, notes: separator.S.doc.tracks[0].notes.length,
             keys: [keys.width, Math.abs(keys.right - (left.right - 1))], toggles: ['roll-source', 'roll-target'].map((id) => document.getElementById(id).disabled) };
  })()`);
  if (opened.sources !== opened.notes || opened.results !== 0) throw new Error(`a file just opened: the roll shows ${opened.sources} sources' notes of ${opened.notes}, and ${opened.results} result notes`);
  if (opened.keys[0] !== 48 || opened.keys[1] > 0.5) throw new Error(`#keys is ${opened.keys[0]} px wide, ${opened.keys[1]} px from the right end of the left side`);
  if (opened.toggles.some(Boolean)) throw new Error(`with a file open the roll's toggles are off: ${opened.toggles}`);
  const placed = await page.evaluate(`(async () => {
    await separator.auto();
    const { copies } = await import('/state.js');
    const S = separator.S;
    return { results: separator.roll.shown().results.length, notes: new Set(copies(S.doc, S.project, S.aside).map((note) => note.id)).size };
  })()`);
  if (placed.results === 0 || placed.results !== placed.notes) throw new Error(`after auto-arrange the roll shows ${placed.results} result notes for ${placed.notes} notes placed`);
  const coloured = await page.evaluate(ROLL_COLOURED);
  if (coloured < 10) throw new Error(`${coloured} pixels about the middle of #roll have a target's colour`);
  await page.move(...CORNER);
  await context.shot('roll-auto');
});

step("the roll's view toggles and a row's view take notes out of the roll, not out of the rows or the sound", async (page) => {
  const before = await page.evaluate(`(async () => {
    const { soundTracks } = await import('/mix.js');
    const S = separator.S, player = separator.player;
    window.rowsDrawn = () => [...document.querySelectorAll('#tracks .row canvas')].map((canvas) => canvas.toDataURL()).join();
    window.heardNow = () => JSON.stringify([soundTracks(S.doc, S.project, S.aside), player.state.gains]);
    if (!window.loads) {
      const load = player.load;
      player.load = function (...given) { window.loads.count += 1; return load.apply(this, given); };
    }
    window.loads = { count: 0 };
    window.before = { rows: rowsDrawn(), heard: heardNow() };
    return { results: separator.roll.shown().results.length };
  })()`);
  await page.evaluate(COUNT_REQUESTS);
  const look = `(() => { const shown = separator.roll.shown(); return { results: shown.results.length, sources: shown.sources.length, view: { ...separator.S.rollView },
    rows: rowsDrawn() === window.before.rows, heard: heardNow() === window.before.heard, loads: window.loads.count, asked: ${UNKEPT}.length,
    focused: document.activeElement === document.getElementById('roll-target') }; })()`;
  await page.click('#roll-target');
  const off = await page.evaluate(look);
  if (off.results !== 0 || off.sources === 0 || off.view.target !== false || off.view.source !== true) throw new Error(`#roll-target off: ${JSON.stringify(off)}`);
  if (!off.rows || !off.heard || off.loads !== 0 || off.asked !== 0 || off.focused) throw new Error(`#roll-target off changed the rows, the sound or asked the server, or keeps the focus: ${JSON.stringify(off)}`);
  await page.click('#roll-target');
  const on = await page.evaluate(look);
  if (on.results !== before.results || on.view.target !== true) throw new Error(`#roll-target on again: ${JSON.stringify(on)}`);
  // T1's view off: the notes placed on T1 alone leave the roll
  const first = await page.evaluate('separator.S.project.targets[0].id');
  await page.click(`[data-key="t:${first}"] .view`);
  const hidden = await page.evaluate(`(() => {
    const S = separator.S, results = separator.roll.shown().results;
    const elsewhere = Object.values(S.project.placement).filter((ids) => ids.length === 0 || ids.some((id) => id !== '${first}')).length;
    return { results: results.length, elsewhere, onFirst: results.filter((note) => note.targets.includes('${first}')).length, ...${look} };
  })()`);
  if (hidden.results !== hidden.elsewhere || hidden.onFirst !== 0 || hidden.results >= before.results) throw new Error(`T1's view off: ${JSON.stringify(hidden)}`);
  if (!hidden.rows || !hidden.heard || hidden.loads !== 0 || hidden.asked !== 0) throw new Error(`T1's view off changed the rows or the sound, or asked the server: ${JSON.stringify(hidden)}`);
  await page.click(`[data-key="t:${first}"] .view`);
  if ((await page.evaluate('separator.roll.shown().results.length')) !== before.results) throw new Error("T1's view on again does not bring its notes back");
});

step('the wheel moves the roll up and down within the keys, zoom-fit fits it again', async (page) => {
  await page.click('#zoom-fit');
  // A wheel turned over an element (deltaY < 0: away from the hand), with the keys given held. With
  // Shift the view moves when the scroll bar's scroll event comes, at a frame: that is waited for.
  const wheel = (selector, options) => page.evaluate(`(async () => {
    const over = document.querySelector(${JSON.stringify(selector)}), at = over.getBoundingClientRect(), from = separator.S.view.scrollTick;
    over.dispatchEvent(new WheelEvent('wheel', { clientX: at.left + at.width / 2, clientY: at.top + at.height / 2, bubbles: true, cancelable: true, ...${JSON.stringify(options)} }));
    for (let tries = 0; ${Boolean(options.shiftKey)} && separator.S.view.scrollTick === from && tries < 40; tries++) await pause(0.05);
    await pause(0.2);
    const roll = document.getElementById('roll');
    return { roll: { ...separator.S.roll }, view: { ...separator.S.view }, height: roll.clientHeight };
  })()`);
  const first = await page.evaluate('({ ...separator.S.roll })');
  const up = await wheel('#roll', { deltaY: -100 });
  if (Math.abs(up.roll.top - (first.top + 3)) > 1e-9 || up.roll.pxPerKey !== first.pxPerKey) throw new Error(`the wheel up moved the roll from ${JSON.stringify(first)} to ${JSON.stringify(up.roll)}`);
  const down = await wheel('#roll', { deltaY: 100 });
  if (Math.abs(down.roll.top - first.top) > 1e-9) throw new Error(`the wheel down again: ${JSON.stringify(down.roll)}, not ${JSON.stringify(first)}`);
  // a touchpad's many small steps move it by their sum: twenty-five of 4 pixels are a notch, three rows
  // in all (not three each); ten of 30 pixels down, nine rows
  const summed = await page.evaluate(`(async () => {
    const roll = document.getElementById('roll'), at = roll.getBoundingClientRect(), tops = [separator.S.roll.top];
    for (const [count, deltaY] of [[25, -4], [10, 30]]) {
      for (let step = 0; step < count; step++) roll.dispatchEvent(new WheelEvent('wheel', { clientX: at.left + at.width / 2, clientY: at.top + at.height / 2, deltaY, bubbles: true, cancelable: true }));
      await pause(0.2);
      tops.push(separator.S.roll.top);
    }
    return tops;
  })()`);
  if (Math.abs(summed[1] - (first.top + 3)) > 1e-9 || Math.abs(summed[2] - (first.top - 6)) > 1e-9) throw new Error(`small steps of the wheel moved the roll from ${summed[0]} to ${summed[1]} and ${summed[2]}, not ${first.top + 3} and ${first.top - 6}`);
  await wheel('#roll', { deltaY: -200 });
  let highest = down;
  for (let times = 0; times < 50; times++) highest = await wheel('#keys', { deltaY: -100 });
  if (highest.roll.top !== 127) throw new Error(`at the top end the roll begins at ${highest.roll.top}`);
  let lowest = highest;
  for (let times = 0; times < 50; times++) lowest = await wheel('#roll', { deltaY: 100 });
  const below = lowest.roll.top - lowest.height / lowest.roll.pxPerKey; // (the row that begins at the lower edge: -1 when row 0 ends there)
  if (Math.abs(below + 1) > 1e-9) throw new Error(`at the bottom end row ${below} begins at the lower edge, not row -1 (row 0 the last shown)`);
  // Shift+wheel and Ctrl+wheel over the roll go along the piece and zoom, as over the rows; the plain wheel over the rows leaves the roll
  await page.click('#zoom-fit');
  for (let times = 0; times < 3; times++) await page.click('#zoom-in');
  const along = await page.evaluate('({ roll: { ...separator.S.roll }, view: { ...separator.S.view } })');
  const shifted = await wheel('#roll', { deltaY: 200, shiftKey: true });
  if (!(shifted.view.scrollTick > along.view.scrollTick) || shifted.roll.top !== along.roll.top) throw new Error(`Shift+wheel over the roll: ${JSON.stringify(along)} -> ${JSON.stringify(shifted)}`);
  const zoomed = await wheel('#roll', { deltaY: -100, ctrlKey: true });
  if (!(zoomed.view.pxPerTick > shifted.view.pxPerTick) || zoomed.roll.top !== along.roll.top) throw new Error(`Ctrl+wheel over the roll: ${JSON.stringify(shifted)} -> ${JSON.stringify(zoomed)}`);
  const rows = await wheel('#tracks .row canvas', { deltaY: -100 });
  if (rows.roll.top !== along.roll.top) throw new Error(`the wheel over the rows moved the roll to ${rows.roll.top}`);
  await page.click('#zoom-fit');
  const fitted = await page.evaluate('({ ...separator.S.roll })');
  if (fitted.top !== first.top || fitted.pxPerKey !== first.pxPerKey) throw new Error(`#zoom-fit gave the roll ${JSON.stringify(fitted)}, not ${JSON.stringify(first)}`);
});

step('the border between the rows and the roll is dragged, kept, and never leaves the roll less than 120 pixels', async (page, context) => {
  const heights = `(() => {
    const split = document.getElementById('split').getBoundingClientRect(), roll = document.getElementById('roll');
    return { rows: document.getElementById('tracks').getBoundingClientRect().height, roll: document.getElementById('roll-row').getBoundingClientRect().height,
             drawn: roll.height / (devicePixelRatio || 1) - roll.clientHeight, kept: localStorage.getItem('strings-separator.split'),
             split: { x: split.left + split.width / 2, y: split.top + split.height / 2 }, window: innerHeight };
  })()`;
  // A drag of the border from where it is to a height of the window, in five moves as a hand makes it.
  const drag = async (from, toY) => {
    await page.mouse('down', from.x, from.y);
    for (let move = 1; move <= 5; move++) await page.mouse('move', from.x, from.y + ((toY - from.y) * move) / 5);
    await page.mouse('up', from.x, toY);
    await page.evaluate('pause(0.1)');
    return page.evaluate(heights);
  };
  const before = await page.evaluate(heights);
  if (before.kept !== null) throw new Error(`before any drag the page keeps the height ${before.kept}`);
  const lower = await drag(before.split, before.split.y + 60);
  if (Math.abs(lower.rows - (before.rows + 60)) > 1 || Math.abs(lower.roll - (before.roll - 60)) > 1) throw new Error(`a drag of 60 px: rows ${before.rows} -> ${lower.rows}, roll ${before.roll} -> ${lower.roll}`);
  if (Math.abs(Number(lower.kept) - lower.rows) > 1 || lower.drawn !== 0) throw new Error(`after the drag the page keeps ${lower.kept} for rows ${lower.rows} high, and the roll's canvas is ${lower.drawn} px off its box`);
  const bottom = await drag(lower.split, lower.window - 2);
  if (bottom.roll < 119.5 || bottom.roll > 121) throw new Error(`dragged to the bottom of the window the roll is ${bottom.roll} px high`);
  const top = await drag(bottom.split, 2);
  if (Math.abs(top.rows - 62) > 0.5) throw new Error(`dragged to the top of the window the rows are ${top.rows} px high`);
  const chosen = await drag(top.split, top.split.y + 150);
  // kept for the next visit, before a file is opened and with one
  await page.go(`${context.base}/`);
  const again = await page.evaluate(`({ ...${heights}, toggles: ['roll-source', 'roll-target'].map((id) => document.getElementById(id).disabled), shown: separator.roll.shown() })`);
  if (Math.abs(again.rows - chosen.rows) > 1) throw new Error(`after a reload the rows are ${again.rows} px high, not ${chosen.rows}`);
  if (again.toggles.join() !== 'true,true' || again.shown.sources.length + again.shown.results.length !== 0) throw new Error(`with no file open: the roll's toggles off ${again.toggles}, notes shown ${JSON.stringify(again.shown)}`);
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  const opened = await page.evaluate(heights);
  if (Math.abs(opened.rows - chosen.rows) > 1) throw new Error(`with a file open the rows are ${opened.rows} px high, not ${chosen.rows}`);
  await context.shot('roll-dragged');
  // (back to what a first visit sees, for the steps that follow)
  await page.evaluate('localStorage.clear()');
  await page.go(`${context.base}/`);
});

step('the roll in both themes and at 1000 pixels wide', async (page, context) => {
  await page.evaluate(`(async () => { await separator.openPath(${JSON.stringify(piece('sketch'))}); await separator.auto(); })()`);
  for (const [width, height, theme, shot] of [[1600, 950, 'light', 'roll-light'], [1000, 800, 'dark', 'roll-narrow']]) {
    await page.size(width, height);
    await page.evaluate(themed(theme));
    await page.move(width - 5, height - 5);
    const wrong = await page.evaluate(LOOK);
    if (wrong.length) throw new Error(`at ${width} px, ${theme}: ${wrong.join('; ')}`);
    const coloured = await page.evaluate(ROLL_COLOURED);
    if (coloured < 10) throw new Error(`at ${width} px, ${theme}: ${coloured} pixels about the middle of #roll have a target's colour`);
    await context.shot(shot);
  }
  await page.size(WINDOW.width, WINDOW.height);
  await page.evaluate(themed('dark'));
});

step('the roll draws a fixed, a doubled, a deleted, an out-of-range fixed and a pale note each in its own way', async (page, context) => {
  // After auto-arrange, through the tools (nothing is fixed or deleted by hand on the page yet): of
  // notes that follow one another, one fixed where it is, one on two targets, one deleted, one fixed
  // on a string whose range is then narrowed to leave it outside, the target of another muted; one
  // more chosen, and one fixed where it is and chosen.
  const made = await page.evaluate(`(async () => {
    await separator.openPath(${JSON.stringify(piece('sketch'))});
    await separator.auto();
    const S = separator.S, strings = S.project.targets.filter((target) => target.instrument !== 'other').map((target) => target.id);
    const notes = separator.roll.shown().results.filter((note) => note.tick >= S.doc.ppq * 8 && strings.includes(note.targets[0])).sort((a, b) => a.tick - b.tick || a.pitch - b.pitch);
    const on = (note) => note.targets[0];
    const doubled = notes[0];
    const fixed = notes.find((note) => note !== doubled);
    const deleted = notes.find((note) => ![doubled, fixed].includes(note));
    const outside = notes.find((note) => ![doubled, fixed, deleted].includes(note) && on(note) !== on(fixed));
    const second = strings.find((id) => id !== on(doubled));
    // (the muted target is none of the fixed notes': the doubled note stays unfaded by its other side)
    const pale = notes.find((note) => ![doubled, fixed, deleted, outside].includes(note) && ![on(fixed), on(outside)].includes(on(note)));
    // (the chosen ones two rows or more from the others: a ring, drawn over everything, may cover a neighbour narrow enough)
    const apart = (note) => [doubled, fixed, deleted, outside].every((other) => Math.abs(other.pitch - note.pitch) >= 2);
    const chosen = notes.find((note) => ![doubled, fixed, deleted, outside, pale].includes(note) && on(note) !== on(pale) && apart(note));
    const fixedChosen = notes.find((note) => ![doubled, fixed, deleted, outside, pale, chosen].includes(note) && ![on(pale), on(outside)].includes(on(note)) && apart(note)
                                     && Math.abs(note.pitch - chosen.pitch) >= 2);
    if (!outside || !pale || !chosen || !fixedChosen) return { missing: true, targets: S.project.targets };
    const all = [doubled, fixed, deleted, outside, pale, chosen, fixedChosen];
    const instrument = S.project.targets.find((target) => target.id === on(outside)).instrument;
    const manual = { ...S.project.manual, [fixed.id]: [on(fixed)], [deleted.id]: [], [outside.id]: [on(outside)], [fixedChosen.id]: [on(fixedChosen)] };
    const placement = { ...S.project.placement, [doubled.id]: S.project.targets.map((target) => target.id).filter((id) => [on(doubled), second].includes(id)),
                        [fixed.id]: [on(fixed)], [deleted.id]: [], [outside.id]: [on(outside)], [fixedChosen.id]: [on(fixedChosen)] };
    const ranges = { ...S.project.ranges, [instrument]: [outside.pitch + 1, Math.max(outside.pitch + 1, S.project.ranges[instrument][1])] };
    S.project = { ...S.project, manual, placement, ranges };
    S.mix = { ...S.mix, ['t:' + on(pale)]: { mute: true } };
    S.chosen = [chosen.id, fixedChosen.id];
    separator.refresh();
    return { ids: { doubled: doubled.id, fixed: fixed.id, deleted: deleted.id, outside: outside.id, pale: pale.id, chosen: chosen.id, fixedChosen: fixedChosen.id },
             muted: 't:' + on(pale),
             from: Math.min(...all.map((note) => note.tick)), to: Math.max(...all.map((note) => note.tick + note.dur)),
             shortest: Math.min(...all.map((note) => note.dur)), low: Math.min(...all.map((note) => note.pitch)), high: Math.max(...all.map((note) => note.pitch)) };
  })()`);
  if (made.missing) throw new Error(`the sketch's targets after auto-arrange do not give the kinds on seven notes: ${JSON.stringify(made.targets)}`);
  const flags = await page.evaluate(`(async () => {
    const { faded } = await import('/mix.js'), { trackKeys } = await import('/state.js');
    const S = separator.S, results = separator.roll.shown().results, of = (id) => results.find((note) => note.id === id);
    const pale = faded(trackKeys(S.doc, S.project, S.aside), S.mix, S.listen, S.project);
    return { notes: Object.fromEntries(Object.entries(${JSON.stringify(made.ids)}).map(([kind, id]) => [kind, of(id)])), pale };
  })()`);
  const { doubled, fixed, deleted, outside, pale, fixedChosen } = flags.notes;
  if (!doubled?.doubled || doubled.targets.length !== 2 || doubled.fixed) throw new Error(`the doubled note: ${JSON.stringify(doubled)}`);
  if (!fixed?.fixed || fixed.outside || fixed.doubled) throw new Error(`the fixed note: ${JSON.stringify(fixed)}`);
  if (!fixedChosen?.fixed || fixedChosen.outside) throw new Error(`the fixed and chosen note: ${JSON.stringify(fixedChosen)}`);
  if (deleted?.targets.join() !== 'deleted' || deleted.fixed) throw new Error(`the deleted note: ${JSON.stringify(deleted)}`);
  if (!outside?.fixed || !outside.outside) throw new Error(`the out-of-range fixed note: ${JSON.stringify(outside)}`);
  if (!flags.pale.includes(made.muted) || pale?.targets.some((id) => !flags.pale.includes(`t:${id}`))) throw new Error(`the pale note ${JSON.stringify(pale)}, the rows drawn pale ${flags.pale}`);
  // close enough that the shortest of them is 30 pixels wide (as far as all of them fit), their pitches filling the roll
  await page.evaluate(`(async () => {
    const S = separator.S, { fitPitch } = await import('/geometry.js'), { scrollToTick } = await import('/app.js');
    S.view.pxPerTick = Math.min(0.9, 30 / ${made.shortest}, (document.getElementById('roll').clientWidth - 120) / ${made.to - made.from});
    S.roll = fitPitch(${made.low}, ${made.high}, document.getElementById('roll').clientHeight);
    scrollToTick(${made.from} - 60 / S.view.pxPerTick);
    await pause(0.2);
  })()`);
  const seen = await page.evaluate(`Object.fromEntries(Object.entries(${JSON.stringify(made.ids)}).map(([kind, id]) => [kind, separator.roll.placeOf(id)]))`);
  const unseen = Object.keys(seen).filter((kind) => seen[kind] === null);
  if (unseen.length) throw new Error(`not in the roll's view: ${unseen.join(', ')} (${JSON.stringify(made)})`);
  await page.move(...CORNER);
  await context.shot('roll-kinds');
  await page.evaluate(themed('light'));
  await context.shot('roll-kinds-light');
  await page.evaluate(themed('dark'));
  console.log(`  (close: ${Object.entries(seen).map(([kind, at]) => `${kind} at ${Math.round(at.x)},${Math.round(at.y)}`).join(', ')})`);
  // At the zoom a file opens with, where the notes are narrow, every mark is there: the out-of-range
  // note's border in --bad, the fixed notes' caps in --note-pin (the chosen one's inside its ring),
  // the deleted note's frame in --note-deleted, hollow (less than half of its rectangle in that
  // colour), both colours of the doubled note.
  await page.click('#zoom-fit');
  await page.evaluate('pause(0.2)');
  const marks = await page.evaluate(`(async () => {
    const { noteBox, trackColor } = await import('/geometry.js');
    const S = separator.S, results = separator.roll.shown().results, of = (id) => results.find((note) => note.id === id);
    const canvas = document.getElementById('roll'), ctx = canvas.getContext('2d'), ratio = devicePixelRatio || 1;
    const rgb = (hex) => [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16));
    const token = (name) => rgb(getComputedStyle(document.documentElement).getPropertyValue(name).trim());
    const colourOf = (target) => rgb(trackColor(S.project.targets.findIndex((one) => one.id === target) + 1, false));
    const same = (pixel, colour) => pixel[3] === 255 && colour.every((value, k) => Math.abs(pixel[k] - value) <= 6);
    // How many pixels of a colour lie on a note's rectangle, and \`pad\` pixels about it, of how many.
    const on = (id, colour, pad = 0) => {
      const box = noteBox(of(id), S.view, S.roll);
      const x = Math.floor((box.x - pad) * ratio), y = Math.floor((box.y - pad) * ratio);
      const data = ctx.getImageData(x, y, Math.ceil((box.x + box.w + pad) * ratio) - x, Math.ceil((box.y + box.h + pad) * ratio) - y).data;
      let count = 0;
      for (let at = 0; at < data.length; at += 4) if (same(data.slice(at, at + 4), colour)) count++;
      return [count, data.length / 4];
    };
    const ids = ${JSON.stringify(made.ids)};
    const [deleted, area] = on(ids.deleted, token('--note-deleted'));
    return { widths: Object.fromEntries(Object.entries(ids).map(([kind, id]) => [kind, Number(noteBox(of(id), S.view, S.roll).w.toFixed(1))])),
             outside: on(ids.outside, token('--bad'), 2)[0], fixed: on(ids.fixed, token('--note-pin'), 1)[0], fixedChosen: on(ids.fixedChosen, token('--note-pin'))[0],
             deleted, deletedFilled: deleted >= area / 2, doubled: of(ids.doubled).targets.map((target) => on(ids.doubled, colourOf(target))[0]) };
  })()`);
  console.log(`  (at the zoom a file opens with, the notes are ${JSON.stringify(marks.widths)} pixels long)`);
  if (marks.widths.doubled >= 6 || marks.widths.deleted >= 6) throw new Error(`at the zoom of a file just opened the notes are not narrow: ${JSON.stringify(marks.widths)}`);
  if (!marks.outside || !marks.fixed || !marks.fixedChosen) throw new Error(`narrow, the marks of the fixed notes are missing: ${JSON.stringify(marks)}`);
  if (!marks.deleted || marks.deletedFilled) throw new Error(`narrow, the deleted note is not drawn hollow: ${JSON.stringify(marks)}`);
  if (marks.doubled.some((count) => count === 0)) throw new Error(`narrow, the doubled note does not show both its targets' colours: ${JSON.stringify(marks)}`);
  await page.move(...CORNER);
  await context.shot('roll-kinds-fit');
  await page.evaluate(themed('light'));
  await context.shot('roll-kinds-fit-light');
  await page.evaluate(themed('dark'));
  const narrow = await page.evaluate(`Object.fromEntries(Object.entries(${JSON.stringify(made.ids)}).map(([kind, id]) => [kind, separator.roll.placeOf(id)]))`);
  console.log(`  (narrow: ${Object.entries(narrow).map(([kind, at]) => `${kind} at ${at ? `${Math.round(at.x)},${Math.round(at.y)}` : 'unseen'}`).join(', ')})`);
});

step('a note out of range on the orange track (the eighth colour) and on a track of another colour: in both themes a pixel in a gap of the dashes has the colour of --note-out-back and a pixel on a dash the out colour; the legend\'s out sample too; pictures at 3 times', async (page, context) => {
  const made = await page.evaluate(`(async () => {
    await separator.openPath(${JSON.stringify(piece('sketch'))});
    await separator.auto();
    const S = separator.S;
    for (let more = S.project.targets.length; more < 8; more++) document.getElementById('add-target').click();
    const targets = S.project.targets;
    if (targets.length !== 8) return { wrong: targets.length };
    const strings = ['vn1', 'vn2', 'va', 'vc', 'cb'];
    if (!strings.includes(targets[7].instrument)) S.project = { ...S.project, targets: targets.map((target, place) => (place === 7 ? { ...target, instrument: 'vc' } : target)) };
    const notes = separator.roll.shown().results.filter((note) => note.tick >= S.doc.ppq * 8 && note.targets.length === 1 && strings.includes(S.project.targets.find((target) => target.id === note.targets[0])?.instrument))
      .sort((a, b) => a.tick - b.tick || a.pitch - b.pitch);
    const orange = notes[0], other = notes.find((note) => Math.abs(note.pitch - orange.pitch) >= 4 && note.tick >= orange.tick + orange.dur + S.doc.ppq);
    const third = S.project.targets[2].id, eighth = S.project.targets[7].id;
    const placement = { ...S.project.placement, [orange.id]: [eighth], [other.id]: [third] };
    // (the ranges of both notes' instruments begin above both notes)
    const ranges = { ...S.project.ranges };
    for (const id of [third, eighth]) {
      const instrument = S.project.targets.find((target) => target.id === id).instrument;
      ranges[instrument] = [Math.max(orange.pitch, other.pitch) + 1, Math.max(Math.max(orange.pitch, other.pitch) + 1, ranges[instrument][1])];
    }
    S.project = { ...S.project, placement, ranges };
    separator.refresh();
    return { orange: orange.id, other: other.id, third, eighth, ppq: S.doc.ppq, from: Math.min(orange.tick, other.tick), to: Math.max(orange.tick + orange.dur, other.tick + other.dur),
             low: Math.min(orange.pitch, other.pitch), high: Math.max(orange.pitch, other.pitch), shortest: Math.min(orange.dur, other.dur) };
  })()`);
  if (made.wrong) throw new Error(`the sketch after auto-arrange and added targets has ${made.wrong} targets, not 8`);
  // every colour the check reads is the page's: the out mark's, the ground line's, and the eighth colour of the tracks
  const PIXELS = `(async () => {
    const { noteBox, trackColor } = await import('/geometry.js');
    const S = separator.S, light = document.documentElement.dataset.theme === 'light', ratio = devicePixelRatio || 1;
    const rgb = (hex) => [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16));
    const token = (name) => rgb(getComputedStyle(document.documentElement).getPropertyValue(name).trim());
    const canvas = document.getElementById('roll'), ctx = canvas.getContext('2d');
    const at = (x, y) => [...ctx.getImageData(Math.floor(x * ratio), Math.floor(y * ratio), 1, 1).data];
    const alike = (pixel, colour) => pixel[3] === 255 && colour.every((value, k) => Math.abs(pixel[k] - value) <= 3);
    const found = {};
    for (const [name, id] of [['orange', ${JSON.stringify(made.orange)}], ['other', ${JSON.stringify(made.other)}]]) {
      const note = separator.roll.shown().results.find((one) => one.id === id);
      const box = noteBox(note, S.view, S.roll), x = Math.round(box.x), y = Math.round(box.y);
      // the border is 2 pixels wide on the rectangle's edge, dashes 4 long with gaps 3 (from the corner): a dash at 0-3, a gap at 4-6
      const dash = at(x + 2, y), gap = at(x + 5, y), second = at(x + 9, y), secondGap = at(x + 12, y);
      found[name] = { width: box.w, dash: alike(dash, token('--bad')), gap: alike(gap, token('--note-out-back')), secondDash: alike(second, token('--bad')), secondGap: alike(secondGap, token('--note-out-back')),
                      seen: [dash, gap], track: alike(at(x + box.w / 2, y + box.h / 2), rgb(trackColor(S.project.targets.findIndex((target) => target.id === note.targets[0]) + 1, light))) };
    }
    const sample = document.querySelector('#roll-kind-out + .sample'), data = sample.getContext('2d').getImageData(0, 0, sample.width, sample.height).data;
    let bad = 0, back = 0;
    for (let place = 0; place < data.length; place += 4) {
      if (alike([...data.slice(place, place + 4)], token('--bad'))) bad++;
      if (alike([...data.slice(place, place + 4)], token('--note-out-back'))) back++;
    }
    found.sample = { bad, back };
    found.back = getComputedStyle(document.documentElement).getPropertyValue('--note-out-back').trim();
    return found;
  })()`;
  await page.evaluate(`(async () => {
    const S = separator.S, { fitPitch } = await import('/geometry.js'), { scrollToTick } = await import('/app.js');
    S.view.pxPerTick = Math.min(0.9, 70 / ${made.shortest}, (document.getElementById('roll').clientWidth - 120) / ${made.to - made.from});
    S.roll = fitPitch(${made.low}, ${made.high}, document.getElementById('roll').clientHeight);
    scrollToTick(${made.from} - 60 / S.view.pxPerTick);
    await pause(0.2);
    separator.roll.draw();
  })()`);
  const want = { dark: '#101216', light: '#ffffff' };
  for (const theme of ['dark', 'light']) {
    await page.evaluate(themed(theme));
    await page.evaluate('(async () => { await pause(0.2); separator.roll.draw(); })()');
    const found = await page.evaluate(PIXELS);
    if (found.back !== want[theme]) throw new Error(`in the ${theme} theme --note-out-back is ${found.back}, not ${want[theme]}`);
    for (const name of ['orange', 'other']) {
      const one = found[name];
      if (one.width < 30 || !one.track || !one.dash || !one.gap || !one.secondDash || !one.secondGap) {
        throw new Error(`in the ${theme} theme the out note on the ${name} track (${one.width.toFixed(0)} pixels long, its colour ${one.track ? '' : 'not '}the track's): the pixels on its first dash and gap ${JSON.stringify(one.seen)}; dash ${one.dash}, gap ${one.gap}, second dash ${one.secondDash}, second gap ${one.secondGap}`);
      }
    }
    if (!(found.sample.bad > 0) || !(found.sample.back > 0)) throw new Error(`in the ${theme} theme the legend's out sample has ${found.sample.bad} pixels of the out colour and ${found.sample.back} of the ground line's`);
    await page.move(...CORNER);
    const [x, y, width, height] = await page.evaluate(`(() => { const at = document.getElementById('roll').getBoundingClientRect(); return [at.left, at.top, at.width, at.height]; })()`);
    const near = await page.evaluate(`(() => { const S = separator.S; return [separator.roll.placeOf(${JSON.stringify(made.orange)}), separator.roll.placeOf(${JSON.stringify(made.other)})]; })()`);
    // the picture is of both notes, whole (each with room about it), and the step sees what it photographs: pixels of the eighth
    // track colour, of the third track's and of the out colour in the clip
    const left = Math.max(x, Math.min(...near.map((place) => place.x)) - 100), right = Math.min(x + width, Math.max(...near.map((place) => place.x)) + 100);
    const top = Math.max(y, Math.min(...near.map((place) => place.y)) - 50), bottom = Math.min(y + height, Math.max(...near.map((place) => place.y)) + 50);
    const clip = [left, top, right - left, bottom - top];
    const inClip = await page.evaluate(`(async () => {
      const { trackColor } = await import('/geometry.js');
      const S = separator.S, light = document.documentElement.dataset.theme === 'light', ratio = devicePixelRatio || 1, canvas = document.getElementById('roll');
      const at = canvas.getBoundingClientRect(), clip = ${JSON.stringify(clip)};
      const rgb = (hex) => [1, 3, 5].map((place) => parseInt(hex.slice(place, place + 2), 16));
      const want = { eighth: rgb(trackColor(8, light)), third: rgb(trackColor(3, light)), bad: rgb(getComputedStyle(document.documentElement).getPropertyValue('--bad').trim()) };
      const data = canvas.getContext('2d').getImageData(Math.round((clip[0] - at.left) * ratio), Math.round((clip[1] - at.top) * ratio), Math.round(clip[2] * ratio), Math.round(clip[3] * ratio)).data;
      const counts = { eighth: 0, third: 0, bad: 0 };
      for (let place = 0; place < data.length; place += 4) {
        for (const [name, colour] of Object.entries(want)) if (data[place + 3] === 255 && colour.every((value, k) => Math.abs(data[place + k] - value) <= 3)) counts[name]++;
      }
      return counts;
    })()`);
    if (!(inClip.eighth > 50) || !(inClip.third > 50) || !(inClip.bad > 20)) throw new Error(`in the ${theme} theme the picture's part of the roll holds ${JSON.stringify(inClip)} pixels of the eighth track's colour, the third's and the out colour`);
    await context.shot(`out-back-${theme}`, { clip, scale: 3 });
    if (theme === 'dark') {
      await context.shot('out-sample', { clip: await page.evaluate(`(() => { const at = document.getElementById('roll-row').getBoundingClientRect(); return [at.left, at.top, 260, 140]; })()`), scale: 3 });
    }
  }
  await page.evaluate(themed('dark'));
  await page.click('#zoom-fit');
});

step('a long piece: the roll draws only what is seen', async (page) => {
  // (the score folded by its border, so that the roll has the height below the rows: the whole piece's
  // pitches then fit it, and with the whole piece in view every note is to be painted)
  await page.evaluate("localStorage.setItem('strings-separator.score', '0')");
  try {
    await page.evaluate(`(async () => { await separator.openPath(${JSON.stringify(piece('coriolan'))}); await separator.auto(); })()`);
    const whole = await page.evaluate(`(() => { const began = performance.now(); const painted = separator.roll.draw(); return { ms: performance.now() - began, painted }; })()`);
    for (let times = 0; times < 10; times++) await page.click('#zoom-in');
    // Along the piece to its end, each drawing: how many notes it painted (separator.roll.draw gives
    // it), against the notes whose rectangle (geometry.noteBox) touches the roll. Touching counts, an
    // edge included: the search draws a note that ends exactly at the left edge, and the row that
    // begins exactly at the lower edge, so the painted ones are never more than the touching ones.
    const took = await page.evaluate(`(async () => {
      const { noteBox } = await import('/geometry.js');
      const S = separator.S, shown = separator.roll.shown(), all = [...shown.sources, ...shown.results];
      const bar = document.getElementById('hscroll'), roll = document.getElementById('roll'), most = bar.scrollWidth - bar.clientWidth;
      const times = [], over = [];
      let painted = 0, share = 0;
      for (let step = 0; step <= 40; step++) {
        bar.scrollLeft = (most * step) / 40;
        await new Promise(requestAnimationFrame);
        const began = performance.now();
        const drawn = separator.roll.draw();
        times.push(performance.now() - began);
        const width = roll.clientWidth, height = roll.clientHeight;
        const touching = all.filter((note) => {
          const box = noteBox(note, S.view, S.roll);
          return box.x <= width && box.x + box.w >= 0 && box.y <= height && box.y + box.h >= 0;
        }).length;
        if (drawn > touching) over.push({ step, drawn, touching });
        painted += drawn;
        share = Math.max(share, drawn / all.length);
      }
      return { most: Math.max(...times), mean: times.reduce((sum, time) => sum + time, 0) / times.length, over, painted, share, all: all.length,
               end: S.view.scrollTick + bar.clientWidth / S.view.pxPerTick, length: S.doc.length };
    })()`);
    console.log(`  (${took.all} notes in the roll, the sources' and the results'; the whole piece: ${whole.painted} painted in ${whole.ms.toFixed(1)} ms; zoomed in, along to the end: at most ${(took.share * 100).toFixed(1)}% of them painted in a drawing, at most ${took.most.toFixed(1)} ms a drawing, ${took.mean.toFixed(1)} ms on average)`);
    if (took.end < took.length) throw new Error(`the scroll ended at tick ${took.end} of ${took.length}`);
    if (whole.painted !== took.all) throw new Error(`the whole piece in view: ${whole.painted} notes painted of ${took.all}`);
    if (took.over.length) throw new Error(`a drawing painted more notes than touch the roll: ${JSON.stringify(took.over.slice(0, 3))}`);
    if (took.painted === 0 || took.share >= 0.1) throw new Error(`zoomed in, a drawing painted up to ${(took.share * 100).toFixed(1)}% of the ${took.all} notes (${took.painted} in all)`);
    if (took.most >= 50) throw new Error(`a drawing of the roll took ${took.most.toFixed(1)} ms`);
    await page.click('#zoom-fit');
  } finally {
    await page.evaluate("localStorage.removeItem('strings-separator.score')");
  }
});

step('with the roll, still no element has a title attribute, and the page has complained of nothing', async (page) => {
  const titled = await page.evaluate('document.querySelectorAll("[title]").length');
  if (titled !== 0) throw new Error(`${titled} elements have a title attribute`);
  const others = page.complaints.filter((complaint) => !/status of 400/.test(complaint));
  if (others.length) throw new Error(`the page complained:\n  ${others.join('\n  ')}`);
});

// ---- choosing result notes on the roll -----------------------------------------------------------

// The real mouse pressed at `from` and moved to `to` in five moves, as a hand drags, Shift or Ctrl
// held; the button stays down until letGo.
async function dragTo(page, from, to, keys = {}) {
  await page.mouse('down', from.x, from.y, keys);
  for (let move = 1; move <= 5; move++) await page.mouse('move', from.x + ((to.x - from.x) * move) / 5, from.y + ((to.y - from.y) * move) / 5, keys);
  await page.evaluate('pause(0.05)');
}
async function letGo(page, at, keys = {}) {
  await page.mouse('up', at.x, at.y, keys);
  await page.evaluate('pause(0.05)');
}

// The place of the window a fraction across and down the roll, in whole pixels.
const rollAt = (across, down) => `(() => {
  const at = document.getElementById('roll').getBoundingClientRect();
  return { x: Math.round(at.left + at.width * ${across}), y: Math.round(at.top + at.height * ${down}) };
})()`;

// The first of PRESSABLE's notes from the `least`th on, and after every note of `before`, at whose
// place the roll itself is seen now (the menu of the notes chosen so far does not lie over it).
async function nextSeen(page, notes, least, ...before) {
  const from = Math.max(least, ...before.map((note) => notes.indexOf(note) + 1));
  const at = await page.evaluate(`${JSON.stringify(notes.slice(from))}.findIndex(${ROLL_THERE})`);
  if (at < 0) throw new Error(`no note from the ${from}th on is seen without the menu over it`);
  return notes[from + at];
}

// A place of the roll near the one a fraction across and down it where no result note lies
// (geometry.noteAt) and no menu over it, in the window's whole pixels; null when there is none
// within 60 pixels.
const groundNear = (across, down) => `(async () => {
  const { noteAt } = await import('/geometry.js');
  const S = separator.S, results = separator.roll.shown().results, at = document.getElementById('roll').getBoundingClientRect();
  const x = Math.round(at.left + at.width * ${across}), y = Math.round(at.top + at.height * ${down});
  for (let reach = 0; reach < 60; reach += 2) {
    for (const [dx, dy] of [[0, 0], [reach, 0], [-reach, 0], [0, reach], [0, -reach], [reach, reach], [-reach, -reach], [reach, -reach], [-reach, reach]]) {
      const px = x + dx, py = y + dy;
      if (px > at.left + 2 && px < at.right - 2 && py > at.top + 2 && py < at.bottom - 2 && !noteAt(results, px - at.left, py - at.top, S.view, S.roll)
          && ${ROLL_THERE}({ x: px, y: py })) return { x: px, y: py };
    }
  }
  return null;
})()`;

// What a box drawn from one place of the window to another holds (geometry.boxFrom and notesIn: the
// ids), and what is chosen after it, given what was chosen before and how it chooses ('only',
// 'add' or 'toggle').
const boxed = (from, to, had, mode) => `(async () => {
  const { boxFrom, chosenAfter, notesIn } = await import('/geometry.js');
  const S = separator.S, at = document.getElementById('roll').getBoundingClientRect();
  const box = boxFrom(${from.x} - at.left, ${from.y} - at.top, ${to.x} - at.left, ${to.y} - at.top, S.view, S.roll);
  const inside = notesIn(separator.roll.shown().results, box).map((note) => note.id);
  return { box, inside, chosen: chosenAfter(${JSON.stringify(had)}, inside, ${JSON.stringify(mode)}) };
})()`;

// The pointer the roll holds (setPointerCapture) taken from it, or called off by the browser.
const brokenOff = (how) => `(() => {
  const roll = document.getElementById('roll'), pointer = [...Array(16).keys()].find((id) => roll.hasPointerCapture(id));
  if (pointer === undefined) return 'the roll does not hold the pointer';
  if (${JSON.stringify(how)} === 'lost') roll.releasePointerCapture(pointer);
  else roll.dispatchEvent(new PointerEvent('pointercancel', { pointerId: pointer, bubbles: true }));
  return '';
})()`;

step('a press chooses one result note; Ctrl toggles; Shift takes the box from the note pressed before', async (page) => {
  await page.evaluate(themed('dark'));
  await page.evaluate(`(async () => { await separator.openPath(${JSON.stringify(piece('sketch'))}); await separator.auto(); })()`);
  const notes = await page.evaluate(PRESSABLE);
  if (notes.length < 12) throw new Error(`only ${notes.length} result notes of the sketch's first bars can be pressed`);
  // a, b and c the first three; d after c, the box between them holding four notes or more; e
  // after d, its box with c holding notes that c and d's does not. d and e are found once the
  // note before them is pressed, among those the menu of the chosen notes does not lie over then.
  const [a, b, c] = notes;
  const after = (previous) => page.evaluate(`(async () => {
    const { boxOf, notesIn } = await import('/geometry.js');
    const results = separator.roll.shown().results, notes = ${JSON.stringify(notes)}, c = notes[2], previous = ${JSON.stringify(previous)};
    const inside = (note) => notesIn(results, boxOf(c, note)).map((one) => one.id);
    const found = notes.find((note) => note.tick > previous.tick && ${ROLL_THERE}(note)
                              && (previous.id === c.id ? inside(note).length >= 4 : inside(note).some((id) => !inside(previous).includes(id))));
    return found && { note: found, inside: inside(found) };
  })()`);
  await pressAt(page, a);
  await chosenIs(page, 'a pressed', [a.id], a.id);
  await pressAt(page, b, { ctrl: true });
  await chosenIs(page, 'b pressed with Ctrl', [a.id, b.id], b.id);
  await pressAt(page, a, { ctrl: true });
  await chosenIs(page, 'a pressed again with Ctrl', [b.id], a.id);
  await pressAt(page, c);
  await chosenIs(page, 'c pressed', [c.id], c.id);
  const d = await after(c);
  if (!d || !d.inside.includes(c.id) || !d.inside.includes(d.note.id)) throw new Error(`no note d after c (${c.id}) in the sketch's first bars: ${JSON.stringify(d)}`);
  await pressAt(page, d.note, { shift: true });
  await chosenIs(page, 'd pressed with Shift', d.inside, c.id);
  const e = await after(d.note);
  if (!e) throw new Error(`no note e after d (${d.note.id}) in the sketch's first bars`);
  await pressAt(page, e.note, { ctrl: true, shift: true });
  await chosenIs(page, 'e pressed with Ctrl+Shift', [...d.inside, ...e.inside.filter((id) => !d.inside.includes(id))], c.id);
});

step('a drag draws a box and chooses what sounds in it; Shift adds, Ctrl toggles', async (page, context) => {
  const { anchor } = await page.evaluate(CHOSEN);
  // a box, one beside it with Shift, one across both with Ctrl
  const boxes = [{ from: [0.08, 0.2], to: [0.4, 0.8], keys: {}, mode: 'only' },
                 { from: [0.55, 0.2], to: [0.9, 0.8], keys: { shift: true }, mode: 'add' },
                 { from: [0.25, 0.15], to: [0.7, 0.85], keys: { ctrl: true }, mode: 'toggle' }];
  for (const { from, to, keys, mode } of boxes) {
    const start = await page.evaluate(groundNear(...from)), end = await page.evaluate(rollAt(...to));
    if (!start) throw new Error(`no empty ground near ${from} of the roll`);
    const { chosen: had } = await page.evaluate(CHOSEN);
    const want = await page.evaluate(boxed(start, end, had, mode));
    if (want.inside.length < 3) throw new Error(`the box of ${mode} holds ${want.inside.length} notes`);
    if (mode === 'toggle' && !(want.inside.some((id) => had.includes(id)) && want.inside.some((id) => !had.includes(id)))) {
      throw new Error('the box of Ctrl holds no note chosen, or none not chosen');
    }
    await dragTo(page, start, end, keys);
    const drawn = await page.evaluate(CHOSEN);
    const same = drawn.box && ['tick0', 'tick1', 'low', 'high'].every((side) => Math.abs(drawn.box[side] - want.box[side]) < 1e-6);
    if (!same) throw new Error(`while the box of ${mode} is drawn S.box is ${JSON.stringify(drawn.box)}, not ${JSON.stringify(want.box)}`);
    if (JSON.stringify(drawn.chosen) !== JSON.stringify(want.chosen)) throw new Error(`while the box of ${mode} is drawn the notes chosen are ${JSON.stringify(drawn.chosen)}, not ${JSON.stringify(want.chosen)}`);
    if (mode === 'only') await context.shot('roll-box');
    await letGo(page, end, keys);
    await chosenIs(page, `the box of ${mode} let go`, want.chosen, anchor);
    if ((await page.evaluate(CHOSEN)).box !== null) throw new Error(`the box of ${mode} is still there after the button was let go`);
  }
});

step("a press on empty ground lets go of the notes; a source's note cannot be chosen", async (page) => {
  const notes = await page.evaluate(PRESSABLE);
  const ground = await page.evaluate(groundNear(0.5, 0.05));
  const before = await page.evaluate(CHOSEN);
  if (!ground || before.chosen.length === 0) throw new Error(`no empty ground (${JSON.stringify(ground)}) or nothing chosen (${before.chosen.length})`);
  await pressAt(page, ground, { ctrl: true });
  await chosenIs(page, 'empty ground pressed with Ctrl', before.chosen, before.anchor);
  await pressAt(page, ground, { shift: true });
  await chosenIs(page, 'empty ground pressed with Shift', before.chosen, before.anchor);
  const note = await nextSeen(page, notes, 3);
  await pressAt(page, note, {}, 4);
  await chosenIs(page, 'a note pressed, the pointer moved 4 pixels meanwhile', [note.id], note.id);
  await pressAt(page, ground);
  await chosenIs(page, 'empty ground pressed', [], null);
  // with the result notes out of the roll, a press on a source's note chooses nothing
  await pressAt(page, note);
  await page.click('#roll-target');
  await chosenIs(page, '#roll-target off', [], null);
  const source = await page.evaluate(`(async () => {
    const { noteBox } = await import('/geometry.js');
    const S = separator.S, roll = document.getElementById('roll'), at = roll.getBoundingClientRect();
    for (const note of separator.roll.shown().sources) {
      const box = noteBox(note, S.view, S.roll), x = box.x + box.w / 2, y = box.y + box.h / 2;
      if (box.w >= 6 && x > 2 && x < roll.clientWidth - 2 && y > 2 && y < roll.clientHeight - 2) return { x: Math.round(at.left + x), y: Math.round(at.top + y) };
    }
    return null;
  })()`);
  if (!source) throw new Error("no source's note in the roll's view");
  await pressAt(page, source);
  await chosenIs(page, "a source's note pressed", [], null);
  await pressAt(page, source, { ctrl: true });
  await chosenIs(page, "a source's note pressed with Ctrl", [], null);
  await page.click('#roll-target');
});

step('Escape while a box is drawn, and a drag that is broken off, give back what was chosen before', async (page) => {
  const notes = await page.evaluate(PRESSABLE);
  const a = await nextSeen(page, notes, 0);
  await pressAt(page, a);
  const b = await nextSeen(page, notes, 5, a);
  await pressAt(page, b, { ctrl: true });
  await chosenIs(page, 'two notes chosen', [a.id, b.id], b.id);
  const start = await page.evaluate(groundNear(0.3, 0.1)), end = await page.evaluate(rollAt(0.8, 0.9));
  // Escape while the box is drawn; the button let go after it changes nothing
  await dragTo(page, start, end);
  const drawn = await page.evaluate(CHOSEN);
  if (!drawn.box || JSON.stringify(drawn.chosen) === JSON.stringify([a.id, b.id])) throw new Error(`the box chose nothing else: ${JSON.stringify(drawn)}`);
  await page.key('Escape');
  await chosenIs(page, 'Escape while the box is drawn', [a.id, b.id], b.id);
  if ((await page.evaluate(CHOSEN)).box !== null) throw new Error('after Escape the box is still there');
  await page.mouse('move', end.x - 30, end.y);
  await letGo(page, { x: end.x - 30, y: end.y });
  await chosenIs(page, 'the button let go after Escape', [a.id, b.id], b.id);
  // the pointer taken from the roll while the box is drawn, and one the browser calls off
  for (const how of ['lost', 'cancel']) {
    await dragTo(page, start, end);
    const broken = await page.evaluate(brokenOff(how));
    if (broken) throw new Error(broken);
    await page.mouse('move', end.x - 30, end.y);
    await page.evaluate('pause(0.05)');
    await chosenIs(page, `the box broken off (${how})`, [a.id, b.id], b.id);
    if ((await page.evaluate(CHOSEN)).box !== null) throw new Error(`the box broken off (${how}) is still there`);
    await letGo(page, { x: end.x - 30, y: end.y });
    await chosenIs(page, `the button let go after the box was broken off (${how})`, [a.id, b.id], b.id);
  }
  // Escape held down while the box is drawn, and while a panel is open: its repeats let go of nothing
  await dragTo(page, start, end);
  await page.key('Escape', { repeats: 3 });
  await chosenIs(page, 'Escape held while the box is drawn', [a.id, b.id], b.id);
  if ((await page.evaluate(CHOSEN)).box !== null) throw new Error('after Escape held the box is still there');
  await letGo(page, end);
  await page.click('#ranges');
  await page.key('Escape', { repeats: 3 });
  if (!(await page.evaluate("document.getElementById('ranges-panel').hidden"))) throw new Error('Escape held leaves #ranges-panel open');
  await chosenIs(page, 'Escape held with a panel open', [a.id, b.id], b.id);
  // Escape with a panel open closes the panel; in a field that is typed in it is the field's;
  // else it lets go of every note
  await page.click('#ranges');
  await page.key('Escape');
  if (!(await page.evaluate("document.getElementById('ranges-panel').hidden"))) throw new Error('Escape leaves #ranges-panel open');
  await chosenIs(page, 'Escape with a panel open', [a.id, b.id], b.id);
  await page.evaluate("document.getElementById('save-name').focus()");
  await page.key('Escape');
  await page.evaluate("document.getElementById('save-name').blur()");
  await chosenIs(page, 'Escape in #save-name', [a.id, b.id], b.id);
  await page.key('Escape');
  await chosenIs(page, 'Escape', [], null);
});

step('another button pressed while a box is drawn breaks it off and opens no menu; the next press is a press', async (page) => {
  const notes = await page.evaluate(PRESSABLE);
  const a = await nextSeen(page, notes, 0);
  await pressAt(page, a);
  const b = await nextSeen(page, notes, 5, a);
  await pressAt(page, b, { ctrl: true });
  await chosenIs(page, 'two notes chosen', [a.id, b.id], b.id);
  // (whether the menus asked for were refused: a listener of the page's own window, after the page's)
  await page.evaluate(`(() => {
    if (!window.menus) window.addEventListener('contextmenu', (event) => window.menus.push(event.defaultPrevented));
    window.menus = [];
  })()`);
  const start = await page.evaluate(groundNear(0.3, 0.1)), end = await page.evaluate(rollAt(0.8, 0.9));
  await dragTo(page, start, end);
  if (!(await page.evaluate(CHOSEN)).box) throw new Error('no box is drawn');
  // the right button pressed while the left is held; the left let go first, then the right
  await page.mouse('down', end.x, end.y, { button: 'right' });
  await page.evaluate('pause(0.05)');
  await chosenIs(page, 'the right button pressed while the box is drawn', [a.id, b.id], b.id);
  if ((await page.evaluate(CHOSEN)).box !== null) throw new Error('the box is still there after the right button was pressed');
  await page.mouse('move', end.x - 40, end.y - 20);
  await page.mouse('up', end.x - 40, end.y - 20);
  await page.mouse('move', end.x - 60, end.y - 30);
  await page.mouse('up', end.x - 60, end.y - 30, { button: 'right' });
  await page.evaluate('pause(0.05)');
  await chosenIs(page, 'both buttons let go', [a.id, b.id], b.id);
  const after = await page.evaluate(`({ box: separator.S.box, menus: window.menus })`);
  if (after.box !== null) throw new Error('the box is still there after both buttons were let go');
  if (after.menus.join() !== 'true') throw new Error(`the menus asked for (refused or not): ${JSON.stringify(after.menus)}, not one refused`);
  // the next press is a press; a press of the right button alone asks for its menu as ever
  const c = await nextSeen(page, notes, 8, b);
  await pressAt(page, c);
  await chosenIs(page, 'a press after the box was broken off', [c.id], c.id);
  await page.mouse('down', end.x, end.y, { button: 'right' });
  await page.mouse('up', end.x, end.y, { button: 'right' });
  await page.evaluate('pause(0.05)');
  await chosenIs(page, 'the right button pressed alone', [c.id], c.id);
  const menus = await page.evaluate('window.menus');
  if (menus.join() !== 'true,false') throw new Error(`after a right press of its own the menus are ${JSON.stringify(menus)}, not one refused and one let be`);
});

step('the window losing the focus breaks a gesture off, as does a move that says the left button is up; the next press is a press', async (page) => {
  const notes = await page.evaluate(PRESSABLE);
  const a = await nextSeen(page, notes, 0);
  await pressAt(page, a);
  const b = await nextSeen(page, notes, 5, a);
  await pressAt(page, b, { ctrl: true });
  let start = await page.evaluate(groundNear(0.3, 0.1));
  const end = await page.evaluate(rollAt(0.8, 0.9));
  // (the tools cannot take the focus from the headless window: the page is given the window's blur)
  await dragTo(page, start, end);
  await page.evaluate("window.dispatchEvent(new FocusEvent('blur'))");
  await chosenIs(page, 'the window lost the focus while the box was drawn', [a.id, b.id], b.id);
  if ((await page.evaluate(CHOSEN)).box !== null) throw new Error('the box is still there after the window lost the focus');
  await page.mouse('move', end.x - 30, end.y);
  await letGo(page, { x: end.x - 30, y: end.y });
  await chosenIs(page, 'the button let go after the window lost the focus', [a.id, b.id], b.id);
  const c = await nextSeen(page, notes, 8, b);
  await pressAt(page, c);
  await chosenIs(page, 'a press after the window lost the focus', [c.id], c.id);
  // a move that tells the page no button is held (the left let go where its release did not reach it)
  start = await page.evaluate(groundNear(0.3, 0.1)); // (where the menu of c is not)
  await dragTo(page, start, end);
  await page.mouse('move', end.x - 30, end.y, { buttons: 0 });
  await page.evaluate('pause(0.05)');
  await chosenIs(page, 'a move with no button held while the box was drawn', [c.id], c.id);
  if ((await page.evaluate(CHOSEN)).box !== null) throw new Error('the box is still there after a move with no button held');
  await letGo(page, { x: end.x - 30, y: end.y });
  const d = await nextSeen(page, notes, 9, c);
  await pressAt(page, d);
  await chosenIs(page, 'a press after the move with no button held', [d.id], d.id);
});

step('what is chosen never names a note the roll does not show', async (page) => {
  const notes = await page.evaluate(PRESSABLE);
  // b, then a on another track with Ctrl (the anchor); a's track out of view. (Each is a note on one
  // track that the menu of the notes chosen before does not lie over.)
  const seenOnOne = (other) => page.evaluate(`${JSON.stringify(notes)}.find((note) => note.targets.length === 1 && note.targets[0] !== ${JSON.stringify(other)} && ${ROLL_THERE}(note))`);
  const b = await seenOnOne(null);
  await pressAt(page, b);
  const a = await seenOnOne(b.targets[0]);
  await pressAt(page, a, { ctrl: true });
  await chosenIs(page, 'two notes on two tracks', [b.id, a.id], a.id);
  await page.click(`[data-key="t:${a.targets[0]}"] .view`);
  await chosenIs(page, `the view of ${a.targets[0]} off`, [b.id], null);
  await page.click(`[data-key="t:${a.targets[0]}"] .view`);
  // every note in view chosen, then auto-arrange again
  const start = await page.evaluate(groundNear(0.01, 0.02)), end = await page.evaluate(rollAt(0.99, 0.98));
  await dragTo(page, start, end);
  await letGo(page, end);
  const many = (await page.evaluate(CHOSEN)).chosen.length;
  if (many < 12) throw new Error(`a box over the roll chose ${many} notes`);
  await page.evaluate('separator.auto()');
  const kept = await page.evaluate(`(() => {
    const S = separator.S, shown = new Set(separator.roll.shown().results.map((note) => note.id));
    return { chosen: S.chosen.length, unshown: S.chosen.filter((id) => !shown.has(id)), anchor: S.anchor, anchorShown: S.anchor === null || shown.has(S.anchor) };
  })()`);
  if (kept.unshown.length || !kept.anchorShown) throw new Error(`after auto-arrange again the roll does not show ${JSON.stringify(kept.unshown)} of the ${kept.chosen} notes chosen, or the anchor ${kept.anchor}`);
});

step('choosing asks the server nothing and leaves Render as it was, also while a render runs; a press on the roll takes the focus from a field', async (page) => {
  const notes = await page.evaluate(PRESSABLE);
  await page.evaluate(COUNT_REQUESTS);
  const render = await renderIs(page);
  const first = await nextSeen(page, notes, 1);
  await pressAt(page, first);
  const start = await page.evaluate(groundNear(0.3, 0.1)), end = await page.evaluate(rollAt(0.6, 0.9));
  await dragTo(page, start, end, { shift: true });
  await letGo(page, end, { shift: true });
  await page.key('Escape');
  const requests = await page.evaluate('window.asked.length');
  if (requests || (await renderIs(page)) !== render) throw new Error(`choosing asked ${requests} requests, and left #render ${await renderIs(page)} (was ${render})`);
  // a press, then one with Ctrl, while a render waits for its answer
  await page.evaluate('(() => { separator.api.answerDelay = 1500; window.running = separator.render(); })()');
  const second = await nextSeen(page, notes, 2);
  await pressAt(page, second);
  const third = await nextSeen(page, notes, 3, second);
  await pressAt(page, third, { ctrl: true });
  const busy = await page.evaluate('separator.S.busy');
  await chosenIs(page, `two notes pressed while busy (${busy})`, [second.id, third.id], third.id);
  await page.evaluate('(async () => { await window.running; separator.api.answerDelay = 0; })()');
  if (busy !== 'render') throw new Error(`the notes were pressed while the page was ${busy}, not rendering`);
  await chosenIs(page, 'after the render answered', [second.id, third.id], third.id);
  // the focus in a field, a press on the roll: Escape is the page's again
  await page.evaluate("document.getElementById('save-name').focus()");
  await pressAt(page, await nextSeen(page, notes, 4, third));
  const focused = await page.evaluate('document.activeElement?.id ?? ""');
  if (focused === 'save-name') throw new Error('#save-name keeps the focus after a press on the roll');
  await page.key('Escape');
  await chosenIs(page, 'Escape after a press on the roll', [], null);
});

step('a box over a whole long piece is chosen at once', async (page, context) => {
  // (the score folded, as in the long piece's step above: the roll as high as it was without one, all the piece's pitches in it)
  await page.evaluate("localStorage.setItem('strings-separator.score', '0')");
  try {
    await page.evaluate(`(async () => { await separator.openPath(${JSON.stringify(piece('coriolan'))}); await separator.auto(); })()`);
    await page.click('#zoom-fit');
    await page.evaluate('pause(0.2)');
    // from the top right corner of the roll to beyond its bottom left one (the roll holds the pointer outside it)
    const { from, to } = await page.evaluate(`(() => {
      const at = document.getElementById('roll').getBoundingClientRect();
      return { from: { x: Math.floor(at.right) - 2, y: Math.ceil(at.top) + 2 }, to: { x: Math.round(at.left) - 40, y: Math.round(at.bottom) + 8 } };
    })()`);
    const results = await page.evaluate('separator.roll.shown().results.length');
    const want = await page.evaluate(boxed(from, to, [], 'only'));
    if (want.inside.length !== results) throw new Error(`the box from corner to corner holds ${want.inside.length} of the ${results} result notes`);
    await dragTo(page, from, to);
    // How long the box takes to follow the pointer: moves the page's script makes while the real button is held.
    const moves = await page.evaluate(`(() => {
      const roll = document.getElementById('roll'), pointer = [...Array(16).keys()].find((id) => roll.hasPointerCapture(id)), times = [];
      if (pointer === undefined) return null;
      for (let move = 1; move <= 10; move++) {
        const began = performance.now();
        roll.dispatchEvent(new PointerEvent('pointermove', { pointerId: pointer, clientX: ${to.x} + move, clientY: ${to.y}, buttons: 1, bubbles: true }));
        times.push(performance.now() - began);
      }
      return { most: Math.max(...times), mean: times.reduce((sum, time) => sum + time, 0) / times.length };
    })()`);
    if (!moves) throw new Error('the roll does not hold the pointer while the box is drawn');
    const began = Date.now();
    await page.mouse('up', to.x, to.y);
    let chosen = 0;
    for (let tries = 0; tries < 100 && chosen !== results; tries++) chosen = await page.evaluate('separator.S.chosen.length');
    const took = Date.now() - began;
    console.log(`  (${results} result notes; while the box is drawn a move of the pointer takes at most ${moves.most.toFixed(1)} ms, ${moves.mean.toFixed(1)} ms on average; all chosen ${took} ms after the button was let go)`);
    if (chosen !== results || took > 500) throw new Error(`${chosen} of the ${results} result notes chosen ${took} ms after the button was let go`);
    if ((await page.evaluate(CHOSEN)).box !== null) throw new Error('the box is still there after the button was let go');
    // the rings, closer
    for (let times = 0; times < 5; times++) await page.click('#zoom-in');
    await page.move(...CORNER);
    await context.shot('roll-chosen');
    await page.click('#zoom-fit');
  } finally {
    await page.evaluate("localStorage.removeItem('strings-separator.score')");
  }
  const others = page.complaints.filter((complaint) => !/status of 400/.test(complaint));
  if (others.length) throw new Error(`the page complained:\n  ${others.join('\n  ')}`);
});
}
