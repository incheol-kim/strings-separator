// The menu of the chosen notes, its keys, undo and redo; doubling, and a target track's own divisi,
// doubling main and doubling sub.

import { WINDOW } from '../browser.mjs';
import { CORNER, settled, LOOK, BALLOON, on, renderIs, typed, COUNT_REQUESTS, asked, UNKEPT, sentence, said, themed, language, messageNow, saveInto, pressSave, ownSelect } from './helpers.mjs';
import { CHOSEN, chosenIs, pressAt, PRESSABLE, ROLL_THERE, MENU, noteNow, targetIds, onOne, handSaid, outOfRangeNow, same, chooseOnly, handStart } from './helpers_roll.mjs';

export default function (step, ctx) {
const { piece } = ctx;

// The lines the menu has for notes on tracks: fix to every target, in their order (T1 … with its
// instrument), release when `release`, then delete.
const LINES = (release) => `(async () => {
  const { t } = await import('/i18n.js');
  return [...separator.S.project.targets.map((target, place) => t('menu.fix', { track: 'T' + (place + 1), instrument: t('instrument.' + target.instrument) })),
          ...(${release} ? [t('menu.release')] : []), t('menu.delete')];
})()`;
// A result note's box (geometry.noteBox) in the window's pixels.
const noteBoxOf = (id) => `(async () => {
  const { noteBox } = await import('/geometry.js');
  const S = separator.S, note = separator.roll.shown().results.find((one) => one.id === ${JSON.stringify(id)}), at = document.getElementById('roll').getBoundingClientRect();
  const box = noteBox(note, S.view, S.roll);
  return { left: at.left + box.x, top: at.top + box.y, right: at.left + box.x + box.w, bottom: at.top + box.y + box.h };
})()`;

// What is wrong with where the menu stands: outside the roll, or over a chosen note (or the ring
// two pixels around it). Nothing: [].
async function menuPlaceWrong(page, ids) {
  const menu = await page.evaluate(MENU);
  const wrong = [];
  if (!menu.shown) return ['the menu is hidden'];
  const { box, roll } = menu;
  if (box.left < roll.left - 0.5 || box.top < roll.top - 0.5 || box.right > roll.right + 0.5 || box.bottom > roll.bottom + 0.5) wrong.push(`the menu ${JSON.stringify(box)} leaves the roll ${JSON.stringify(roll)}`);
  for (const id of ids) {
    const note = await page.evaluate(noteBoxOf(id));
    if (box.left < note.right + 2 && note.left - 2 < box.right && box.top < note.bottom + 2 && note.top - 2 < box.bottom) wrong.push(`the menu ${JSON.stringify(box)} lies over ${id} ${JSON.stringify(note)}`);
  }
  return wrong;
}

// A line of the menu pressed with the real mouse, found by its words. Gives back where the focus
// was while the button was down (the line is made anew after what it does, which would hide that).
async function pressLine(page, words) {
  const at = await page.evaluate(`(() => {
    const line = [...document.querySelectorAll('#menu button')].find((one) => one.textContent === ${JSON.stringify(words)});
    if (!line || document.getElementById('menu').hidden) return null;
    const box = line.getBoundingClientRect();
    return { x: Math.round(box.left + box.width / 2), y: Math.round(box.top + box.height / 2) };
  })()`);
  if (!at) throw new Error(`the menu shows no line "${words}"`);
  await page.mouse('down', at.x, at.y);
  const focused = await page.evaluate('document.activeElement === document.body ? "" : document.activeElement.id || document.activeElement.textContent');
  await page.mouse('up', at.x, at.y);
  await page.evaluate('pause(0.1)');
  return focused;
}

step('a chosen note has a menu beside it: a line for every track with its number, then delete', async (page, context) => {
  const notes = await handStart(page);
  const targets = await targetIds(page), ppq = await page.evaluate('separator.S.doc.ppq');
  // (a note away from the roll's left edge, where its ring would be cut)
  const first = notes.find((note) => same(note.targets, [targets[0]]) && note.tick >= ppq * 2);
  if (!first || targets.length < 3) throw new Error(`the sketch after auto-arrange has the targets ${targets} and no note on T1 alone to press`);
  if ((await page.evaluate(MENU)).shown) throw new Error('the menu is shown with nothing chosen');
  await pressAt(page, first);
  const menu = await page.evaluate(MENU), want = await page.evaluate(LINES(false));
  if (!menu.shown || !same(menu.lines, want)) throw new Error(`the menu of a note on T1: shown ${menu.shown}, the lines ${JSON.stringify(menu.lines)}, not ${JSON.stringify(want)}`);
  if (menu.off.some(Boolean)) throw new Error(`lines of the menu are off: ${JSON.stringify(menu.off)}`);
  console.log(`  (the menu of ${menu.lines.length} lines is ${Math.round(menu.box.right - menu.box.left)}×${Math.round(menu.box.bottom - menu.box.top)} pixels)`);
  const wrong = await menuPlaceWrong(page, [first.id]);
  if (wrong.length) throw new Error(wrong.join('; '));
  if (menu.focused) throw new Error('the menu has the focus');
  if (await page.evaluate(on('undo')) || await page.evaluate(on('redo'))) throw new Error('#undo or #redo is on with nothing done');
  await page.move(...CORNER);
  await context.shot('roll-menu');
  await page.evaluate(themed('light'));
  if (!same((await page.evaluate(MENU)).lines, want) || (await menuPlaceWrong(page, [first.id])).length) throw new Error('the menu after the theme changed is not the same');
  await context.shot('roll-menu-light');
  await page.evaluate(themed('dark'));
});

step('digit 2 fixes the chosen note to T2 and renders nothing', async (page, context) => {
  const [id] = (await page.evaluate(CHOSEN)).chosen;
  const targets = await targetIds(page);
  await page.evaluate(COUNT_REQUESTS);
  await page.key('Digit2');
  const now = await page.evaluate(noteNow(id));
  if (!same(now.placement, [targets[1]]) || !same(now.manual, [targets[1]])) throw new Error(`after Digit2 ${id} is placed on ${now.placement}, fixed to ${now.manual}, not ${targets[1]}`);
  if (!now.shown?.fixed || !same(now.shown.targets, [targets[1]])) throw new Error(`after Digit2 the roll shows ${id} as ${JSON.stringify(now.shown)}`);
  if (!same(now.chosen, [id])) throw new Error(`after Digit2 the notes chosen are ${now.chosen}`);
  if ((await renderIs(page)) !== 'on') throw new Error('#render is off after a note was fixed');
  const told = await messageNow(page), want = await handSaid(page, 'fix', 1, 'T2', await outOfRangeNow(page, [id]));
  if (told.text !== want) throw new Error(`the message says "${told.text}", not "${want}"`);
  const requests = await page.evaluate(`${UNKEPT}.length`);
  if (requests) throw new Error(`a fix asked the server ${requests} times: ${await page.evaluate(`${UNKEPT}.join()`)}`);
  const lines = (await page.evaluate(MENU)).lines;
  if (!same(lines, await page.evaluate(LINES(true)))) throw new Error(`the menu of a fixed note: ${JSON.stringify(lines)}`);
  if (!(await page.evaluate(on('undo'))) || await page.evaluate(on('redo'))) throw new Error('after a fix #undo is off or #redo on');
  // the fixed note's marks seen plainly, without the ring of a chosen note over them; then chosen again
  await page.key('Escape');
  await page.move(...CORNER);
  await context.shot('roll-fixed');
  const place = await page.evaluate(`separator.roll.placeOf(${JSON.stringify(id)})`);
  await pressAt(page, { x: Math.round(place.x), y: Math.round(place.y) });
  await chosenIs(page, 'the fixed note pressed again', [id], id);
});

step("the menu's lines do the same as the keys", async (page) => {
  const [id] = (await page.evaluate(CHOSEN)).chosen;
  const targets = await targetIds(page);
  const third = (await page.evaluate(LINES(true)))[2];
  await page.evaluate(COUNT_REQUESTS);
  const focused = await pressLine(page, third);
  const now = await page.evaluate(noteNow(id));
  if (!same(now.placement, [targets[2]]) || !same(now.manual, [targets[2]])) throw new Error(`after "${third}" ${id} is placed on ${now.placement}, fixed to ${now.manual}`);
  if (!same(now.chosen, [id])) throw new Error(`a press on the menu changed what is chosen: ${now.chosen}`);
  const menu = await page.evaluate(MENU);
  if (focused || menu.focused) throw new Error(`a press on a line of the menu took the focus (${focused})`);
  if (!same(menu.lines, await page.evaluate(LINES(true)))) throw new Error(`the menu after the press: ${JSON.stringify(menu.lines)}`);
  const told = (await messageNow(page)).text, want = await handSaid(page, 'fix', 1, 'T3', await outOfRangeNow(page, [id]));
  if (told !== want || (await page.evaluate(`${UNKEPT}.length`))) throw new Error(`the message says "${told}", not "${want}", or the server was asked`);
});

step('Delete sends the note to the deleted row, which appears; its menu has restore alone; R brings it back with a render', async (page, context) => {
  const [id] = (await page.evaluate(CHOSEN)).chosen;
  if ((await page.evaluate(noteNow(id))).deletedRow) throw new Error('the deleted row is there before a note is deleted');
  await page.key('Delete');
  const now = await page.evaluate(noteNow(id));
  if (!same(now.placement, []) || !same(now.manual, []) || !now.deletedRow || !same(now.shown?.targets, ['deleted'])) throw new Error(`after Delete: ${JSON.stringify(now)}`);
  const told = (await messageNow(page)).text, want = await handSaid(page, 'delete', 1);
  if (told !== want) throw new Error(`the message says "${told}", not "${want}"`);
  // the deleted note chosen again by a press
  await page.key('Escape');
  if ((await page.evaluate(MENU)).shown) throw new Error('the menu is shown after Escape let go of the note');
  const place = await page.evaluate(`separator.roll.placeOf(${JSON.stringify(id)})`);
  await pressAt(page, { x: Math.round(place.x), y: Math.round(place.y) });
  await chosenIs(page, 'the deleted note pressed', [id], id);
  const lines = (await page.evaluate(MENU)).lines, restore = await sentence(page, 'menu.restore');
  if (!same(lines, [restore])) throw new Error(`the menu of a deleted note: ${JSON.stringify(lines)}`);
  await page.move(...CORNER);
  await page.evaluate("(async () => { const rows = document.getElementById('tracks'); rows.scrollTop = rows.scrollHeight; await pause(0.1); })()"); // (the deleted row, at the bottom, in the picture)
  await context.shot('roll-deleted');
  await page.evaluate(COUNT_REQUESTS);
  await page.key('KeyR');
  await page.evaluate(`(async () => { ${settled}; })()`);
  const back = await page.evaluate(noteNow(id));
  if (back.deletedRow || !(back.placement?.length > 0) || back.manual !== null) throw new Error(`after R: ${JSON.stringify(back)}`);
  if ((await asked(page, '/api/render')) !== 1) throw new Error(`R asked for ${await asked(page, '/api/render')} renders`);
});

step('release lets a fixed note go and renders again', async (page) => {
  const notes = await page.evaluate(PRESSABLE);
  const targets = await targetIds(page);
  const note = notes.find((one) => onOne(one) && one.targets[0] !== targets[1]);
  await chooseOnly(page, note);
  await page.key('Digit2');
  if (!same((await page.evaluate(noteNow(note.id))).manual, [targets[1]])) throw new Error(`Digit2 did not fix ${note.id}`);
  await page.evaluate(COUNT_REQUESTS);
  await page.key('KeyR');
  await page.evaluate(`(async () => { ${settled}; })()`);
  const manual = await page.evaluate('separator.S.project.manual');
  if (Object.keys(manual).length || (await renderIs(page)) !== 'off' || (await asked(page, '/api/render')) !== 1) {
    throw new Error(`after R: manual ${JSON.stringify(manual)}, #render ${await renderIs(page)}, ${await asked(page, '/api/render')} renders`);
  }
});

step('Ctrl+Z takes a step back, also behind a render; Ctrl+Shift+Z goes forward again', async (page) => {
  const HAND = '({ targets: separator.S.project.targets, manual: separator.S.project.manual, placement: separator.S.project.placement })';
  const notes = await page.evaluate(PRESSABLE);
  const targets = await targetIds(page);
  const note = notes.find((one) => onOne(one) && one.targets[0] !== targets[2]);
  await chooseOnly(page, note);
  const before = await page.evaluate(HAND);
  await page.key('Digit3');
  const fixed = await page.evaluate(HAND);
  if (same(fixed, before) || !same(fixed.manual[note.id], [targets[2]])) throw new Error(`Digit3 did not fix ${note.id}`);
  await page.click('#render');
  await page.evaluate(`(async () => { ${settled}; })()`);
  const rendered = await page.evaluate(HAND);
  if (!same(rendered.manual, fixed.manual) || !same(rendered.placement[note.id], [targets[2]])) throw new Error(`the render moved the fixed note: ${JSON.stringify(rendered.placement[note.id])}`);
  const check = async (what, want, key) => {
    const now = await page.evaluate(HAND), told = (await messageNow(page)).text, sentenceWanted = await sentence(page, key);
    if (!same(now, want)) throw new Error(`${what}: the tracks, the hand or the placement are not as they should be (${note.id}: ${JSON.stringify(now.placement[note.id])}, manual ${JSON.stringify(now.manual)})`);
    if (told !== sentenceWanted) throw new Error(`${what}: the message says "${told}", not "${sentenceWanted}"`);
    if (await page.evaluate('document.activeElement !== document.body')) throw new Error(`${what}: the focus is on ${await page.evaluate('document.activeElement.id')}`);
  };
  await page.key('KeyZ', { ctrl: true });
  await check('Ctrl+Z after the render', before, 'undo.done');
  if ((await renderIs(page)) !== 'off') throw new Error('#render is on after Ctrl+Z gave back the rendered state');
  await page.key('KeyZ', { ctrl: true, shift: true });
  await check('Ctrl+Shift+Z', rendered, 'redo.done');
  await page.click('#undo');
  await check('#undo', before, 'undo.done');
  await page.click('#redo');
  await check('#redo', rendered, 'redo.done');
  await page.click('#undo');
  await page.key('KeyY', { ctrl: true });
  await check('Ctrl+Y', rendered, 'redo.done');
  await page.key('KeyY', { ctrl: true });
  if ((await messageNow(page)).text !== await sentence(page, 'redo.nothing') || await page.evaluate(on('redo'))) throw new Error('with nothing to do again Ctrl+Y does not say so, or #redo is on');
  // a file opened empties the history
  await page.evaluate(`(async () => { await separator.openPath(${JSON.stringify(piece('sketch'))}); await separator.auto(); })()`);
  if (await page.evaluate(on('undo')) || await page.evaluate(on('redo'))) throw new Error('#undo or #redo is on after a file was opened and auto-arranged');
  const opened = await page.evaluate(HAND);
  await page.key('KeyZ', { ctrl: true });
  if ((await messageNow(page)).text !== await sentence(page, 'undo.nothing') || !same(await page.evaluate(HAND), opened)) throw new Error('with nothing to take back Ctrl+Z does not say so, or changed something');
});

step('a key that would change nothing takes no step: what can be done again is kept', async (page) => {
  const notes = await page.evaluate(PRESSABLE);
  const targets = await targetIds(page);
  const [kept, moved] = notes.filter((one) => onOne(one) && one.targets[0] !== targets[1]);
  await chooseOnly(page, kept);
  await page.key('Digit2');
  await chooseOnly(page, moved);
  await page.key('Digit2');
  await page.key('KeyZ', { ctrl: true }); // (moved's fix taken back: it can be done again)
  const STEPS = `({ past: separator.S.history.past.length, future: separator.S.history.future.length, redo: !document.getElementById('redo').disabled,
                    message: document.getElementById('message').textContent })`;
  const before = await page.evaluate(STEPS);
  if (before.future !== 1 || !before.redo) throw new Error(`after a fix taken back: ${JSON.stringify(before)}`);
  // kept, pinned on T2 already, fixed to T2 again: nothing changes, nothing is said
  await chooseOnly(page, kept);
  await page.evaluate('window.projectBefore = separator.S.project');
  await page.key('Digit2');
  const after = await page.evaluate(STEPS), untouched = await page.evaluate('separator.S.project === window.projectBefore');
  if (!same(after, before) || !untouched) throw new Error(`Digit2 on a note pinned on T2 already: ${JSON.stringify(before)} -> ${JSON.stringify(after)}, the project ${untouched ? 'the same' : 'another'}`);
  await page.key('KeyZ', { ctrl: true, shift: true });
  if (!same((await page.evaluate(noteNow(moved.id))).manual, [targets[1]])) throw new Error('what could be done again is lost');
});

step('a doubled note: with one of its tracks hidden only the shown side is handled', async (page, context) => {
  const notes = await page.evaluate(PRESSABLE);
  const targets = await targetIds(page), ppq = await page.evaluate('separator.S.doc.ppq');
  const note = notes.find((one) => same(one.targets, [targets[0]]) && one.tick >= ppq * 2);
  await page.evaluate(`(() => {
    const S = separator.S;
    S.project = { ...S.project, placement: { ...S.project.placement, ${JSON.stringify(note.id)}: ${JSON.stringify([targets[0], targets[1]])} } };
    separator.refresh();
  })()`);
  const two = await page.evaluate(noteNow(note.id));
  if (two.times !== 1 || !two.shown.doubled || !same(two.shown.targets, [targets[0], targets[1]])) throw new Error(`the note on T1 and T2 is shown as ${JSON.stringify(two)}`);
  await chooseOnly(page, note);
  await page.move(...CORNER);
  await context.shot('roll-doubled');
  await page.click(`[data-key="t:${targets[1]}"] .view`);
  await chosenIs(page, 'T2 out of view', [note.id], note.id);
  await page.key('Digit3');
  const moved = await page.evaluate(noteNow(note.id));
  if (!same(moved.placement, [targets[1], targets[2]]) || !same(moved.manual, [targets[1], targets[2]])) throw new Error(`Digit3 with T2 out of view: ${JSON.stringify(moved)}`);
  await page.click(`[data-key="t:${targets[1]}"] .view`);
  await chosenIs(page, 'T2 in view again', [note.id], note.id);
  await page.key('Delete');
  const gone = await page.evaluate(noteNow(note.id));
  if (!same(gone.placement, []) || !same(gone.manual, []) || !gone.deletedRow) throw new Error(`Delete with both sides in view: ${JSON.stringify(gone)}`);
});

step('the menu stays inside the roll and off the chosen notes at the right end and at the top', async (page, context) => {
  const notes = await page.evaluate(PRESSABLE);
  const targets = await targetIds(page), ppq = await page.evaluate('separator.S.doc.ppq');
  // the last note of the first bars on one track but T1 (Digit1 below moves it), from the third bar on
  const note = notes.filter((one) => onOne(one) && one.targets[0] !== targets[0] && one.tick >= ppq * 8).pop();
  if (!note) throw new Error(`no note of the third and fourth bars is on one track but T1: ${JSON.stringify(notes.map((one) => one.targets))}`);
  await chooseOnly(page, note);
  const middle = await menuPlaceWrong(page, [note.id]);
  if (middle.length) throw new Error(`in the middle: ${middle.join('; ')}`);
  // zoomed in, the view scrolled so that the note ends 4 pixels before the roll's right edge: no room
  // to its right, so the menu stands to its left, above or below it
  await page.evaluate(`(async () => {
    const { scrollToTick } = await import('/app.js');
    const S = separator.S, width = document.getElementById('roll').clientWidth;
    S.view.pxPerTick *= 2;
    scrollToTick(${note.tick + note.dur} - (width - 4) / S.view.pxPerTick);
    await pause(0.2);
  })()`);
  const right = await page.evaluate(MENU), box = await page.evaluate(noteBoxOf(note.id));
  if (Math.abs(box.right - (right.roll.right - 4)) > 2) throw new Error(`the note ends at ${box.right}, not 4 pixels before ${right.roll.right}`);
  const wrongRight = await menuPlaceWrong(page, [note.id]);
  if (wrongRight.length || right.box.left >= box.right) throw new Error(`at the right end: ${wrongRight.join('; ')} (the menu ${JSON.stringify(right.box)}, the note ${JSON.stringify(box)})`);
  await page.move(...CORNER);
  await context.shot('roll-menu-right');
  // the wheel over the menu moves the roll as over the roll beside it
  const top = await page.evaluate('separator.S.roll.top');
  const wheeled = await page.evaluate(`(async () => {
    const menu = document.getElementById('menu'), at = menu.getBoundingClientRect();
    menu.dispatchEvent(new WheelEvent('wheel', { clientX: at.left + at.width / 2, clientY: at.top + at.height / 2, deltaY: 100, bubbles: true, cancelable: true }));
    await pause(0.2);
    return separator.S.roll.top;
  })()`);
  if (wheeled !== top - 3) throw new Error(`the wheel over the menu moved the roll from ${top} to ${wheeled}`);
  if ((await menuPlaceWrong(page, [note.id])).length) throw new Error(`after the wheel: ${(await menuPlaceWrong(page, [note.id])).join('; ')}`);
  // the note's row the top one of the roll
  await page.evaluate(`(async () => { separator.S.roll = { ...separator.S.roll, top: ${note.pitch} }; separator.roll.draw(); await pause(0.1); })()`);
  const atTop = await page.evaluate(noteBoxOf(note.id)), roll = (await page.evaluate(MENU)).roll;
  if (Math.abs(atTop.top - roll.top) > 0.5) throw new Error(`the note's row begins at ${atTop.top}, the roll at ${roll.top}`);
  const wrongTop = await menuPlaceWrong(page, [note.id]);
  if (wrongTop.length) throw new Error(`at the top: ${wrongTop.join('; ')}`);
  // out of sight: the menu goes, the note stays chosen, and a key still acts on it, saying so
  await page.evaluate(`(async () => { const bar = document.getElementById('hscroll'); bar.scrollLeft = ${note.tick + note.dur + 50} * separator.S.view.pxPerTick; await pause(0.2); })()`);
  if ((await page.evaluate(MENU)).shown || (await page.evaluate(`separator.roll.placeOf(${JSON.stringify(note.id)})`)) !== null) throw new Error('the menu is shown with the chosen note out of sight');
  await chosenIs(page, 'the note out of sight', [note.id], note.id);
  await page.key('Digit1');
  const fixed = await page.evaluate(noteNow(note.id)), told = (await messageNow(page)).text, want = await handSaid(page, 'fix', 1, 'T1', await outOfRangeNow(page, [note.id]));
  if (!same(fixed.manual, [targets[0]]) || told !== want) throw new Error(`Digit1 on the note out of sight: fixed to ${fixed.manual}, the message "${told}"`);
});

// How many result notes that are not chosen the menu lies over where it stands, how many it would
// lie over in the first place beside a note (to its right, its top at the note's top, moved up to
// stay in the roll), and how many in the place the menu's rule gives (geometry.menuPlace) with every
// other note the roll shows taken: counted from every note the roll shows; whether the first place fits.
const coverOf = (id) => `(async () => {
  const { boundsOf, noteBox, menuPlace, MENU_GAP } = await import('/geometry.js');
  const S = separator.S, roll = document.getElementById('roll'), at = roll.getBoundingClientRect(), menu = document.getElementById('menu');
  const results = separator.roll.shown().results, chosen = new Set(S.chosen);
  const others = results.filter((one) => !chosen.has(one.id)).map((one) => noteBox(one, S.view, S.roll));
  const note = noteBox(results.find((one) => one.id === ${JSON.stringify(id)}), S.view, S.roll), w = menu.offsetWidth, h = menu.offsetHeight;
  const over = (a) => others.filter((b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h).length;
  const first = { x: note.x + note.w + MENU_GAP, y: Math.min(roll.clientHeight - h, Math.max(0, note.y)), w, h };
  const pane = { w: roll.clientWidth, h: roll.clientHeight }, ruled = menuPlace(boundsOf([note], pane.w, pane.h), { w, h }, pane, others);
  const now = menu.getBoundingClientRect();
  return { shown: !menu.hidden, first: over(first), fits: first.x + w <= roll.clientWidth, least: over({ x: Math.round(ruled.x), y: Math.round(ruled.y), w, h }),
           now: over({ x: now.left - at.left, y: now.top - at.top, w, h }) };
})()`;

step('beside the chosen notes the menu stands where it lies over the fewest other notes', async (page, context) => {
  const notes = await page.evaluate(PRESSABLE);
  const ppq = await page.evaluate('separator.S.doc.ppq');
  // a note whose menu would lie over notes in the first place: the menu went where it covers as few as a
  // place beside it can (the rule's place with every other note the roll shows taken: the page looks only
  // at the notes near), and for some note that is fewer than the first (one away from the roll's left
  // edge whose menu covers none, if there is one; else the first such). Where no place beside a note
  // lies over fewer, the menu rightly stays in the first.
  let found = null;
  for (const note of notes.filter(onOne)) {
    await chooseOnly(page, note);
    const cover = await page.evaluate(coverOf(note.id));
    if (!cover.shown || !cover.fits || cover.first === 0) continue;
    if (cover.now !== cover.least) throw new Error(`${note.id}: the menu lies over ${cover.now} notes, the place its rule gives over ${cover.least}, the first place beside it over ${cover.first}`);
    if (cover.now >= cover.first) continue;
    found ??= { note, cover };
    if (cover.now === 0 && note.tick >= ppq * 2) {
      found = { note, cover };
      break;
    }
  }
  if (found && (await page.evaluate(CHOSEN)).chosen[0] !== found.note.id) await chooseOnly(page, found.note);
  if (!found) throw new Error('no note of the first bars has a menu that went from notes to a place over fewer');
  const wrong = await menuPlaceWrong(page, [found.note.id]);
  if (wrong.length) throw new Error(wrong.join('; '));
  console.log(`  (${found.note.id}: the first place beside it lies over ${found.cover.first} notes, the menu stands where it lies over ${found.cover.now})`);
  await page.move(...CORNER);
  await context.shot('roll-menu-clear');
});

step('while Shift is held the menu steps aside: a Shift press on a note it lay over is taken, and it comes back for the new selection', async (page) => {
  const notes = await page.evaluate(PRESSABLE);
  // a chosen note whose menu lies over a note that a press would find (found by choosing them in turn)
  let pair = null;
  for (const note of notes.filter(onOne)) {
    await chooseOnly(page, note);
    const under = await page.evaluate(`${JSON.stringify(notes)}.find((one) => one.id !== ${JSON.stringify(note.id)} && !${ROLL_THERE}(one)) ?? null`);
    if (under) {
      pair = { note, under };
      break;
    }
  }
  if (!pair) throw new Error('the menu of no note of the first bars lies over another note');
  const { note, under } = pair;
  const want = await page.evaluate(`(async () => {
    const { boxOf, notesIn } = await import('/geometry.js');
    const results = separator.roll.shown().results, of = (id) => results.find((one) => one.id === id);
    return [...new Set(notesIn(results, boxOf(of(${JSON.stringify(note.id)}), of(${JSON.stringify(under.id)}))).map((one) => one.id))];
  })()`);
  await page.keyDown('ShiftLeft');
  const aside = await page.evaluate(`({ shown: !document.getElementById('menu').hidden, there: ${ROLL_THERE}(${JSON.stringify(under)}) })`);
  if (aside.shown || !aside.there) throw new Error(`with Shift held the menu is shown ${aside.shown}, the roll at ${under.id}'s place ${aside.there}`);
  await pressAt(page, under, { shift: true });
  await chosenIs(page, `${under.id}, which the menu lay over, pressed with Shift`, want, note.id);
  if ((await page.evaluate(MENU)).shown) throw new Error('the menu came back while Shift is still held');
  await page.keyUp('ShiftLeft');
  const back = await page.evaluate(MENU), handled = await page.evaluate(`${JSON.stringify(want)}.some((id) => id in separator.S.project.manual)`);
  if (!back.shown || !same(back.lines, await page.evaluate(LINES(handled)))) throw new Error(`Shift let go: the menu is shown ${back.shown} with ${JSON.stringify(back.lines)}`);
  const wrong = await menuPlaceWrong(page, want);
  if (wrong.length) throw new Error(`for the new selection: ${wrong.join('; ')}`);
  // Ctrl held hides it too; the window losing the focus meanwhile brings it back (the key's release may never come)
  await page.keyDown('ControlLeft');
  if ((await page.evaluate(MENU)).shown) throw new Error('the menu is shown with Ctrl held');
  await page.evaluate("window.dispatchEvent(new FocusEvent('blur'))");
  if (!(await page.evaluate(MENU)).shown) throw new Error('the menu stays hidden after the window lost the focus with Ctrl held');
  await page.keyUp('ControlLeft');
  if (!(await page.evaluate(MENU)).shown) throw new Error('the menu is hidden after Ctrl was let go');
});

step('after a target is removed the digits follow the new numbers', async (page) => {
  await page.evaluate(PRESSABLE);
  const old = await page.evaluate('separator.S.project.targets.map((target) => ({ ...target }))');
  const renderBefore = await renderIs(page);
  await page.key('Escape');
  await page.evaluate(COUNT_REQUESTS);
  await page.click(`[data-key="t:${old[0].id}"] .remove`);
  await page.evaluate(`(async () => { ${settled}; })()`);
  const targets = await targetIds(page);
  if (!same(targets, old.slice(1).map((target) => target.id)) || (await asked(page, '/api/render')) !== 1) throw new Error(`after T1's ×: the targets ${targets}, ${await asked(page, '/api/render')} renders`);
  const notes = await page.evaluate(PRESSABLE);
  const note = notes.find((one) => onOne(one) && one.targets[0] !== targets[0]);
  await chooseOnly(page, note);
  const first = (await page.evaluate(MENU)).lines[0], want = await said(page, 'menu.fix', { track: 'T1', instrument: await sentence(page, `instrument.${old[1].instrument}`) });
  if (first !== want) throw new Error(`the menu's first line is "${first}", not "${want}"`);
  await page.key('Digit1');
  const fixed = await page.evaluate(noteNow(note.id));
  if (!same(fixed.placement, [old[1].id]) || !same(fixed.manual, [old[1].id])) throw new Error(`Digit1 after T1 was removed: ${JSON.stringify(fixed)}`);
  // the fix, then the removal with its render: two steps back
  await page.key('KeyZ', { ctrl: true });
  await page.key('KeyZ', { ctrl: true });
  const back = await page.evaluate('separator.S.project.targets.map((target) => ({ ...target }))');
  if (!same(back, old) || (await renderIs(page)) !== renderBefore) throw new Error(`two steps back: the targets ${JSON.stringify(back)}, #render ${await renderIs(page)} (${renderBefore} before)`);
});

step("a target muted and turned down, removed and brought back by undo, is still muted and turned down; redo removes it and undo brings it back once more", async (page) => {
  const targets = await targetIds(page);
  if (targets.length < 2) throw new Error(`${targets.length} targets: a smoke step needs two`);
  const key = `t:${targets[1]}`;
  await page.click(`[data-key="${key}"] .mute`);
  await page.evaluate(`(() => { const field = document.querySelector('[data-key="${key}"] .volume'); field.value = '0.4'; field.dispatchEvent(new Event('input', { bubbles: true })); })()`);
  const mixNow = () => page.evaluate(`({ ...separator.S.mix['${key}'] })`);
  // what the row shows: M pressed, and the volume slider's value
  const rowShows = () => page.evaluate(`({ mute: document.querySelector('[data-key="${key}"] .mute').getAttribute('aria-pressed'), volume: document.querySelector('[data-key="${key}"] .volume').value })`);
  const set = await mixNow();
  if (!set.mute || set.volume !== 0.4) throw new Error(`the row muted and turned down: ${JSON.stringify(set)}`);
  await page.click(`[data-key="${key}"] .remove`);
  await page.evaluate(`(async () => { ${settled}; })()`);
  if ((await targetIds(page)).includes(targets[1]) || await page.evaluate(`'${key}' in separator.S.mix`)) throw new Error('the target was not removed with its mixer');
  await page.key('KeyZ', { ctrl: true });
  const back = await mixNow();
  const shown = await rowShows();
  if (!same(await targetIds(page), targets) || !back.mute || back.volume !== 0.4 || shown.mute !== 'true' || shown.volume !== '0.4') {
    throw new Error(`undo of the removal: the targets ${await targetIds(page)}, the mixer ${JSON.stringify(back)}, the row shows ${JSON.stringify(shown)}`);
  }
  await page.key('KeyZ', { ctrl: true, shift: true });
  if ((await targetIds(page)).includes(targets[1]) || await page.evaluate(`'${key}' in separator.S.mix`)) throw new Error('redo did not remove the target again');
  await page.key('KeyZ', { ctrl: true });
  const again = await mixNow();
  const shownAgain = await rowShows();
  if (!again.mute || again.volume !== 0.4 || shownAgain.mute !== 'true' || shownAgain.volume !== '0.4') throw new Error(`undo once more: the mixer ${JSON.stringify(again)}, the row shows ${JSON.stringify(shownAgain)}`);
  await page.click(`[data-key="${key}"] .mute`); // (as the next steps found it)
  await page.evaluate(`(() => { const field = document.querySelector('[data-key="${key}"] .volume'); field.value = '1'; field.dispatchEvent(new Event('input', { bubbles: true })); })()`);
});

step('a target added, reset fixed and reset deleted are each a step back', async (page) => {
  const old = await targetIds(page);
  await page.click('#add-target');
  if ((await targetIds(page)).length !== old.length + 1) throw new Error('#add-target added no target');
  await page.key('KeyZ', { ctrl: true });
  if (!same(await targetIds(page), old)) throw new Error(`Ctrl+Z after #add-target: ${await targetIds(page)}`);
  const notes = await page.evaluate(PRESSABLE);
  const note = notes.find(onOne);
  await chooseOnly(page, note);
  await page.key('Digit2');
  const fixed = await page.evaluate('({ ...separator.S.project.manual })');
  await page.click('#reset-fixed');
  await page.evaluate(`(async () => { ${settled}; })()`);
  if (Object.values(await page.evaluate('separator.S.project.manual')).some((ids) => ids.length > 0)) throw new Error('reset fixed left a note fixed');
  await page.key('KeyZ', { ctrl: true });
  if (!same(await page.evaluate('separator.S.project.manual'), fixed)) throw new Error('Ctrl+Z after reset fixed does not give the fixed note back');
  await chooseOnly(page, note);
  await page.key('Delete');
  const deleted = await page.evaluate('({ ...separator.S.project.manual })');
  await page.click('#reset-deleted');
  await page.evaluate(`(async () => { ${settled}; })()`);
  if (Object.values(await page.evaluate('separator.S.project.manual')).some((ids) => ids.length === 0)) throw new Error('reset deleted left a note deleted');
  await page.key('KeyZ', { ctrl: true });
  const again = await page.evaluate(noteNow(note.id));
  if (!same(await page.evaluate('separator.S.project.manual'), deleted) || !again.deletedRow) throw new Error(`Ctrl+Z after reset deleted: ${JSON.stringify(again)}`);
});

step('while a render runs, in a field that is typed in, and with Ctrl held, the keys of the hand are not heard', async (page) => {
  const STATE = 'JSON.stringify([separator.S.project.placement, separator.S.project.manual, separator.S.history.past.length, separator.S.history.future.length])';
  const notes = await page.evaluate(PRESSABLE);
  const note = notes.find(onOne);
  await chooseOnly(page, note);
  const before = await page.evaluate(STATE);
  const lines = (await page.evaluate(MENU)).lines;
  await page.evaluate('(() => { separator.api.answerDelay = 1500; window.running = separator.render(); })()');
  await page.key('Digit2');
  await page.key('Delete');
  await page.key('KeyZ', { ctrl: true });
  await pressLine(page, lines[1]);
  const during = await page.evaluate(`({ state: ${STATE}, busy: separator.S.busy, off: [...document.querySelectorAll('#menu button')].map((line) => line.disabled),
                                         undo: document.getElementById('undo').disabled, redo: document.getElementById('redo').disabled })`);
  await page.evaluate('(async () => { await window.running; separator.api.answerDelay = 0; })()');
  if (during.busy !== 'render') throw new Error(`the keys were pressed while the page was ${during.busy}, not rendering`);
  if (during.state !== before) throw new Error('a key or a line of the menu changed the state while a render ran');
  if (!during.off.length || !during.off.every(Boolean) || !during.undo || !during.redo) throw new Error(`while a render ran: the lines off ${JSON.stringify(during.off)}, #undo off ${during.undo}, #redo off ${during.redo}`);
  if ((await page.evaluate(MENU)).off.some(Boolean)) throw new Error('the lines of the menu stay off after the render');
  // a digit in #divisi is the field's
  const settledState = await page.evaluate(STATE);
  await page.click('#divisi');
  await page.key('Digit2');
  const field = await page.evaluate(`({ value: document.getElementById('divisi').value, focused: document.activeElement.id, state: ${STATE} })`);
  await page.evaluate(`(() => { ${typed('#divisi', 1)}; document.getElementById('divisi').blur(); })()`);
  if (!field.value.includes('2') || field.focused !== 'divisi' || field.state !== settledState) throw new Error(`Digit2 in #divisi: the field holds "${field.value}", the focus on ${field.focused}, the state ${field.state === settledState ? 'as it was' : 'changed'}`);
  // Ctrl+Z in #save-name is the field's
  const name = await page.evaluate('document.getElementById("save-name").value');
  await page.click('#save-name');
  await page.key('KeyA');
  await page.key('KeyZ', { ctrl: true });
  const named = await page.evaluate(`({ focused: document.activeElement.id, state: ${STATE} })`);
  await page.evaluate(`(() => { const field = document.getElementById('save-name'); field.value = ${JSON.stringify(name)}; field.blur(); })()`);
  if (named.focused !== 'save-name' || named.state !== settledState) throw new Error(`Ctrl+Z in #save-name: the focus on ${named.focused}, the state ${named.state === settledState ? 'as it was' : 'changed'}`);
  // with Ctrl held a digit fixes nothing (as Ctrl+R is not release: the browser's reload)
  await page.key('Digit2', { ctrl: true });
  if ((await page.evaluate(STATE)) !== settledState) throw new Error('Ctrl+Digit2 changed the state');
  await chosenIs(page, 'after the keys that were not heard', [note.id], note.id);
});

step('in the Korean input mode the keys are heard all the same', async (page) => {
  const [id] = (await page.evaluate(CHOSEN)).chosen;
  const targets = await targetIds(page);
  await page.key('Digit1');
  if (!same((await page.evaluate(noteNow(id))).manual, [targets[0]])) throw new Error('Digit1 did not fix the note');
  await page.key('KeyR', { key: 'Process' });
  await page.evaluate(`(async () => { ${settled}; })()`);
  const released = await page.evaluate(noteNow(id));
  if (released.manual !== null) throw new Error(`R in the Korean input mode left the note fixed: ${JSON.stringify(released)}`);
  await chosenIs(page, 'after the release', [id], id);
  await page.key('Digit2', { key: 'Process' });
  const fixed = await page.evaluate(noteNow(id));
  if (!same(fixed.placement, [targets[1]]) || !same(fixed.manual, [targets[1]])) throw new Error(`Digit2 in the Korean input mode: ${JSON.stringify(fixed)}`);
});

step('a save with "deleted" included writes the deleted notes as a track of their own', async (page) => {
  const [id] = (await page.evaluate(CHOSEN)).chosen;
  await page.key('Delete');
  const written = await page.evaluate(`(() => { const [track, index] = ${JSON.stringify(id)}.split(':'); return separator.S.doc.tracks.find((one) => String(one.id) === track).notes[Number(index)]; })()`);
  const folder = saveInto();
  await page.evaluate(typed('#save-folder', folder));
  if (await page.evaluate('separator.S.project.includeDeleted')) throw new Error('#include-deleted is on in a file just opened');
  await page.click('#include-deleted');
  await page.evaluate(typed('#save-name', 'hand-deleted.mid'));
  await pressSave(page);
  await page.click('#include-deleted');
  await page.evaluate(typed('#save-name', 'hand-kept.mid'));
  await pressSave(page);
  const read = async (name) => page.evaluate(`(async () => {
    const opened = await separator.api.open({ path: ${JSON.stringify(`${folder}/`)} + ${JSON.stringify(name)} });
    return opened.doc.tracks.filter((track) => track.madeHere).map((track) => ({ name: track.name, notes: track.notes }));
  })()`);
  const withDeleted = await read('hand-deleted.mid'), without = await read('hand-kept.mid');
  const deletedTrack = withDeleted.find((track) => track.name === 'Deleted');
  if (!deletedTrack || !deletedTrack.notes.some((note) => same(note, written))) throw new Error(`with "deleted" included: the result tracks ${withDeleted.map((track) => `${track.name} ${track.notes.length}`)}, the note ${JSON.stringify(written)}`);
  if (without.some((track) => track.name === 'Deleted')) throw new Error('without "deleted" included the file has a Deleted track');
});

step('Space plays while the menu is shown', async (page) => {
  const notes = await page.evaluate(PRESSABLE);
  const note = notes.find(onOne);
  await chooseOnly(page, note);
  if (!(await page.evaluate(MENU)).shown) throw new Error('the menu is not shown');
  await page.key('Space');
  const playing = await page.evaluate('(async () => { for (let tries = 0; !separator.player.playing && tries < 150; tries++) await pause(0.1); return separator.player.playing; })()');
  const menu = await page.evaluate(MENU);
  await page.key('Space');
  if (!playing) throw new Error('Space did not play with the menu shown');
  if (!menu.shown || menu.focused) throw new Error(`while playing the menu is shown ${menu.shown}, has the focus ${menu.focused}`);
  await chosenIs(page, 'after Space', [note.id], note.id);
});

step('with the roll at its least height every line of the menu can be reached', async (page, context) => {
  const notes = await page.evaluate(PRESSABLE);
  const note = notes.find(onOne);
  await chooseOnly(page, note);
  await page.key('Digit1'); // (fixed: its menu has every line there is, release too)
  // the border dragged to the bottom of the window, then the note's row brought to the roll's middle
  const split = await page.evaluate(`(() => { const at = document.getElementById('split').getBoundingClientRect(); return { x: Math.round(at.left + at.width / 2), y: Math.round(at.top + at.height / 2) }; })()`);
  const bottom = await page.evaluate('innerHeight - 2');
  await page.mouse('down', split.x, split.y);
  for (let move = 1; move <= 5; move++) await page.mouse('move', split.x, split.y + ((bottom - split.y) * move) / 5);
  await page.mouse('up', split.x, bottom);
  await page.evaluate(`(async () => {
    const { clampTop } = await import('/geometry.js');
    const S = separator.S, height = document.getElementById('roll').clientHeight;
    S.roll = { ...S.roll, top: clampTop(${note.pitch} + height / S.roll.pxPerKey / 2, S.roll.pxPerKey, height) };
    separator.roll.draw();
    await pause(0.2);
  })()`);
  const MENU_LOW = `(() => {
    const menu = document.getElementById('menu'), roll = document.getElementById('roll').getBoundingClientRect(), box = menu.getBoundingClientRect();
    const last = [...menu.querySelectorAll('button')].pop()?.getBoundingClientRect();
    return { roll: { top: roll.top, bottom: roll.bottom, height: roll.height }, menu: { top: box.top, bottom: box.bottom }, shown: !menu.hidden,
             scrolls: menu.scrollHeight > menu.clientHeight, lines: menu.querySelectorAll('button').length, last: last && { top: last.top, bottom: last.bottom } };
  })()`;
  const inside = (inner, outer) => inner.top >= outer.top - 0.5 && inner.bottom <= outer.bottom + 0.5;
  const low = await page.evaluate(MENU_LOW);
  if (low.roll.height > 121) throw new Error(`the roll dragged to its least height is ${low.roll.height} pixels high`);
  if (!low.shown || !inside(low.menu, low.roll)) throw new Error(`with the roll ${low.roll.height} pixels high the menu (shown ${low.shown}) is ${JSON.stringify(low.menu)}, the roll ${JSON.stringify(low.roll)}`);
  console.log(`  (the roll ${low.roll.height} pixels high: the menu of ${low.lines} lines is ${Math.round(low.menu.bottom - low.menu.top)} pixels high and ${low.scrolls ? 'scrolls inside itself' : 'fits'})`);
  await page.move(...CORNER);
  await context.shot('roll-menu-low');
  // a menu that scrolls keeps the plain wheel from the roll under it
  if (low.scrolls) {
    const moved = await page.evaluate(`(async () => {
      const menu = document.getElementById('menu'), at = menu.getBoundingClientRect(), top = separator.S.roll.top;
      menu.dispatchEvent(new WheelEvent('wheel', { clientX: at.left + at.width / 2, clientY: at.top + at.height / 2, deltaY: 100, bubbles: true, cancelable: true }));
      await pause(0.2);
      return separator.S.roll.top !== top;
    })()`);
    if (moved) throw new Error('the wheel over a menu that scrolls moved the roll');
  }
  // its last line scrolled into view, seen whole, and pressed
  const lastWords = (await page.evaluate(MENU)).lines.at(-1);
  await page.evaluate("(async () => { const menu = document.getElementById('menu'); menu.scrollTop = menu.scrollHeight; await pause(0.1); })()");
  const scrolled = await page.evaluate(MENU_LOW);
  if (!inside(scrolled.last, scrolled.menu) || !inside(scrolled.last, scrolled.roll)) throw new Error(`the menu's last line, scrolled to, is ${JSON.stringify(scrolled.last)}, the menu ${JSON.stringify(scrolled.menu)}, the roll ${JSON.stringify(scrolled.roll)}`);
  await pressLine(page, lastWords);
  if (!same((await page.evaluate(noteNow(note.id))).placement, [])) throw new Error(`"${lastWords}", the menu's last line, did not delete the note`);
  // (back to the rows' height a first visit has, for the steps that follow)
  await page.evaluate("(() => { localStorage.removeItem('strings-separator.split'); separator.refresh(); })()");
});

step('fixing every note of a long piece is done at once', async (page) => {
  await page.evaluate(`(async () => { await separator.openPath(${JSON.stringify(piece('coriolan'))}); await separator.auto(); })()`);
  await page.click('#zoom-fit');
  // what a frame costs with every note chosen: the menu placed (geometry.boundsOf over them all, the
  // notes near them looked up), and the roll drawn with it
  const frame = await page.evaluate(`(async () => {
    const { showMenu } = await import('/menu.js');
    separator.choose(separator.roll.shown().results.map((note) => note.id));
    const time = (work) => {
      const times = [];
      for (let i = 0; i < 20; i++) { const began = performance.now(); work(); times.push(performance.now() - began); }
      return { most: Math.max(...times), mean: times.reduce((sum, one) => sum + one, 0) / times.length };
    };
    return { menu: time(showMenu), draw: time(() => separator.roll.draw()), chosen: separator.S.chosen.length };
  })()`);
  console.log(`  (${frame.chosen} notes chosen, the whole piece in view: the menu placed in at most ${frame.menu.most.toFixed(1)} ms (${frame.menu.mean.toFixed(1)} on average), the roll drawn with it in at most ${frame.draw.most.toFixed(1)} ms (${frame.draw.mean.toFixed(1)}))`);
  if (frame.menu.most >= 50) throw new Error(`placing the menu with every note chosen took ${frame.menu.most.toFixed(1)} ms`);
  const count = await page.evaluate(`(() => {
    separator.choose(separator.roll.shown().results.map((note) => note.id));
    // (the time the page takes over the key: from the keydown's first listener to its last)
    window.handled = {};
    window.addEventListener('keydown', () => { window.handled.from = performance.now(); }, { capture: true, once: true });
    window.addEventListener('keydown', () => { window.handled.to = performance.now(); }, { once: true });
    return separator.S.chosen.length;
  })()`);
  const began = Date.now();
  await page.key('Digit1');
  let fixed = 0;
  for (let tries = 0; tries < 100 && fixed !== count; tries++) fixed = await page.evaluate(`(async () => (await import('/state.js')).manualOf(separator.S.project, 'fixed').length)()`);
  const took = Date.now() - began, inPage = await page.evaluate('window.handled.to - window.handled.from');
  console.log(`  (${count} notes chosen; fixed to T1 in ${inPage.toFixed(0)} ms in the page, ${took} ms from the key to the state seen by the tool, its 150 ms pause included)`);
  if (fixed !== count || took > 1000) throw new Error(`${fixed} of the ${count} notes chosen were fixed ${took} ms after Digit1`);
  const told = (await messageNow(page)).text, want = await handSaid(page, 'fix', count, 'T1', await outOfRangeNow(page, 'separator.S.chosen'));
  if (told !== want) throw new Error(`the message says "${told}", not "${want}"`);
});

step("the menu speaks the page's language: in Korean, English and Japanese its lines are the page's words, each on one line and none cut, contrabass among them", async (page, context) => {
  await handStart(page);
  const targets = await targetIds(page), ppq = await page.evaluate('separator.S.doc.ppq');
  // (contrabass, the longest name of an instrument, on the first line)
  await page.evaluate(typed(`[data-key="t:${targets[0]}"] select.instrument`, 'cb'));
  const instrument = await page.evaluate('separator.S.project.targets[0].instrument');
  if (instrument !== 'cb') throw new Error(`T1's instrument chosen in its row is ${instrument}, not cb`);
  const note = (await page.evaluate(PRESSABLE)).find((one) => same(one.targets, [targets[0]]) && one.tick >= ppq * 2);
  if (!note) throw new Error('the sketch after auto-arrange has no note on T1 alone to press');
  await chooseOnly(page, note);
  await page.move(...CORNER);
  // every line's words against its own width, and its height; the menu's own width (it hides what overflows sideways)
  const FIT = `(() => {
    const menu = document.getElementById('menu');
    return { lines: [...menu.querySelectorAll('button')].map((line) => ({ words: line.textContent, scroll: line.scrollWidth, width: line.clientWidth, height: line.getBoundingClientRect().height })),
             scroll: menu.scrollWidth, width: menu.clientWidth };
  })()`;
  for (const code of ['ko', 'en', 'ja']) {
    await page.evaluate(language(code));
    const menu = await page.evaluate(MENU), want = await page.evaluate(LINES(false));
    if (!menu.shown || !same(menu.lines, want)) throw new Error(`in ${code} the menu (shown ${menu.shown}) has the lines ${JSON.stringify(menu.lines)}, not ${JSON.stringify(want)}`);
    const fit = await page.evaluate(FIT), first = fit.lines[0].height;
    const wrong = fit.lines.filter((line) => line.scroll > line.width || line.height !== first);
    if (wrong.length || fit.scroll > fit.width) throw new Error(`in ${code} lines of the menu are cut or on more than one line: ${JSON.stringify(wrong)} (the first is ${first} pixels high; the menu ${fit.scroll} wide inside ${fit.width})`);
    const place = await menuPlaceWrong(page, [note.id]);
    if (place.length) throw new Error(`in ${code}: ${place.join('; ')}`);
    console.log(`  (${code}: the menu of ${fit.lines.length} lines is ${Math.round(menu.box.right - menu.box.left)}×${Math.round(menu.box.bottom - menu.box.top)} pixels, its first line "${fit.lines[0].words}")`);
    await context.shot(`menu-${code}`, { selector: '#menu', pad: 6 });
  }
  await page.evaluate(language('ko'));
});

step('with the menu, still no element has a title attribute, and the page has complained of nothing', async (page) => {
  const titled = await page.evaluate('document.querySelectorAll("[title]").length');
  if (titled !== 0) throw new Error(`${titled} elements have a title attribute`);
  const others = page.complaints.filter((complaint) => !/status of 400/.test(complaint));
  if (others.length) throw new Error(`the page complained:\n  ${others.join('\n  ')}`);
});

// ---- doubling, and a target track's own divisi, doubling main and doubling sub -------------------

step('the global toggle is called doubling', async (page) => {
  await page.evaluate(`(async () => { await separator.openPath(${JSON.stringify(piece('sketch'))}); await separator.auto(); })()`);
  const seen = await page.evaluate(`(async () => {
    const { t } = await import('/i18n.js');
    const toggle = document.getElementById('doubling'), project = separator.S.project;
    return { old: !!document.getElementById('unison'), text: toggle?.textContent, want: t('doubling'), tip: toggle?.dataset.tip,
             state: project.doubling, oldState: 'unison' in project };
  })()`);
  if (seen.old || seen.text !== seen.want || seen.tip !== 'tip.doubling') throw new Error(`the toggle: ${JSON.stringify(seen)}`);
  if (seen.state !== false || seen.oldState) throw new Error(`the state of a file just arranged: doubling ${seen.state}, unison ${seen.oldState ? 'there' : 'not there'}`);
  await page.move(0, 400);
  await page.hover('#doubling');
  const shown = await page.evaluate(BALLOON);
  if (shown !== (await sentence(page, 'tip.doubling'))) throw new Error(`the balloon of #doubling says ${JSON.stringify(shown)}`);
  await page.move(0, 400);
  // pressed, the state says so; pressed again, Render is off as it was
  await page.click('#doubling');
  const pressed = await page.evaluate(`[separator.S.project.doubling, document.getElementById('doubling').getAttribute('aria-pressed')]`);
  await page.click('#doubling');
  if (pressed.join() !== 'true,true' || (await renderIs(page)) !== 'off') throw new Error(`#doubling pressed: ${pressed}, and back: #render ${await renderIs(page)}`);
});

// The own settings every row shows, by the row's key: for each select its value, the words of its
// first entry and whether it is off. Rows without them are not there.
const OWN_SHOWN = `(() => {
  const shown = {};
  for (const row of document.querySelectorAll('#tracks .row[data-key]')) {
    const selects = [...row.querySelectorAll('select[data-setting]')];
    if (selects.length) shown[row.dataset.key] = Object.fromEntries(selects.map((select) => [select.dataset.setting, { value: select.value, first: select.options[0].textContent, off: select.disabled }]));
  }
  return shown;
})()`;
// The notes on a target: the most of them sounding at one time as written (counted where one
// begins), how many notes are on the other track, and the whole placement (in the order of its ids).
const ON_TARGET = (id) => `(async () => {
  const { playing } = await import('/state.js');
  const S = separator.S, other = S.project.targets.find((target) => target.instrument === 'other')?.id ?? null;
  const notes = playing(S.doc, S.project, S.aside), on = (note, target) => (S.project.placement[note.id] ?? []).includes(target);
  const mine = notes.filter((note) => on(note, ${JSON.stringify(id)}));
  const most = Math.max(0, ...mine.map((note) => mine.filter((one) => one.tick <= note.tick && note.tick < one.tick + one.dur).length));
  return { most, other: other ? notes.filter((note) => on(note, other)).length : 0, placement: Object.entries(S.project.placement).sort() };
})()`;

step('a target row has its own divisi, doubling main and doubling sub, on the global setting at first', async (page, context) => {
  await page.evaluate(`(async () => { await separator.openPath(${JSON.stringify(piece('sketch'))}); await separator.auto(); })()`);
  const targets = await page.evaluate('separator.S.project.targets.map((target) => [target.id, target.instrument])');
  const strings = targets.filter(([, instrument]) => instrument !== 'other').map(([id]) => id);
  if (strings.length === targets.length) throw new Error(`the sketch arranged has no other track to look at: ${JSON.stringify(targets)}`);
  const words = await page.evaluate(`(async () => {
    const { t } = await import('/i18n.js'), global = (value) => t('row.global', { value });
    return { one: global(1), two: global(2), off: global(t('row.off')), on: global(t('row.on')) };
  })()`);
  let shown = await page.evaluate(OWN_SHOWN);
  if (Object.keys(shown).join() !== strings.map((id) => `t:${id}`).join()) throw new Error(`the rows with settings of their own are ${Object.keys(shown)}, not those of ${strings}`);
  for (const [key, own] of Object.entries(shown)) {
    const kinds = Object.keys(own).join(), values = Object.values(own).map((one) => one.value).join(), firsts = Object.values(own).map((one) => one.first);
    if (kinds !== 'divisi,doublingMain,doublingSub' || values !== ',,' || firsts.join() !== [words.one, words.off, words.off].join()) throw new Error(`${key}: ${JSON.stringify(own)}`);
  }
  // the piece's divisi and doubling changed: the first entries follow at once
  await page.evaluate(typed('#divisi', 2));
  await page.click('#doubling');
  shown = await page.evaluate(OWN_SHOWN);
  const followed = Object.values(shown).every((own) => own.divisi.first === words.two && own.doublingMain.first === words.on && own.doublingSub.first === words.on);
  await page.evaluate(typed('#divisi', 1));
  await page.click('#doubling');
  if (!followed) throw new Error(`with divisi 2 and doubling on the rows say ${JSON.stringify(shown)}`);
  if ((await renderIs(page)) !== 'off') throw new Error('#render is on with the piece\'s settings as they were');
  // one row with values of its own, and the rest on the piece's, in three languages, both themes, 1600 and 1000 wide
  const second = strings[1];
  await page.evaluate(typed(ownSelect(second, 'divisi'), 3));
  await page.evaluate(typed(ownSelect(second, 'doublingMain'), 'false'));
  for (const [width, height, theme, code, shot] of [[1600, 950, 'dark', 'en', 'rows-settings'], [1600, 950, 'light', 'ko', 'rows-settings-light'],
                                                    [1000, 800, 'dark', 'ko', 'rows-settings-narrow'], [1600, 950, 'dark', 'ja', 'rows-settings-ja'],
                                                    [1000, 800, 'light', 'ja', null], [1000, 800, 'dark', 'en', null]]) {
    await page.size(width, height);
    await page.evaluate(language(code));
    await page.evaluate(themed(theme));
    await page.move(width - 5, height - 5);
    const wrong = await page.evaluate(LOOK);
    if (wrong.length) throw new Error(`at ${width} px, ${theme}, ${code}: ${wrong.join('; ')}`);
    if (shot) await context.shot(shot);
  }
  await page.size(WINDOW.width, WINDOW.height);
  await page.evaluate(themed('dark'));
  // other's row, the sources' and the deleted row have none
  const without = await page.evaluate(`[...document.querySelectorAll('#tracks .row.source, #tracks .row.deleted, #tracks .row.target')]
    .filter((row) => row.querySelector('select[data-setting]') && (!row.classList.contains('target') || row.querySelector('select.instrument').value === 'other')).length`);
  if (without) throw new Error(`${without} rows that are no string target have settings of their own`);
  await page.evaluate(`(async () => { document.getElementById('tracks').scrollTop = 1e6; await pause(0.2); })()`);
  await page.move(...CORNER);
  await context.shot('rows-settings-other');
  await page.evaluate(`document.getElementById('tracks').scrollTop = 0`);
  await page.evaluate(typed(ownSelect(second, 'divisi'), ''));
  await page.evaluate(typed(ownSelect(second, 'doublingMain'), ''));
  if ((await renderIs(page)) !== 'off') throw new Error('#render is on with every row on the piece\'s settings again');
});

step("a target's own divisi is used from the next render on, and asks nothing until then", async (page) => {
  // (the sketch arranged, every row on the piece's settings, the piece's divisi 1)
  const first = (await targetIds(page))[0];
  const before = await page.evaluate(ON_TARGET(first));
  await page.evaluate(COUNT_REQUESTS);
  await page.evaluate(typed(ownSelect(first, 'divisi'), 2));
  const set = await page.evaluate(`[separator.S.project.targets[0].divisi, document.activeElement === document.querySelector('${ownSelect(first, 'divisi')}'), ${UNKEPT}.length]`);
  if (set.join() !== '2,false,0' || (await renderIs(page)) !== 'on') throw new Error(`T1's divisi 2: [divisi, focused, requests] ${set}, #render ${await renderIs(page)}`);
  await page.click('#render');
  await page.evaluate(`(async () => { ${settled}; })()`);
  const after = await page.evaluate(ON_TARGET(first));
  console.log(`  (T1 sounds at most ${before.most} then ${after.most} notes at once; ${before.other} then ${after.other} notes on other)`);
  if (before.most !== 1 || after.most !== 2) throw new Error(`T1 sounds at most ${before.most} notes at once with divisi 1, ${after.most} with its own 2`);
  if (after.other > before.other) throw new Error(`with T1's own divisi 2, ${after.other} notes go to other, ${before.other} before`);
  if ((await renderIs(page)) !== 'off' || (await page.evaluate(`document.querySelector('${ownSelect(first, 'divisi')}').value`)) !== '2') throw new Error('after the render: #render on, or the row does not show T1\'s 2');
  await page.evaluate(typed(ownSelect(first, 'divisi'), ''));
  if ((await renderIs(page)) !== 'on') throw new Error('#render is off with T1 back on the piece\'s divisi');
  await page.click('#render');
  await page.evaluate(`(async () => { ${settled}; })()`);
  const again = await page.evaluate(ON_TARGET(first));
  if (!same(again.placement, before.placement)) throw new Error('with T1 on the piece\'s divisi again the placement is not the first one');
});

step("a target's doubling main and sub are kept and make Render due", async (page) => {
  const [first, second] = await targetIds(page);
  await page.evaluate(COUNT_REQUESTS);
  await page.evaluate(typed(ownSelect(first, 'doublingMain'), 'false'));
  if ((await renderIs(page)) !== 'on') throw new Error("#render is off after T1's doubling main");
  await page.evaluate(typed(ownSelect(second, 'doublingSub'), 'true'));
  const look = `[separator.S.project.targets[0].doublingMain, separator.S.project.targets[1].doublingSub, document.querySelector('${ownSelect(first, 'doublingMain')}').value,
                 document.querySelector('${ownSelect(second, 'doublingSub')}').value, document.activeElement?.tagName]`;
  const set = await page.evaluate(look);
  if (set.join() !== 'false,true,false,true,BODY' || (await asked(page, '/api/render')) !== 0) throw new Error(`chosen: [T1 main, T2 sub, their selects, the focus] ${set}`);
  await page.click('#render');
  await page.evaluate(`(async () => { ${settled}; })()`);
  const kept = await page.evaluate(look);
  if (kept.slice(0, 4).join() !== 'false,true,false,true' || (await renderIs(page)) !== 'off') throw new Error(`after the render: ${kept}, #render ${await renderIs(page)}`);
  // doubling asked for by a row (T2's doubling sub on): the render's sentence is the render's alone (the engine
  // doubles; no notice that it does not)
  const done = (await sentence(page, 'render.done')).split('{')[0];
  const told = await page.evaluate('document.getElementById("message").textContent');
  if (!told.startsWith(done)) throw new Error(`with T2's doubling sub on, the render's sentence says "${told}"`);
  await page.evaluate(typed(ownSelect(first, 'doublingMain'), ''));
  await page.evaluate(typed(ownSelect(second, 'doublingSub'), ''));
  if ((await renderIs(page)) !== 'on') throw new Error('#render is off with both back on the piece\'s doubling');
  await page.click('#render');
  await page.evaluate(`(async () => { ${settled}; })()`);
  if ((await renderIs(page)) !== 'off') throw new Error('#render is on after the render');
});

step("auto-arrange keeps a row's own settings", async (page) => {
  // the string targets (other may come and go with the overflow): [id, instrument, divisi, doubling main, doubling sub]
  const strings = () => page.evaluate(`separator.S.project.targets.filter((target) => target.instrument !== 'other')
    .map((target) => [target.id, target.instrument, target.divisi, target.doublingMain, target.doublingSub])`);
  const before = await strings();
  const [first, second] = before.map(([id]) => id);
  await page.evaluate(typed(ownSelect(first, 'divisi'), 3));
  await page.evaluate(typed(ownSelect(second, 'doublingSub'), 'false'));
  await page.click('#auto');
  await page.evaluate(`(async () => { ${settled}; })()`);
  const after = await strings();
  const shown = await page.evaluate(`[document.querySelector('${ownSelect(first, 'divisi')}').value, document.querySelector('${ownSelect(second, 'doublingSub')}').value]`);
  const want = [[...before[0].slice(0, 2), 3, null, null], [...before[1].slice(0, 2), null, null, false], ...before.slice(2)];
  if (!same(after, want) || shown.join() !== '3,false' || (await renderIs(page)) !== 'off') throw new Error(`after auto-arrange the string targets are ${JSON.stringify(after)}, not ${JSON.stringify(want)}; the rows show ${shown}`);
  await page.evaluate(typed(ownSelect(first, 'divisi'), ''));
  await page.evaluate(typed(ownSelect(second, 'doublingSub'), ''));
  await page.click('#auto');
  await page.evaluate(`(async () => { ${settled}; })()`);
  if (!same(await strings(), before)) throw new Error(`back on the piece's settings, auto-arrange gives ${await strings()}, not ${before}`);
});

step("undo takes back a note fixed by hand and leaves a row's own divisi chosen after it; Render is on", async (page) => {
  const notes = await handStart(page);
  const targets = await targetIds(page);
  const note = notes.find((one) => same(one.targets, [targets[0]]));
  await chooseOnly(page, note);
  await page.key('Digit2');
  const fixed = await page.evaluate(noteNow(note.id));
  if (!same(fixed.manual, [targets[1]])) throw new Error(`Digit2: ${JSON.stringify(fixed)}`);
  await page.evaluate(typed(ownSelect(targets[0], 'divisi'), 2));
  const own = `[document.querySelector('${ownSelect(targets[0], 'divisi')}').value, separator.S.project.targets[0].divisi]`;
  await page.key('KeyZ', { ctrl: true });
  const back = await page.evaluate(noteNow(note.id)), kept = await page.evaluate(own);
  if (back.manual !== null || !same(back.placement, [targets[0]])) throw new Error(`after Ctrl+Z the note is ${JSON.stringify(back)}`);
  if (kept.join() !== '2,2' || (await renderIs(page)) !== 'on') throw new Error(`after Ctrl+Z T1's own divisi: [its select, the state] ${kept}, #render ${await renderIs(page)}`);
  // done again: the note fixed again, T1's own divisi as it is
  await page.key('KeyZ', { ctrl: true, shift: true });
  const again = await page.evaluate(noteNow(note.id)), still = await page.evaluate(own);
  if (!same(again.manual, [targets[1]]) || still.join() !== '2,2') throw new Error(`after Ctrl+Shift+Z: the note ${JSON.stringify(again)}, T1's own divisi ${still}`);
  await page.evaluate(typed(ownSelect(targets[0], 'divisi'), ''));
});

step("a target's own settings hold with the piece's divisi at 10 and 16, in English and Japanese; the look check sees a line that does not fit", async (page, context) => {
  // (the sketch arranged by the step before)
  // the look check reads the line: with a left side too narrow for it, it says which words leave their rows
  const narrow = await page.evaluate(`(async () => {
    document.documentElement.style.setProperty('--left', '340px');
    await pause(0.2);
    const wrong = ${LOOK};
    document.documentElement.style.removeProperty('--left');
    await pause(0.2);
    return wrong.filter((one) => / word /.test(one));
  })()`);
  if (!narrow.length) throw new Error('with the left side 340 pixels wide the look check finds no word of a row\'s own settings out of its row');
  // the room left at the line's left end, the least of the rows (its first word is there: the line stands at the right)
  const SPARE = `Math.min(...[...document.querySelectorAll('#tracks .row.own .settings')].map((line) => line.firstElementChild.getBoundingClientRect().left - line.getBoundingClientRect().left))`;
  const spare = {};
  for (const code of ['en', 'ja']) {
    await page.evaluate(language(code));
    for (const divisi of [10, 16]) {
      await page.evaluate(typed('#divisi', divisi));
      await page.evaluate('pause(0.2)');
      const first = await page.evaluate(`document.querySelector('#tracks .row.own select[data-setting="divisi"]').options[0].textContent`);
      const want = await page.evaluate(`(async () => (await import('/i18n.js')).t('row.global', { value: ${divisi} }))()`);
      if (first !== want) throw new Error(`with the piece's divisi ${divisi} the rows say ${first}, not ${want}`);
      const wrong = await page.evaluate(LOOK);
      if (wrong.length) throw new Error(`${code}, the piece's divisi ${divisi}: ${wrong.join('; ')}`);
      spare[`${code} ${divisi}`] = Math.round(await page.evaluate(SPARE));
    }
    if (code === 'en') await context.shot('rows-settings-divisi-16');
  }
  console.log(`  (pixels to spare at the left of the line: ${Object.entries(spare).map(([what, px]) => `${what}: ${px}`).join(', ')})`);
  await page.evaluate(typed('#divisi', 1));
  await page.evaluate(language('en'));
});

step("the hand's keys are not heard while a select has the focus: a digit, Delete and R change no note; Space still plays; after a press on the roll they act again", async (page) => {
  const notes = await handStart(page);
  const targets = await targetIds(page);
  const note = notes.find((one) => onOne(one) && one.targets[0] !== targets[1] && one.targets[0] !== targets[2]);
  // fixed to T2 first: R would release it, Delete delete it, a digit move it
  await chooseOnly(page, note);
  await page.key('Digit2');
  const before = await page.evaluate(noteNow(note.id));
  if (!same(before.manual, [targets[1]])) throw new Error(`${note.id} was not fixed to T2: ${JSON.stringify(before)}`);
  // T1's own divisi select given the focus by the tools (a press would open its list, which a
  // headless browser draws nowhere), the chosen note still chosen
  const select = ownSelect(targets[0], 'divisi');
  const focus = `document.querySelector(${JSON.stringify(select)}).focus()`, focused = `document.activeElement === document.querySelector(${JSON.stringify(select)})`;
  const seen = [];
  for (const code of ['Delete', 'KeyR', 'Digit3']) {
    await page.evaluate(focus);
    await page.key(code);
    const now = await page.evaluate(noteNow(note.id));
    seen.push(`${code}: the select ${await page.evaluate(focused) ? 'kept' : 'lost'} the focus, its value "${await page.evaluate(`document.querySelector(${JSON.stringify(select)}).value`)}"`);
    if (!same(now.placement, before.placement) || !same(now.manual, before.manual) || !same(now.chosen, [note.id])) throw new Error(`${code} with the select focused: ${JSON.stringify(now)}, was ${JSON.stringify(before)}`);
  }
  console.log(`  (${seen.join('; ')})`);
  // Space plays from there
  await page.evaluate(focus);
  await page.key('Space');
  const played = await page.evaluate('(async () => { for (let tries = 0; !separator.player.playing && tries < 300; tries++) await pause(0.1); return separator.player.playing; })()');
  await page.click('#stop');
  if (!played) throw new Error('Space with the select focused did not play');
  // a press on the roll takes the focus from the select: the keys are the hand's again
  await page.evaluate(focus);
  await chooseOnly(page, note);
  if (await page.evaluate(focused)) throw new Error('the select keeps the focus after a press on the roll');
  await page.key('Digit3');
  const after = await page.evaluate(noteNow(note.id));
  if (!same(after.manual, [targets[2]])) throw new Error(`Digit3 after a press on the roll: ${JSON.stringify(after)}`);
});

step('Escape does one thing at a time: a balloon closes and the chosen note stays chosen; the next Escape lets the note go', async (page) => {
  const notes = await handStart(page);
  const note = notes.find((one) => one.tick > 0 && onOne(one));
  await chooseOnly(page, note);
  await page.hover('#doubling');
  const shown = (await page.evaluate(BALLOON)) !== null;
  if (!shown) throw new Error('the balloon of #doubling did not come');
  await page.key('Escape');
  if (!(await page.evaluate("document.getElementById('balloon').hidden"))) throw new Error('Escape left the balloon shown');
  await chosenIs(page, 'Escape with a balloon shown', [note.id], note.id);
  await page.key('Escape');
  await chosenIs(page, 'the Escape after the balloon', [], null);
});

step("with a target's own settings, still no element has a title attribute, and the page has complained of nothing", async (page) => {
  const titled = await page.evaluate('document.querySelectorAll("[title]").length');
  if (titled !== 0) throw new Error(`${titled} elements have a title attribute`);
  const others = page.complaints.filter((complaint) => !/status of 400/.test(complaint));
  if (others.length) throw new Error(`the page complained:\n  ${others.join('\n  ')}`);
});
}
