// The engine chosen on the page, each engine's last result kept with the work on the file; the
// engine a server opens a piece with: --engine model, and a model the program cannot use.

import fs from 'node:fs';
import { waitUntil, WINDOW } from '../browser.mjs';
import { CORNER, renderIs, typed, COUNT_REQUESTS, UNKEPT, sentence, themed, language, pressed, BALLOON, balloonOf, ENGINE_SHOWN, statusOf } from './helpers.mjs';
import { same } from './helpers_roll.mjs';
import { KEPT, openedAnew, WORK, alike, keptOf } from './helpers_keep.mjs';

export default function (step, ctx) {
const { piece, scratch, startExtra, endExtra } = ctx;

// An engine chosen as a person does: the select taken (it has the focus), set, then its change.
const chosenBy = (name) => `(() => {
  const select = document.getElementById('engine');
  select.focus();
  select.value = ${JSON.stringify(name)};
  select.dispatchEvent(new Event('change', { bubbles: true }));
})()`;
// The placement as the steps compare it, the order of its keys aside.
const PLACED = 'JSON.stringify(Object.entries(separator.S.project.placement).sort())';
// What the page shows after a switch: the engine chosen, the placement, the engine of the last render, #render,
// the requests but those that keep the work (COUNT_REQUESTS counts them), the message line and its kind.
const SWITCHED = `({ chosen: separator.S.engine, shown: document.getElementById('engine').value, placed: ${PLACED},
  rendered: separator.S.rendered?.engine ?? null, render: !document.getElementById('render').disabled ? 'on' : 'off',
  asked: ${UNKEPT}.length, message: document.getElementById('message').textContent, kind: document.getElementById('message').className })`;
// Records the engine every render and auto-arrange asks for (window.engineAsked; null: none named), from now on.
const WATCH_ENGINE = `(() => {
  if (!window.engineAsked) {
    for (const kind of ['render', 'auto']) {
      const asked = separator.api[kind];
      separator.api[kind] = (body) => { window.engineAsked.push(body.engine ?? null); return asked(body); };
    }
  }
  window.engineAsked = [];
})()`;
// A switch's look against what it should show: `placed` the placement, `render` #render, `engine` the one chosen.
function switchIs(what, seen, { placed, render, engine }) {
  if (seen.chosen !== engine || seen.shown !== engine || seen.placed !== placed || seen.render !== render || seen.asked !== 0) {
    throw new Error(`${what}: #engine at ${seen.shown} (chosen ${seen.chosen}), the placement ${seen.placed === placed ? 'as it should be' : 'another'}, #render ${seen.render}, ${seen.asked} requests`);
  }
}

step("the engine is a setting of the piece: a file first opens with the server's; the neural network chosen puts Render on and renders; each engine's last result is shown again at once, with no request; a setting changed leaves the screen and puts Render on; the file opened again has its kept engine", async (page, context) => {
  await page.evaluate(themed('dark'));
  await page.evaluate(language('ko'));
  // no file yet: the select is there, off, with the engines the server offers
  await page.go(`${context.base}/`);
  await page.evaluate('(async () => { for (let tries = 0; document.getElementById("engine").options.length === 0 && tries < 50; tries++) await pause(0.1); })()');
  const none = await page.evaluate(ENGINE_SHOWN);
  if (!none.off || JSON.stringify(none.options) !== JSON.stringify([['rules', '규칙', false], ['model', '신경망', false]]) || none.value !== 'rules' || none.label !== '엔진') {
    throw new Error(`with no file open: ${JSON.stringify(none)}`);
  }
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  const first = await page.evaluate(ENGINE_SHOWN);
  if (first.off || first.chosen !== 'rules' || first.value !== 'rules' || first.tip !== null) throw new Error(`as the file first opens: ${JSON.stringify(first)}`);
  await page.move(...CORNER);
  await context.shot('engine-select', { selector: '#controls' });
  // the rules (the server's): auto-arrange, asked with their name
  await page.evaluate(WATCH_ENGINE);
  await page.evaluate('separator.auto()');
  const byRules = { placed: await page.evaluate(PLACED), message: await page.evaluate(MESSAGE) };
  if ((await page.evaluate('separator.S.rendered.engine')) !== 'rules' || (await renderIs(page)) !== 'off') throw new Error('auto-arrange did not render with the rules');
  // the neural network chosen: nothing of the screen changes, Render comes on, nothing is asked; the select lets go of the focus
  await page.evaluate(COUNT_REQUESTS);
  await page.evaluate(chosenBy('model'));
  switchIs('the neural network chosen', await page.evaluate(SWITCHED), { placed: byRules.placed, render: 'on', engine: 'model' });
  if ((await page.evaluate(ENGINE_SHOWN)).focused !== '') throw new Error(`after a change #engine keeps the focus: ${(await page.evaluate(ENGINE_SHOWN)).focused}`);
  // Render: by the model, asked by its name
  await pressed(page, '#render');
  const byModel = { placed: await page.evaluate(PLACED), message: await page.evaluate(MESSAGE) };
  const asked = await page.evaluate('window.engineAsked');
  if ((await page.evaluate('separator.S.rendered.engine')) !== 'model' || (await renderIs(page)) !== 'off' || asked.join() !== 'rules,model') {
    throw new Error(`the model's render: by ${await page.evaluate('separator.S.rendered.engine')}, #render ${await renderIs(page)}, asked for ${asked}`);
  }
  if (byModel.placed === byRules.placed) throw new Error('the model placed the sketch as the rules did: a switch cannot be seen');
  // back to the rules: their last result at once, with no request, its sentence said again; and the model's again
  await page.evaluate(COUNT_REQUESTS);
  await page.evaluate(chosenBy('rules'));
  const back = await page.evaluate(SWITCHED);
  switchIs('back to the rules', back, { placed: byRules.placed, render: 'off', engine: 'rules' });
  // (the rules' sentence as it was said when only they had rendered, and now, both having rendered, how many notes the two
  // engines place differently, which the model's own sentence ends with as well)
  const lead = (await sentence(page, 'engines.differ')).split('{')[0], ending = byModel.message.slice(byModel.message.lastIndexOf(lead));
  if (!ending.startsWith(lead) || byRules.message.includes(lead)) throw new Error(`the sentences of the two renders: "${byRules.message}", "${byModel.message}"`);
  if (back.rendered !== 'rules' || back.message !== byRules.message + (await sentence(page, 'render.then')) + ending || back.kind !== 'good') throw new Error(`back to the rules: ${JSON.stringify({ ...back, placed: undefined })}`);
  await page.evaluate(chosenBy('model'));
  const again = await page.evaluate(SWITCHED);
  switchIs('the neural network again', again, { placed: byModel.placed, render: 'off', engine: 'model' });
  if (again.message !== byModel.message) throw new Error(`the neural network again says "${again.message}"`);
  console.log(`  (the rules' render: "${byRules.message}"; the model's: "${byModel.message}")`);
  // a setting changed: a switch changes nothing of the screen and leaves Render on; the setting as it was: at once again
  await page.evaluate(typed('#divisi', 2));
  await page.evaluate(COUNT_REQUESTS);
  await page.evaluate(chosenBy('rules'));
  switchIs('the rules, divisi changed', await page.evaluate(SWITCHED), { placed: byModel.placed, render: 'on', engine: 'rules' });
  await page.evaluate(chosenBy('model'));
  switchIs('the neural network, divisi changed', await page.evaluate(SWITCHED), { placed: byModel.placed, render: 'on', engine: 'model' });
  await page.evaluate(typed('#divisi', 1));
  if ((await renderIs(page)) !== 'off') throw new Error('divisi as the model rendered it: #render is on');
  await page.evaluate(chosenBy('rules'));
  switchIs('the rules, divisi as it was', await page.evaluate(SWITCHED), { placed: byRules.placed, render: 'off', engine: 'rules' });
  await page.evaluate(chosenBy('model'));
  switchIs('the neural network, divisi as it was', await page.evaluate(SWITCHED), { placed: byModel.placed, render: 'off', engine: 'model' });
  // kept with the work: the file opened again has the neural network chosen and its render, Render off
  await page.evaluate(KEPT);
  const key = await page.evaluate('separator.S.session.key'), kept = keptOf(key);
  if (kept?.version !== 3 || kept.page.engine !== 'model' || kept.page.rendered?.engine !== 'model') throw new Error(`kept: ${JSON.stringify({ version: kept?.version, engine: kept?.page.engine, rendered: kept?.page.rendered?.engine })}`);
  await openedAnew(page, context, piece('sketch'));
  await page.evaluate(COUNT_REQUESTS);
  const opened = await page.evaluate(SWITCHED);
  if (opened.chosen !== 'model' || opened.shown !== 'model' || opened.placed !== byModel.placed || opened.render !== 'off' || !opened.message.includes(await sentence(page, 'opened.resumed'))) {
    throw new Error(`opened again: ${JSON.stringify({ ...opened, placed: opened.placed === byModel.placed })}`);
  }
  // its render is remembered as the model's (Render off when it is chosen again); the rules' needs a Render
  await page.evaluate(chosenBy('rules'));
  switchIs('opened again, the rules chosen', await page.evaluate(SWITCHED), { placed: byModel.placed, render: 'on', engine: 'rules' });
  await page.evaluate(chosenBy('model'));
  switchIs('opened again, the neural network again', await page.evaluate(SWITCHED), { placed: byModel.placed, render: 'off', engine: 'model' });
});

step("a switch of engine: what is remembered of a render is of the state it was sent with; notes chosen stay chosen where the roll still shows them; the select, its words and the message line follow the language; Render stays in sight in a narrow window; nothing remembered of one file is shown for another; undo, redo and start over leave the select as it is", async (page, context) => {
  await page.evaluate(language('ko'));
  await page.evaluate(`(async () => { await separator.openPath(${JSON.stringify(piece('sketch'))}); await separator.auto(); })()`);
  const byRules = await page.evaluate(PLACED);
  // the model asked to render, and divisi changed while it runs: Render is on after the answer
  await page.evaluate(chosenBy('model'));
  await page.evaluate(`(async () => {
    separator.api.answerDelay = 600;
    const done = separator.render();
    await pause(0.1);
    const field = document.getElementById('divisi');
    field.value = '2';
    field.dispatchEvent(new Event('change', { bubbles: true }));
    await done;
    separator.api.answerDelay = 0;
  })()`);
  const meanwhile = { render: await renderIs(page), divisi: await page.evaluate('separator.S.project.divisi'), rendered: await page.evaluate('separator.S.rendered.engine') };
  if (meanwhile.render !== 'on' || meanwhile.divisi !== 2 || meanwhile.rendered !== 'model') throw new Error(`divisi changed while the model rendered: ${JSON.stringify(meanwhile)}`);
  const byModel = await page.evaluate(PLACED);
  // what is remembered is the model's result of divisi 1, as it was sent: no engine's fits divisi 2
  await page.evaluate(COUNT_REQUESTS);
  await page.evaluate(chosenBy('rules'));
  switchIs('the rules, divisi changed while the model rendered', await page.evaluate(SWITCHED), { placed: byModel, render: 'on', engine: 'rules' });
  await page.evaluate(chosenBy('model'));
  switchIs('the neural network, divisi changed while it rendered', await page.evaluate(SWITCHED), { placed: byModel, render: 'on', engine: 'model' });
  await page.evaluate(typed('#divisi', 1));
  if ((await renderIs(page)) !== 'off') throw new Error('divisi back to what the model was sent: #render is on');
  await page.evaluate(chosenBy('rules'));
  switchIs('the rules, divisi as it was sent', await page.evaluate(SWITCHED), { placed: byRules, render: 'off', engine: 'rules' });
  // notes chosen: T1's notes out of the roll, every note it shows chosen; after a switch the notes it still shows stay chosen
  const firstTarget = await page.evaluate('separator.S.project.targets[0].id');
  await page.click(`[data-key="t:${firstTarget}"] .view`);
  const chosen = await page.evaluate(`(() => {
    separator.choose(separator.roll.shown().results.map((note) => note.id));
    return separator.S.chosen.slice();
  })()`);
  await page.evaluate(chosenBy('model'));
  const kept = await page.evaluate(`({ chosen: separator.S.chosen.slice(), shown: separator.roll.shown().results.map((note) => note.id) })`);
  const expected = chosen.filter((id) => kept.shown.includes(id));
  console.log(`  (notes chosen: ${chosen.length} before the switch, ${kept.chosen.length} after it, of which the roll still shows ${expected.length})`);
  if (chosen.length === 0 || !same(kept.chosen, expected)) throw new Error(`notes chosen: ${chosen.length} before the switch, ${kept.chosen.length} after it, the roll still showing ${expected.length} of them`);
  await page.click(`[data-key="t:${firstTarget}"] .view`);
  await page.key('Escape');
  // the language changed after a switch: the select's words, its label and the message line follow
  for (const code of ['en', 'ja', 'ko']) {
    await page.evaluate(language(code));
    const shown = await page.evaluate(ENGINE_SHOWN), message = await page.evaluate(MESSAGE);
    const words = await page.evaluate(`(async () => { const { t } = await import('/i18n.js'); return [t('engine'), t('engine.rules'), t('engine.model'), t('render.done').split('{')[0]]; })()`);
    if (shown.label !== words[0] || shown.options.map((option) => option[1]).join() !== words.slice(1, 3).join() || !message.startsWith(words[3])) {
      throw new Error(`in ${code}: ${JSON.stringify({ label: shown.label, options: shown.options, message })}`);
    }
    await page.move(...CORNER);
    await context.shot(`engine-select-${code}`, { selector: '#controls' });
  }
  // a narrow window: the engine and Render on one row, in sight
  for (const width of [1000, 760]) {
    await page.size(width, 800);
    const seen = await page.evaluate(`(() => {
      const box = (id) => document.getElementById(id).getBoundingClientRect(), bar = document.getElementById('controls').getBoundingClientRect();
      const engine = box('engine'), render = box('render');
      return { together: Math.abs((engine.top + engine.bottom) / 2 - (render.top + render.bottom) / 2) <= 2, left: engine.left, right: render.right, bottom: render.bottom,
               width: innerWidth, barBottom: bar.bottom };
    })()`);
    if (!seen.together || seen.left < 0 || seen.right > seen.width || seen.bottom > seen.barBottom) throw new Error(`at ${width} px: ${JSON.stringify(seen)}`);
    await page.move(width - 5, 795);
    await context.shot(`engine-bar-${width}`, { selector: '#controls' });
  }
  await page.size(WINDOW.width, WINDOW.height);
  // another file (nothing kept for it: the server's engine) arranged: nothing remembered of the first is shown for it
  await page.evaluate(`(async () => { await separator.openPath(${JSON.stringify(piece('sketchTwo'))}); await separator.auto(); })()`);
  const two = { placed: await page.evaluate(PLACED), results: await page.evaluate('Object.keys(separator.S.results)'), chosen: await page.evaluate('separator.S.engine') };
  if (two.results.join() !== 'rules' || two.chosen !== 'rules') throw new Error(`the second file: ${JSON.stringify({ results: two.results, chosen: two.chosen })}`);
  await page.evaluate(COUNT_REQUESTS);
  await page.evaluate(chosenBy('model'));
  switchIs("the second file, the neural network (the first file's result is not its)", await page.evaluate(SWITCHED), { placed: two.placed, render: 'on', engine: 'model' });
  // and the first again: only its own render, the model's (kept with it), is remembered
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  const reopened = { results: await page.evaluate('Object.keys(separator.S.results)'), chosen: await page.evaluate('separator.S.engine'), placed: await page.evaluate(PLACED) };
  if (reopened.results.join() !== 'model' || reopened.chosen !== 'model' || reopened.placed !== byModel) throw new Error(`the first file again: ${JSON.stringify({ results: reopened.results, chosen: reopened.chosen, placed: reopened.placed === byModel })}`);
  await page.evaluate(COUNT_REQUESTS);
  await page.evaluate(chosenBy('rules'));
  switchIs('the first file again, the rules', await page.evaluate(SWITCHED), { placed: byModel, render: 'on', engine: 'rules' });
  // a fix (a step of the history), then undo and redo: the select stays at the rules, and with the model's placement
  // brought back Render stays on; the model chosen, its render again at once
  const fixed = await page.evaluate(`(() => {
    const S = separator.S, note = separator.roll.shown().results.find((one) => one.targets.length === 1 && one.targets[0] !== 'deleted');
    const to = S.project.targets.find((target) => target.instrument !== 'other' && target.id !== note.targets[0]).id;
    separator.choose([note.id]);
    separator.hand({ kind: 'fix', target: to });
    return { id: note.id, to, manual: S.project.manual[note.id] ?? null, steps: S.history.past.length };
  })()`);
  if (fixed.manual?.join() !== fixed.to || fixed.steps !== 1 || (await renderIs(page)) !== 'on') throw new Error(`the fix: ${JSON.stringify(fixed)}`);
  for (const how of ['undo', 'redo', 'undo']) {
    await page.evaluate(`separator.${how}()`);
    const seen = await page.evaluate(SWITCHED);
    const placed = how === 'undo' ? byModel : seen.placed;
    if (seen.chosen !== 'rules' || seen.shown !== 'rules' || seen.placed !== placed || seen.rendered !== 'model' || seen.render !== 'on') {
      throw new Error(`after ${how}: ${JSON.stringify({ ...seen, placed: seen.placed === byModel })}`);
    }
  }
  await page.evaluate(chosenBy('model'));
  switchIs('the model chosen after undo', await page.evaluate(SWITCHED), { placed: byModel, render: 'off', engine: 'model' });
  // start over: the select stays as it is
  await pressed(page, '#start-over');
  const over = { chosen: await page.evaluate('separator.S.engine'), shown: await page.evaluate("document.getElementById('engine').value"), placed: await page.evaluate('Object.keys(separator.S.project.placement).length'), render: await renderIs(page) };
  if (over.chosen !== 'model' || over.shown !== 'model' || over.placed !== 0 || over.render !== 'on') throw new Error(`after start over: ${JSON.stringify(over)}`);
});

step('playing goes on over a switch of engine, with the placement the switch shows', async (page) => {
  await page.evaluate(`(async () => { await separator.openPath(${JSON.stringify(piece('sketch'))}); await separator.auto(); })()`);
  await page.evaluate(chosenBy('model'));
  await pressed(page, '#render');
  await page.click('#play');
  const before = await page.evaluate(`(async () => {
    for (let tries = 0; !separator.player.playing && tries < 300; tries++) await pause(0.1);
    await pause(0.5);
    return { playing: separator.player.playing, listen: separator.S.listen, tracks: JSON.stringify(separator.player.tracks) };
  })()`);
  if (!before.playing || before.listen.target !== true) throw new Error(`before the switch: ${JSON.stringify({ playing: before.playing, listen: before.listen })}`);
  const after = await page.evaluate(`(async () => {
    const { soundTracks } = await import('/mix.js');
    const S = separator.S, player = separator.player, at = player.tick();
    ${chosenBy('rules')};
    const switched = S.rendered.engine;
    for (let tries = 0; !player.playing && tries < 50; tries++) await pause(0.1);
    await pause(0.5);
    return { switched, playing: player.playing, at, tick: player.tick(), loaded: JSON.stringify(player.tracks), now: JSON.stringify(soundTracks(S.doc, S.project, S.aside)),
             heard: Object.entries(player.state.gains).filter(([key, gain]) => key.startsWith('t:') && gain > 0).length };
  })()`);
  await page.click('#stop');
  console.log(`  (playing at tick ${after.at} as the rules' last result was shown; at ${after.tick} half a second on, ${after.heard} target tracks heard)`);
  if (after.switched !== 'rules' || !after.playing || !(after.tick > after.at) || after.loaded !== after.now || after.loaded === before.tracks || after.heard === 0) {
    throw new Error(`over the switch: ${JSON.stringify({ switched: after.switched, playing: after.playing, at: after.at, tick: after.tick, loadedNow: after.loaded === after.now, changed: after.loaded !== before.tracks, heard: after.heard })}`);
  }
});

step("on the longest sample sketch a switch shows the other engine's last result at once", async (page) => {
  await page.evaluate(`(async () => { await separator.openPath(${JSON.stringify(piece('coriolanSketch'))}); await separator.auto(); })()`);
  await page.evaluate(chosenBy('model'));
  await pressed(page, '#render');
  const notes = await page.evaluate('Object.keys(separator.S.project.placement).length');
  const timed = (name) => page.evaluate(`(async () => {
    const begun = performance.now();
    ${chosenBy(name)};
    const done = performance.now() - begun;
    await new Promise((resolve) => requestAnimationFrame(() => resolve()));
    return { done, drawn: performance.now() - begun, engine: separator.S.rendered.engine, render: !document.getElementById('render').disabled };
  })()`);
  const toRules = await timed('rules'), toModel = await timed('model');
  console.log(`  (${notes} notes: to the rules' result ${Math.round(toRules.done)} ms, drawn after ${Math.round(toRules.drawn)} ms; to the model's ${Math.round(toModel.done)} ms, drawn after ${Math.round(toModel.drawn)} ms)`);
  if (toRules.engine !== 'rules' || toModel.engine !== 'model' || toRules.render || toModel.render) throw new Error(`the switches: ${JSON.stringify({ toRules, toModel })}`);
  if (Math.max(toRules.drawn, toModel.drawn) > 1500) throw new Error(`a switch on ${notes} notes took ${Math.round(Math.max(toRules.drawn, toModel.drawn))} ms`);
});

// ---- the engine a server opens a piece with: --engine model, and a model the program cannot use ----

// The work a server of startExtra keeps for a file (in that server's user's folder), or null.
const extraKeptFile = (name, key) => `${scratch}/home-${name}/sessions/${key}.json`;
const extraKeptOf = (name, key) => (fs.existsSync(extraKeptFile(name, key)) ? JSON.parse(fs.readFileSync(extraKeptFile(name, key), 'utf8')) : null);
// What the page says when the program cannot use its model, for that problem, in the page's language.
const modelSaid = (page, problem) => page.evaluate(`(async () => (await import('/i18n.js')).modelSentence(${JSON.stringify(problem)}))()`);
const MESSAGE = `document.getElementById('message').textContent`;
const times = (text, part) => text.split(part).length - 1;
// What a server printed, once it has printed `text` (waited for at most 5 seconds: its lines come through a pipe).
async function printed(started, text) {
  await waitUntil(() => started.said().includes(text), { seconds: 5 });
  return started.said();
}
const BOTH = [{ name: 'rules', problem: null }, { name: 'model', problem: null }];

step("a server started with --engine model opens a piece with the neural network when none is kept for it, and renders and auto-arranges with it; work kept with a render by the rules opens with Render on until Render; a render that asked for the model and was answered by the rules leaves the rules chosen, Render off, and says why every time", async (page, context) => {
  const main = await statusOf(context.base);
  if (main.engine !== 'rules' || main.modelProblem !== null || JSON.stringify(main.engines) !== JSON.stringify(BOTH)) throw new Error(`the main server says ${JSON.stringify({ engine: main.engine, modelProblem: main.modelProblem, engines: main.engines })}`);
  const extra = await startExtra('model', ['--engine', 'model']);
  try {
    const said = await statusOf(extra.base);
    if (said.engine !== 'model' || said.modelProblem !== null || JSON.stringify(said.engines) !== JSON.stringify(BOTH)) throw new Error(`the model's server says ${JSON.stringify({ engine: said.engine, modelProblem: said.modelProblem, engines: said.engines })}`);
    const line = 'A piece opens on the page with the model engine when no engine is kept for it.';
    const told = await printed(extra, line);
    if (!told.includes(line) || told.includes('cannot be used')) throw new Error(`the model's server printed:\n${told}`);
    await page.go(`${extra.base}/`);
    await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
    if ((await page.evaluate(ENGINE_SHOWN)).chosen !== 'model') throw new Error(`a file with nothing kept opens with ${(await page.evaluate(ENGINE_SHOWN)).chosen}`);
    await page.evaluate(WATCH_ENGINE);
    await page.evaluate('separator.auto()');
    const words = { missing: await modelSaid(page, 'missing'), runtime: await modelSaid(page, 'runtime') };
    const rendered = await page.evaluate(`({ engine: separator.S.rendered?.engine, placed: Object.keys(separator.S.project.placement).length, message: ${MESSAGE}, asked: window.engineAsked })`);
    console.log(`  (auto-arranged by the model: "${rendered.message}")`);
    if (rendered.engine !== 'model' || rendered.placed === 0 || (await renderIs(page)) !== 'off' || rendered.message.includes(words.runtime) || rendered.asked.join() !== 'model') {
      throw new Error(`after auto-arrange: ${JSON.stringify(rendered)}, #render ${await renderIs(page)}`);
    }
    await page.move(...CORNER);
    await context.shot('model-engine-rendered');
    // the work kept, its render as the rules had made it (the model chosen): its placement shown, Render on until Render
    await page.evaluate(KEPT);
    const key = await page.evaluate('separator.S.session.key'), kept = extraKeptOf('model', key);
    if (kept?.page.engine !== 'model' || kept.page.rendered?.engine !== 'model') throw new Error(`kept: the engine ${kept?.page.engine}, the render's ${kept?.page.rendered?.engine}`);
    const changed = JSON.parse(JSON.stringify(kept));
    changed.page.rendered.engine = 'rules';
    fs.writeFileSync(extraKeptFile('model', key), JSON.stringify(changed));
    await openedAnew(page, { base: extra.base }, piece('sketch'));
    const opened = { work: await page.evaluate(WORK), shown: await page.evaluate('separator.roll.shown().results.length'), render: await renderIs(page), chosen: await page.evaluate('separator.S.engine') };
    if (!alike(opened.work.placement, kept.state.placement) || opened.shown === 0 || opened.render !== 'on' || opened.chosen !== 'model') {
      throw new Error(`opened with a render by the rules: ${Object.keys(opened.work.placement).length} notes placed (kept ${Object.keys(kept.state.placement).length}), ${opened.shown} shown in the roll, #render ${opened.render}, the engine ${opened.chosen}`);
    }
    await page.move(...CORNER);
    await context.shot('model-engine-kept-rules');
    await pressed(page, '#render');
    await page.evaluate(KEPT);
    const after = { engine: extraKeptOf('model', key).page.rendered.engine, render: await renderIs(page) };
    if (after.engine !== 'model' || after.render !== 'off') throw new Error(`after Render: the kept render's engine ${after.engine}, #render ${after.render}`);
    // A render that asked for the model and was answered by the rules (made so here: the server's answer changed
    // on its way, as when the model fails while it scores the piece): the rules chosen, Render off, and the
    // message line says why after the render's sentence, plain, every time it happens.
    await page.evaluate(WATCH_ENGINE);
    await page.evaluate(COUNT_REQUESTS);
    await page.evaluate(`(() => {
      const real = separator.api.render;
      window.realRender = real;
      separator.api.render = async (body) => ({ ...(await real(body)), engine: 'rules', modelProblem: 'runtime' });
    })()`);
    const failed = [];
    for (const divisi of [2, 1]) {
      if (divisi === 1) await page.evaluate(chosenBy('model')); // (the neural network chosen again: the fall before chose the rules)
      await page.evaluate(typed('#divisi', divisi));
      if ((await renderIs(page)) !== 'on') throw new Error(`with divisi ${divisi} #render is off`);
      await pressed(page, '#render');
      failed.push({ ...(await page.evaluate(SWITCHED)), placed: undefined });
      if (divisi === 2) {
        await page.move(...CORNER);
        await context.shot('model-runtime-said');
      }
    }
    const asked = await page.evaluate('window.engineAsked');
    await page.evaluate('separator.api.render = window.realRender');
    console.log(`  (the model failed while it ran: "${failed[0].message}")`);
    if (asked.join() !== 'model,model' || failed.some((one) => one.chosen !== 'rules' || one.shown !== 'rules' || one.rendered !== 'rules' || one.render !== 'off')) {
      throw new Error(`renders that asked for the model (${asked}) and fell back to the rules: ${JSON.stringify(failed)}`);
    }
    if (failed.some((one) => times(one.message, words.runtime) !== 1 || !one.message.endsWith(words.runtime) || one.kind !== '')) throw new Error(`what the two renders said: ${JSON.stringify(failed.map((one) => [one.message, one.kind]))}`);
  } finally {
    await page.go(`${context.base}/`).catch(() => {});
    await endExtra(extra);
  }
});

step("a server asked for the model when the model is not there: the neural network is offered but cannot be chosen, and its balloon says why; pieces open with the rules; the page says so once a visit, after the sentence of the file it opens; a file kept with the model opens with the rules, its placement shown, Render on", async (page, context) => {
  const extra = await startExtra('missing', [piece('sketch'), '--engine', 'model'], { STRINGS_SEPARATOR_MODEL: `${scratch}/no-model/separator.onnx` });
  try {
    const said = await statusOf(extra.base);
    const offered = [{ name: 'rules', problem: null }, { name: 'model', problem: 'missing' }];
    if (said.engine !== 'rules' || said.modelProblem !== 'missing' || JSON.stringify(said.engines) !== JSON.stringify(offered)) throw new Error(`the server says ${JSON.stringify({ engine: said.engine, modelProblem: said.modelProblem, engines: said.engines })}`);
    const line = 'A piece opens on the page with the rules engine when no engine is kept for it.';
    const told = await printed(extra, line);
    if (times(told, 'the trained model cannot be used') !== 1 || !told.includes('is not there') || !told.includes(line)) throw new Error(`the server printed:\n${told}`);
    // As the page starts: the file it opens, then the model's sentence once, plain (after the file's sentence)
    const started = async () => {
      await page.go(`${extra.base}/`);
      const expected = await modelSaid(page, 'missing');
      let start = null;
      for (let tries = 0; tries < 100; tries++) {
        start = await page.evaluate(`({ open: Boolean(separator.S.doc) && !separator.S.busy, message: ${MESSAGE}, kind: document.getElementById('message').className })`);
        if (start.open && start.message.includes(expected)) break;
        await page.pause(0.1);
      }
      const name = piece('sketch').split('/').pop();
      if (!start.open || !start.message.startsWith(`${name}:`) || !start.message.endsWith(expected) || times(start.message, expected) !== 1 || start.kind !== '') {
        throw new Error(`as the page starts: ${JSON.stringify(start)}`);
      }
      return { ...start, expected };
    };
    const start = await started();
    console.log(`  (as the page starts: "${start.message}")`);
    // the neural network offered, not to be chosen; its balloon says why
    const tip = await page.evaluate(`(async () => (await import('/i18n.js')).engineTip('missing'))()`);
    const shown = await page.evaluate(ENGINE_SHOWN);
    if (JSON.stringify(shown.options) !== JSON.stringify([['rules', '규칙', false], ['model', '신경망', true]]) || shown.chosen !== 'rules' || shown.tip !== tip) throw new Error(`#engine: ${JSON.stringify(shown)}`);
    await page.move(0, 400);
    await page.hover('#engine');
    const balloon = await balloonOf(page);
    if (balloon !== tip) throw new Error(`the balloon of #engine says ${JSON.stringify(balloon)}, not ${JSON.stringify(tip)}`);
    await page.hover('#engine');
    await page.evaluate(BALLOON);
    await context.shot('engine-balloon-missing');
    await page.move(...CORNER);
    await context.shot('model-missing-said');
    await page.evaluate(COUNT_REQUESTS);
    await page.evaluate(chosenBy('model'));
    const refused = await page.evaluate(ENGINE_SHOWN);
    if (refused.chosen !== 'rules' || refused.value !== 'rules' || (await page.evaluate(`${UNKEPT}.length`)) !== 0) throw new Error(`the neural network chosen anyway: ${JSON.stringify(refused)}`);
    // said again in another language when the language changes: the message line and the balloon
    const was = await page.evaluate("document.getElementById('language').value");
    const other = was === 'ja' ? 'en' : 'ja';
    await page.evaluate(language(other));
    const translated = { message: await page.evaluate(MESSAGE), expected: await modelSaid(page, 'missing'), tip: (await page.evaluate(ENGINE_SHOWN)).tip,
                         wanted: await page.evaluate(`(async () => (await import('/i18n.js')).engineTip('missing'))()`) };
    await page.evaluate(language(was));
    if (!translated.message.endsWith(translated.expected) || translated.expected === start.expected || translated.tip !== translated.wanted || translated.tip === tip) throw new Error(`in ${other}: ${JSON.stringify(translated)}`);
    // auto-arrange by the rules, and the sentence not said again
    await page.evaluate('separator.auto()');
    const arranged = { engine: await page.evaluate('separator.S.rendered.engine'), render: await renderIs(page), message: await page.evaluate(MESSAGE) };
    if (arranged.engine !== 'rules' || arranged.render !== 'off' || arranged.message.includes(start.expected)) throw new Error(`after auto-arrange: ${JSON.stringify(arranged)}`);
    // the work kept as a page that could use the model kept it: the neural network chosen, its render
    await page.evaluate(KEPT);
    const key = await page.evaluate('separator.S.session.key'), kept = extraKeptOf('missing', key);
    const changed = JSON.parse(JSON.stringify(kept));
    changed.page.engine = 'model';
    changed.page.rendered.engine = 'model';
    fs.writeFileSync(extraKeptFile('missing', key), JSON.stringify(changed));
    // a new visit: the file opens with the rules, its placement shown, Render on; the model's sentence once
    const again = await started();
    const opened = { work: await page.evaluate(WORK), chosen: await page.evaluate('separator.S.engine'), render: await renderIs(page) };
    if (!alike(opened.work.placement, kept.state.placement) || opened.chosen !== 'rules' || opened.render !== 'on') {
      throw new Error(`a file kept with the model: ${JSON.stringify({ chosen: opened.chosen, render: opened.render, placed: Object.keys(opened.work.placement).length })}`);
    }
    console.log(`  (a file kept with the model: "${again.message}")`);
  } finally {
    await page.go(`${context.base}/`).catch(() => {});
    await endExtra(extra);
  }
});

step('a refusal of safe after the model failed says the refusal, then that the model could not be used', async (page, context) => {
  await page.go(`${context.base}/`);
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  const before = await page.evaluate(ENGINE_SHOWN);
  // the server's answer to auto-arrange alone stood in for: safe refused, after a render the model failed in
  await page.evaluate(`(() => {
    window.realFetch = window.fetch;
    window.fetch = (address, ...rest) => (String(address) === '/api/auto'
      ? Promise.resolve(new Response(JSON.stringify({ error: 'REFUSED', modelProblem: 'runtime' }),
                                     { status: 400, headers: { 'Content-Type': 'application/json' } }))
      : window.realFetch(address, ...rest));
  })()`);
  try {
    await pressed(page, '#auto');
    const seen = await page.evaluate(`({ message: ${MESSAGE}, kind: document.getElementById('message').className, shown: ${ENGINE_SHOWN} })`);
    const why = await modelSaid(page, 'runtime');
    console.log(`  (the refusal: "${seen.message}")`);
    if (!seen.message.startsWith('REFUSED') || !seen.message.endsWith(why) || times(seen.message, why) !== 1 || seen.kind !== 'bad') {
      throw new Error(`what the refusal said: ${JSON.stringify({ message: seen.message, kind: seen.kind })}`);
    }
    if (seen.shown.value !== before.value || seen.shown.chosen !== before.chosen) throw new Error(`the engine before ${before.value} (${before.chosen}), after ${seen.shown.value} (${seen.shown.chosen})`);
    await page.move(...CORNER);
    await context.shot('auto-refused-model-said');
  } finally {
    await page.evaluate('window.fetch = window.realFetch');
  }
});

step('with the rules engine, still no element has a title attribute, and the page has complained of nothing', async (page) => {
  const titled = await page.evaluate('document.querySelectorAll("[title]").length');
  if (titled !== 0) throw new Error(`${titled} elements have a title attribute`);
  const others = page.complaints.filter((complaint) => !/status of 400/.test(complaint));
  if (others.length) throw new Error(`the page complained:\n  ${others.join('\n  ')}`);
});
}
