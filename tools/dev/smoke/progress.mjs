// How far a render or auto-arrange is, and Cancel: the bar beside the message line (its sentence, the time
// that remains, the button), a long render watched and cancelled, another sentence said while it runs, a
// Cancel the server did not take at first, a short render laid once, an answer of the progress that comes
// after the request's own, a page read again while a render runs, auto-arrange's choice and the steps of
// its extending, the row in both themes and in three languages, the connections its questions go over.
//
// The long sample renders in about 10 seconds in the machine's balanced power mode and in about 28 in its
// quiet one: the bounds on what the page does when (the bar, the sentence after Cancel, the server's jobs
// emptied) are its own and do not depend on that; a bound on a whole piece of work allows for the quiet mode.

import { waitUntil } from '../browser.mjs';
import { COUNT_REQUESTS, LOOK, holding, language, themed, typed } from './helpers.mjs';

export default function (step, ctx) {
const { piece } = ctx;

// The message row as it stands: whether the bar is there, how full (0 to 1; null while it is not there), the
// time it says, the message line and its kind, which of the actions are on, what the page is busy with and the
// job it watches, the row's height and where the stage begins, what has the focus.
const ROW = `(() => {
  const at = (id) => document.getElementById(id).getBoundingClientRect();
  const bar = document.getElementById('progress'), fill = document.querySelector('#progress-bar .fill');
  const shown = !bar.hidden && bar.offsetParent !== null;
  return { shown, fill: shown ? Math.round((fill.getBoundingClientRect().width / at('progress-bar').width) * 1000) / 1000 : null,
           moving: shown ? getComputedStyle(fill).animationName !== 'none' : false,
           time: document.getElementById('progress-time').textContent,
           message: document.getElementById('message').textContent, kind: document.getElementById('message').className,
           on: ['cancel', 'render', 'auto', 'open', 'save'].filter((id) => !document.getElementById(id).disabled),
           busy: separator.S.busy, job: separator.job(), row: at('message-row').height, stage: at('stage').top,
           focused: document.activeElement === document.body ? '' : document.activeElement.id || document.activeElement.tagName };
})()`;
// What a request may not change: the state of the page (and its undo history, each engine's last result).
const STATE = `JSON.stringify({ project: separator.S.project, rendered: separator.S.rendered, history: separator.S.history, engine: separator.S.engine,
                                results: separator.S.results, mix: separator.S.mix, aside: separator.S.aside })`;

// Waits in the page until `condition` (an expression) holds, at most `seconds`: the page's clock then
// (performance.now()), or null when the time is up (the page's own `until` gives the last value instead).
const clockWhen = (condition, seconds) => `(async () => {
  const begun = performance.now();
  while (!(${condition})) {
    if (performance.now() - begun > ${seconds * 1000}) return null;
    await pause(0.05);
  }
  return performance.now();
})()`;
// A sentence of the page in the language set, as a pattern that takes any numbers in its fields (grouped as the
// page groups them: 7,848), and such a number as a number.
async function pattern(page, key) {
  const text = await page.evaluate(`(async () => { const { TEXT, getLanguage } = await import('/i18n.js'); return TEXT[getLanguage()][${JSON.stringify(key)}]; })()`);
  return new RegExp(`^${text.replace(/[.*+?^$()|[\]\\]/g, '\\$&').replace(/\{\w+\}/g, '(\\d{1,3}(?:,\\d{3})*)')}$`);
}
const numberOf = (said) => Number(String(said).replaceAll(',', ''));
// The condition that the message line says a sentence of that pattern.
const saying = (sentence) => `new RegExp(${JSON.stringify(sentence.source)}).test(document.getElementById('message').textContent)`;
const sentenceOf = (page, key) => page.evaluate(`(async () => (await import('/i18n.js')).t(${JSON.stringify(key)}))()`);
// What the server says of a job (GET /api/progress?job=), asked from outside the page.
const onServer = async (base, job) => (await fetch(`${base}/api/progress?job=${encodeURIComponent(job)}`)).json();
// Records in the page when the next press of a button comes (window.pressedAt, the page's clock).
const PRESS_TIMED = (id) => `(() => {
  window.pressedAt = null;
  document.getElementById(${JSON.stringify(id)}).addEventListener('pointerdown', () => { window.pressedAt = performance.now(); }, { once: true });
})()`;
// Records in the page what #message says from now on, each time it changes (window.messages).
const MESSAGES = `(() => {
  window.messages = [];
  window.messagesWatched?.disconnect();
  window.messagesWatched = new MutationObserver(() => window.messages.push(document.getElementById('message').textContent));
  window.messagesWatched.observe(document.getElementById('message'), { childList: true, characterData: true, subtree: true });
})()`;

// The long sample as it opens (its wind parts in use beside the sketch), the five strings at divisi 2 (its
// search about 10 seconds in the balanced power mode, 28 in the quiet one; at divisi 3 about 14 and 36).
async function longSample(page, divisi = 2) {
  const targets = await page.evaluate(`(async () => {
    await separator.openPath(${JSON.stringify(piece('coriolanSketch'))});
    const { addTarget, withDivisi } = await import('/state.js');
    let project = separator.S.project;
    for (const instrument of ['vn1', 'vn2', 'va', 'vc', 'cb']) project = addTarget(project, instrument);
    separator.S.project = withDivisi(project, ${divisi});
    separator.refresh();
    return separator.S.project.targets.map((target) => target.instrument).join();
  })()`);
  if (targets !== 'vn1,vn2,va,vc,cb') throw new Error(`the long sample's targets are ${targets}`);
}
// Render pressed on the long sample, and waited for until the message line counts the search's chords (the bar
// within 2 seconds of the press, the chords within 10). The sentence's pattern.
async function searching(page) {
  const search = await pattern(page, 'progress.search');
  await page.click('#render');
  if ((await page.evaluate(clockWhen(`!document.getElementById('progress').hidden`, 2))) === null) throw new Error(`2 seconds after Render no bar: ${JSON.stringify(await page.evaluate(ROW))}`);
  if ((await page.evaluate(clockWhen(saying(search), 10))) === null) throw new Error(`10 seconds after Render no chord is counted: ${JSON.stringify(await page.evaluate(ROW))}`);
  return search;
}
// Cancel pressed, and waited for until the page is no longer busy (within 2 seconds of the press): how long it took.
async function cancelled(page) {
  await page.evaluate(PRESS_TIMED('cancel'));
  await page.click('#cancel');
  const ended = await page.evaluate(clockWhen('separator.S.busy === null', 2));
  if (ended === null) throw new Error(`2 seconds after Cancel the page is still busy: ${JSON.stringify(await page.evaluate(ROW))}`);
  return ended - (await page.evaluate('window.pressedAt'));
}

step('a long render shows the bar at once, its chords counted up and then the time that remains, only Cancel on; Cancel leaves the page as it was, at once', async (page, context) => {
  await longSample(page);
  const search = await pattern(page, 'progress.search'), time = await pattern(page, 'progress.remaining');
  const running = await sentenceOf(page, 'render.running');
  const before = await page.evaluate(STATE);
  if ((await page.evaluate(ROW)).shown) throw new Error('the bar is there before anything runs');
  await page.evaluate(PRESS_TIMED('render'));
  await page.click('#render');
  const shown = await page.evaluate(clockWhen(`!document.getElementById('progress').hidden`, 2));
  const first = await page.evaluate(ROW);
  if (shown === null || shown - (await page.evaluate('window.pressedAt')) > 2000) throw new Error(`no bar within 2 seconds of Render: ${JSON.stringify(first)}`);
  // before any answer of the progress: the sentence the render began with, the bar's track empty and still
  if (first.message === running && (first.fill !== 0 || first.moving)) throw new Error(`before anything is counted the bar is ${JSON.stringify(first)}`);
  if (first.on.join() !== 'cancel') throw new Error(`while the render runs these are on: ${first.on.join(', ')} (Cancel alone should be)`);
  const counted = await page.evaluate(clockWhen(saying(search), 2));
  if (counted === null || counted - (await page.evaluate('window.pressedAt')) > 2000) throw new Error(`no chord counted within 2 seconds of Render: ${JSON.stringify(await page.evaluate(ROW))}`);
  const one = await page.evaluate(ROW);
  await page.evaluate('pause(1)');
  const two = await page.evaluate(ROW);
  const [, doneOne, total] = search.exec(one.message) ?? [], [, doneTwo, totalTwo] = search.exec(two.message) ?? [];
  if (!(numberOf(doneTwo) > numberOf(doneOne)) || total !== totalTwo || !(two.fill > one.fill) || two.busy !== 'render') {
    throw new Error(`a second later the chords counted do not go up: "${one.message}" (${one.fill}) -> "${two.message}" (${two.fill})`);
  }
  const timed = await page.evaluate(clockWhen(`new RegExp(${JSON.stringify(time.source)}).test(document.getElementById('progress-time').textContent)`, 10));
  const during = await page.evaluate(ROW);
  if (timed === null) throw new Error(`no time that remains is said: ${JSON.stringify(during)}`);
  if (!(numberOf(time.exec(during.time)[1]) >= 1) || !search.test(during.message) || during.on.join() !== 'cancel') throw new Error(`while the render runs: ${JSON.stringify(during)}`);
  await context.shot('progress-render');

  const job = during.job;
  if (!/^[A-Za-z0-9_-]{22}$/.test(job ?? '') || !(await onServer(context.base, job)).running) throw new Error(`the job ${job} is not running on the server`);
  await page.evaluate(COUNT_REQUESTS);
  const took = await cancelled(page);
  const after = await page.evaluate(ROW);
  const cancelledSentence = await sentenceOf(page, 'render.cancelled');
  if (took > 2000 || after.message !== cancelledSentence || after.kind !== '' || after.shown) throw new Error(`${Math.round(took)} ms after Cancel: ${JSON.stringify(after)}`);
  if ((await page.evaluate(STATE)) !== before) throw new Error('after Cancel the state is not what it was before Render');
  if (!after.on.includes('render') || after.on.includes('cancel') || after.focused !== '') throw new Error(`after Cancel: on ${after.on.join(', ')}, the focus on "${after.focused}"`);
  if (after.row !== during.row || after.stage !== during.stage) throw new Error(`the bar going moved the page: the row ${during.row} -> ${after.row}, the stage at ${during.stage} -> ${after.stage}`);
  if ((await onServer(context.base, job)).running) throw new Error(`after Cancel the server still runs ${job}`);
  // (counted from the end of the request: a question asked while it still ran is not one asked after)
  await page.evaluate('window.asked.length = 0');
  await page.evaluate('pause(1)');
  const asked = await page.evaluate("window.asked.filter((one) => one.startsWith('/api/progress'))");
  if (asked.length) throw new Error(`after Cancel the page still asks how far it is: ${asked.join(', ')}`);
  if ((await page.evaluate(ROW)).message !== cancelledSentence) throw new Error('the sentence of the cancel did not stay');
  await context.shot('progress-cancelled');
});

step('a render that follows a change, cancelled (× on a target that holds notes; reset deleted; release and reset fixed of notes fixed since the last render, and a release whose render fails): the line says the change stands and where its notes are, Render is on, nothing is laid; Ctrl+Z takes the change back', async (page, context) => {
  await longSample(page);
  await page.evaluate('separator.render()'); // (a first render, so that the targets hold notes)
  // The state as it bears on this: the notes computed without a place (state.unplaced), those placed on a target and
  // those on it alone, the targets, the last render, the steps of the history; and the hand's record and the place of notes.
  const facts = (target) => page.evaluate(`(async () => {
    const { unplaced } = await import('/state.js'), S = separator.S, places = Object.values(S.project.placement);
    return { unplaced: unplaced(S.doc, S.project, S.aside), on: places.filter((ids) => ids.includes(${JSON.stringify(target)})).length,
             alone: places.filter((ids) => ids.length === 1 && ids[0] === ${JSON.stringify(target)}).length,
             targets: S.project.targets.map((one) => one.id), rendered: JSON.stringify(S.rendered), steps: S.history.past.length };
  })()`);
  const handled = (ids) => page.evaluate(`${JSON.stringify(ids)}.map((id) => [separator.S.project.manual[id] ?? null, separator.S.project.placement[id] ?? null])`);
  // the last render as the page holds it once a render that followed a change laid nothing (state.staleRender: its key taken away)
  const stale = (rendered) => JSON.stringify({ ...JSON.parse(rendered), key: '' });
  const told = (unplaced) => page.evaluate(`(async () => (await import('/i18n.js')).cancelledSentence({ kind: 'render', after: true, unplaced: ${unplaced} }))()`);
  const asked = await sentenceOf(page, 'render.cancelled');
  const search = await pattern(page, 'progress.search');
  const counted = async (what) => {
    if ((await page.evaluate(clockWhen(saying(search), 10))) === null) throw new Error(`10 seconds after ${what} no note is counted: ${JSON.stringify(await page.evaluate(ROW))}`);
  };
  const [target, second] = await page.evaluate('separator.S.project.targets.map((one) => one.id)');
  const rendered = await facts(target);
  if (rendered.unplaced !== 0 || !(rendered.alone > 0) || rendered.steps !== 0) throw new Error(`after the first render: ${JSON.stringify(rendered)}`);

  // × on the first violin: the target goes, the notes on it alone are left without a place, and its render begins
  await page.click(`[data-key="t:${target}"] .remove`);
  await counted('×');
  await cancelled(page);
  const removed = await facts(target), row = await page.evaluate(ROW);
  const sentence = await told(rendered.alone);
  if (row.message !== sentence || row.message === asked || row.kind !== '' || row.shown) throw new Error(`after Cancel of the render that followed ×: "${row.message}", not "${sentence}" (${JSON.stringify(row)})`);
  if (removed.targets.includes(target) || removed.unplaced !== rendered.alone || removed.rendered !== stale(rendered.rendered) || removed.steps !== 1) throw new Error(`after Cancel: ${JSON.stringify(removed)} (before ×: ${JSON.stringify(rendered)})`);
  if (!row.on.includes('render') || row.on.includes('cancel') || row.on.includes('save') || row.focused !== '') throw new Error(`after Cancel: on ${row.on.join(', ')}, the focus on "${row.focused}"`);
  await context.shot('cancel-after-change');
  await page.key('KeyZ', { ctrl: true });
  const back = await facts(target);
  if (JSON.stringify(back) !== JSON.stringify(rendered) || (await page.evaluate(ROW)).on.includes('render')) throw new Error(`Ctrl+Z after the cancel: ${JSON.stringify(back)}, not ${JSON.stringify(rendered)}`);

  // reset deleted: five notes of the second violin deleted by hand, then let go by reset deleted (they lose their
  // place with their record), its render cancelled
  const notes = await page.evaluate(`separator.roll.shown().results.filter((one) => one.targets.length === 1 && one.targets[0] === ${JSON.stringify(second)}).slice(0, 5).map((one) => one.id)`);
  await page.evaluate(`(() => { separator.choose(${JSON.stringify(notes)}); separator.hand({ kind: 'delete' }); separator.choose([]); })()`);
  const deleted = notes.map(() => [[], []]);
  if (notes.length !== 5 || JSON.stringify(await handled(notes)) !== JSON.stringify(deleted)) throw new Error(`the notes deleted by hand: ${JSON.stringify(await handled(notes))}`);
  const beforeReset = await facts(second);
  await page.click('#reset-deleted');
  await counted('reset deleted');
  await cancelled(page);
  const reset = await facts(second), resetRow = await page.evaluate(ROW);
  const resetSentence = await told(5);
  if (resetRow.message !== resetSentence || resetRow.kind !== '' || resetRow.shown) throw new Error(`after Cancel of the render that followed reset deleted: "${resetRow.message}", not "${resetSentence}"`);
  const inRoll = await page.evaluate(`separator.roll.shown().results.filter((one) => ${JSON.stringify(notes)}.includes(one.id)).length`);
  if (JSON.stringify(await handled(notes)) !== JSON.stringify(notes.map(() => [null, null])) || inRoll !== 0 || reset.unplaced !== 5 || reset.rendered !== stale(beforeReset.rendered) || reset.steps !== beforeReset.steps + 1) {
    throw new Error(`after Cancel: the notes ${JSON.stringify(await handled(notes))}, ${inRoll} in the roll, ${JSON.stringify(reset)}`);
  }
  if (!resetRow.on.includes('render') || resetRow.on.includes('cancel')) throw new Error(`after Cancel these are on: ${resetRow.on.join(', ')}`);
  await page.key('KeyZ', { ctrl: true });
  if (JSON.stringify(await handled(notes)) !== JSON.stringify(deleted) || (await facts(second)).unplaced !== 0) throw new Error(`Ctrl+Z after the cancel: the notes ${JSON.stringify(await handled(notes))}`);

  // release, and reset fixed, of notes fixed since the last render: the records, so the key, are that render's
  // again, while the notes stand where the hand put them. (A render laid first, the notes deleted above in it.)
  const rendering = async (what) => {
    await page.click('#render');
    if ((await page.evaluate(clockWhen('separator.S.busy === null', 120))) === null) throw new Error(`${what}: Render did not end in 120 seconds`);
  };
  await rendering('before the release');
  const [viola, cello] = await page.evaluate('separator.S.project.targets.slice(2, 4).map((one) => one.id)');
  const moved = await page.evaluate(`separator.roll.shown().results.filter((one) => one.targets.length === 1 && one.targets[0] === ${JSON.stringify(viola)}).slice(0, 3).map((one) => one.id)`);
  const asRendered = await handled(moved);
  const fixed = moved.map(() => [[cello], [cello]]), released = moved.map(() => [null, [cello]]);
  const fixToCello = async () => {
    await page.evaluate(`(() => { separator.choose(${JSON.stringify(moved)}); separator.hand({ kind: 'fix', target: ${JSON.stringify(cello)} }); separator.choose([]); })()`);
    if (moved.length !== 3 || JSON.stringify(await handled(moved)) !== JSON.stringify(fixed)) throw new Error(`the notes fixed to the cello: ${JSON.stringify(await handled(moved))}`);
  };
  await fixToCello();
  await page.evaluate(`(() => { separator.choose(${JSON.stringify(moved)}); separator.hand({ kind: 'release' }); separator.choose([]); })()`);
  await counted('release');
  await cancelled(page);
  const releasedRow = await page.evaluate(ROW);
  if (releasedRow.message !== (await told(0)) || JSON.stringify(await handled(moved)) !== JSON.stringify(released)) throw new Error(`after Cancel of the render that followed release: "${releasedRow.message}", the notes ${JSON.stringify(await handled(moved))}`);
  if (!releasedRow.on.includes('render') || releasedRow.on.includes('cancel')) throw new Error(`after Cancel of the render that followed release these are on: ${releasedRow.on.join(', ')} (Render is not)`);
  // kept so with the work: the piece opened again takes it up with Render on, the rest as it was
  const PAGE_PART = 'JSON.stringify({ listen: separator.S.listen, engine: separator.S.engine, rendered: separator.S.rendered, targets: separator.S.project.targets.length })';
  const keptPart = await page.evaluate(PAGE_PART);
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('coriolanSketch'))})`);
  const reopened = await page.evaluate(ROW);
  if (!reopened.on.includes('render') || reopened.kind !== 'good' || !reopened.message.includes(await sentenceOf(page, 'opened.resumed')) || (await page.evaluate(PAGE_PART)) !== keptPart
      || JSON.stringify(await handled(moved)) !== JSON.stringify(released)) {
    throw new Error(`opened again: "${reopened.message}", on ${reopened.on.join(', ')}, ${await page.evaluate(PAGE_PART)} (was ${keptPart}), the notes ${JSON.stringify(await handled(moved))}`);
  }
  // Render places them anew, where the render before had them, and is off afterwards
  await rendering('after the release');
  if (JSON.stringify(await handled(moved)) !== JSON.stringify(asRendered) || (await page.evaluate(ROW)).on.includes('render')) throw new Error(`Render after it: the notes ${JSON.stringify(await handled(moved))}, not ${JSON.stringify(asRendered)}; on ${(await page.evaluate(ROW)).on.join(', ')}`);
  // in another pass, reset fixed: Ctrl+Z after the cancel gives back the fixed notes and Render as it was before
  await fixToCello();
  const renderBefore = (await page.evaluate(ROW)).on.includes('render');
  await page.click('#reset-fixed');
  await counted('reset fixed');
  await cancelled(page);
  const resetFixedRow = await page.evaluate(ROW);
  if (resetFixedRow.message !== (await told(0)) || JSON.stringify(await handled(moved)) !== JSON.stringify(released) || !resetFixedRow.on.includes('render')) {
    throw new Error(`after Cancel of the render that followed reset fixed: "${resetFixedRow.message}", the notes ${JSON.stringify(await handled(moved))}, on ${resetFixedRow.on.join(', ')}`);
  }
  await page.key('KeyZ', { ctrl: true });
  if (JSON.stringify(await handled(moved)) !== JSON.stringify(fixed) || (await page.evaluate(ROW)).on.includes('render') !== renderBefore) throw new Error(`Ctrl+Z after the cancel: the notes ${JSON.stringify(await handled(moved))}, Render ${renderBefore ? 'not on' : 'on'} as before`);
  // a render that followed a release and failed (the page's request refused for this pass): its error said, the
  // release standing, Render on all the same
  await page.evaluate(`(() => { window.renderWrapped = separator.api.render; separator.api.render = async () => { throw new Error('refused for the smoke test'); }; })()`);
  try {
    await page.evaluate(`(() => { separator.choose(${JSON.stringify(moved)}); separator.hand({ kind: 'release' }); separator.choose([]); })()`);
    if ((await page.evaluate(clockWhen('separator.S.busy === null', 5))) === null) throw new Error('the render that failed did not end');
    const failedRow = await page.evaluate(ROW);
    if (failedRow.message !== 'refused for the smoke test' || failedRow.kind !== 'bad' || JSON.stringify(await handled(moved)) !== JSON.stringify(released) || !failedRow.on.includes('render')) {
      throw new Error(`after the render that followed release failed: "${failedRow.message}" (${failedRow.kind}), the notes ${JSON.stringify(await handled(moved))}, on ${failedRow.on.join(', ')}`);
    }
  } finally {
    await page.evaluate('(() => { separator.api.render = window.renderWrapped; delete window.renderWrapped; })()');
  }
});

step('a sentence the page says while a render runs (a file dropped meanwhile) stays beside the moving bar, until Cancel says its own', async (page, context) => {
  await longSample(page);
  await searching(page);
  const wait = await sentenceOf(page, 'open.wait');
  // a file dropped onto the window while the render runs: the page says to wait, as a bad line, and opens nothing
  await page.evaluate(`(() => {
    const data = new DataTransfer();
    data.items.add(new File([new Uint8Array([0x4d, 0x54, 0x68, 0x64])], 'dropped.mid', { type: 'audio/midi' }));
    window.dispatchEvent(new DragEvent('drop', { dataTransfer: data, bubbles: true, cancelable: true }));
  })()`);
  const said = await page.evaluate(ROW);
  if (said.message !== wait || said.kind !== 'bad' || said.busy !== 'render') throw new Error(`the file dropped while the render runs: ${JSON.stringify(said)}`);
  await page.evaluate('pause(1)');
  const later = await page.evaluate(ROW);
  if (later.message !== wait || later.kind !== 'bad') throw new Error(`a second after the drop the message line says "${later.message}" (${later.kind || 'plain'}), not "${wait}"`);
  if (!(later.fill > said.fill) || later.busy !== 'render' || !later.shown) throw new Error(`a second after the drop the bar did not go on: ${said.fill} -> ${later.fill}, ${JSON.stringify(later)}`);
  await context.shot('progress-other-sentence');
  await cancelled(page);
  const after = await page.evaluate(ROW);
  if (after.message !== (await sentenceOf(page, 'render.cancelled')) || after.kind !== '' || after.shown) throw new Error(`after Cancel: ${JSON.stringify(after)}`);
});

step('a Cancel the server has not taken yet is asked again until it is: the render is cancelled all the same, and no stop is asked after it ended', async (page, context) => {
  await longSample(page);
  const before = await page.evaluate(STATE);
  // (the first stop answered as when the server does not hold the job yet, without asking it)
  await page.evaluate(`(() => {
    const stopping = separator.api.stop;
    window.stopWrapped = stopping;
    window.stopsAsked = [];
    separator.api.stop = async (job) => {
      window.stopsAsked.push(performance.now());
      return window.stopsAsked.length === 1 ? { asked: false } : stopping(job);
    };
  })()`);
  try {
    await searching(page);
    const job = await page.evaluate('separator.job()');
    const took = await cancelled(page);
    const ended = await page.evaluate('performance.now()');
    const after = await page.evaluate(ROW);
    if (took > 2000 || after.message !== (await sentenceOf(page, 'render.cancelled')) || after.shown || after.on.includes('cancel')) throw new Error(`${Math.round(took)} ms after Cancel: ${JSON.stringify(after)}`);
    if ((await page.evaluate(STATE)) !== before) throw new Error('after Cancel the state is not what it was before Render');
    await page.evaluate('pause(1)');
    const stops = await page.evaluate('window.stopsAsked');
    if (stops.length < 2 || stops.some((at) => at > ended)) throw new Error(`the stops were asked at ${stops.map((at) => Math.round(at - stops[0]))} ms after the first, the request ending at ${Math.round(ended - stops[0])} ms`);
    if ((await onServer(context.base, job)).running) throw new Error(`after Cancel the server still runs ${job}`);
  } finally {
    await page.evaluate('(() => { separator.api.stop = window.stopWrapped; })()');
  }
});

step('a short render ends as before: its result laid once, the undo history one step (the target taken out); an answer of the progress held back past it changes nothing', async (page) => {
  await page.evaluate(`(async () => { await separator.openPath(${JSON.stringify(piece('sketch'))}); await separator.auto(); })()`);
  const first = await page.evaluate('separator.S.project.targets[0].id');
  await page.evaluate(COUNT_REQUESTS);
  await page.evaluate(MESSAGES);
  await page.evaluate('separator.api.progressDelay = 1000');
  // (× on a target with notes: a step of the history, and its notes rendered again at once)
  await page.click(`[data-key="t:${first}"] .remove`);
  const ended = await page.evaluate(clockWhen('separator.S.busy === null', 30));
  if (ended === null) throw new Error('the render did not end in 30 seconds');
  const seen = await page.evaluate(`(async () => {
    const { renderKey } = await import('/state.js');
    const S = separator.S;
    return { row: ${ROW}, history: S.history.past.length, renders: window.asked.filter((one) => one === '/api/render').length,
             keyed: S.rendered?.key === renderKey(S.doc, S.project), targets: S.project.targets.map((target) => target.id) };
  })()`);
  const said = seen.row.message;
  const laid = await page.evaluate(`window.messages.filter((one) => one === ${JSON.stringify(said)}).length`);
  if (seen.targets.includes(first) || seen.history !== 1 || seen.renders !== 1 || !seen.keyed) throw new Error(`after the target went: ${JSON.stringify(seen)}`);
  if (seen.row.kind !== 'good' || laid !== 1 || seen.row.shown || seen.row.on.includes('cancel') || seen.row.on.includes('render')) {
    throw new Error(`the render's end: said ${laid} times, ${JSON.stringify(seen.row)}`);
  }
  // an answer held back past the render's own changes nothing, and nothing is asked any more
  await page.evaluate('window.asked.length = 0');
  await page.evaluate('pause(1.5)');
  const later = await page.evaluate(ROW);
  const asked = await page.evaluate("window.asked.filter((one) => one.startsWith('/api/progress'))");
  await page.evaluate('separator.api.progressDelay = 0');
  if (later.shown || later.message !== said || later.time !== '' || asked.length) throw new Error(`after the render: ${JSON.stringify(later)}, asked ${asked.join(', ')}`);
});

