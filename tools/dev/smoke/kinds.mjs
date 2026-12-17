// The kinds of result notes the roll shows.

import fs from 'node:fs';
import { CORNER, settled, LOOK, typed, COUNT_REQUESTS, UNKEPT, sentence, said, themed, language, messageNow, balloonOf } from './helpers.mjs';
import { CHOSEN, chosenIs, pressAt, PRESSABLE, MENU, onOne, handSaid, outOfRangeNow, same, chooseOnly, handStart } from './helpers_roll.mjs';
import { KEPT, keptOf } from './helpers_keep.mjs';

export default function (step, ctx) {
const { piece, root } = ctx;

// The kinds, differs last: its switch can be used only while both engines have rendered the piece, which the steps
// here never do (differs.mjs does), so it stands off and unchecked while the page's state keeps it on.
const KIND_NAMES = ['normal', 'divisi', 'doubled', 'fixed', 'out', 'deleted', 'differs'];
const ALL_ON = KIND_NAMES.map(() => true);
// The switches, in the order of KIND_NAMES, checked for the kinds named (differs as the page's state keeps it: on).
const kindsOn = (...on) => KIND_NAMES.map((kind) => kind === 'differs' || on.includes(kind));
// The kinds named switched, each by a press on it.
const pressKinds = async (page, ...kinds) => {
  for (const kind of kinds) await page.click(`#roll-kind-${kind}`);
};
// The kinds' switches as they stand, each in the order of KIND_NAMES: checked, off, and what the
// page's state says; and where the focus is ('' on the page itself).
const KINDS_NOW = `(() => ({
  checked: ${JSON.stringify(KIND_NAMES)}.map((kind) => document.getElementById('roll-kind-' + kind).checked),
  off: ${JSON.stringify(KIND_NAMES)}.map((kind) => document.getElementById('roll-kind-' + kind).disabled),
  state: ${JSON.stringify(KIND_NAMES)}.map((kind) => separator.S.rollKinds[kind]),
  focused: document.activeElement === document.body ? '' : document.activeElement.id || document.activeElement.tagName,
}))()`;
// Throws unless the switches are checked as `checked` says (differs: as the state says, but shown unchecked), the
// page's state with them, all of them off or all on as `off` says (differs: always off), and the focus not on one of them.
async function kindsAre(page, what, checked, off = false) {
  const now = await page.evaluate(KINDS_NOW);
  const shown = checked.map((on, place) => on && KIND_NAMES[place] !== 'differs');
  if (!same(now.checked, shown) || !same(now.state, checked) || now.off.some((one, place) => one !== (KIND_NAMES[place] === 'differs' || off)) || now.focused.startsWith('roll-kind')) {
    throw new Error(`${what}: the kinds' switches ${JSON.stringify(now)}, not checked ${JSON.stringify(checked)} and ${off ? 'off' : 'on'}`);
  }
}
// What the roll shows: the ids of its result notes, in the order of the ids, and how many sources' notes.
const ROLL_SHOWS = `(() => { const shown = separator.roll.shown(); return { results: shown.results.map((note) => note.id).sort(), sources: shown.sources.length }; })()`;
// The top of the roll's row: its left column (the switches, the keys) and the start of the roll.
const ROLL_TOP = `(() => { const at = document.getElementById('roll-row').getBoundingClientRect(); return [at.left, at.top, 760, 140]; })()`;
// The notes the first step of the kinds handled by hand, for the steps after it: one fixed within
// its range, one fixed on a violin below its range, one deleted, and the violin's target.
let sortedNotes = null;

step("the roll's kinds: seven switches under its view, all on; a fix below the violin's range says so; with every kind on the roll shows what it showed", async (page, context) => {
  const notes = await handStart(page);
  await kindsAre(page, 'the sketch opened and auto-arranged', ALL_ON);
  const ppq = await page.evaluate('separator.S.doc.ppq');
  const targets = await page.evaluate(`separator.S.project.targets.map((target, place) => ({ id: target.id, number: place + 1, instrument: target.instrument,
    low: separator.S.project.ranges[target.instrument]?.[0] ?? null }))`);
  const violin = targets.find((target) => target.instrument === 'vn1') ?? targets.find((target) => target.instrument === 'vn2');
  const own = (note) => targets.find((target) => target.id === note.targets[0]);
  const inRange = notes.find((note) => onOne(note) && note.tick >= ppq * 2 && own(note).instrument !== 'other' && note.pitch >= (violin?.low ?? 0));
  const below = notes.find((note) => onOne(note) && violin && note.pitch < violin.low && own(note).id !== violin.id);
  const deleted = notes.find((note) => onOne(note) && ![inRange?.id, below?.id].includes(note.id));
  if (!violin || !inRange || !below || !deleted) throw new Error(`the sketch's first bars after auto-arrange give no note to fix in range, below the violin, and to delete: ${JSON.stringify(targets)}`);
  const before = await page.evaluate(ROLL_SHOWS);
  // fixed to its own track by its number; the low one onto the violin; the third deleted
  await chooseOnly(page, inRange);
  await page.key(`Digit${own(inRange).number}`);
  if ((await messageNow(page)).text !== await handSaid(page, 'fix', 1, `T${own(inRange).number}`)) throw new Error(`a fix within the range: the message says "${(await messageNow(page)).text}"`);
  await chooseOnly(page, below);
  await page.key(`Digit${violin.number}`);
  const told = (await messageNow(page)).text, want = await handSaid(page, 'fix', 1, `T${violin.number}`, 1);
  const outSaid = await said(page, 'hand.outside.alone');
  if ((await outOfRangeNow(page, [below.id])) !== 1 || told !== want || !told.includes(outSaid)) throw new Error(`a fix of pitch ${below.pitch} onto the violin (from ${violin.low}): the message says "${told}", not "${want}"`);
  await chooseOnly(page, deleted);
  await page.key('Delete');
  await page.key('Escape');
  // every kind on: the roll shows the same notes as before; the three as they are, the rest normal
  const after = await page.evaluate(ROLL_SHOWS);
  if (!same(after, before)) throw new Error(`with every kind on, the roll shows ${after.results.length} result notes and ${after.sources} sources' notes, not ${before.results.length} and ${before.sources}`);
  await kindsAre(page, 'after the fixes and the delete', ALL_ON);
  const ids = { inRange: inRange.id, below: below.id, deleted: deleted.id };
  const flags = await page.evaluate(`(() => {
    const results = separator.roll.shown().results, ids = ${JSON.stringify(ids)}, of = (id) => results.find((note) => note.id === id);
    const plain = results.filter((note) => !Object.values(ids).includes(note.id));
    return { inRange: of(ids.inRange), below: of(ids.below), deleted: of(ids.deleted), plain: plain.every((note) => !note.fixed && !note.outside && note.targets[0] !== 'deleted') };
  })()`);
  if (!flags.inRange?.fixed || flags.inRange.outside || !flags.below?.fixed || !flags.below.outside || flags.deleted?.targets.join() !== 'deleted' || !flags.plain) {
    throw new Error(`the notes as the roll has them: ${JSON.stringify(flags)}`);
  }
  sortedNotes = { ...ids, violin };
  await page.move(...CORNER);
  await context.shot('roll-kinds-switches', { clip: await page.evaluate(ROLL_TOP) });
  await page.evaluate(themed('light'));
  await context.shot('roll-kinds-switches-light', { clip: await page.evaluate(ROLL_TOP) });
  await page.evaluate(themed('dark'));
});

step('the kinds sift the result notes: normal, divisi and doubled off leave the three handled by hand; fixed, out and deleted off take theirs away; the sources stay; nothing is asked or kept', async (page, context) => {
  const { inRange, below, deleted } = sortedNotes;
  const before = await page.evaluate(ROLL_SHOWS);
  await page.evaluate(COUNT_REQUESTS);
  const shows = async (what, checked, ids) => {
    await kindsAre(page, what, checked);
    const now = await page.evaluate(ROLL_SHOWS);
    if (!same(now.results, [...ids].sort()) || now.sources !== before.sources) throw new Error(`${what}: the roll shows ${JSON.stringify(now.results)} and ${now.sources} sources' notes, not ${JSON.stringify([...ids].sort())} and ${before.sources}`);
  };
  await pressKinds(page, 'normal', 'divisi', 'doubled');
  await shows('normal, divisi and doubled off', kindsOn('fixed', 'out', 'deleted'), [inRange, below, deleted]);
  await page.move(...CORNER);
  await context.shot('roll-kinds-normal-off');
  await page.evaluate(themed('light'));
  await context.shot('roll-kinds-normal-off-light');
  await page.evaluate(themed('dark'));
  await pressKinds(page, 'fixed');
  await shows('fixed off as well: the note fixed below the violin stays, being out', kindsOn('out', 'deleted'), [below, deleted]);
  await pressKinds(page, 'out');
  await shows('out off as well', kindsOn('deleted'), [deleted]);
  await pressKinds(page, 'deleted');
  await shows('every kind off', kindsOn(), []);
  if (await page.evaluate(`${UNKEPT}.length`)) throw new Error(`the kinds' switches asked the server: ${await page.evaluate(`${UNKEPT}.join()`)}`);
  // fixed, out and deleted on again; the Deleted row's view off: deleted checked shows no deleted note
  await pressKinds(page, 'fixed', 'out', 'deleted');
  await shows('fixed, out and deleted on again', kindsOn('fixed', 'out', 'deleted'), [inRange, below, deleted]);
  await page.click('[data-key="deleted"] .view');
  await shows("the Deleted row's view off, deleted checked", kindsOn('fixed', 'out', 'deleted'), [inRange, below]);
  // what is kept of the work then (the row's view, just pressed, is kept) has the same shape as ever:
  // no word of the kinds, though normal is off
  await page.evaluate(KEPT);
  const key = await page.evaluate('separator.S.session?.key ?? null'), kept = key && keptOf(key);
  if (!kept || kept.page.mix.deleted?.view !== false || Object.keys(kept.page).sort().join() !== 'clefs,engine,listen,mix,rendered,rollView' || JSON.stringify(kept).includes('rollKinds')) {
    throw new Error(`what is kept of the work: ${kept ? `its page part ${JSON.stringify(kept.page).slice(0, 300)}` : 'nothing'}`);
  }
  await page.click('[data-key="deleted"] .view');
  await pressKinds(page, 'normal', 'divisi', 'doubled');
  await shows('every kind on, the Deleted row viewed', ALL_ON, before.results);
});

step('a chosen note the kinds hide leaves the selection and its menu goes; a hidden note cannot be chosen; Space plays after a switch is pressed', async (page) => {
  const { inRange, below, deleted } = sortedNotes;
  const notes = await page.evaluate(PRESSABLE);
  // (a note of no other kind than normal, as the roll has it)
  const normal = await page.evaluate("separator.roll.shown().results.filter((note) => !note.divisi && !note.doubled && !note.fixed && !note.outside && note.targets[0] !== 'deleted').map((note) => note.id)");
  const plain = notes.find((note) => onOne(note) && normal.includes(note.id) && ![inRange, below, deleted].includes(note.id));
  await chooseOnly(page, plain);
  if (!(await page.evaluate(MENU)).shown) throw new Error('the chosen note has no menu');
  await page.click('#roll-kind-normal');
  const hidden = { ...(await page.evaluate(CHOSEN)), menu: (await page.evaluate(MENU)).shown };
  if (hidden.chosen.length || hidden.anchor !== null || hidden.menu) throw new Error(`normal off with a normal note chosen: ${JSON.stringify(hidden)}`);
  await kindsAre(page, 'normal off', kindsOn('divisi', 'doubled', 'fixed', 'out', 'deleted'));
  // pressed where it is no longer drawn: nothing is chosen; the note fixed below the violin, drawn, is
  await pressAt(page, plain);
  await chosenIs(page, 'a press where the hidden note lies', [], null);
  const place = await page.evaluate(`separator.roll.placeOf(${JSON.stringify(below)})`);
  await pressAt(page, { x: Math.round(place.x), y: Math.round(place.y) });
  await chosenIs(page, 'a press on the note fixed below the violin', [below], below);
  await page.key('Escape');
  // a switch pressed, then Space: it plays, and the switch is as it was
  await page.click('#roll-kind-normal');
  await kindsAre(page, 'normal on again', ALL_ON);
  await page.key('Space');
  const playing = await page.evaluate('(async () => { for (let tries = 0; !separator.player.playing && tries < 150; tries++) await pause(0.1); return separator.player.playing; })()');
  await page.key('Space');
  if (!playing) throw new Error('Space did not play after a switch of the kinds was pressed');
  await kindsAre(page, 'after Space', ALL_ON);
  await page.click('#stop');
});

step('a range narrowed without a render puts notes a render placed out of range: out alone shows them, each with its dashed border; the defaults take them back', async (page, context) => {
  const { below, violin } = sortedNotes;
  await pressKinds(page, 'normal', 'divisi', 'doubled', 'fixed', 'deleted');
  await kindsAre(page, 'out alone', kindsOn('out'));
  if (!same((await page.evaluate(ROLL_SHOWS)).results, [below])) throw new Error(`out alone, before the range is narrowed: ${JSON.stringify((await page.evaluate(ROLL_SHOWS)).results)}`);
  // the violin's highest typed as C5 in the ranges panel (its text chosen first, as Ctrl+A does), and Enter
  const field = `#ranges-panel input[data-instrument="${violin.instrument}"][data-end="high"]`;
  await page.click('#ranges');
  await page.click(field);
  await page.evaluate(`document.querySelector(${JSON.stringify(field)}).select()`);
  await page.key('KeyC', { shift: true });
  await page.key('Digit5');
  await page.key('Enter');
  await page.key('Escape');
  const range = await page.evaluate(`[separator.S.project.ranges[${JSON.stringify(violin.instrument)}].join('-'), document.getElementById('ranges-panel').hidden]`);
  if (range.join() !== `${violin.low}-72,true`) throw new Error(`the violin's range after C5 was typed, and the panel hidden: ${range}`);
  const shown = await page.evaluate('separator.roll.shown().results.map((note) => ({ id: note.id, fixed: note.fixed, outside: note.outside }))');
  const placed = await outOfRangeNow(page, 'Object.keys(separator.S.project.placement)');
  const unfixed = shown.filter((note) => !note.fixed);
  if (shown.length !== placed || !shown.every((note) => note.outside) || !shown.some((note) => note.id === below) || unfixed.length === 0) {
    throw new Error(`out alone with the violin up to C5: the roll shows ${shown.length} notes (${unfixed.length} not fixed), ${placed} are out of range: ${JSON.stringify(shown.slice(0, 5))}`);
  }
  // the dashed border in --bad about a note that is out and not fixed, brought into the roll's view
  const border = await page.evaluate(`(async () => {
    const { fitPitch, noteBox } = await import('/geometry.js'), { scrollToTick } = await import('/app.js');
    const S = separator.S, ids = ${JSON.stringify(unfixed.map((note) => note.id))};
    const note = separator.roll.shown().results.find((one) => ids.includes(one.id));
    const canvas = document.getElementById('roll'), ctx = canvas.getContext('2d'), ratio = devicePixelRatio || 1;
    S.roll = fitPitch(note.pitch - 6, note.pitch + 6, canvas.clientHeight);
    scrollToTick(Math.max(0, note.tick - 200 / S.view.pxPerTick));
    await pause(0.2);
    separator.roll.draw(); // (now, not at the next frame)
    const bad =[1, 3, 5].map((at) => parseInt(getComputedStyle(document.documentElement).getPropertyValue('--bad').trim().slice(at, at + 2), 16));
    const box = noteBox(note, S.view, S.roll), x = Math.floor((box.x - 2) * ratio), y = Math.floor((box.y - 2) * ratio);
    const data = ctx.getImageData(x, y, Math.ceil((box.x + box.w + 2) * ratio) - x, Math.ceil((box.y + box.h + 2) * ratio) - y).data;
    let count = 0;
    for (let at = 0; at < data.length; at += 4) if (data[at + 3] === 255 && bad.every((value, k) => Math.abs(data[at + k] - value) <= 6)) count++;
    return { id: note.id, count };
  })()`);
  if (!border || border.count < 4) throw new Error(`no dashed border about a note out of range and not fixed: ${JSON.stringify(border)}`);
  await page.move(...CORNER);
  await context.shot('roll-kinds-out-range');
  // the defaults: only the note fixed below the violin is out again
  await page.click('#ranges');
  await page.click('#ranges-panel button.default');
  await page.key('Escape');
  if (!same((await page.evaluate(ROLL_SHOWS)).results, [below])) throw new Error(`out alone after the defaults: ${JSON.stringify((await page.evaluate(ROLL_SHOWS)).results)}`);
});

step('the kinds are all on again when a file opens, at start over, and when the page is loaded anew', async (page, context) => {
  await kindsAre(page, 'out alone, from the step before', kindsOn('out'));
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  await kindsAre(page, 'the file opened again', ALL_ON);
  await page.click('#roll-kind-normal');
  await page.click('#roll-kind-deleted');
  await page.click('#start-over');
  await page.evaluate(`(async () => { ${settled}; })()`);
  await kindsAre(page, 'after start over', ALL_ON);
  await page.click('#roll-kind-fixed');
  await page.go(`${context.base}/`);
  await kindsAre(page, 'the page loaded anew, no file open', ALL_ON, true);
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  await kindsAre(page, 'the page loaded anew, the file open', ALL_ON);
});

step("the kinds' switches stand on three lines (three, three and one) in the three languages and wrap inside a narrow pane; each sample shows its own mark in both themes (the seventh, differs, the mark at the corner of a note); the balloons of out, divisi and doubled say what they are", async (page, context) => {
  await page.evaluate(`(async () => { await separator.openPath(${JSON.stringify(piece('sketch'))}); await separator.auto(); })()`);
  const was = await page.evaluate("document.getElementById('language').value");
  if (!(await page.evaluate("document.getElementById('tips').checked"))) await page.click('#tips');
  // How the lines stand: the kinds on each (by their order), the tops of its switches, the right end
  // of the longest against the left column's room (its right padding kept), and the look of the page.
  const LINE = `(() => {
    const lines = [...document.querySelectorAll('#roll-kinds .line')].map((line) => [...line.querySelectorAll('label')]);
    const view = document.getElementById('roll-view'), room = view.getBoundingClientRect().right - parseFloat(getComputedStyle(view).paddingRight);
    return { kinds: lines.map((labels) => labels.map((label) => label.querySelector('input').id.slice('roll-kind-'.length))),
             tops: lines.map((labels) => [...new Set(labels.map((label) => Math.round(label.getBoundingClientRect().top)))]),
             right: Math.round(Math.max(...lines.flat().map((label) => label.getBoundingClientRect().right))), room: Math.round(room) };
  })()`;
  for (const code of ['ko', 'en', 'ja']) {
    await page.evaluate(language(code));
    const line = await page.evaluate(LINE), wrong = await page.evaluate(LOOK);
    if (!same(line.kinds, [KIND_NAMES.slice(0, 3), KIND_NAMES.slice(3, 6), ['differs']]) || line.tops.some((tops) => tops.length !== 1) || !(line.tops[0][0] < line.tops[1][0] && line.tops[1][0] < line.tops[2][0]) || line.right > line.room) {
      throw new Error(`in ${code} the kinds' switches stand at ${JSON.stringify(line)}`);
    }
    if (wrong.length) throw new Error(`in ${code}: ${wrong.join('; ')}`);
    console.log(`  (${code}: the longer line of the kinds ends at ${line.right}, ${line.room - line.right} pixels before the end of its room)`);
    for (const kind of ['out', 'divisi', 'doubled']) {
      await page.hover(`label[data-tip="tip.roll.kind.${kind}"]`);
      const balloon = await balloonOf(page), want = await sentence(page, `tip.roll.kind.${kind}`);
      if (balloon !== want) throw new Error(`in ${code} the balloon of ${kind} says "${balloon}", not "${want}"`);
    }
  }
  // A pane narrower than a line (the left column made narrower for a moment): the switches of each
  // go on to another line, each whole inside the pane, none over the keys.
  const INSIDE = `(() => {
    const view = document.getElementById('roll-view'), at = view.getBoundingClientRect(), style = getComputedStyle(view);
    const room = { left: at.left + parseFloat(style.paddingLeft), right: at.right - parseFloat(style.paddingRight) };
    const keys = document.getElementById('keys').getBoundingClientRect();
    const labels = [...document.querySelectorAll('#roll-kinds label')].map((label) => label.getBoundingClientRect());
    return { tops: labels.map((one) => Math.round(one.top)),
             out: labels.map((one, place) => (one.left < room.left - 0.5 || one.right > room.right + 0.5 || one.right > keys.left + 0.5 ? place : -1)).filter((place) => place >= 0) };
  })()`;
  await page.evaluate("document.documentElement.style.setProperty('--left', '250px')");
  try {
    for (const code of ['ko', 'en', 'ja']) {
      await page.evaluate(language(code));
      const narrow = await page.evaluate(INSIDE);
      if (narrow.out.length || new Set(narrow.tops).size <= 3) throw new Error(`in ${code}, the left column 250 pixels wide: the switches ${narrow.out.map((place) => KIND_NAMES[place]).join(', ') || 'none'} leave the pane, their tops ${narrow.tops}`);
    }
    await page.move(...CORNER);
    await context.shot('roll-kinds-narrow', { clip: await page.evaluate(ROLL_TOP) });
  } finally {
    await page.evaluate("document.documentElement.style.removeProperty('--left')");
  }
  // Each sample has its own mark and none of another's, in the roll's colours: normal the first
  // target's fill alone, in one band of rows; divisi that fill alone in two bands, one note above the
  // other; doubled that fill and the second target's colour (the stripes); fixed that fill and the cap
  // and frame (--note-pin); out that fill and the dashed border (--bad); deleted its hollow frame
  // (--note-deleted on less than half of it) and no fill; differs that fill and the triangle at its corner (--note-differs).
  const SAMPLES = `(async () => {
    const { trackColor } = await import('/geometry.js');
    const light = document.documentElement.dataset.theme === 'light';
    const rgb = (hex) => [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16));
    const token = (name) => rgb(getComputedStyle(document.documentElement).getPropertyValue(name).trim());
    const colours = { fill: rgb(trackColor(1, light)), second: rgb(trackColor(2, light)), pin: token('--note-pin'), bad: token('--bad'), deleted: token('--note-deleted'), differs: token('--note-differs') };
    const found = {};
    for (const kind of ${JSON.stringify(KIND_NAMES)}) {
      const canvas = document.querySelector('#roll-kind-' + kind + ' + .sample');
      const data = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data;
      const is = (at, colour) => data[at + 3] === 255 && colour.every((value, k) => Math.abs(data[at + k] - value) <= 6);
      found[kind] = { of: data.length / 4 };
      for (const [name, colour] of Object.entries(colours)) {
        let count = 0;
        for (let at = 0; at < data.length; at += 4) if (is(at, colour)) count++;
        found[kind][name] = count;
      }
      // the bands: runs of rows that hold the fill
      let bands = 0, inside = false;
      for (let y = 0; y < canvas.height; y++) {
        let filled = false;
        for (let x = 0; x < canvas.width && !filled; x++) filled = is((y * canvas.width + x) * 4, colours.fill);
        if (filled && !inside) bands++;
        inside = filled;
      }
      found[kind].bands = bands;
    }
    return found;
  })()`;
  const MARKS = { normal: { fill: true, second: false, pin: false, bad: false, deleted: false, differs: false, bands: 1 },
                  divisi: { fill: true, second: false, pin: false, bad: false, deleted: false, differs: false, bands: 2 },
                  doubled: { fill: true, second: true, pin: false, bad: false, deleted: false, differs: false, bands: 1 },
                  fixed: { fill: true, second: false, pin: true, bad: false, deleted: false, differs: false, bands: 1 },
                  out: { fill: true, second: false, pin: false, bad: true, deleted: false, differs: false, bands: 1 },
                  deleted: { fill: false, second: false, pin: false, bad: false, deleted: true, differs: false, bands: 0 },
                  differs: { fill: true, second: false, pin: false, bad: false, deleted: false, differs: true, bands: 1 } };
  for (const theme of ['dark', 'light']) {
    await page.evaluate(themed(theme));
    const samples = await page.evaluate(SAMPLES);
    const wrong = KIND_NAMES.flatMap((kind) => Object.entries(MARKS[kind])
      .filter(([name, has]) => (name === 'bands' ? samples[kind].bands !== has : (samples[kind][name] > 0) !== has))
      .map(([name, has]) => (name === 'bands' ? `${kind} has ${samples[kind].bands} bands of fill, not ${has}` : `${kind} ${has ? 'has no' : 'has'} ${name}`)));
    if (samples.deleted.deleted >= samples.deleted.of / 2) wrong.push('deleted is not hollow');
    if (wrong.length) throw new Error(`in the ${theme} theme the samples: ${wrong.join('; ')} (${JSON.stringify(samples)})`);
    await page.move(...CORNER);
    await context.shot(`roll-kinds-line-${theme}`, { clip: await page.evaluate(ROLL_TOP) });
  }
  await page.evaluate(themed('dark'));
  await page.evaluate(language(was));
});

// The roll zoomed onto the first of the result notes it shows: eight bars from a little before it, the
// pitches of the notes there filling it; drawn at once. Gives back, of the notes there wholly in
// view, how many pixels of each of their targets' colours their rectangles hold.
const ZOOM_ON_FIRST = `(async () => {
  const { fitPitch, noteBox, trackColor } = await import('/geometry.js'), { scrollToTick } = await import('/app.js');
  const S = separator.S, canvas = document.getElementById('roll'), ctx = canvas.getContext('2d'), ratio = devicePixelRatio || 1;
  const results = separator.roll.shown().results, first = Math.min(...results.map((note) => note.tick)), span = S.doc.ppq * 32;
  const near = results.filter((note) => note.tick >= first && note.tick + note.dur <= first + span);
  S.view.pxPerTick = (canvas.clientWidth - 120) / span;
  S.roll = fitPitch(Math.min(...near.map((note) => note.pitch)), Math.max(...near.map((note) => note.pitch)), canvas.clientHeight);
  scrollToTick(Math.max(0, first - 60 / S.view.pxPerTick));
  await pause(0.2);
  separator.roll.draw();
  const light = document.documentElement.dataset.theme === 'light';
  const rgb = (hex) => [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16));
  const colourOf = (target) => rgb(trackColor(S.project.targets.findIndex((one) => one.id === target) + 1, light));
  return near.map((note) => {
    const box = noteBox(note, S.view, S.roll);
    if (box.x < 0 || box.x + box.w > canvas.clientWidth || box.y < 0 || box.y + box.h > canvas.clientHeight) return null;
    const x = Math.floor(box.x * ratio), y = Math.floor(box.y * ratio);
    const data = ctx.getImageData(x, y, Math.max(1, Math.ceil((box.x + box.w) * ratio) - x), Math.max(1, Math.ceil((box.y + box.h) * ratio) - y)).data;
    const pixels = (colour) => {
      let count = 0;
      for (let at = 0; at < data.length; at += 4) if (data[at + 3] === 255 && colour.every((value, k) => Math.abs(data[at + k] - value) <= 6)) count++;
      return count;
    };
    return { id: note.id, width: Math.round(box.w), colours: note.targets.map((target) => pixels(colourOf(target))) };
  }).filter(Boolean);
})()`;

step('divisi and doubled: the Mozart sketch rendered at divisi 2 with doubling; divisi alone shows the notes the rules engine counts, doubled alone the notes on two targets, striped, normal alone neither', async (page, context) => {
  // The same render tools/dev/pin_divisi.py made, with what the rules engine's reading counts as divisi.
  const pinned = JSON.parse(fs.readFileSync(`${root}/tests/pinned/divisi.json`, 'utf8')).cases['mozart-k525-2.one'];
  await page.evaluate(themed('dark'));
  await page.evaluate(`(async () => { await separator.openPath(${JSON.stringify(piece('sketch'))}); await separator.auto(); })()`);
  await page.evaluate(typed('#divisi', 2));
  await page.click('#doubling');
  await page.click('#render');
  await page.evaluate('(async () => { for (let tries = 0; separator.S.busy && tries < 600; tries++) await pause(0.1); })()');
  await kindsAre(page, 'the sketch rendered at divisi 2 with doubling', ALL_ON);
  const rendered = await page.evaluate(`(() => {
    const S = separator.S;
    return { divisi: S.project.divisi, doubling: S.project.doubling, targets: S.project.targets.map((target) => [target.id, target.instrument]),
             placement: Object.entries(S.project.placement).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)) };
  })()`);
  const want = Object.entries(pinned.state.placement).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
  if (rendered.divisi !== 2 || rendered.doubling !== true || !same(rendered.targets, pinned.state.targets.map((target) => [target.id, target.instrument])) || !same(rendered.placement, want)) {
    throw new Error(`the page's render is not the one pinned: divisi ${rendered.divisi}, doubling ${rendered.doubling}, targets ${JSON.stringify(rendered.targets)}, ${rendered.placement.filter(([id, ids], place) => !same([id, ids], want[place])).length} notes placed otherwise`);
  }
  const doubledPlaced = rendered.placement.filter(([, ids]) => ids.length > 1).length;
  const FLAGS = "separator.roll.shown().results.map((note) => ({ id: note.id, divisi: note.divisi, doubled: note.doubled, fixed: note.fixed, outside: note.outside, deleted: note.targets[0] === 'deleted', targets: note.targets.length }))";
  const shots = async (name) => {
    await page.move(...CORNER);
    await context.shot(name);
    await page.evaluate(themed('light'));
    await context.shot(`${name}-light`);
    await page.evaluate(themed('dark'));
  };
  // divisi alone: every note shown is divisi, and they are the notes the rules engine's reading counts
  await pressKinds(page, 'normal', 'doubled', 'fixed', 'out', 'deleted');
  await kindsAre(page, 'divisi alone', kindsOn('divisi'));
  const divisi = await page.evaluate(FLAGS);
  const divisiIds = divisi.map((note) => note.id).sort();
  console.log(`  (divisi alone: the roll shows ${divisi.length} notes; the rules engine's reading counts ${pinned.divisi.length} divisi notes in this render)`);
  if (!divisi.every((note) => note.divisi) || !same(divisiIds, pinned.divisi)) throw new Error(`divisi alone the roll shows ${divisi.length} notes (${divisi.filter((note) => !note.divisi).length} not divisi), not the ${pinned.divisi.length} the rules engine counts`);
  await page.evaluate(ZOOM_ON_FIRST);
  await shots('roll-kinds-divisi');
  // doubled alone: every note shown is on two targets, drawn in both their colours (the stripes)
  await pressKinds(page, 'divisi', 'doubled');
  await kindsAre(page, 'doubled alone', kindsOn('doubled'));
  const doubled = await page.evaluate(FLAGS);
  console.log(`  (doubled alone: the roll shows ${doubled.length} notes; ${doubledPlaced} notes of the render are on two targets or more)`);
  if (doubled.length === 0 || doubled.length !== doubledPlaced || !doubled.every((note) => note.doubled && note.targets >= 2)) throw new Error(`doubled alone the roll shows ${doubled.length} notes (${doubled.filter((note) => !note.doubled).length} not doubled), the render has ${doubledPlaced} on two targets`);
  const striped = await page.evaluate(ZOOM_ON_FIRST);
  console.log(`  (doubled alone, zoomed: ${striped.length} notes in view, from ${Math.min(...striped.map((note) => note.width))} to ${Math.max(...striped.map((note) => note.width))} pixels long, each with both its targets' colours)`);
  if (striped.length === 0 || !striped.every((note) => note.colours.length >= 2 && note.colours.every((count) => count > 0))) throw new Error(`doubled alone, notes not drawn in both their targets' colours: ${JSON.stringify(striped.filter((note) => !note.colours.every((count) => count > 0)).slice(0, 5))}`);
  await shots('roll-kinds-doubled');
  // normal alone: no note shown is divisi or doubled, nor of the hand's kinds
  await pressKinds(page, 'doubled', 'normal');
  await kindsAre(page, 'normal alone', kindsOn('normal'));
  const normal = await page.evaluate(FLAGS);
  console.log(`  (normal alone: the roll shows ${normal.length} notes of the ${rendered.placement.length})`);
  if (normal.length === 0 || normal.some((note) => note.divisi || note.doubled || note.fixed || note.outside || note.deleted)) throw new Error(`normal alone the roll shows ${normal.length} notes, of them ${normal.filter((note) => note.divisi || note.doubled).length} divisi or doubled`);
  if (normal.length + new Set([...divisiIds, ...doubled.map((note) => note.id)]).size !== rendered.placement.length) throw new Error(`normal (${normal.length}), divisi (${divisi.length}) and doubled (${doubled.length}) do not make up the ${rendered.placement.length} notes`);
  await page.evaluate(ZOOM_ON_FIRST);
  await shots('roll-kinds-normal-alone');
  await pressKinds(page, 'divisi', 'doubled', 'fixed', 'out', 'deleted');
  await kindsAre(page, 'every kind on again', ALL_ON);
});

step('with the kinds, still no element has a title attribute, and the page has complained of nothing', async (page) => {
  const titled = await page.evaluate('document.querySelectorAll("[title]").length');
  if (titled !== 0) throw new Error(`${titled} elements have a title attribute`);
  const others = page.complaints.filter((complaint) => !/status of 400/.test(complaint));
  if (others.length) throw new Error(`the page complained:\n  ${others.join('\n  ')}`);
});
}
