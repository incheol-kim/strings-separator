// The work on a file kept and taken up again, start over, the save fields.

import fs from 'node:fs';
import path from 'node:path';
import { settled, on, renderIs, typed, COUNT_REQUESTS, asked, sentence, listening, messageNow, saveInto, pressSave, ownSelect } from './helpers.mjs';
import { PRESSABLE, noteNow, targetIds, onOne, handSaid, outOfRangeNow, same, chooseOnly, handStart } from './helpers_roll.mjs';
import { KEPT, openedAnew, WORK, alike, keptFile, keptOf } from './helpers_keep.mjs';

export default function (step, ctx) {
const { piece, scratch, openPage } = ctx;

// A row's mix setting as the page has it (false when nothing was set).
const mixed = (page, key, name) => page.evaluate(`separator.S.mix[${JSON.stringify(key)}]?.${name} ?? false`);
// The piece arranged and saved into a folder of the tool's own, as `name`: the result file's path.
async function savedResult(page, name) {
  const folder = `${scratch}/kept`;
  fs.mkdirSync(folder, { recursive: true });
  await page.evaluate(`(async () => { await separator.openPath(${JSON.stringify(piece('sketch'))}); await separator.auto(); })()`);
  if (await page.evaluate("document.getElementById('incremental').checked")) await page.click('#incremental');
  await page.evaluate(typed('#save-folder', folder));
  await page.evaluate(typed('#save-name', name));
  await pressSave(page);
  if (!fs.existsSync(`${folder}/${name}`)) throw new Error(`no ${name} was saved: the message says "${(await messageNow(page)).text}"`);
  return `${folder}/${name}`;
}

step('the work on a file is there again after the page is loaded anew', async (page, context) => {
  const notes = await handStart(page);
  const targets = await targetIds(page);
  const [fixed, deleted] = notes.filter((one) => onOne(one) && one.targets[0] !== targets[1]);
  await chooseOnly(page, fixed);
  await page.key('Digit2');
  await chooseOnly(page, deleted);
  await page.key('Delete');
  await page.key('Escape');
  await page.click(`[data-key="t:${targets[0]}"] .mute`);
  await page.click('#roll-source');
  const look = async () => ({ work: await page.evaluate(WORK), mute: await mixed(page, `t:${targets[0]}`, 'mute'), rollView: await page.evaluate('separator.S.rollView'),
                              render: await renderIs(page) });
  const before = await look();
  if (!same(before.work.manual[fixed.id], [targets[1]]) || !same(before.work.manual[deleted.id], []) || !before.mute || before.rollView.source !== false || before.render !== 'on') {
    throw new Error(`the work before the page is loaded anew: ${fixed.id} ${JSON.stringify(before.work.manual[fixed.id])}, ${deleted.id} ${JSON.stringify(before.work.manual[deleted.id])}, T1 muted ${before.mute}, the roll's view ${JSON.stringify(before.rollView)}, #render ${before.render}`);
  }
  await page.evaluate(KEPT);
  await openedAnew(page, context, piece('sketch'));
  const after = await look();
  if (!alike(after.work, before.work)) throw new Error(`opened again, the targets, the hand, the placement or divisi are not as they were: ${JSON.stringify(after.work).slice(0, 300)}`);
  if (!after.mute || !same(after.rollView, before.rollView) || after.render !== 'on') throw new Error(`opened again: T1 muted ${after.mute}, the roll's view ${JSON.stringify(after.rollView)}, #render ${after.render}`);
  const told = (await messageNow(page)).text, resumed = await sentence(page, 'opened.resumed');
  if (!told.includes(resumed)) throw new Error(`the message says "${told}", nothing of "${resumed}"`);
  const fresh = await page.evaluate('[separator.S.history.past.length, separator.S.history.future.length, separator.S.chosen.length]');
  if (fresh.join() !== '0,0,0') throw new Error(`opened again: [steps back, steps forward, notes chosen] ${fresh}`);
  // the picture: the fixed and the deleted note in the first bars, T1 pale, the message
  await page.evaluate(PRESSABLE);
  await page.move(1595, 945);
  await context.shot('resumed');
});

step('a file whose last render is still good opens with Render off', async (page, context) => {
  await page.evaluate(`(async () => { await separator.openPath(${JSON.stringify(piece('sketch'))}); await separator.auto(); })()`);
  const targets = await targetIds(page);
  if ((await renderIs(page)) !== 'off' || targets.length === 0) throw new Error(`after auto-arrange: the targets ${targets}, #render ${await renderIs(page)}`);
  await page.evaluate(KEPT);
  await openedAnew(page, context, piece('sketch'));
  const again = await targetIds(page);
  if (!same(again, targets) || (await renderIs(page)) !== 'off') throw new Error(`opened again: the targets ${again} (were ${targets}), #render ${await renderIs(page)}`);
});

step('the result file saved from a piece opens with the work of the piece', async (page) => {
  const result = await savedResult(page, 'kept_sep.mid');
  const before = await page.evaluate(WORK);
  await page.evaluate(KEPT);
  await page.evaluate(`separator.openPath(${JSON.stringify(result)})`);
  const after = await page.evaluate(WORK);
  const earlier = await page.evaluate('separator.S.doc.tracks.filter((track) => track.madeHere).map((track) => separator.S.project.sources[track.id].removed)');
  if (!alike(after, before)) throw new Error(`the result file opens with the targets ${JSON.stringify(after.targets.map((target) => target.id))} and ${Object.keys(after.placement).length} notes placed, not the piece's ${JSON.stringify(before.targets.map((target) => target.id))} and ${Object.keys(before.placement).length}`);
  if (earlier.length < 2 || earlier.some((removed) => !removed)) throw new Error(`the earlier result tracks of the result file (removed?): ${earlier}`);
  if ((await renderIs(page)) !== 'off') throw new Error('#render is on: the result file does not give the key of the piece\'s last render');
  const told = (await messageNow(page)).text;
  if (!told.includes(await sentence(page, 'opened.resumed'))) throw new Error(`the message says "${told}"`);
});

step('what is kept while the result file is open still fits the piece it was saved from', async (page) => {
  const result = await savedResult(page, 'kept_sep.mid');
  await page.evaluate(KEPT);
  await page.evaluate(`separator.openPath(${JSON.stringify(result)})`);
  // an earlier result track taken back into the work and rendered with the rest, and divisi 3
  const taken = await page.evaluate(`(async () => {
    const { setSource } = await import('/state.js');
    const S = separator.S, earlier = S.doc.tracks.find((track) => track.madeHere).id;
    S.project = setSource(S.project, earlier, { removed: false });
    separator.refresh();
    await separator.render();
    return { earlier, placed: Object.keys(S.project.placement).filter((id) => id.startsWith(earlier + ':')).length };
  })()`);
  if (taken.placed === 0) throw new Error(`the earlier result track ${taken.earlier}, taken back, has no note placed`);
  await page.evaluate(typed('#divisi', 3));
  const work = await page.evaluate(WORK);
  await page.evaluate(KEPT);
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  const back = await page.evaluate(WORK), told = (await messageNow(page)).text;
  if (!told.includes(await sentence(page, 'opened.resumed')) || told.includes(await sentence(page, 'opened.lost'))) throw new Error(`the piece opened again says "${told}"`);
  const own = (placement) => Object.fromEntries(Object.entries(placement).filter(([id]) => !id.startsWith(taken.earlier + ':')));
  if (back.divisi !== 3 || !alike(back.targets, work.targets) || !alike(back.placement, own(work.placement))) {
    throw new Error(`the piece opened again: divisi ${back.divisi}, the targets ${JSON.stringify(back.targets.map((target) => target.id))}, ${Object.keys(back.placement).length} notes placed of the ${Object.keys(own(work.placement)).length} of its own`);
  }
});

step('another file opens as it is, and the first one keeps its work', async (page) => {
  await page.evaluate(`(async () => { await separator.openPath(${JSON.stringify(piece('sketch'))}); await separator.auto(); })()`);
  const targets = await targetIds(page);
  await page.evaluate(KEPT);
  // T1 muted, and the other file opened at once: what was not kept yet goes before it opens
  await page.click(`[data-key="t:${targets[0]}"] .mute`);
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketchTwo'))})`);
  const two = { targets: await targetIds(page), message: (await messageNow(page)).text };
  const resumed = await sentence(page, 'opened.resumed'), lost = await sentence(page, 'opened.lost');
  if (two.targets.length || two.message.includes(resumed) || two.message.includes(lost)) throw new Error(`the other file opens with the targets ${two.targets}, saying "${two.message}"`);
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  const one = { targets: await targetIds(page), mute: await mixed(page, `t:${targets[0]}`, 'mute'), message: (await messageNow(page)).text };
  if (!same(one.targets, targets) || !one.mute || !one.message.includes(resumed)) throw new Error(`the first file again: the targets ${one.targets} (were ${targets}), T1 muted ${one.mute}, the message "${one.message}"`);
});

step('start over gives the file as it first opens, and Ctrl+Z gives the work back', async (page, context) => {
  const notes = await handStart(page);
  const targets = await targetIds(page), source = await page.evaluate('separator.S.doc.tracks[0].id');
  if (!(await page.evaluate(on('start-over')))) throw new Error('#start-over is off with a file open');
  const note = notes.find((one) => onOne(one) && one.targets[0] !== targets[1]);
  await chooseOnly(page, note);
  await page.key('Digit2');
  await page.evaluate(typed(ownSelect(targets[0], 'divisi'), 2));
  await page.click(`[data-key="s:${source}"] .mute`);
  const before = { work: await page.evaluate(WORK), render: await renderIs(page), steps: await page.evaluate('separator.S.history.past.length') };
  await page.click('#start-over');
  await page.evaluate(`(async () => { ${settled}; })()`);
  const fresh = await page.evaluate(`({ ...${WORK}, chosen: separator.S.chosen.length, rendered: separator.S.rendered, steps: separator.S.history.past.length,
                                       mute: separator.S.mix['s:${source}']?.mute ?? false, message: document.getElementById('message').textContent })`);
  const started = await sentence(page, 'started-over');
  if (fresh.targets.length || Object.keys(fresh.manual).length || Object.keys(fresh.placement).length || fresh.rendered !== null || fresh.chosen || fresh.steps !== before.steps + 1) {
    throw new Error(`after #start-over: ${fresh.targets.length} targets, ${Object.keys(fresh.manual).length} notes handled, ${Object.keys(fresh.placement).length} placed, rendered ${JSON.stringify(fresh.rendered)}, ${fresh.chosen} chosen, ${fresh.steps} steps back`);
  }
  if (!fresh.mute || fresh.message !== started) throw new Error(`after #start-over: S1 muted ${fresh.mute}, the message "${fresh.message}"`);
  await page.move(1595, 945);
  await context.shot('started-over');
  // Ctrl+Z: the work as it was, T1's own divisi too
  await page.key('KeyZ', { ctrl: true });
  const back = await page.evaluate(WORK);
  if (!alike(back, before.work) || (await renderIs(page)) !== before.render) throw new Error(`Ctrl+Z after #start-over: ${back.targets.length} targets, T1's divisi ${back.targets[0]?.divisi}, #render ${await renderIs(page)} (was ${before.render})`);
  // done again, and kept: the file opens as it first does (S1 still muted: that much is taken up again)
  await page.key('KeyZ', { ctrl: true, shift: true });
  await page.evaluate(KEPT);
  await openedAnew(page, context, piece('sketch'));
  const again = await page.evaluate(WORK);
  if (again.targets.length || Object.keys(again.manual).length || !(await mixed(page, `s:${source}`, 'mute'))) throw new Error(`opened again after #start-over: ${again.targets.length} targets, ${Object.keys(again.manual).length} notes handled, S1 muted ${await mixed(page, `s:${source}`, 'mute')}`);
  const resumed = await sentence(page, 'opened.resumed'), next = await sentence(page, 'opened.next');
  if (!(await messageNow(page)).text.includes(resumed)) throw new Error(`opened again after #start-over with S1 muted, the message says "${(await messageNow(page)).text}"`);
  // S1 heard again: what is kept is the file as it first opens, and it opens as new
  await page.click(`[data-key="s:${source}"] .mute`);
  await page.evaluate(KEPT);
  await openedAnew(page, context, piece('sketch'));
  const plain = (await messageNow(page)).text;
  if (plain.includes(resumed) || !plain.includes(next)) throw new Error(`opened again after #start-over and nothing else kept, the message says "${plain}"`);
});

step('a work state that no longer fits is dropped and said', async (page, context) => {
  await page.evaluate(`(async () => { await separator.openPath(${JSON.stringify(piece('sketch'))}); await separator.auto(); })()`);
  await page.evaluate(KEPT);
  const key = await page.evaluate('separator.S.session?.key ?? null');
  const kept = key && keptOf(key);
  if (!kept?.state?.targets?.length) throw new Error(`nothing with targets is kept for the sketch (key ${key})`);
  // a note fixed to a target that is not there
  kept.state.manual = { ...kept.state.manual, [Object.keys(kept.state.placement)[0]]: ['t99'] };
  fs.writeFileSync(keptFile(key), JSON.stringify(kept));
  await openedAnew(page, context, piece('sketch'));
  const seen = { work: await page.evaluate(WORK), message: (await messageNow(page)).text };
  const lost = await sentence(page, 'opened.lost'), resumed = await sentence(page, 'opened.resumed');
  if (seen.work.targets.length || Object.keys(seen.work.manual).length || !seen.message.includes(lost) || seen.message.includes(resumed)) {
    throw new Error(`opened with a kept state that does not fit: ${seen.work.targets.length} targets, ${Object.keys(seen.work.manual).length} notes handled, the message "${seen.message}"`);
  }
  // said once: the state the file opened with takes the place of the one that did not fit, which is set
  // aside as it was
  await page.evaluate(KEPT);
  const replaced = keptOf(key), unfit = keptFile(key).replace(/\.json$/, '.unfit.json');
  if (!fs.existsSync(unfit) || !alike(JSON.parse(fs.readFileSync(unfit, 'utf8')), kept)) throw new Error(`the state that did not fit is not set aside as it was in ${unfit}`);
  if (replaced?.count !== 1) throw new Error(`what takes its place is kept on the count ${replaced?.count}, not 1`);
  await openedAnew(page, context, piece('sketch'));
  const second = { work: await page.evaluate(WORK), message: (await messageNow(page)).text };
  if (second.message.includes(lost) || second.message.includes(resumed) || second.work.targets.length || JSON.stringify(replaced?.state ?? null).includes('t99')) {
    throw new Error(`opened a second time: ${second.work.targets.length} targets, the message "${second.message}", kept ${JSON.stringify(replaced).slice(0, 200)}`);
  }
  // the work after it is kept again
  await page.evaluate('separator.auto()');
  await page.evaluate(KEPT);
  const again = keptOf(key);
  if (!again?.state?.targets?.length || JSON.stringify(again.state.manual).includes('t99')) throw new Error(`after auto-arrange the kept state is ${JSON.stringify(again).slice(0, 200)}`);
  await openedAnew(page, context, piece('sketch'));
  if (!(await messageNow(page)).text.includes(resumed) || !(await targetIds(page)).length) throw new Error('the work kept after the state that did not fit is not taken up again');
});

step('work kept by a newer version of the program: the piece opens as new, says so, and nothing is sent for it', async (page, context) => {
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  const key = await page.evaluate('separator.S.session.key');
  // what a later version might keep: a field this one does not know, on its own count
  const newer = { version: 4, count: 7, name: 'mozart-k525-2.one.mid', state: { divisi: 3, laterField: true }, page: { laterPart: {} } };
  fs.mkdirSync(path.dirname(keptFile(key)), { recursive: true });
  fs.writeFileSync(keptFile(key), JSON.stringify(newer));
  const bytes = fs.readFileSync(keptFile(key));
  await openedAnew(page, context, piece('sketch'));
  const opened = { work: await page.evaluate(WORK), session: await page.evaluate('separator.S.session'), message: (await messageNow(page)).text };
  const said = await sentence(page, 'opened.newer'), next = await sentence(page, 'opened.next');
  if (opened.work.targets.length || opened.work.divisi !== 1 || opened.session !== null) throw new Error(`opened with work of a newer version: ${opened.work.targets.length} targets, divisi ${opened.work.divisi}, S.session ${JSON.stringify(opened.session)}`);
  if (!opened.message.includes(said) || !opened.message.includes(next) || opened.message.includes(await sentence(page, 'opened.resumed'))) throw new Error(`the message says "${opened.message}"`);
  await page.move(1595, 945);
  await context.shot('newer-version');
  // auto-arrange and a fix: no request keeps anything, and what is kept stays as it was, also as the page goes
  await page.evaluate(COUNT_REQUESTS);
  const notes = await page.evaluate(`(async () => { await separator.auto(); return ${PRESSABLE}; })()`);
  const targets = await targetIds(page);
  const note = notes.find((one) => onOne(one) && one.targets[0] !== targets[1]);
  await chooseOnly(page, note);
  await page.key('Digit2');
  await page.evaluate(KEPT);
  if (!same((await page.evaluate(noteNow(note.id))).manual, [targets[1]])) throw new Error('the fix was not done');
  if ((await asked(page, '/api/session')) !== 0) throw new Error(`${await asked(page, '/api/session')} saves of the work were sent`);
  await openedAnew(page, context, piece('sketch'));
  if (!fs.readFileSync(keptFile(key)).equals(bytes)) throw new Error(`what the newer version kept was changed: ${fs.readFileSync(keptFile(key), 'utf8').slice(0, 200)}`);
  if (fs.readdirSync(path.dirname(keptFile(key))).length !== 1) throw new Error(`the user's folder holds ${fs.readdirSync(path.dirname(keptFile(key)))}`);
});

// The sentence the server refuses a save of the work with, in a language: asked by the tool itself,
// with a count no save builds on (0, while something is kept): it stores nothing.
async function refusalOf(context, key, language) {
  const answer = await fetch(`${context.base}/api/session`, {
    method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Language': language },
    body: JSON.stringify({ key, name: 'stale.mid', state: {}, page: {}, count: 0 }),
  });
  if (answer.status !== 409) throw new Error(`a save on count 0 was answered ${answer.status}, not 409`);
  return (await answer.json()).error;
}

step('two pages on one piece: the one that opened it before the other kept its work is refused, says so once and keeps nothing more', async (page, context) => {
  const notes = await handStart(page);
  const targets = await targetIds(page);
  const [mine, more, third] = notes.filter((one) => onOne(one) && one.targets[0] !== targets[1]);
  // this page fixes a note to T2: kept
  await chooseOnly(page, mine);
  await page.key('Digit2');
  await page.evaluate(KEPT);
  const key = await page.evaluate('separator.S.session.key');
  const first = keptOf(key);
  if (!same(first?.state.manual[mine.id], [targets[1]])) throw new Error(`the fix is not kept: ${JSON.stringify(first?.state.manual)}`);
  // a second page (a browser of its own) opens the piece, takes up that fix, mutes T1: kept on the count after it
  const other = await openPage(`${context.base}/`);
  let theirs;
  try {
    await other.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
    const took = await other.evaluate(`separator.S.project.manual[${JSON.stringify(mine.id)}] ?? null`);
    if (!same(took, [targets[1]])) throw new Error(`the second page opens the piece with ${mine.id} fixed to ${JSON.stringify(took)}`);
    await other.click(`[data-key="t:${targets[0]}"] .mute`);
    await other.evaluate(KEPT);
    theirs = keptOf(key);
    if (!theirs?.page.mix[`t:${targets[0]}`]?.mute || theirs.count !== first.count + 1) throw new Error(`what the second page kept: count ${theirs?.count} (was ${first.count}), the mix ${JSON.stringify(theirs?.page.mix)}`);
  } finally {
    await other.close();
  }
  const theirBytes = fs.readFileSync(keptFile(key));
  // this page's next change is refused: the message line says the server's sentence, nothing is stored
  const complained = page.complaints.length;
  await page.evaluate(COUNT_REQUESTS);
  await chooseOnly(page, more);
  await page.key('Digit2');
  await page.evaluate(KEPT);
  const refusal = await refusalOf(context, key, await page.evaluate("document.getElementById('language').value"));
  const told = await messageNow(page);
  if (told.text !== refusal || told.kind !== 'bad') throw new Error(`after the refusal the message says "${told.text}" (${told.kind}), not "${refusal}"`);
  if ((await page.evaluate('separator.S.session')) !== null || (await asked(page, '/api/session')) !== 1) throw new Error(`after the refusal S.session is ${JSON.stringify(await page.evaluate('separator.S.session'))}, ${await asked(page, '/api/session')} saves were sent`);
  if (!fs.readFileSync(keptFile(key)).equals(theirBytes)) throw new Error('the refused save changed what is kept');
  // a further change sends nothing, and the message line is the hand's: the refusal was said once
  await chooseOnly(page, third);
  await page.key('Digit2');
  await page.evaluate(KEPT);
  if ((await asked(page, '/api/session')) !== 1) throw new Error(`a change after the refusal sent ${(await asked(page, '/api/session')) - 1} more saves`);
  const after = (await messageNow(page)).text, fixed = await handSaid(page, 'fix', 1, 'T2', await outOfRangeNow(page, [third.id]));
  if (after !== fixed) throw new Error(`a change after the refusal: the message says "${after}", not "${fixed}"`);
  // the work on this page is all there, and its result file is saved as ever
  const work = await page.evaluate(WORK);
  if (![mine, more, third].every((one) => same(work.manual[one.id], [targets[1]]))) throw new Error(`the work on the page after the refusal: ${JSON.stringify([mine, more, third].map((one) => work.manual[one.id]))}`);
  const folder = `${scratch}/kept`;
  fs.mkdirSync(folder, { recursive: true });
  if (await page.evaluate("document.getElementById('incremental').checked")) await page.click('#incremental');
  await page.evaluate(typed('#save-folder', folder));
  await page.evaluate(typed('#save-name', 'refused_sep.mid'));
  await pressSave(page);
  if (!fs.existsSync(`${folder}/refused_sep.mid`)) throw new Error(`the result file was not saved after the refusal: the message says "${(await messageNow(page)).text}"`);
  // the page loaded anew sends nothing as it goes; the piece opened again shows what the other page kept
  await openedAnew(page, context, piece('sketch'));
  if (!fs.readFileSync(keptFile(key)).equals(theirBytes)) throw new Error('leaving the page changed what is kept');
  const again = { work: await page.evaluate(WORK), mute: await mixed(page, `t:${targets[0]}`, 'mute'), message: (await messageNow(page)).text };
  if (!again.mute || !same(again.work.manual[mine.id], [targets[1]]) || more.id in again.work.manual || third.id in again.work.manual) {
    throw new Error(`opened again: T1 muted ${again.mute}, ${mine.id} ${JSON.stringify(again.work.manual[mine.id])}, ${more.id} ${JSON.stringify(again.work.manual[more.id])}, ${third.id} ${JSON.stringify(again.work.manual[third.id])}`);
  }
  if (!again.message.includes(await sentence(page, 'opened.resumed'))) throw new Error(`opened again the message says "${again.message}"`);
  // (the browser logs the refused save, answered 409, as an error: that one is expected)
  const others = page.complaints.splice(complained).filter((complaint) => !/status of 409/.test(complaint));
  if (others.length) throw new Error(`the page complained:\n  ${others.join('\n  ')}`);
});

step('keeping the work never holds up the hand', async (page, context) => {
  await page.evaluate(`(async () => { await separator.openPath(${JSON.stringify(piece('coriolan'))}); await separator.auto(); })()`);
  await page.click('#zoom-fit');
  const targets = await targetIds(page);
  const { count, other } = await page.evaluate(`(() => {
    const ids = separator.roll.shown().results.map((note) => note.id);
    separator.choose(ids);
    // (when the page begins to hear each key, and when it is done with it: the change is made then)
    window.keyTimes = { from: [], to: [] };
    window.addEventListener('keydown', () => window.keyTimes.from.push(performance.now()), { capture: true });
    window.addEventListener('keydown', () => window.keyTimes.to.push(performance.now()));
    return { count: ids.length, other: ids[Math.floor(ids.length / 2)] };
  })()`);
  // every note fixed to T1, and at once one of them chosen alone and fixed to T2
  const began = Date.now();
  await page.key('Digit1');
  await page.evaluate(`separator.choose([${JSON.stringify(other)}])`);
  await page.key('Digit2');
  const took = Date.now() - began, times = await page.evaluate('window.keyTimes');
  const apart = times.from[1] - times.to[0], inPage = times.to[0] - times.from[0];
  const handled = `(async () => {
    const { manualOf } = await import('/state.js'), S = separator.S;
    return { fixed: manualOf(S.project, 'fixed').length, other: S.project.manual[${JSON.stringify(other)}], first: Object.values(S.project.manual).filter((ids) => ids.length === 1 && ids[0] === ${JSON.stringify(targets[0])}).length, busy: S.busy };
  })()`;
  const seen = await page.evaluate(handled);
  console.log(`  (${count} notes fixed to T1 in ${inPage.toFixed(0)} ms in the page, then one of them to T2 ${apart.toFixed(0)} ms later; both done ${took} ms after the first key, its pauses included)`);
  if (apart >= 500 || inPage >= 1000) throw new Error(`the first key took ${inPage} ms in the page, and the second came ${apart} ms after it, not within the half second`);
  if (seen.fixed !== count || !same(seen.other, [targets[1]]) || seen.first !== count - 1 || seen.busy !== null) throw new Error(`after the two keys: ${JSON.stringify(seen)}`);
  // kept as one: the newest
  await page.evaluate(KEPT);
  const kept = keptOf(await page.evaluate('separator.S.session.key'));
  if (!kept || Object.keys(kept.state.manual).length !== count || !same(kept.state.manual[other], [targets[1]])) throw new Error(`what is kept: ${kept ? Object.keys(kept.state.manual).length : 'nothing'} notes handled, ${other} ${JSON.stringify(kept?.state.manual[other])}`);
  // a server that cannot keep the work: the message says so once, and the hand goes on
  const undo = await page.beforeEveryLoad(`(() => {
    const fetched = window.fetch;
    window.fetch = (address, ...rest) => (String(address) === '/api/session'
      ? Promise.resolve(new Response('{}', { status: 500, headers: { 'Content-Type': 'application/json' } })) : fetched(address, ...rest));
  })()`);
  try {
    await page.go(`${context.base}/`);
    const notes = await handStart(page);
    const ids = await targetIds(page);
    const [one, two] = notes.filter((note) => onOne(note) && note.targets[0] !== ids[1]);
    await page.evaluate(KEPT);
    const failed = await sentence(page, 'session.failed');
    if ((await messageNow(page)).text !== failed) throw new Error(`after auto-arrange could not be kept the message says "${(await messageNow(page)).text}"`);
    await chooseOnly(page, one);
    await page.key('Digit2');
    await page.evaluate(KEPT);
    const after = { manual: (await page.evaluate(noteNow(one.id))).manual, message: (await messageNow(page)).text };
    if (!same(after.manual, [ids[1]]) || after.message !== await handSaid(page, 'fix', 1, 'T2', await outOfRangeNow(page, [one.id]))) throw new Error(`a fix when the work cannot be kept: ${JSON.stringify(after)}`);
    await chooseOnly(page, two);
    await page.key('Digit2');
    if (!same((await page.evaluate(noteNow(two.id))).manual, [ids[1]])) throw new Error('the second fix when the work cannot be kept was not done');
  } finally {
    await undo();
    await page.go(`${context.base}/`);
  }
});

step('the save name left empty stays empty when incremental is switched on; Enter leaves the field', async (page) => {
  await page.evaluate(`(async () => { await separator.openPath(${JSON.stringify(piece('sketch'))}); await separator.auto(); })()`);
  if (await page.evaluate("document.getElementById('incremental').checked")) await page.click('#incremental');
  await page.evaluate(typed('#save-name', ''));
  await page.click('#incremental');
  const name = await page.evaluate("document.getElementById('save-name').value");
  await page.click('#incremental');
  if (name !== '') throw new Error(`incremental switched on with no name puts "${name}" into the field`);
  // Enter in the name or the folder leaves the field, and saves nothing
  await page.evaluate(COUNT_REQUESTS);
  await page.evaluate(typed('#save-name', 'fields.mid'));
  await page.evaluate(typed('#save-folder', saveInto()));
  for (const id of ['save-name', 'save-folder']) {
    await page.evaluate(`document.getElementById('${id}').focus()`);
    await page.key('Enter');
    const focused = await page.evaluate('document.activeElement?.id ?? ""');
    if (focused === id) throw new Error(`Enter leaves the focus in #${id}`);
  }
  if ((await asked(page, '/api/save')) !== 0) throw new Error('Enter in a field of the save saved');
  // while a save runs the name and the folder are off
  await page.evaluate('separator.api.answerDelay = 1500');
  let off;
  try {
    await page.click('#save');
    off = await page.evaluate("[document.getElementById('save-name').disabled, document.getElementById('save-folder').disabled, separator.S.busy]");
    await page.evaluate(`(async () => { ${settled}; })()`);
  } finally {
    await page.evaluate('separator.api.answerDelay = 0');
  }
  const after = await page.evaluate("[document.getElementById('save-name').disabled, document.getElementById('save-folder').disabled]");
  if (off.join() !== 'true,true,save' || after.join() !== 'false,false') throw new Error(`[name off, folder off, busy] while the save runs ${off}, after it ${after}`);
});

step('an open refused because the work kept for the piece cannot be read names the file it is kept in, and opens nothing', async (page) => {
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  const key = await page.evaluate('separator.S.session.key');
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketchTwo'))})`);
  // a folder where the sketch's kept work would be: the server cannot read it
  fs.mkdirSync(keptFile(key), { recursive: true });
  try {
    await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
    const seen = { ...(await messageNow(page)), file: await page.evaluate('separator.S.file.name'), busy: await page.evaluate('separator.S.busy') };
    const said = seen.text.replaceAll('\\', '/').toLowerCase();
    if (seen.kind !== 'bad' || !said.includes(keptFile(key).toLowerCase()) || seen.file !== 'mozart-k525-2.two.mid' || seen.busy !== null) throw new Error(`the open refused: ${JSON.stringify(seen)}`);
    // (the piece and the file its work is kept in are never named alike)
    if (['이 파일', 'this file', 'このファイル'].some((words) => seen.text.includes(words))) throw new Error(`the sentence speaks of "this file": "${seen.text}"`);
  } finally {
    fs.rmSync(keptFile(key), { recursive: true, force: true });
  }
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  if ((await page.evaluate('separator.S.file.name')) !== 'mozart-k525-2.one.mid') throw new Error(`with the obstacle gone the piece does not open: ${(await messageNow(page)).text}`);
});

step('start over says what it does while it runs, and an answer of what is no music asked before it does not undo it', async (page) => {
  await page.evaluate(`(async () => { await separator.openPath(${JSON.stringify(piece('sketch'))}); await separator.auto(); })()`);
  const source = await page.evaluate('separator.S.doc.tracks[0].id');
  // the notes that are no music asked again (the source's instrument changed), their answer held back
  await page.evaluate(`(() => {
    window.beforeHold = window.fetch;
    window.asideAnswered = false;
    window.fetch = (address, ...rest) => (String(address) === '/api/aside'
      ? new Promise((resolve) => setTimeout(resolve, 2000)).then(() => window.beforeHold(address, ...rest)).finally(() => { window.asideAnswered = true; })
      : window.beforeHold(address, ...rest));
  })()`);
  let running, fresh, after;
  try {
    await page.evaluate(typed(`[data-key="s:${source}"] select.instrument`, 'vn1'));
    await page.evaluate('separator.api.answerDelay = 600');
    await page.click('#start-over');
    running = { ...(await messageNow(page)), busy: await page.evaluate('separator.S.busy') };
    await page.evaluate(`(async () => { ${settled}; separator.api.answerDelay = 0; window.freshAside = separator.S.aside; })()`);
    fresh = await page.evaluate('({ instrument: separator.S.project.sources[' + JSON.stringify(source) + '].instrument, answered: window.asideAnswered })');
    after = await page.evaluate(`(async () => {
      for (let tries = 0; !window.asideAnswered && tries < 50; tries++) await pause(0.1);
      await pause(0.3);
      return { answered: window.asideAnswered, same: separator.S.aside === window.freshAside };
    })()`);
  } finally {
    await page.evaluate('(() => { separator.api.answerDelay = 0; window.fetch = window.beforeHold; })()');
  }
  const runningSentence = await sentence(page, 'start-over.running');
  if (running.text !== runningSentence || running.busy === null) throw new Error(`while start over runs the message says "${running.text}" (busy ${running.busy}), not "${runningSentence}"`);
  if (fresh.answered || fresh.instrument === 'vn1') throw new Error(`the start over did not come before the held answer: ${JSON.stringify(fresh)}`);
  if (!after.answered || !after.same) throw new Error(`the answer held back came (${after.answered}) and the notes that are no music of the start over were ${after.same ? 'kept' : 'replaced'}`);
});

step('a save that fails once is sent again when the page is loaded anew, or when another file opens', async (page, context) => {
  await page.evaluate(`(async () => { await separator.openPath(${JSON.stringify(piece('sketch'))}); await separator.auto(); })()`);
  const targets = await targetIds(page);
  await page.evaluate(KEPT);
  // the next save of the work fails, the one after it goes through
  const failOnce = `(() => {
    const through = window.fetch;
    let failed = false;
    window.fetch = (address, ...rest) => {
      if (String(address) !== '/api/session' || failed) return through(address, ...rest);
      failed = true;
      return Promise.resolve(new Response('{}', { status: 500, headers: { 'Content-Type': 'application/json' } }));
    };
  })()`;
  const failed = await sentence(page, 'session.failed');
  for (const [place, leave] of [[0, () => openedAnew(page, context, piece('sketch'))],
                                [1, async () => { await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketchTwo'))})`); await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`); }]]) {
    await page.evaluate(failOnce);
    await page.click(`[data-key="t:${targets[place]}"] .mute`);
    await page.evaluate(KEPT);
    if ((await messageNow(page)).text !== failed) throw new Error(`T${place + 1} muted, its save failing: the message says "${(await messageNow(page)).text}"`);
    await leave();
    if (!(await mixed(page, `t:${targets[place]}`, 'mute'))) throw new Error(`T${place + 1} muted, its save failed, then ${place ? 'another file opened' : 'the page loaded anew'}: the sketch opens with T${place + 1} not muted`);
  }
});

step('after start over the sources are listened to, and Play sounds them', async (page) => {
  await page.evaluate(`(async () => { await separator.openPath(${JSON.stringify(piece('sketch'))}); await separator.auto(); })()`);
  const source = `s:${await page.evaluate('separator.S.doc.tracks[0].id')}`;
  if ((await listening(page)) !== 'false,true,false,true') throw new Error(`after auto-arrange the listen toggles are ${await listening(page)}`);
  await page.click('#start-over');
  await page.evaluate(`(async () => { ${settled}; })()`);
  const given = await page.evaluate(`({ gain: separator.player.state.gains[${JSON.stringify(source)}] ?? 0,
    notes: separator.player.tracks.find((track) => track.key === ${JSON.stringify(source)})?.notes.length ?? 0 })`);
  if ((await listening(page)) !== 'true,false,true,false' || !(given.gain > 0) || !(given.notes > 0)) throw new Error(`after start over: the listen toggles ${await listening(page)}, the player gives ${source} ${JSON.stringify(given)}`);
  await page.click('#play');
  const played = await page.evaluate(`(async () => {
    for (let tries = 0; !separator.player.playing && tries < 300; tries++) await pause(0.1);
    await pause(0.8);
    return { playing: separator.player.playing, begun: separator.player.state.begun[${JSON.stringify(source)}] ?? 0 };
  })()`);
  await page.click('#stop');
  if (!played.playing || !(played.begun > 0)) throw new Error(`Play after start over: ${JSON.stringify(played)}`);
  // taken back, the listen toggles stay as they are then
  await page.key('KeyZ', { ctrl: true });
  if ((await listening(page)) !== 'true,false,true,false' || !(await targetIds(page)).length) throw new Error(`start over taken back: the listen toggles ${await listening(page)}`);
});

step("a viola's clef set to treble and bass is kept with the work as version 3 and is there when the file opens again, Render off; kept work of version 2 has none", async (page, context) => {
  await page.evaluate(`(async () => { await separator.openPath(${JSON.stringify(piece('sketch'))}); await separator.auto(); })()`);
  const viola = await page.evaluate("separator.S.project.targets.find((target) => target.instrument === 'va')?.id ?? null");
  if (!viola) throw new Error('auto-arrange made no viola');
  const button = `[data-key="t:${viola}"] button.clef`;
  const clef = () => page.evaluate(`separator.score.staves().find((staff) => staff.key === 't:${viola}')?.clef`);
  await page.click(button);
  await page.evaluate(KEPT);
  const key = await page.evaluate('separator.S.session.key');
  const kept = keptOf(key);
  if (kept?.version !== 3 || JSON.stringify(kept.page.clefs) !== JSON.stringify({ [viola]: 'auto' })) throw new Error(`kept: version ${kept?.version}, clefs ${JSON.stringify(kept?.page?.clefs)}`);
  const was = await renderIs(page);
  await openedAnew(page, context, piece('sketch'));
  const again = { clefs: await page.evaluate('separator.S.clefs'), pressed: await page.evaluate(`document.querySelector('${button}')?.getAttribute('aria-pressed')`), render: await renderIs(page) };
  if (JSON.stringify(again.clefs) !== JSON.stringify({ [viola]: 'auto' }) || again.pressed !== 'true' || again.render !== 'off' || was !== 'off') throw new Error(`opened again: ${JSON.stringify(again)}, Render was ${was}`);
  // (read at the first zoom of the staves: the staff's clef as the score lists it)
  for (let times = 0; times < 7; times++) await page.click('#zoom-in');
  await page.evaluate('pause(0.3)');
  if ((await clef()) !== null) throw new Error(`opened again, the viola's staff is in the clef ${await clef()}`);
  // work kept by version 2 has no clefs: read as it is, every staff in its own clef; the next save writes version 3
  const old = { ...keptOf(key), version: 2 };
  delete old.page.clefs;
  fs.writeFileSync(keptFile(key), JSON.stringify(old));
  await openedAnew(page, context, piece('sketch'));
  const old2 = { clefs: await page.evaluate('separator.S.clefs'), kept: await page.evaluate('separator.S.session.count'), targets: await page.evaluate('separator.S.project.targets.length') };
  if (JSON.stringify(old2.clefs) !== '{}' || old2.targets === 0 || !(old2.kept > 0)) throw new Error(`work of version 2 opened: ${JSON.stringify(old2)}`);
  await page.click(button);
  await page.evaluate(KEPT);
  if (keptOf(key).version !== 3 || JSON.stringify(keptOf(key).page.clefs) !== JSON.stringify({ [viola]: 'auto' })) throw new Error(`after a press on work of version 2: ${JSON.stringify(keptOf(key))}`);
});

step('with the work kept, still no element has a title attribute, and the page has complained of nothing', async (page) => {
  const titled = await page.evaluate('document.querySelectorAll("[title]").length');
  if (titled !== 0) throw new Error(`${titled} elements have a title attribute`);
  const others = page.complaints.filter((complaint) => !/status of 400/.test(complaint));
  if (others.length) throw new Error(`the page complained:\n  ${others.join('\n  ')}`);
});
}