step("an answer of the progress that comes after the request's own does not bring the bar back, nor change the message line", async (page) => {
  await longSample(page);
  // (when each question of the progress is asked, when the server's answer arrives (before the page holds it
  // back), and when each answer comes to the page, and whether it said the job runs)
  await page.evaluate(`(() => {
    const asking = separator.api.progress, fetching = window.fetch;
    window.progressAsked = [];
    window.progressArrived = [];
    window.progressAnswered = [];
    window.progressWrapped = asking;
    window.progressFetched = fetching;
    window.fetch = async (address, ...rest) => {
      const answer = await fetching(address, ...rest);
      if (String(address).startsWith('/api/progress?')) window.progressArrived.push(performance.now());
      return answer;
    };
    separator.api.progress = async (job) => {
      window.progressAsked.push(performance.now());
      const answer = await asking(job);
      window.progressAnswered.push({ at: performance.now(), running: answer.running });
      return answer;
    };
  })()`);
  try {
    await searching(page);
    const held = await page.evaluate('(() => { separator.api.progressDelay = 1500; return performance.now(); })()');
    if ((await page.evaluate(clockWhen(`window.progressAsked.some((at) => at > ${held})`, 2))) === null) throw new Error('no question was asked with its answer held back');
    // (the server has answered it: the page holds the answer)
    const asked = await page.evaluate(`window.progressAsked.find((at) => at > ${held})`);
    if ((await page.evaluate(clockWhen(`window.progressArrived.some((at) => at > ${asked})`, 2))) === null) throw new Error('the question held back was not answered by the server within 2 seconds');
    await cancelled(page);
    const ended = await page.evaluate('performance.now()');
    const cancelledSentence = await sentenceOf(page, 'render.cancelled');
    const late = await page.evaluate(clockWhen(`window.progressAnswered.some((one) => one.running && one.at > ${ended})`, 3));
    if (late === null) throw new Error(`no answer that the job runs came after the render's: ${JSON.stringify(await page.evaluate('window.progressAnswered'))}`);
    for (const wait of [0, 0.4]) {
      await page.evaluate(`pause(${wait})`);
      const row = await page.evaluate(ROW);
      if (row.shown || row.message !== cancelledSentence || row.time !== '' || row.busy !== null) throw new Error(`after a late answer: ${JSON.stringify(row)}`);
    }
  } finally {
    await page.evaluate('(() => { separator.api.progressDelay = 0; separator.api.progress = window.progressWrapped; window.fetch = window.progressFetched; })()');
  }
});

