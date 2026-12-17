// Auto-arrange's settings (divisi extend to, track extend to, safe), and the rules engine: the lines
// it keeps, doubling, the divisi hint, Render after a change of engine.

import fs from 'node:fs';
import { WINDOW } from '../browser.mjs';
import { PIECES } from './machinery.mjs';
import { CORNER, LOOK, renderIs, typed, COUNT_REQUESTS, UNKEPT, sentence, said, themed, language, pressed, balloonOf, ownSelect, ENGINE_SHOWN, statusOf } from './helpers.mjs';
import { targetIds, same, chooseOnly, handStart } from './helpers_roll.mjs';
import { KEPT, openedAnew, WORK, alike, keptFile, keptOf } from './helpers_keep.mjs';

export default function (step, ctx) {
const { piece, root } = ctx;

// (The numbers of notes and tracks the steps name hold for both engines: the Mozart sketch's usual
// choice is the quartet's four tracks with a few notes on other; five tracks still leave some there.)

const AUTO_FIELDS = ['auto-divisi-to', 'auto-tracks-to', 'auto-safe'];
// The keys that type a value: its digits, '-' and 'e' (what a number field takes that is no number).
const keysOf = (value) => [...String(value)].map((letter) => ({ '-': 'Minus', e: 'KeyE' }[letter] ?? `Digit${letter}`));
// A value typed into a field as a person does: the field pressed, what it holds chosen, the keys, Enter.
async function typeInto(page, selector, value) {
  await page.click(selector);
  await page.evaluate(`document.querySelector(${JSON.stringify(selector)}).select()`);
  for (const code of keysOf(value)) await page.key(code);
  await page.key('Enter');
}
// auto-arrange's settings set by real input: each number typed into its field, safe pressed when it
// is not as wanted. What is not given is left as it is.
async function autoSet(page, { divisiTo, tracksTo, safe }) {
  if (divisiTo !== undefined) await typeInto(page, '#auto-divisi-to', divisiTo);
  if (tracksTo !== undefined) await typeInto(page, '#auto-tracks-to', tracksTo);
  if (safe !== undefined && (await page.evaluate("document.getElementById('auto-safe').checked")) !== safe) await page.click('#auto-safe');
}
const AUTO_SHOWN = `(() => ({ divisiTo: document.getElementById('auto-divisi-to').value, tracksTo: document.getElementById('auto-tracks-to').value,
  safe: document.getElementById('auto-safe').checked, off: ${JSON.stringify(AUTO_FIELDS)}.map((id) => document.getElementById(id).disabled),
  focused: document.activeElement === document.body ? '' : document.activeElement.id || document.activeElement.tagName }))()`;
// What the page has after auto-arrange: the target rows, the instruments, how many are strings, how
// many notes the engine sent to other in the last render and how many are on an other track, the
// targets' own divisi, the undo history's length and ↶, the message line; and the state's part a
// refusal must leave alone.
const ARRANGED = `(() => {
  const S = separator.S, overflow = S.rendered?.overflow ?? null;
  const other = S.project.targets.find((target) => target.instrument === 'other')?.id ?? null;
  return { rows: [...document.querySelectorAll('#tracks .row.target')].map((row) => row.dataset.key),
           instruments: S.project.targets.map((target) => target.instrument),
           strings: S.project.targets.filter((target) => target.instrument !== 'other').length,
           sent: overflow ? overflow.short + overflow.outOfRange + overflow.pinned : null,
           onOther: other ? Object.values(S.project.placement).filter((where) => where.includes(other)).length : 0,
           own: [...document.querySelectorAll('#tracks .row.target select[data-setting="divisi"]')].map((select) => select.value),
           history: S.history.past.length, undo: !document.getElementById('undo').disabled,
           message: document.getElementById('message').textContent, kind: document.getElementById('message').className,
           work: JSON.stringify({ targets: S.project.targets, placement: S.project.placement, manual: S.project.manual, rendered: S.rendered }) };
})()`;
// Records what auto-arrange is asked with (window.autoAsked: its three settings), from now on.
const WATCH_AUTO = `(() => {
  if (!window.autoAsked) {
    const asked = separator.api.auto;
    separator.api.auto = (body) => { window.autoAsked.push({ safe: body.safe, divisi_to: body.divisi_to, tracks_to: body.tracks_to }); return asked(body); };
  }
  window.autoAsked = [];
})()`;
// The sketch's usual choice, as the first of these steps found it: { strings, sent }.
let usualChoice = null;

step("auto-arrange's group holds its button and its three settings, in order; the engine and Render, and the hand's buttons, stand in groups of their own; the name group first, then the eight groups in their order; a line between two groups of a row, none before its first nor before the name group; at 1000 pixels a group goes to the next row whole; both themes", async (page, context) => {
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  await page.evaluate(language('ko'));
  const BAR = `(() => {
    const box = (element) => element.getBoundingClientRect();
    const bar = box(document.getElementById('controls'));
    const groups = [...document.querySelectorAll('#controls .group')];
    const tops = [...new Set(groups.map((group) => Math.round(box(group).top)))].sort((a, b) => a - b);
    const lines = groups.map((group) => {
      const at = box(group), row = tops.indexOf(Math.round(at.top));
      const first = !groups.some((other) => other !== group && Math.round(box(other).top) === Math.round(at.top) && box(other).left < at.left);
      const before = getComputedStyle(group, '::before');
      const x = at.left + parseFloat(before.left);
      const middles = [...group.children].filter((child) => child.offsetParent).map((child) => { const one = box(child); return one.top + one.height / 2; });
      return { id: group.id, row, first, line: before.display !== 'none' && x >= bar.left && x + parseFloat(before.width) <= bar.right,
               whole: Math.max(...middles) - Math.min(...middles) <= 2 };
    });
    const children = (id) => [...document.getElementById(id).children].map((child) => child.id || child.querySelector('input, select')?.id || child.tagName);
    const autoAcross = [...document.getElementById('g-auto').children].map((child) => Math.round(box(child).left));
    return { lines, rows: tops.length, auto: children('g-auto'), autoAcross, render: children('g-render'), hand: children('g-hand'),
             order: groups.map((group) => group.id), actions: Boolean(document.getElementById('g-actions')) };
  })()`;
  for (const [width, height] of [[1600, 950], [1000, 800]]) {
    await page.size(width, height);
    for (const theme of ['dark', 'light']) {
      await page.evaluate(themed(theme));
      const seen = await page.evaluate(BAR);
      const order = 'g-brand,g-file,g-sources,g-settings,g-auto,g-render,g-hand,g-play,g-save';
      if (seen.order.join() !== order || seen.actions) throw new Error(`the bar's groups are ${seen.order.join()}${seen.actions ? ' and #g-actions' : ''}`);
      if (seen.auto.join() !== 'auto,auto-divisi-to,auto-tracks-to,auto-safe' || !seen.autoAcross.every((left, at) => at === 0 || left > seen.autoAcross[at - 1])) {
        throw new Error(`#g-auto holds ${seen.auto.join()}, from the left at ${seen.autoAcross.join()}`);
      }
      if (seen.render.join() !== 'engine,render' || seen.hand.join() !== 'reset-fixed,reset-deleted,undo,redo') throw new Error(`#g-render holds ${seen.render}, #g-hand ${seen.hand}`);
      const wrong = seen.lines.filter((group) => group.line !== !(group.first || group.id === 'g-brand') || !group.whole);
      if (wrong.length) throw new Error(`at ${width} px, ${theme}: ${wrong.map((group) => `#${group.id} (row ${group.row}${group.first ? ', first' : ''}) ${group.whole ? '' : 'broken, '}line ${group.line ? 'seen' : 'not seen'}`).join('; ')}`);
      if (width === 1000 && seen.rows < 2) throw new Error('at 1000 px the bar stands on one row: no group went to the next');
      const look = await page.evaluate(LOOK);
      if (look.length) throw new Error(`at ${width} px, ${theme}: ${look.join('; ')}`);
      await page.move(width - 5, height - 5);
      await context.shot(`auto-bar-${width}-${theme}`, { selector: '#controls' });
    }
    console.log(`  (at ${width} px the bar has ${(await page.evaluate(BAR)).rows} rows)`);
  }
  await page.evaluate(themed('dark'));
  await page.size(WINDOW.width, WINDOW.height);
});

step("auto-arrange's settings: on with a file, off without one and while a request runs; a number typed is made whole within its limits and the field lets go, so that Space plays; kept for the next visit; their balloons", async (page, context) => {
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  await page.evaluate(language('ko'));
  let shown = await page.evaluate(AUTO_SHOWN);
  if (shown.off.some(Boolean)) throw new Error(`with a file open the settings are off: ${JSON.stringify(shown)}`);
  // off while a render runs, as the button is
  const running = await page.evaluate(`(async () => {
    separator.api.answerDelay = 300;
    const done = separator.render();
    await pause(0.05);
    const off = ${JSON.stringify(['auto', ...AUTO_FIELDS])}.map((id) => document.getElementById(id).disabled);
    await done;
    separator.api.answerDelay = 0;
    return { off, after: ${JSON.stringify(AUTO_FIELDS)}.map((id) => document.getElementById(id).disabled) };
  })()`);
  if (!running.off.every(Boolean) || running.after.some(Boolean)) throw new Error(`while a render runs [auto, the three] off: ${running.off}; after it: ${running.after}`);
  // each value typed: what the field then shows, and the focus gone from it
  for (const [field, value, want] of [['#auto-divisi-to', 9, '6'], ['#auto-divisi-to', -3, '0'], ['#auto-divisi-to', 'e', '0'], ['#auto-divisi-to', 2, '2'],
                                      ['#auto-tracks-to', -2, '0'], ['#auto-tracks-to', 'e', '0'], ['#auto-tracks-to', 40, '40']]) {
    await typeInto(page, field, value);
    shown = await page.evaluate(AUTO_SHOWN);
    const now = field === '#auto-divisi-to' ? shown.divisiTo : shown.tracksTo;
    if (now !== want || shown.focused === field.slice(1)) throw new Error(`${value} typed into ${field}: it shows "${now}", not "${want}"; the focus is on ${shown.focused || 'the page'}`);
  }
  await page.click('#auto-safe');
  shown = await page.evaluate(AUTO_SHOWN);
  if (!shown.safe || shown.focused === 'auto-safe') throw new Error(`safe pressed: ${JSON.stringify(shown)}`);
  await context.shot('auto-settings', { selector: '#g-auto', pad: 8 });
  // Space plays after a value was changed
  await typeInto(page, '#auto-tracks-to', 40);
  await page.key('Space');
  const playing = await page.evaluate('(async () => { for (let tries = 0; !separator.player.playing && tries < 150; tries++) await pause(0.1); return separator.player.playing; })()');
  await page.key('Space');
  if (!playing) throw new Error('Space did not play after a number of auto-arrange was typed');
  await page.click('#stop');
  // the balloons
  for (const [selector, key] of [['label[data-tip="tip.auto.divisiTo"]', 'tip.auto.divisiTo'], ['label[data-tip="tip.auto.tracksTo"]', 'tip.auto.tracksTo'],
                                 ['label[data-tip="tip.auto.safe"]', 'tip.auto.safe']]) {
    await page.move(0, 400);
    await page.hover(selector);
    const balloon = await balloonOf(page), want = await sentence(page, key);
    if (balloon !== want) throw new Error(`the balloon of ${key} says ${JSON.stringify(balloon)}, not ${JSON.stringify(want)}`);
  }
  await page.move(...CORNER);
  // kept by the browser, not with the work on the file: as they were after the page is loaded anew,
  // off until a file is open
  const kept = await page.evaluate("['safe', 'divisi-to', 'tracks-to'].map((name) => localStorage.getItem('strings-separator.' + name))");
  if (kept.join() !== 'on,2,40') throw new Error(`the browser keeps [safe, divisi-to, tracks-to] ${kept}`);
  await page.go(`${context.base}/`);
  shown = await page.evaluate(`(async () => { for (let tries = 0; document.getElementById('language').options.length === 0 && tries < 50; tries++) await pause(0.1); return ${AUTO_SHOWN}; })()`);
  if (shown.divisiTo !== '2' || shown.tracksTo !== '40' || !shown.safe || !shown.off.every(Boolean)) throw new Error(`after a reload with no file open: ${JSON.stringify(shown)}`);
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  shown = await page.evaluate(AUTO_SHOWN);
  if (shown.divisiTo !== '2' || shown.tracksTo !== '40' || !shown.safe || shown.off.some(Boolean)) throw new Error(`after a reload, the file open: ${JSON.stringify(shown)}`);
  const session = await page.evaluate('(async () => { await pause(1); return separator.S.session?.key ?? null; })()');
  const work = session && keptOf(session);
  if (work && /divisi-to|tracks-to|divisi_to|tracks_to|"safe"/.test(JSON.stringify(work))) throw new Error('the work kept for the file holds auto-arrange\'s settings');
  // back to the defaults
  await autoSet(page, { divisiTo: 0, tracksTo: 0, safe: false });
});

step("a number field keeps the focus while an arrow key is held in it and steps at each repeat (five key-downs, five steps), lets go when the key is let go or the window loses the focus; a held spin arrow's release lets go; a number typed is taken and the field lets go at Enter and at a press elsewhere; then Space plays; the three fields alike", async (page) => {
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  await page.evaluate(language('ko'));
  await autoSet(page, { divisiTo: 0, tracksTo: 0, safe: false });
  await typeInto(page, '#divisi', 1);
  const FOCUSED = "document.activeElement === document.body ? '' : document.activeElement.id || document.activeElement.tagName";
  // the upper arrow of a field: at its right end (the buttons stand a few pixels in from the edge), in the upper half (shown while the pointer is on the field)
  const arrow = async (selector) => {
    await page.evaluate(`document.querySelector(${JSON.stringify(selector)}).scrollIntoView({ block: 'nearest', inline: 'nearest' })`);
    const [x, y] = await page.evaluate(`(() => { const r = document.querySelector(${JSON.stringify(selector)}).getBoundingClientRect(); return [r.right - 14, r.top + r.height * 0.25]; })()`);
    const over = await page.evaluate(`document.elementFromPoint(${x}, ${y})?.id ?? ''`);
    if (over !== selector.slice(1)) throw new Error(`${selector}: at its upper arrow (${Math.round(x)}, ${Math.round(y)}) lies ${over || 'something else'}`);
    return [x, y];
  };
  const valueOf = (selector) => page.evaluate(`Number(document.querySelector(${JSON.stringify(selector)}).value)`);
  // pressed on the arrow and held for a second, then let go at `leaveTo` (where it is, when null)
  async function hold(selector, leaveTo = null) {
    const [x, y] = await arrow(selector);
    const from = await valueOf(selector);
    await page.move(x, y);
    // (pressed as soon as the field is under the pointer, which shows its arrows: long before its balloon comes)
    await page.evaluate(`until(() => document.querySelector(${JSON.stringify(selector)}).matches(':hover'), 5)`);
    await page.mouse('down', x, y);
    let during;
    try {
      await page.pause(1); // (held for a second: how long the arrow is held is what is tested)
      during = { value: await valueOf(selector), focused: await page.evaluate(FOCUSED) };
    } finally {
      if (leaveTo) await page.mouse('move', leaveTo[0], leaveTo[1]);
      await page.mouse('up', ...(leaveTo ?? [x, y]));
    }
    // (until the field has let the focus go, as it is to)
    await page.evaluate(`until(() => document.activeElement !== document.querySelector(${JSON.stringify(selector)}), 5)`);
    return { from, during, after: await valueOf(selector), focused: await page.evaluate(FOCUSED) };
  }
  async function spacePlays(what) {
    await page.key('Space');
    const playing = await page.evaluate('(async () => { for (let tries = 0; !separator.player.playing && tries < 150; tries++) await pause(0.1); return separator.player.playing; })()');
    await page.key('Space');
    await page.click('#stop');
    if (!playing) throw new Error(`Space did not play ${what}`);
  }
  for (const [selector, leaveTo] of [['#auto-divisi-to', null], ['#divisi', null], ['#auto-tracks-to', [700, 500]]]) {
    const seen = await hold(selector, leaveTo);
    console.log(`  (${selector} held for a second${leaveTo ? ', let go elsewhere' : ''}: ${seen.from} to ${seen.after}; the focus ${seen.during.focused || 'on the page'} while held, ${seen.focused || 'on the page'} after)`);
    if (seen.after - seen.from <= 2 || seen.during.value - seen.from <= 2) throw new Error(`${selector} held down for a second went from ${seen.from} to ${seen.during.value} (${seen.after} when let go): it does not keep stepping`);
    if (seen.during.focused !== selector.slice(1)) throw new Error(`${selector} held down has not the focus (${seen.during.focused || 'the page'})`);
    if (seen.focused !== '') throw new Error(`${selector} let go${leaveTo ? ' elsewhere' : ''} keeps the focus (${seen.focused})`);
    await spacePlays(`after ${selector} was held down`);
  }
  // An arrow key held down in a field: the field focused by a press in its text (it keeps the focus), the key down and
  // repeating (a key-down for each step, the repeats flagged as a held key's are), then let go. Each step is taken
  // while the key is held, the field keeps the focus until the key is let go, and then nothing has it.
  // (Both holds are followed because the browsers send different events: a held spin arrow sends input at each
  // step and change once at the release, a held arrow key sends change at each repeat.)
  async function holdKey(selector, code, downs) {
    await page.click(selector);
    const from = await valueOf(selector);
    if ((await page.evaluate(FOCUSED)) !== selector.slice(1)) throw new Error(`${selector} pressed in its text has not the focus`);
    let during;
    await page.key(code, { repeats: downs - 1, hold: true });
    try {
      during = { value: await valueOf(selector), focused: await page.evaluate(FOCUSED) };
    } finally {
      await page.keyUp(code);
    }
    return { from, during, after: await valueOf(selector), focused: await page.evaluate(FOCUSED) };
  }
  for (const [selector, code, downs, start, step] of [['#auto-divisi-to', 'ArrowUp', 5, 0, 1], ['#divisi', 'ArrowUp', 5, 1, 1], ['#auto-tracks-to', 'ArrowUp', 6, 10, 1], ['#auto-tracks-to', 'ArrowDown', 1, 16, -1]]) {
    await typeInto(page, selector, start);
    const seen = await holdKey(selector, code, downs);
    console.log(`  (${selector}, ${code} held for ${downs} key-downs: ${seen.from} to ${seen.during.value}, ${seen.after} after the key is let go; the focus ${seen.during.focused || 'on the page'} while held, ${seen.focused || 'on the page'} after)`);
    if (seen.during.value !== seen.from + step * downs || seen.after !== seen.during.value) throw new Error(`${selector} with ${code} down ${downs} times went from ${seen.from} to ${seen.during.value} (${seen.after} when let go), not by ${step * downs}`);
    if (seen.during.focused !== selector.slice(1)) throw new Error(`${selector} lost the focus while ${code} was held (${seen.during.focused || 'the page'})`);
    if (seen.focused !== '') throw new Error(`${selector} keeps the focus after ${code} is let go (${seen.focused})`);
    await spacePlays(`after ${code} was held in ${selector}`);
  }
  // The window losing the focus while an arrow key is held after it stepped: the field lets go, the value is what the key-downs
  // made it, the key let go afterwards changes nothing, Space plays. (The tools cannot take the focus from the headless window:
  // the page is given the window's blur, as the steps of the roll's gestures do.)
  for (const selector of ['#divisi', '#auto-tracks-to']) {
    await typeInto(page, selector, 4);
    await page.click(selector);
    const from = await valueOf(selector);
    await page.key('ArrowUp', { repeats: 2, hold: true });
    try {
      const held = { value: await valueOf(selector), focused: await page.evaluate(FOCUSED) };
      if (held.value !== from + 3 || held.focused !== selector.slice(1)) throw new Error(`${selector} with ArrowUp held three times: ${JSON.stringify(held)}, not ${from + 3} with the focus on it`);
      await page.evaluate("window.dispatchEvent(new FocusEvent('blur'))");
    } finally {
      const lost = { value: await valueOf(selector), focused: await page.evaluate(FOCUSED) };
      await page.keyUp('ArrowUp');
      const after = { value: await valueOf(selector), focused: await page.evaluate(FOCUSED) };
      console.log(`  (${selector}, ArrowUp held three times, then the window's blur: ${JSON.stringify(lost)}; the key let go: ${JSON.stringify(after)})`);
      if (lost.value !== from + 3 || lost.focused !== '') throw new Error(`${selector}: the window lost the focus while ArrowUp was held after it stepped: ${JSON.stringify(lost)}, not ${from + 3} and no focus`);
      if (after.value !== lost.value || after.focused !== '') throw new Error(`${selector}: the key let go after the window's blur changed ${JSON.stringify(lost)} into ${JSON.stringify(after)}`);
    }
    await spacePlays(`after the window lost the focus while ArrowUp was held in ${selector}`);
  }
  // typed: a number and Enter, and a number and a press elsewhere, let the field go at once
  for (const selector of ['#divisi', '#auto-divisi-to', '#auto-tracks-to']) {
    await typeInto(page, selector, 2);
    if ((await page.evaluate(FOCUSED)) !== '') throw new Error(`a number typed into ${selector} and Enter: the focus stays on it`);
    await page.click(selector);
    await page.evaluate(`document.querySelector(${JSON.stringify(selector)}).select()`);
    await page.key('Digit3');
    await page.click('#roll');
    if ((await page.evaluate(FOCUSED)) === selector.slice(1)) throw new Error(`a number typed into ${selector} and a press elsewhere: the focus stays on it`);
    // (the value was taken at that change: what the field shows, and what the page uses or the browser keeps)
    const taken = await page.evaluate(`({ shown: document.querySelector(${JSON.stringify(selector)}).value,
      used: ${selector === '#divisi' ? 'String(separator.S.project.divisi)' : `localStorage.getItem('strings-separator.${selector === '#auto-divisi-to' ? 'divisi-to' : 'tracks-to'}')`} })`);
    if (taken.shown !== '3' || taken.used !== '3') throw new Error(`a number typed into ${selector} and a press elsewhere: the field shows "${taken.shown}", the page has "${taken.used}", not 3`);
    await spacePlays(`after a number was typed into ${selector}`);
  }
  await autoSet(page, { divisiTo: 0, tracksTo: 0, safe: false });
  await typeInto(page, '#divisi', 1);
});

step('safe refuses auto-arrange on the Mozart sketch, whose usual choice sends notes to other: the message line says why, and the target rows, the placement and the undo history stay as they were', async (page, context) => {
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  await page.evaluate(language('ko'));
  await page.evaluate(WATCH_AUTO);
  await autoSet(page, { divisiTo: 0, tracksTo: 0, safe: false });
  await pressed(page, '#auto');
  const usual = await page.evaluate(ARRANGED);
  if (usual.strings !== 4 || !(usual.sent > 0) || usual.onOther !== usual.sent || usual.kind !== 'good' || !usual.message.includes('other')) {
    throw new Error(`the usual choice: ${usual.strings} string tracks, ${usual.sent} notes sent to other (${usual.onOther} on it), the message "${usual.message}"`);
  }
  usualChoice = { strings: usual.strings, sent: usual.sent };
  console.log(`  (the usual choice: ${usual.instruments.join(', ')}; ${usual.sent} notes on other)`);
  await pressed(page, '#start-over');
  const before = await page.evaluate(ARRANGED);
  await page.evaluate(COUNT_REQUESTS);
  await autoSet(page, { safe: true });
  await pressed(page, '#auto');
  const after = await page.evaluate(ARRANGED);
  const asked = await page.evaluate('window.autoAsked');
  if (JSON.stringify(asked) !== JSON.stringify([{ safe: false, divisi_to: 0, tracks_to: 0 }, { safe: true, divisi_to: 0, tracks_to: 0 }])) throw new Error(`auto-arrange was asked with ${JSON.stringify(asked)}`);
  if (after.kind !== 'bad' || !['safe', 'other', 'divisi extend to', 'track extend to'].every((word) => after.message.includes(word))) throw new Error(`the refusal says "${after.message}" (${after.kind})`);
  // ↶ is on before the press already (start over is a step back): the history and ↶ are as they were, no step added
  for (const what of ['rows', 'work', 'history', 'undo']) {
    if (JSON.stringify(after[what]) !== JSON.stringify(before[what])) throw new Error(`the refusal changed ${what}: ${JSON.stringify(before[what]).slice(0, 200)} -> ${JSON.stringify(after[what]).slice(0, 200)}`);
  }
  // (besides the questions of how far it is, while it runs)
  const work = `${UNKEPT}.filter((one) => !one.startsWith('/api/progress?')).join()`;
  if ((await page.evaluate(work)) !== '/api/auto') throw new Error(`the refusal asked ${await page.evaluate(work)}`);
  console.log(`  (the refusal: "${after.message}")`);
  for (const theme of ['dark', 'light']) {
    await page.evaluate(themed(theme));
    await page.move(...CORNER);
    await context.shot(`auto-refused-${theme}`);
  }
  await page.evaluate(themed('dark'));
});

step('safe refuses on top of a piece auto-arranged, handled by hand and rendered: the rows, the placement, the kept work, the undo history and ↶ are what they were before the press', async (page, context) => {
  await page.evaluate(language('ko'));
  await autoSet(page, { divisiTo: 0, tracksTo: 0, safe: false });
  const notes = await handStart(page);
  // a note on T1 alone fixed to T2 by its key (a step of the history), then Render
  const targets = await targetIds(page), ppq = await page.evaluate('separator.S.doc.ppq');
  const note = notes.find((one) => same(one.targets, [targets[0]]) && one.tick >= ppq * 2);
  if (!note || targets.length < 2) throw new Error(`the sketch after auto-arrange has the targets ${targets} and no note on T1 alone`);
  await chooseOnly(page, note);
  await page.key('Digit2');
  await page.key('Escape');
  await page.click('#render');
  await page.evaluate(`(async () => { for (let tries = 0; separator.S.busy && tries < 600; tries++) await pause(0.1); await ${KEPT}; })()`);
  const key = await page.evaluate('separator.S.session?.key ?? null');
  const keptNow = () => { const kept = key && keptOf(key); return kept ? JSON.stringify({ state: kept.state, page: kept.page }) : null; };
  const HISTORY = 'JSON.stringify(separator.S.history)';
  const before = { ...(await page.evaluate(ARRANGED)), kept: keptNow(), history: await page.evaluate(HISTORY), render: await renderIs(page) };
  const fixed = await page.evaluate(`separator.S.project.manual[${JSON.stringify(note.id)}] ?? null`);
  if (!same(fixed, [targets[1]]) || before.history === JSON.stringify({ past: [], future: [] }) || !before.undo || !before.kept || before.rows.length < 2 || before.render !== 'off') {
    throw new Error(`before the press: the note fixed to ${JSON.stringify(fixed)}, ${before.rows.length} rows, ↶ ${before.undo ? 'on' : 'off'}, Render ${before.render}, kept work ${before.kept ? 'there' : 'missing'}`);
  }
  // safe on, the numbers 0: the quartet leaves notes on other
  await autoSet(page, { safe: true });
  await pressed(page, '#auto');
  await page.evaluate(KEPT);
  const after = { ...(await page.evaluate(ARRANGED)), kept: keptNow(), history: await page.evaluate(HISTORY), render: await renderIs(page) };
  if (after.kind !== 'bad' || !after.message.startsWith('safe: ')) throw new Error(`the refusal says "${after.message}" (${after.kind})`);
  for (const what of ['rows', 'work', 'own', 'history', 'undo', 'render', 'kept']) {
    if (after[what] !== before[what] && JSON.stringify(after[what]) !== JSON.stringify(before[what])) {
      throw new Error(`the refusal changed ${what}: ${JSON.stringify(before[what]).slice(0, 160)} -> ${JSON.stringify(after[what]).slice(0, 160)}`);
    }
  }
  await page.move(...CORNER);
  await context.shot('auto-refused-rendered');
  await autoSet(page, { safe: false });
});

step('track extend to 5 makes five target tracks, fewer notes on other than the usual choice', async (page) => {
  if (!usualChoice) throw new Error('the step before found no usual choice');
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  await autoSet(page, { divisiTo: 0, tracksTo: 5, safe: false });
  await pressed(page, '#auto');
  const seen = await page.evaluate(ARRANGED);
  if (seen.strings !== 5 || !(seen.sent < usualChoice.sent) || seen.kind !== 'good') throw new Error(`track extend to 5: ${seen.instruments.join(', ')}, ${seen.sent} notes on other (at first ${usualChoice.sent}): "${seen.message}"`);
  console.log(`  (track extend to 5: ${seen.instruments.join(', ')}; ${seen.sent} notes on other)`);
});

step('divisi extend to 2 and track extend to 5 with safe: auto-arrange is done, no note on other (said and placed), and a row shows its own divisi 2', async (page, context) => {
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  await page.evaluate(language('ko'));
  await autoSet(page, { divisiTo: 2, tracksTo: 5, safe: true });
  await pressed(page, '#auto');
  const seen = await page.evaluate(ARRANGED);
  if (seen.kind !== 'good' || seen.sent !== 0 || seen.onOther !== 0 || seen.instruments.includes('other') || seen.message.includes('other')) {
    throw new Error(`divisi extend to 2, track extend to 5, safe: ${seen.instruments.join(', ')}, ${seen.sent} sent to other, ${seen.onOther} on it: "${seen.message}" (${seen.kind})`);
  }
  if (!seen.own.includes('2')) throw new Error(`no row shows its own divisi 2: ${seen.own.join(', ')}`);
  console.log(`  (done: ${seen.instruments.join(', ')}; own divisi ${seen.own.map((value) => value || '-').join(', ')})`);
  for (const theme of ['dark', 'light']) {
    await page.evaluate(themed(theme));
    await page.move(...CORNER);
    await context.shot(`auto-done-${theme}`);
  }
  await page.evaluate(themed('dark'));
});

step('divisi extend to 2 alone: as many target tracks as the usual choice, fewer notes on other', async (page) => {
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  await autoSet(page, { divisiTo: 2, tracksTo: 0, safe: false });
  await pressed(page, '#auto');
  const seen = await page.evaluate(ARRANGED);
  if (seen.strings !== usualChoice.strings || !(seen.sent < usualChoice.sent) || seen.kind !== 'good') {
    throw new Error(`divisi extend to 2: ${seen.instruments.join(', ')}, ${seen.sent} notes on other (at first ${usualChoice.strings} tracks, ${usualChoice.sent} notes)`);
  }
});

step('on a sketch whose notes five tracks do not all seat, track extend to 8 makes more than five target tracks', async (page) => {
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  await autoSet(page, { divisiTo: 0, tracksTo: 5, safe: false });
  await pressed(page, '#auto');
  const five = await page.evaluate(ARRANGED);
  if (five.strings !== 5 || !(five.sent > 0)) throw new Error(`with five tracks ${five.sent} notes are on other: not a sketch for this step`);
  await pressed(page, '#start-over');
  await autoSet(page, { tracksTo: 8 });
  await pressed(page, '#auto');
  const eight = await page.evaluate(ARRANGED);
  if (!(eight.strings > 5) || eight.strings > 8 || eight.kind !== 'good') throw new Error(`track extend to 8: ${eight.instruments.join(', ')}`);
  console.log(`  (track extend to 8: ${eight.instruments.join(', ')}; ${eight.sent} notes on other)`);
});

step('with the lowest notes of the cello and the contrabass raised above notes of the sketch, safe refuses with both numbers large, saying the notes are out of range; ↶ stays off', async (page, context) => {
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  await page.evaluate(language('en'));
  // E2 typed as the lowest of the cello and of the contrabass in the ranges panel: the sketch's two notes below it lie below every instrument
  await page.click('#ranges');
  for (const instrument of ['vc', 'cb']) await typeInto(page, `#ranges-panel input[data-instrument="${instrument}"][data-end="low"]`, 'e2');
  await page.key('Escape');
  const lows = await page.evaluate('[separator.S.project.ranges.vc[0], separator.S.project.ranges.cb[0]]');
  if (lows.join() !== '40,40') throw new Error(`the lowest of the cello and the contrabass are ${lows}, not E2 (40)`);
  const before = await page.evaluate(ARRANGED);
  await autoSet(page, { divisiTo: 6, tracksTo: 40, safe: true });
  await pressed(page, '#auto');
  const after = await page.evaluate(ARRANGED);
  // (out of the range of every track chosen, and none may take them: nothing is offered)
  if (after.kind !== 'bad' || !after.message.includes('2 out of range for every track chosen') || !after.message.includes('No instrument can take 2 of them')
      || after.message.includes('extend to')) throw new Error(`the refusal says "${after.message}" (${after.kind})`);
  if (after.undo || after.history !== 0 || after.rows.length !== 0 || after.work !== before.work) throw new Error(`after the refusal: ${after.rows.length} target rows, ${after.history} steps back, ↶ ${after.undo ? 'on' : 'off'}`);
  console.log(`  (the refusal: "${after.message}")`);
  await page.move(...CORNER);
  await context.shot('auto-refused-range');
  // the ranges and the settings back to their defaults
  await page.click('#ranges');
  await page.click('#ranges-panel button.default');
  await page.key('Escape');
  await autoSet(page, { divisiTo: 0, tracksTo: 0, safe: false });
  await page.evaluate(language('ko'));
});

step("with auto-arrange's settings, still no element has a title attribute, and the page has complained of nothing", async (page) => {
  const titled = await page.evaluate('document.querySelectorAll("[title]").length');
  if (titled !== 0) throw new Error(`${titled} elements have a title attribute`);
  const others = page.complaints.filter((complaint) => !/status of 400/.test(complaint));
  if (others.length) throw new Error(`the page complained:\n  ${others.join('\n  ')}`);
});

// ---- the rules engine: the lines it keeps, doubling, the divisi hint, Render after a change of engine ----

// The notes the sketch's answer (its truth file beside it in samples/sketches, read here, never opened by
// the page) gives to an instrument, whose start lies in bars `first` to `last` as the ruler counts them
// (geometry.barLines, bar 1 at tick 0): { id, pitch, where } with the placement the page has, by start.
async function answerOf(page, instrument, first, last) {
  const answer = JSON.parse(fs.readFileSync(`${root}/${PIECES.sketch.replace(/\.mid$/, '.truth.json')}`, 'utf8'));
  const part = Object.keys(answer.parts).find((key) => answer.parts[key] === instrument);
  const ids = Object.entries(answer.tracks).flatMap(([track, notes]) => notes.flatMap((said, index) => (said.split('+').includes(part) ? [`${track}:${index}`] : [])));
  return page.evaluate(`(async () => {
    const { barLines } = await import('/geometry.js');
    const S = separator.S, bars = barLines(S.doc.timeSigs, S.doc.ppq, S.doc.length);
    const from = bars[${first - 1}].tick, to = bars[${last}].tick;
    const note = (id) => { const at = id.lastIndexOf(':'); return S.doc.tracks.find((track) => track.id === id.slice(0, at)).notes[Number(id.slice(at + 1))]; };
    return ${JSON.stringify(ids)}.filter((id) => note(id)[0] >= from && note(id)[0] < to).sort((a, b) => note(a)[0] - note(b)[0])
      .map((id) => ({ id, pitch: note(id)[2], where: S.project.placement[id] ?? null }));
  })()`);
}
// The roll showing bars `first` to `last` across, the pitches sounding there filling it.
const rollOnBars = (first, last) => `(async () => {
  const { barLines, fitPitch } = await import('/geometry.js'), { scrollToTick } = await import('/app.js');
  const S = separator.S, roll = document.getElementById('roll'), bars = barLines(S.doc.timeSigs, S.doc.ppq, S.doc.length);
  const from = bars[${first - 1}].tick, to = bars[${last}].tick;
  const there = separator.roll.shown().results.filter((note) => note.tick < to && note.tick + note.dur > from);
  S.view.pxPerTick = roll.clientWidth / (to - from);
  S.roll = fitPitch(Math.min(...there.map((note) => note.pitch)), Math.max(...there.map((note) => note.pitch)), roll.clientHeight);
  scrollToTick(from);
  await pause(0.2);
})()`;

step("auto-arrange keeps the lines of the sketch whole in its third and fourth bars: the middle line on one track, the bass on another", async (page, context) => {
  await page.evaluate(themed('dark'));
  await page.evaluate(`(async () => { await separator.openPath(${JSON.stringify(piece('sketch'))}); await separator.auto(); })()`);
  // (the answer: 13 notes of the second violin there, the middle line, and 6 of the cello, the bass; none of the viola)
  const middle = await answerOf(page, 'vn2', 3, 4), bass = await answerOf(page, 'vc', 3, 4), viola = await answerOf(page, 'va', 3, 4);
  if (middle.length !== 13 || bass.length !== 6 || viola.length !== 0) throw new Error(`the answer has ${middle.length} notes of the second violin, ${bass.length} of the cello and ${viola.length} of the viola in bars 3 and 4`);
  const other = await page.evaluate("separator.S.project.targets.find((target) => target.instrument === 'other')?.id ?? null");
  const tracksOf = (notes) => [...new Set(notes.map((note) => JSON.stringify(note.where)))];
  const lines = {};
  for (const [line, notes] of [['the middle line', middle], ['the bass', bass]]) {
    const on = tracksOf(notes), where = JSON.parse(on[0]);
    if (on.length !== 1 || where?.length !== 1 || where[0] === other) throw new Error(`${line} of bars 3 and 4 (${notes.map((note) => note.pitch).join(' ')}) lies on ${on.join(' and ')}`);
    lines[line] = where[0];
  }
  if (lines['the middle line'] === lines['the bass']) throw new Error(`the middle line and the bass of bars 3 and 4 share ${lines['the bass']}`);
  const instruments = await page.evaluate(`Object.fromEntries(separator.S.project.targets.map((target) => [target.id, target.instrument]))`);
  console.log(`  (bars 3 and 4: the middle line on ${instruments[lines['the middle line']]}, the bass on ${instruments[lines['the bass']]})`);
  await page.evaluate(rollOnBars(1, 6));
  await page.move(...CORNER);
  await context.shot('rules-lines');
  await page.click('#zoom-fit');
});

// The notes on more than one track: how many, how many were doubled onto each track (a doubled note is on its
// own track first), how many the roll marks as doubled, and the message line.
const DOUBLED = `(() => {
  const S = separator.S, onto = {};
  let two = 0;
  for (const where of Object.values(S.project.placement)) {
    if (where.length < 2) continue;
    two += 1;
    for (const id of where.slice(1)) onto[id] = (onto[id] ?? 0) + 1;
  }
  return { two, onto, marked: separator.roll.shown().results.filter((note) => note.doubled).length, message: document.getElementById('message').textContent };
})()`;

step("doubling on, five targets: phrases go onto the tracks that rest as well, and the roll marks them; with the contrabass's doubling sub off nothing is doubled onto it, and onto the others still", async (page, context) => {
  await page.evaluate(themed('dark'));
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  for (let added = 0; added < 5; added++) await page.click('#add-target');
  const ids = await targetIds(page);
  for (const [place, instrument] of [[1, 'vn2'], [2, 'va'], [3, 'vc'], [4, 'cb']]) await page.evaluate(typed(`[data-key="t:${ids[place]}"] select.instrument`, instrument));
  const instruments = await page.evaluate('separator.S.project.targets.map((target) => target.instrument).join()');
  if (instruments !== 'vn1,vn2,va,vc,cb') throw new Error(`the targets are ${instruments}`);
  const contrabass = ids[4];
  await pressed(page, '#render');
  const plain = await page.evaluate(DOUBLED);
  if (plain.two !== 0) throw new Error(`with doubling off ${plain.two} notes are on more than one track`);
  await page.click('#doubling');
  await pressed(page, '#render');
  // (measured: 196 notes on more than one track; 155 doubled onto the contrabass, 41 onto the cello, 7 onto the second violin)
  const on = await page.evaluate(DOUBLED);
  const done = (await sentence(page, 'render.done')).split('{')[0];
  console.log(`  (doubling on: ${on.two} notes on more than one track; doubled onto ${JSON.stringify(on.onto)})`);
  if (on.two < 50 || !(on.onto[contrabass] > 0) || Object.keys(on.onto).length < 2 || on.marked !== on.two) throw new Error(`doubling on: ${JSON.stringify(on)}`);
  if (!on.message.startsWith(done)) throw new Error(`doubling on, the render says "${on.message}"`);
  // the mark of a doubled note on the contrabass, seen close: the colours of both its tracks on it
  const looked = await page.evaluate(`(async () => {
    const { fitPitch, noteBox, trackColor } = await import('/geometry.js'), { scrollToTick } = await import('/app.js');
    const S = separator.S, roll = document.getElementById('roll'), ctx = roll.getContext('2d'), ratio = devicePixelRatio || 1;
    const note = separator.roll.shown().results.find((one) => one.doubled && one.targets.includes(${JSON.stringify(contrabass)}));
    const there = separator.roll.shown().results.filter((one) => one.tick < note.tick + S.doc.ppq * 8 && one.tick + one.dur > note.tick - S.doc.ppq * 2);
    S.view.pxPerTick = roll.clientWidth / (S.doc.ppq * 10);
    S.roll = fitPitch(Math.min(...there.map((one) => one.pitch)), Math.max(...there.map((one) => one.pitch)), roll.clientHeight);
    scrollToTick(note.tick - S.doc.ppq * 2);
    await pause(0.2);
    separator.roll.draw();
    const rgb = (hex) => [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16));
    const box = noteBox(note, S.view, S.roll), x = Math.floor(box.x * ratio), y = Math.floor(box.y * ratio);
    const data = ctx.getImageData(x, y, Math.max(1, Math.ceil((box.x + box.w) * ratio) - x), Math.max(1, Math.ceil((box.y + box.h) * ratio) - y)).data;
    const count = (colour) => { let found = 0; for (let at = 0; at < data.length; at += 4) if (data[at + 3] === 255 && colour.every((value, k) => Math.abs(data[at + k] - value) <= 6)) found++; return found; };
    return { id: note.id, targets: note.targets, colours: note.targets.map((id) => count(rgb(trackColor(S.project.targets.findIndex((one) => one.id === id) + 1, false)))) };
  })()`);
  if (looked.colours.some((found) => found === 0)) throw new Error(`the doubled note ${looked.id} on ${looked.targets} does not show both its tracks' colours: ${looked.colours}`);
  await page.move(...CORNER);
  await context.shot('doubling-on');
  // the contrabass's doubling sub off: nothing doubled onto it, still onto the others
  await page.evaluate(typed(ownSelect(contrabass, 'doublingSub'), 'false'));
  await pressed(page, '#render');
  const off = await page.evaluate(DOUBLED);
  console.log(`  (the contrabass's doubling sub off: ${off.two} notes on more than one track; doubled onto ${JSON.stringify(off.onto)})`);
  if (off.onto[contrabass] || Object.keys(off.onto).length === 0 || off.marked !== off.two) throw new Error(`the contrabass's doubling sub off: ${JSON.stringify(off)}`);
  await page.move(...CORNER);
  await context.shot('doubling-contrabass-sub-off');
  await page.click('#zoom-fit');
  await page.click('#doubling');
});

step('after auto-arrange the render says which divisi would seat the notes that lack a seat; at that divisi none lacks one and it is not said; where no divisi would do, none is named', async (page, context) => {
  await page.evaluate(language('ko'));
  await page.evaluate(`(async () => { await separator.openPath(${JSON.stringify(piece('sketch'))}); await separator.auto(); })()`);
  const NOW = `({ message: document.getElementById('message').textContent, overflow: separator.S.rendered.overflow })`;
  const hint = await said(page, 'render.hint', { divisi: 2 }), named = (await sentence(page, 'render.hint')).split('{')[0];
  const arranged = await page.evaluate(NOW);
  if (!(arranged.overflow.short > 0) || arranged.overflow.divisiHint !== 2 || !arranged.message.includes(hint)) throw new Error(`after auto-arrange: ${JSON.stringify(arranged)}`);
  console.log(`  (after auto-arrange: "${arranged.message}")`);
  await page.move(...CORNER);
  await context.shot('hint-said');
  // the piece's divisi at 2: every note seated, and the hint not said
  await page.evaluate(typed('#divisi', 2));
  await pressed(page, '#render');
  const two = await page.evaluate(NOW);
  if (two.overflow.short !== 0 || two.message.includes(named)) throw new Error(`with divisi 2: ${JSON.stringify(two)}`);
  // the first violin and the cello alone at divisi 1: hundreds of notes short, and no divisi up to 3 seats them all
  await page.evaluate(`(async () => {
    const S = separator.S;
    S.project = { ...S.project, divisi: 1, targets: S.project.targets.filter((target) => ['vn1', 'vc'].includes(target.instrument)), placement: {}, manual: {} };
    separator.refresh();
    await separator.render();
  })()`);
  const alone = await page.evaluate(NOW);
  console.log(`  (the first violin and the cello alone: "${alone.message}")`);
  if (!(alone.overflow.short > 100) || alone.overflow.divisiHint !== null || alone.message.includes(named)) throw new Error(`the first violin and the cello alone: ${JSON.stringify(alone)}`);
});

step("work kept with a render by another engine than the one chosen for the file opens with its placement shown and Render on; after Render that render is kept and Render is off; work kept by version 1 (no engine) opens with the server's engine; opening writes neither", async (page, context) => {
  await page.evaluate(`(async () => { await separator.openPath(${JSON.stringify(piece('sketch'))}); await separator.auto(); })()`);
  await page.evaluate(KEPT);
  const key = await page.evaluate('separator.S.session.key'), kept = keptOf(key);
  const engine = (await statusOf(context.base)).engine;
  if (engine !== 'rules' || kept?.version !== 3 || kept.page.engine !== engine || kept.page.rendered?.engine !== engine) {
    throw new Error(`the server's engine is ${engine}; kept: version ${kept?.version}, engine ${kept?.page.engine}, the render's ${kept?.page.rendered?.engine}`);
  }
  // as an earlier version of the program kept it: rendered by dealing (the rules chosen); and by version 1 of
  // what is kept, which named no engine at all
  for (const earlier of ['deal', null]) {
    const changed = JSON.parse(JSON.stringify(kept));
    if (earlier) changed.page.rendered.engine = earlier;
    else {
      changed.version = 1;
      delete changed.page.rendered.engine;
      delete changed.page.engine;
    }
    fs.writeFileSync(keptFile(key), JSON.stringify(changed));
    const bytes = fs.readFileSync(keptFile(key));
    await openedAnew(page, context, piece('sketch'));
    const opened = { work: await page.evaluate(WORK), shown: await page.evaluate('separator.roll.shown().results.length'), render: await renderIs(page),
                     chosen: (await page.evaluate(ENGINE_SHOWN)).value };
    if (!alike(opened.work.placement, kept.state.placement) || opened.shown === 0 || opened.render !== 'on' || opened.chosen !== engine) {
      throw new Error(`opened with a render by ${earlier}: ${Object.keys(opened.work.placement).length} notes placed (kept ${Object.keys(kept.state.placement).length}), ${opened.shown} shown in the roll, #render ${opened.render}, #engine at ${opened.chosen}`);
    }
    // nothing is rendered by itself, and what is kept is not written by the opening
    await page.evaluate(KEPT);
    if (!fs.readFileSync(keptFile(key)).equals(bytes)) throw new Error(`opening wrote what is kept (${earlier ? `with a render by ${earlier}` : 'by version 1'}): ${fs.readFileSync(keptFile(key), 'utf8').slice(0, 200)}`);
    if (earlier === 'deal') {
      await page.move(...CORNER);
      await context.shot('engine-changed');
    }
    await pressed(page, '#render');
    await page.evaluate(KEPT);
    const now = keptOf(key), after = { version: now.version, engine: now.page.engine, rendered: now.page.rendered.engine, render: await renderIs(page) };
    if (after.version !== 3 || after.engine !== engine || after.rendered !== engine || after.render !== 'off') throw new Error(`after Render, from a render by ${earlier}: ${JSON.stringify(after)}`);
  }
});
}