step("a page read again while a render runs leaves nothing running on the server: its job is gone within 2 seconds", async (page, context) => {
  await longSample(page);
  await searching(page);
  const job = await page.evaluate('separator.job()');
  if (!(await onServer(context.base, job)).running) throw new Error(`the job ${job} is not running on the server`);
  // (the server asked from here while the page is read again: the milliseconds from the reading until the job is gone)
  const left = Date.now();
  const going = waitUntil(async () => !(await onServer(context.base, job)).running, { seconds: 5, every: 0.05 })
    .then((gone) => (gone ? Date.now() - left : null));
  await page.go(`${context.base}/`);
  const gone = await going;
  if (gone === null || gone > 2000) throw new Error(`the page read again, the server ran the job on for ${gone ?? 'more than 5000'} ms`);
});

step('auto-arrange with track extend to 8 on the long sample says it chooses the ensemble, then each step of extending it tries, and is cancelled', async (page, context) => {
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('coriolanSketch'))})`);
  await page.evaluate(typed('#auto-tracks-to', 8));
  const choice = await pattern(page, 'progress.choice'), extend = await pattern(page, 'progress.extend');
  const before = await page.evaluate(STATE);
  await page.evaluate(MESSAGES);
  await page.click('#auto');
  if ((await page.evaluate(clockWhen(saying(choice), 10))) === null) throw new Error(`no choice of the ensemble is said: ${JSON.stringify(await page.evaluate(ROW))}`);
  const choosing = await page.evaluate(ROW);
  if (!choosing.shown || choosing.on.join() !== 'cancel' || choosing.time !== '') throw new Error(`while auto-arrange chooses: ${JSON.stringify(choosing)}`);
  await context.shot('progress-auto-choice');
  // (the choice takes a minute or more in the quiet power mode)
  if ((await page.evaluate(clockWhen(saying(extend), 240))) === null) throw new Error(`no step of extending is said: ${JSON.stringify(await page.evaluate(ROW))}`);
  const extending = await page.evaluate(ROW);
  const [, tried, most] = extend.exec(extending.message);
  if (numberOf(most) !== 8 || !(numberOf(tried) >= 0 && numberOf(tried) <= 8) || extending.time !== '') throw new Error(`while auto-arrange extends: ${JSON.stringify(extending)}`);
  await context.shot('progress-auto-extend');
  const said = await page.evaluate('window.messages');
  const firstChoice = said.findIndex((one) => choice.test(one)), firstExtend = said.findIndex((one) => extend.test(one));
  if (firstChoice < 0 || firstExtend < firstChoice || said.slice(firstExtend).some((one) => choice.test(one))) throw new Error(`the message line said, in turn: ${said.join(' | ')}`);
  const job = extending.job;
  const took = await cancelled(page);
  const after = await page.evaluate(ROW);
  if (took > 2000 || after.message !== (await sentenceOf(page, 'auto.cancelled')) || after.kind !== '' || after.shown) throw new Error(`${Math.round(took)} ms after Cancel: ${JSON.stringify(after)}`);
  if ((await page.evaluate(STATE)) !== before) throw new Error('after Cancel the state is not what it was before auto-arrange');
  if ((await onServer(context.base, job)).running) throw new Error(`after Cancel the server still runs ${job}`);
});

step('while a render runs the message row holds together in both themes and in three languages, its words said again in the language set', async (page, context) => {
  await longSample(page, 3); // (a longer search: its chords counted and the time that remains said before it ends)
  // The render's answer held back in the page until the row has been seen in its six ways (window.letGo.render), so
  // that the page still runs the render then, however soon the server is done with it.
  await page.evaluate(holding('separator.api.render', 'render', { when: 'after' }));
  let numbers = null, ended = null;
  try {
    await searching(page);
    const timed = `document.getElementById('progress-time').textContent !== ''`;
    if ((await page.evaluate(clockWhen(timed, 10))) === null) throw new Error(`no time that remains is said: ${JSON.stringify(await page.evaluate(ROW))}`);
    const height = (await page.evaluate(ROW)).row;
    const cancelWords = { ko: '취소', en: 'Cancel', ja: 'キャンセル' };
    // (no answer of the progress comes while the row is looked at, so that what it says in each language is the
    // page saying the last answer again; the pointer on the message line, where no balloon comes)
    await page.evaluate('separator.api.progressDelay = 60000');
    await page.evaluate('pause(0.4)');
    const [x, y] = await page.evaluate("(() => { const at = document.getElementById('message').getBoundingClientRect(); return [at.left + 300, at.top + 10]; })()");
    await page.move(x, y);
    for (const theme of ['dark', 'light']) {
      await page.evaluate(themed(theme));
      for (const code of ['ko', 'en', 'ja']) {
        await page.evaluate(language(code));
        const [search, time] = [await pattern(page, 'progress.search'), await pattern(page, 'progress.remaining')];
        const row = await page.evaluate(ROW);
        if (row.busy !== 'render') throw new Error(`the render ended before the row was seen in ${theme} ${code}, its answer held back`);
        if (!search.test(row.message) || !time.test(row.time)) throw new Error(`in ${theme} ${code} the row says "${row.message}" and "${row.time}"`);
        const said = [...search.exec(row.message).slice(1), time.exec(row.time)[1]].join();
        if (numbers !== null && said !== numbers) throw new Error(`in ${theme} ${code} the row says ${said}, not the last answer's ${numbers}`);
        numbers = said;
        if (await page.evaluate("document.getElementById('cancel').textContent") !== cancelWords[code]) throw new Error(`in ${code} Cancel is "${await page.evaluate("document.getElementById('cancel').textContent")}"`);
        if (row.row !== height) throw new Error(`in ${theme} ${code} the row is ${row.row} px high, not ${height}`);
        const wrong = await page.evaluate(LOOK);
        if (wrong.length) throw new Error(`in ${theme} ${code} the page does not hold together: ${wrong.join('; ')}`);
        const clip = await page.evaluate("(() => { const at = document.getElementById('message-row').getBoundingClientRect(); return [0, 0, innerWidth, Math.ceil(at.bottom) + 60]; })()");
        const name = { 'light ko': 'progress-light', 'dark en': 'progress-en', 'dark ja': 'progress-ja' }[`${theme} ${code}`];
        if (name) await context.shot(name, { clip });
        // (and the bar with its words close up, in each theme)
        if (code === 'ko') await context.shot(`progress-row-${theme}`, { selector: '#progress', pad: 4, scale: 3 });
      }
    }
  } finally {
    await page.evaluate('separator.api.progressDelay = 0');
    await page.evaluate(themed('dark'));
    await page.evaluate(language('ko'));
    // Cancel, then the answer let go: the render cancelled, or laid when the server was done before the stop came
    // (Cancel is not there when the render never began)
    await page.click('#cancel').catch(() => {});
    await page.evaluate('window.letGo.render()');
    ended = await page.evaluate(clockWhen('separator.S.busy === null', 30));
    await page.evaluate('window.unheld.render()');
  }
  if (ended === null) throw new Error(`the render did not end once its answer was let go: ${JSON.stringify(await page.evaluate(ROW))}`);
});

const BUSY = "document.getElementById('message').getAttribute('aria-busy')";
step('while a render is watched the message line is busy for screen readers, and after its answer, its cancel or its failure it is not', async (page) => {
  await longSample(page);
  // its answer held back: the render still runs for the page while the line is looked at
  await page.evaluate(holding('separator.api.render', 'render', { when: 'after' }));
  try {
    await searching(page);
    if ((await page.evaluate(BUSY)) !== 'true') throw new Error(`while the render runs #message has aria-busy ${await page.evaluate(BUSY)}`);
  } finally {
    await page.evaluate('window.letGo.render()');
  }
  if ((await page.evaluate(clockWhen('separator.S.busy === null', 30))) === null) throw new Error('the render did not end once its answer was let go');
  await page.evaluate('window.unheld.render()');
  if ((await page.evaluate(BUSY)) !== null) throw new Error(`after the answer #message has aria-busy ${await page.evaluate(BUSY)}`);
});

step('while a render is watched and then cancelled or failed, the message line is busy for screen readers, and afterwards it is not', async (page) => {
  await longSample(page);
  await searching(page);
  if ((await page.evaluate(BUSY)) !== 'true') throw new Error('while the second render runs #message is not busy');
  await cancelled(page);
  if ((await page.evaluate(BUSY)) !== null) throw new Error(`after Cancel #message has aria-busy ${await page.evaluate(BUSY)}`);
  // a render that fails (the server answers 500; how often it was asked counted), its request held until the line has
  // been seen while it runs (Render is still due: the cancel left the state as it was)
  if (!(await page.evaluate(ROW)).on.includes('render')) throw new Error('after Cancel Render is not on, so no failing render can be asked');
  await page.evaluate(`(() => {
    window.realFetch = window.fetch;
    window.failedRenders = 0;
    window.fetch = (address, ...rest) => {
      if (String(address) !== '/api/render') return window.realFetch(address, ...rest);
      window.failedRenders += 1;
      return Promise.resolve(new Response('{}', { status: 500, headers: { 'Content-Type': 'application/json' } }));
    };
  })()`);
  await page.evaluate(holding('window.fetch', 'failing', { only: "String(args[0]) === '/api/render'" }));
  try {
    await page.click('#render');
    if ((await page.evaluate(clockWhen("separator.S.busy === 'render'", 2))) === null) throw new Error(`2 seconds after Render the page is not rendering: ${JSON.stringify(await page.evaluate(ROW))}`);
    if ((await page.evaluate(BUSY)) !== 'true') throw new Error(`while the failing render runs #message has aria-busy ${await page.evaluate(BUSY)}`);
    await page.evaluate('window.letGo.failing()');
    if ((await page.evaluate(clockWhen('separator.S.busy === null', 30))) === null) throw new Error('the failing render did not end');
  } finally {
    await page.evaluate('window.letGo.failing()');
    await page.evaluate('(() => { window.unheld.failing(); window.fetch = window.realFetch; })()');
  }
  const failed = await page.evaluate('window.failedRenders'), row = await page.evaluate(ROW);
  if (failed !== 1 || row.kind !== 'bad') throw new Error(`the failing render was asked ${failed} times (not once), the line says "${row.message}" (${row.kind || 'plain'})`);
  if ((await page.evaluate(BUSY)) !== null) throw new Error(`after a failed render #message has aria-busy ${await page.evaluate(BUSY)}`);
});

// The server answers HTTP/1.1 and keeps the browser's connections: a server that closes each one itself leaves its side
// of every loopback connection waiting two minutes, and now and then the browser's next connect lands there and is
// dropped (net::ERR_CONNECTION_TIMED_OUT). Resource Timing tells a request sent over a connection used before: it has
// no connect of its own, its connect's end being its start. (A few questions may still open a connection of their own.)
step('the questions of how far a render is go over connections the browser keeps: most answers of the progress come over a connection used before', async (page) => {
  await longSample(page);
  await page.evaluate('(() => { performance.setResourceTimingBufferSize(2000); performance.clearResourceTimings(); })()');
  await searching(page);
  await page.evaluate('pause(3)');
  await cancelled(page);
  const seen = await page.evaluate(`(() => {
    const asked = performance.getEntriesByType('resource').filter((entry) => new URL(entry.name).pathname === '/api/progress');
    return { asked: asked.length, kept: asked.filter((entry) => entry.connectEnd === entry.fetchStart).length };
  })()`);
  console.log(`  (${seen.kept} of the ${seen.asked} questions of the progress over a connection used before)`);
  if (seen.asked < 5 || seen.kept * 2 <= seen.asked) throw new Error(`${seen.kept} of the ${seen.asked} questions of the progress went over a connection used before`);
});
}
