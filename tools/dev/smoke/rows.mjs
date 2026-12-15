// The rows' controls, the settings, Render and auto-arrange.

import { settled, LOOK, on, renderIs, typed, COUNT_REQUESTS, asked, sentence, dropped, pedalledMidi } from './helpers.mjs';

export default function (step, ctx) {
const { piece } = ctx;

step('auto-arrange lays the notes of the sketch on target tracks, and Render goes off', async (page, context) => {
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  if ((await renderIs(page)) !== 'on') throw new Error('#render is off on a file just opened');
  const pedal = await sentence(page, 'opened.pedal');
  if ((await page.evaluate('document.getElementById("message").textContent')).includes(pedal)) throw new Error('the sketch has no pedal, yet the message speaks of it');
  const seen = await page.evaluate(`(async () => {
    await separator.auto();
    const { playing } = await import('/state.js');
    const S = separator.S;
    return { rows: document.querySelectorAll('#tracks .row.target').length, targets: S.project.targets.length,
             numbers: [...document.querySelectorAll('#tracks .row.target .number')].map((number) => number.textContent),
             placed: Object.keys(S.project.placement).length, playing: playing(S.doc, S.project, S.aside).length,
             render: document.getElementById('render').disabled, message: document.getElementById('message').textContent };
  })()`);
  if (seen.rows < 4 || seen.rows !== seen.targets) throw new Error(`${seen.rows} target rows for ${seen.targets} targets`);
  if (seen.numbers.join() !== seen.numbers.map((number, place) => `T${place + 1}`).join()) throw new Error(`the target rows are numbered ${seen.numbers.join(', ')}`);
  if (seen.placed !== seen.playing) throw new Error(`${seen.placed} notes placed of the ${seen.playing} computed`);
  if (!seen.render) throw new Error('#render is still on after auto-arrange');
  if (!seen.message.includes('other') && !seen.message.includes(String(seen.targets))) throw new Error(`#message says "${seen.message}"`);
  await context.shot('sketch-auto');
});

step("a target's mix goes with the target: one added in its place begins as new, one a render keeps keeps its own", async (page) => {
  const seen = await page.evaluate(`(async () => {
    const S = separator.S;
    const mute = (id) => document.querySelector('[data-key="t:' + id + '"] .mute');
    const other = S.project.targets.find((target) => target.instrument === 'other' && target.auto);
    const first = S.project.targets[0];
    mute(other.id).click();
    mute(first.id).click();
    const divisi = document.getElementById('divisi');
    divisi.value = '4';
    divisi.dispatchEvent(new Event('change'));
    await separator.render(); // (with divisi 4 every note has a seat: the automatic other goes)
    const dropped = !S.project.targets.some((target) => target.id === other.id);
    document.getElementById('add-target').click();
    const added = S.project.targets[S.project.targets.length - 1];
    return { other: other.id, dropped, added: added.id, pressed: mute(added.id).getAttribute('aria-pressed'), entry: S.mix['t:' + added.id] ?? null,
             first: mute(first.id).getAttribute('aria-pressed'), firstEntry: S.mix['t:' + first.id] ?? null };
  })()`);
  if (!seen.dropped || seen.added !== seen.other) throw new Error(`the automatic other ${seen.other} was ${seen.dropped ? '' : 'not '}dropped, the new target is ${seen.added}`);
  if (seen.pressed !== 'false' || seen.entry !== null) throw new Error(`the new target ${seen.added} begins with M ${seen.pressed} and the mix ${JSON.stringify(seen.entry)}`);
  if (seen.first !== 'true' || seen.firstEntry?.mute !== true) throw new Error(`the first target, kept by the render, lost its mute: M ${seen.first}, ${JSON.stringify(seen.firstEntry)}`);
  // the same when a muted target is removed by its × and another is added in its place
  const again = await page.evaluate(`(() => {
    const S = separator.S;
    document.querySelector('[data-key="t:${seen.added}"] .mute').click();
    document.querySelector('[data-key="t:${seen.added}"] .remove').click();
    document.getElementById('add-target').click();
    const added = S.project.targets[S.project.targets.length - 1];
    return { added: added.id, pressed: document.querySelector('[data-key="t:' + added.id + '"] .mute').getAttribute('aria-pressed'), entry: S.mix['t:' + added.id] ?? null };
  })()`);
  if (again.added !== seen.added || again.pressed !== 'false' || again.entry !== null) throw new Error(`after × and +: ${JSON.stringify(again)}`);
  // (back to the state after auto-arrange)
  await page.evaluate(`(async () => {
    const S = separator.S;
    document.querySelector('[data-key="t:' + S.project.targets[0].id + '"] .mute').click();
    document.querySelector('[data-key="t:${seen.added}"] .remove').click();
    const divisi = document.getElementById('divisi');
    divisi.value = '1';
    divisi.dispatchEvent(new Event('change'));
    await separator.auto();
  })()`);
});

step('divisi, doubling and pedal switch Render on, and off again when undone', async (page) => {
  const divisi = async (value) => {
    await page.evaluate(typed('#divisi', value));
    return page.evaluate('[separator.S.project.divisi, document.getElementById("divisi").value]');
  };
  let seen = await divisi(2);
  if (seen[0] !== 2 || (await renderIs(page)) !== 'on') throw new Error(`divisi 2: ${seen}, #render ${await renderIs(page)}`);
  seen = await divisi(1);
  if (seen[0] !== 1 || (await renderIs(page)) !== 'off') throw new Error(`divisi back to 1: ${seen}, #render ${await renderIs(page)}`);
  seen = await divisi(0);
  if (seen[0] !== 1 || seen[1] !== '1' || (await renderIs(page)) !== 'off') throw new Error(`divisi 0 is taken as ${seen}, #render ${await renderIs(page)}`);
  for (const id of ['pedal', 'doubling']) {
    const look = `[separator.S.project.${id}, document.getElementById('${id}').getAttribute('aria-pressed'), document.activeElement === document.getElementById('${id}')]`;
    await page.click(`#${id}`);
    const pressed = await page.evaluate(look);
    if (pressed.join() !== 'true,true,false' || (await renderIs(page)) !== 'on') throw new Error(`#${id} pressed: [state, aria-pressed, focused] ${pressed}, #render ${await renderIs(page)}`);
    await page.click(`#${id}`);
    const released = await page.evaluate(look);
    if (released.join() !== 'false,false,false' || (await renderIs(page)) !== 'off') throw new Error(`#${id} again: ${released}, #render ${await renderIs(page)}`);
  }
});

step("a target's instrument is chosen in its row, other only where no other target has it", async (page) => {
  const seen = await page.evaluate(`(() => {
    const S = separator.S;
    const choices = (id) => [...document.querySelectorAll('[data-key="t:' + id + '"] select.instrument option')].map((option) => option.value).join();
    const other = S.project.targets.find((target) => target.instrument === 'other');
    const first = S.project.targets.find((target) => target.instrument !== 'other');
    return { other: other && choices(other.id), first: choices(first.id), id: first.id };
  })()`);
  if (!seen.other?.includes('other')) throw new Error(`the other target offers ${seen.other}`);
  if (seen.first !== 'vn1,vn2,va,vc,cb') throw new Error(`a target beside the other target offers ${seen.first}`);
  await page.evaluate(typed(`[data-key="t:${seen.id}"] select.instrument`, 'vc'));
  const changed = await page.evaluate(`[separator.S.project.targets.find((target) => target.id === '${seen.id}').instrument,
                                         document.querySelector('[data-key="t:${seen.id}"] .name').textContent]`);
  if (changed[0] !== 'vc' || !changed[1].startsWith('Cello') || (await renderIs(page)) !== 'on') throw new Error(`after choosing cello: ${changed}, #render ${await renderIs(page)}`);
  await page.evaluate('separator.render()');
  if ((await renderIs(page)) !== 'off') throw new Error('#render is still on after a render');
});

step('a target is added at the bottom; an empty one goes without a render, one with notes renders once', async (page, context) => {
  await page.evaluate(COUNT_REQUESTS);
  const count = await page.evaluate('separator.S.project.targets.length');
  await page.click('#add-target');
  const added = await page.evaluate(`(() => {
    const rows = [...document.querySelectorAll('#tracks .row.target')];
    const last = rows[rows.length - 1];
    return { rows: rows.length, number: last.querySelector('.number').textContent, key: last.dataset.key,
             target: separator.S.project.targets[separator.S.project.targets.length - 1] };
  })()`);
  if (added.rows !== count + 1 || added.number !== `T${count + 1}` || added.target.instrument !== 'vn1') throw new Error(`after +: ${JSON.stringify(added)}`);
  if ((await renderIs(page)) !== 'on') throw new Error('#render is off with a target added');
  await page.click(`[data-key="${added.key}"] .remove`);
  const gone = await page.evaluate(`[document.querySelectorAll('#tracks .row.target').length, !!document.querySelector('[data-key="${added.key}"]')]`);
  if (gone[0] !== count || gone[1] || (await asked(page, '/api/render')) !== 0) throw new Error(`after the empty target's ×: ${gone}, ${await asked(page, '/api/render')} renders`);
  if ((await renderIs(page)) !== 'off') throw new Error('#render is on with the empty target gone again');
  const full = await page.evaluate(`separator.S.project.targets.find((target) => target.instrument !== 'other' && Object.values(separator.S.project.placement).some((ids) => ids.includes(target.id))).id`);
  await page.click(`[data-key="t:${full}"] .remove`);
  await page.evaluate(`(async () => { ${settled}; })()`);
  const after = await page.evaluate(`({ renders: window.asked.filter((one) => one === '/api/render').length, row: !!document.querySelector('[data-key="t:${full}"]'),
                                       placed: Object.values(separator.S.project.placement).some((ids) => ids.includes('${full}')),
                                       targets: separator.S.project.targets.map((target) => target.id) })`);
  if (after.renders !== 1 || after.row || after.placed || after.targets.includes(full)) throw new Error(`after the × of ${full}, which had notes: ${JSON.stringify(after)}`);
  if ((await renderIs(page)) !== 'off') throw new Error('#render is on after the render that the removal ran');
  await context.shot('sketch-target-removed');
});

step("a source's use, its ×, and the panel of source tracks", async (page, context) => {
  const id = await page.evaluate('separator.S.doc.tracks[0].id');
  const row = `[data-key="s:${id}"]`;
  await page.evaluate(COUNT_REQUESTS);
  await page.click(`${row} .use`);
  const unused = await page.evaluate(`[document.querySelector('${row}').classList.contains('unused'), separator.S.project.sources['${id}'].use,
                                        document.querySelector('${row} .use').getAttribute('aria-pressed'), document.activeElement === document.querySelector('${row} .use')]`);
  if (unused.join() !== 'true,false,false,false' || (await renderIs(page)) !== 'on') throw new Error(`use off: [faded, use, aria-pressed, focused] ${unused}, #render ${await renderIs(page)}`);
  await context.shot('sketch-source-unused');
  await page.click(`${row} .use`);
  if ((await page.evaluate(`document.querySelector('${row}').classList.contains('unused')`)) || (await renderIs(page)) !== 'off') throw new Error('use on again: the row is still faded or #render on');
  await page.click(`${row} .remove`);
  if ((await page.evaluate(`!!document.querySelector('${row}')`)) || (await renderIs(page)) !== 'on') throw new Error(`after ×: the row is ${await page.evaluate(`!!document.querySelector('${row}')`) ? 'there' : 'gone'}, #render ${await renderIs(page)}`);
  await page.click('#manage');
  const listed = await page.evaluate(`[!document.getElementById('manage-panel').hidden, document.querySelector('#manage-panel input.shown[data-id="${id}"]')?.checked]`);
  if (listed.join() !== 'true,false') throw new Error(`#manage-panel: [shown, the track's box checked] ${listed}`);
  await context.shot('sketch-manage-panel');
  await page.click(`#manage-panel input.shown[data-id="${id}"]`);
  if (!(await page.evaluate(`!!document.querySelector('${row}')`)) || (await renderIs(page)) !== 'off') throw new Error(`checked again: the row is not back or #render is on`);
  // sifting key switches out again is asked of the server
  await page.click(`#manage-panel input.sift[data-id="${id}"]`);
  await page.evaluate(`(async () => { for (let tries = 0; window.asked.filter((one) => one === '/api/aside').length === 0 && tries < 50; tries++) await pause(0.1); await pause(0.2); })()`);
  const sifted = await page.evaluate(`[separator.S.project.sources['${id}'].sift, document.activeElement?.tagName]`);
  if (sifted[0] !== false || (await asked(page, '/api/aside')) !== 1 || (await renderIs(page)) !== 'on') throw new Error(`sift off: ${sifted}, ${await asked(page, '/api/aside')} asides, #render ${await renderIs(page)}`);
  if (sifted[1] === 'INPUT') throw new Error('the checkbox keeps the focus');
  await page.click(`#manage-panel input.sift[data-id="${id}"]`);
  await page.key('Escape');
  if (!(await page.evaluate(`document.getElementById('manage-panel').hidden`))) throw new Error('Escape leaves #manage-panel open');
  await page.evaluate(`(async () => { await pause(0.3); })()`);
  if ((await renderIs(page)) !== 'off') throw new Error('#render is on with everything as it was');
});

step('the ranges panel takes pitch names, refuses a lowest above the highest, and goes back to the defaults', async (page, context) => {
  await page.click('#ranges');
  const field = (end) => `#ranges-panel input[data-instrument="vn1"][data-end="${end}"]`;
  const shown = await page.evaluate(`[!document.getElementById('ranges-panel').hidden, document.querySelectorAll('#ranges-panel input[data-end]').length,
                                       document.querySelector('${field('low')}').value, document.querySelector('${field('high')}').value]`);
  if (shown.join() !== 'true,10,G3,G7') throw new Error(`#ranges-panel: [open, fields, vn1's lowest and highest] ${shown}`);
  await page.evaluate(typed(field('high'), 'C5'));
  const high = await page.evaluate(`[separator.S.project.ranges.vn1.join('-'), document.querySelector('${field('high')}').classList.contains('bad')]`);
  if (high.join() !== '55-72,false' || (await renderIs(page)) !== 'on') throw new Error(`violin1 up to C5: ${high}, #render ${await renderIs(page)}`);
  await page.evaluate(typed(field('low'), 'C6'));
  const low = await page.evaluate(`[separator.S.project.ranges.vn1.join('-'), document.querySelector('${field('low')}').classList.contains('bad')]`);
  if (low.join() !== '55-72,true') throw new Error(`violin1 from C6 up to C5: ${low}`);
  await context.shot('sketch-ranges-panel');
  await page.click('#ranges-panel button.default');
  const back = await page.evaluate(`[separator.S.project.ranges.vn1.join('-'), document.querySelector('${field('low')}').value, document.querySelector('${field('high')}').value,
                                      document.querySelectorAll('#ranges-panel .bad').length]`);
  if (back.join() !== '55-103,G3,G7,0' || (await renderIs(page)) !== 'off') throw new Error(`after the defaults: ${back}, #render ${await renderIs(page)}`);
  await page.click('#ranges');
  if (!(await page.evaluate(`document.getElementById('ranges-panel').hidden`))) throw new Error('a second press leaves #ranges-panel open');
});

step('a render without target tracks puts everything on Other and points to auto-arrange', async (page) => {
  const seen = await page.evaluate(`(async () => {
    const S = separator.S;
    S.project = { ...S.project, targets: [], placement: {}, manual: {} };
    await separator.render();
    return { targets: S.project.targets.map((target) => target.instrument), rows: [...document.querySelectorAll('#tracks .row.target .name')].map((name) => name.textContent),
             message: document.getElementById('message').textContent };
  })()`);
  const guide = await sentence(page, 'render.noTargets');
  if (seen.targets.join() !== 'other' || seen.rows.join() !== 'Other') throw new Error(`targets ${seen.targets}, rows ${seen.rows}`);
  if (!seen.message.includes(guide)) throw new Error(`#message says "${seen.message}"`);
  await page.evaluate('separator.auto()');
});

step('while a render runs the actions are off and Cancel on, the message line saying it renders; a setting changed meanwhile leaves Render on', async (page) => {
  const seen = await page.evaluate(`(async () => {
    separator.api.answerDelay = 300;
    const running = separator.render();
    await pause(0.05);
    const notOff = ['render', 'auto', 'open', 'save', 'add-target', 'reset-fixed', 'reset-deleted'].filter((id) => !document.getElementById(id).disabled);
    const targets = [...document.querySelectorAll('#tracks .row.target select, #tracks .row.target .remove')].filter((control) => !control.disabled).length;
    const busy = separator.S.busy, message = document.getElementById('message').textContent;
    const bar = !document.getElementById('progress').hidden, cancel = !document.getElementById('cancel').disabled;
    const divisi = document.getElementById('divisi');
    divisi.value = '3';
    divisi.dispatchEvent(new Event('change'));
    await running;
    separator.api.answerDelay = 0;
    return { notOff, targets, busy, message, bar, cancel, after: !document.getElementById('render').disabled, divisi: separator.S.project.divisi,
             barAfter: !document.getElementById('progress').hidden, cancelAfter: !document.getElementById('cancel').disabled };
  })()`);
  // (the sentence it began with, or how far it is: a phase of a render, its numbers any, grouped as the page groups them)
  const running = await sentence(page, 'render.running');
  const phases = await Promise.all(['progress.search', 'progress.scores', 'progress.hint'].map((key) => sentence(page, key)));
  const rendering = (said) => said === running || phases.some((phase) => new RegExp(`^${phase.replace(/[.*+?^$()|[\]\\]/g, '\\$&').replace(/\{\w+\}/g, '\\d{1,3}(?:,\\d{3})*')}$`).test(said));
  if (seen.notOff.length || seen.targets || !seen.cancel) throw new Error(`while rendering these are on: ${seen.notOff.join(', ')} and ${seen.targets} target controls; Cancel ${seen.cancel ? 'on' : 'off'}`);
  if (seen.busy !== 'render' || !rendering(seen.message) || !seen.bar) throw new Error(`while rendering S.busy is ${seen.busy}, #message "${seen.message}", the bar ${seen.bar ? 'there' : 'not there'}`);
  if (!seen.after || seen.divisi !== 3) throw new Error(`after the render: #render ${seen.after ? 'on' : 'off'}, divisi ${seen.divisi}`);
  if (seen.barAfter || seen.cancelAfter) throw new Error(`after the render the bar is ${seen.barAfter ? 'there' : 'gone'} and Cancel ${seen.cancelAfter ? 'on' : 'off'}`);
  await page.evaluate(typed('#divisi', 1));
  if ((await renderIs(page)) !== 'off') throw new Error('#render is on with divisi as it was rendered');
});

step('reset fixed and reset deleted are on only while there is such a note, and render', async (page, context) => {
  const ids = await page.evaluate(`(() => { const S = separator.S; const ids = Object.keys(S.project.placement).slice(0, 8); return { notes: ids, target: S.project.placement[ids[0]][0] }; })()`);
  const buttons = async () => page.evaluate(`[${on('reset-fixed')}, ${on('reset-deleted')}]`);
  if ((await buttons()).join() !== 'false,false') throw new Error(`with nothing handled: [reset fixed, reset deleted] ${await buttons()}`);
  await page.evaluate(`(() => { separator.S.project = { ...separator.S.project, manual: { '${ids.notes[0]}': ['${ids.target}'] } }; separator.refresh(); })()`);
  if ((await buttons()).join() !== 'true,false' || (await renderIs(page)) !== 'on') throw new Error(`with a fixed note: ${await buttons()}, #render ${await renderIs(page)}`);
  await page.evaluate(COUNT_REQUESTS);
  await page.click('#reset-fixed');
  await page.evaluate(`(async () => { ${settled}; })()`);
  if ((await buttons()).join() !== 'false,false' || (await page.evaluate('Object.keys(separator.S.project.manual).length')) || (await asked(page, '/api/render')) !== 1) {
    throw new Error(`after reset fixed: ${await buttons()}, manual ${await page.evaluate('JSON.stringify(separator.S.project.manual)')}`);
  }
  const deleted = Object.fromEntries(ids.notes.map((id) => [id, []]));
  await page.evaluate(`(async () => { separator.S.project = { ...separator.S.project, manual: ${JSON.stringify(deleted)} }; await separator.render(); })()`);
  const row = await page.evaluate(`[!!document.querySelector('[data-key="deleted"]'), [...document.querySelectorAll('[data-key="deleted"] .left button')].map((button) => button.className).join(' ')]`);
  if (!row[0] || row[1] !== 'toggle view' || (await buttons()).join() !== 'false,true') throw new Error(`with deleted notes: the deleted row ${row}, ${await buttons()}`);
  await context.shot('sketch-deleted');
  await page.click('#reset-deleted');
  await page.evaluate(`(async () => { ${settled}; })()`);
  if ((await page.evaluate(`!!document.querySelector('[data-key="deleted"]')`)) || (await buttons()).join() !== 'false,false') throw new Error(`after reset deleted: ${await buttons()}`);
});

step('a file with sustain pedal says so when it opens; an earlier result track is listed, unchecked', async (page, context) => {
  await page.evaluate(dropped('pedalled.mid', pedalledMidi()));
  const seen = await page.evaluate(`[separator.S.file.name, separator.S.doc.tracks[0].pedal.length, document.getElementById('message').textContent]`);
  const pedal = await sentence(page, 'opened.pedal');
  if (seen[0] !== 'pedalled.mid' || seen[1] !== 2) throw new Error(`opened ${seen[0]} with ${seen[1]} pedal events`);
  if (!seen[2].includes(pedal)) throw new Error(`#message says "${seen[2]}"`);
  // one row (the earlier result track is left out), and a clause that says so and where it is
  const told = await page.evaluate(`(async () => {
    const { t } = await import('/i18n.js'), { formatClock } = await import('/geometry.js');
    return { opened: t('opened.one', { name: 'pedalled.mid', tracks: 1, clock: formatClock(separator.S.doc.seconds) }), earlier: t('opened.earlier.one', { n: 1 }) };
  })()`);
  if (!seen[2].startsWith(told.opened) || !seen[2].includes(told.earlier)) throw new Error(`#message says "${seen[2]}", not "${told.opened}" with "${told.earlier}"`);
  // the ruler of a short piece: its bars, bar 1's number written at its left end
  const ruler = await page.evaluate(`(() => {
    const canvas = document.getElementById('ruler'), ratio = devicePixelRatio || 1;
    const hex = getComputedStyle(document.documentElement).getPropertyValue('--ruler-text').trim();
    const want = [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16));
    const pixels = canvas.getContext('2d').getImageData(Math.round(2 * ratio), 0, Math.round(14 * ratio), canvas.height).data;
    let written = 0;
    for (let at = 0; at < pixels.length; at += 4) if (want.every((value, k) => Math.abs(pixels[at + k] - value) <= 40)) written++;
    return { written, length: separator.S.doc.length };
  })()`);
  if (ruler.length !== 5760 || ruler.written < 3) throw new Error(`the ruler of a piece of ${ruler.length} ticks has ${ruler.written} pixels of bar 1's number`);
  await context.shot('pedal-notice');
  await page.click('#manage');
  const listed = await page.evaluate(`(() => {
    const result = separator.S.doc.tracks.find((track) => track.madeHere);
    const box = result && document.querySelector('#manage-panel input.shown[data-id="' + result.id + '"]');
    return { result: result?.name, checked: box?.checked, marked: !!box?.nextElementSibling?.nextElementSibling?.querySelector('.tag'),
             rows: [...document.querySelectorAll('#tracks .row.source .name')].map((name) => name.textContent) };
  })()`);
  if (listed.result !== 'Violin 1' || listed.checked !== false || !listed.marked || listed.rows.join() !== 'Piano') throw new Error(`the earlier result track: ${JSON.stringify(listed)}`);
  await context.shot('pedal-manage-panel');
  await page.key('Escape');
  await page.click('#pedal');
  if ((await page.evaluate('document.getElementById("message").textContent')) !== seen[2]) throw new Error('#message changed with the pedal switched on');
});

step('a control that is off still shows its balloon, and a press does nothing', async (page) => {
  await page.evaluate(`(async () => { await separator.render(); })()`);
  if ((await renderIs(page)) !== 'off') throw new Error('#render is on after a render');
  await page.evaluate(COUNT_REQUESTS);
  await page.move(0, 400);
  await page.hover('#render');
  const shown = await page.evaluate(`(async () => { await pause(0.7); const box = document.getElementById('balloon'); return box.hidden ? null : box.textContent; })()`);
  const want = await sentence(page, 'tip.render');
  if (shown !== want) throw new Error(`the balloon of #render, which is off, says ${JSON.stringify(shown)}`);
  await page.click('#render');
  if ((await asked(page, '/api/render')) !== 0) throw new Error('a press on #render, which is off, rendered');
  await page.move(0, 400);
});

step('a browser that refuses to keep anything leaves the page working', async (page) => {
  const complained = page.complaints.length;
  const seen = await page.evaluate(`(() => {
    const keep = Storage.prototype.setItem;
    Storage.prototype.setItem = () => { throw new DOMException('refused', 'SecurityError'); };
    try {
      const select = document.getElementById('language');
      select.value = 'en';
      select.dispatchEvent(new Event('change'));
      document.getElementById('theme').click();
      document.getElementById('theme').click();
      return document.getElementById('open').textContent;
    } finally {
      Storage.prototype.setItem = keep;
    }
  })()`);
  if (seen !== 'Open') throw new Error(`#open says "${seen}" after choosing English`);
  const added = page.complaints.splice(complained);
  if (added.length) throw new Error(`the page complained:\n  ${added.join('\n  ')}`);
});

step('Coriolan after auto-arrange: rows, panels and the message hold together at 1500 and 1000, in both themes and the three languages', async (page, context) => {
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('coriolan'))})`);
  // the winds: four removed in the panel, three out of use in their rows
  await page.click('#manage');
  for (const number of [1, 2, 3, 4]) await page.click(`#manage-panel input.shown[data-id="${number}"]`);
  await page.key('Escape');
  for (const number of [5, 6, 7]) await page.click(`[data-key="s:${number}"] .use`);
  const seen = await page.evaluate(`(async () => {
    await separator.auto();
    return { sources: document.querySelectorAll('#tracks .row.source').length, unused: document.querySelectorAll('#tracks .row.source.unused').length,
             targets: [...document.querySelectorAll('#tracks .row.target .name')].map((name) => name.textContent),
             named: [...document.querySelectorAll('#tracks .row.source')].filter((row) => row.querySelector('.tag')).map((row) => row.dataset.key) };
  })()`);
  if (seen.sources !== 8 || seen.unused !== 3) throw new Error(`${seen.sources} source rows, ${seen.unused} faded`);
  if (seen.targets.slice(0, 5).join() !== 'Violin 1,Violin 2,Viola,Cello,Contrabass') throw new Error(`the target rows are ${seen.targets}`);
  if (seen.named.join() !== 's:8,s:9,s:10,s:11,s:12') throw new Error(`the rows marked as named by their name: ${seen.named}`);
  // doubling on (here every track is busy and nothing is doubled: the step of doubling shows it at work): the
  // sentence of each render below is the render's alone, nothing said of doubling
  await page.click('#doubling');
  const looks = [[1500, 900, 'dark', 'ko'], [1500, 900, 'light', 'en'], [1000, 800, 'light', 'ja'], [1000, 800, 'dark', 'en'],
                 [1000, 800, 'dark', 'ko'], [1500, 900, 'dark', 'ja']];
  for (const [width, height, theme, language] of looks) {
    await page.size(width, height);
    await page.evaluate(`(async () => {
      const select = document.getElementById('language');
      select.value = ${JSON.stringify(language)};
      select.dispatchEvent(new Event('change'));
      if (document.documentElement.dataset.theme !== ${JSON.stringify(theme)}) document.getElementById('theme').click();
      await separator.render(); // (the message of a render in that language)
      await pause(0.3);
    })()`);
    await page.move(width - 5, height - 5); // (no balloon over the picture)
    const told = await page.evaluate('document.getElementById("message").textContent');
    const done = (await sentence(page, 'render.done')).split('{')[0];
    if (!told.startsWith(done)) throw new Error(`in ${language}, doubling on: the message "${told}"`);
    let wrong = await page.evaluate(LOOK);
    if (wrong.length) throw new Error(`at ${width} px, ${theme}, ${language}: ${wrong.join('; ')}`);
    await context.shot(`coriolan-auto-${width}-${theme}-${language}`);
    for (const panel of ['manage', 'ranges']) {
      await page.click(`#${panel}`);
      await page.move(width - 5, height - 5);
      wrong = await page.evaluate(LOOK);
      if (wrong.length) throw new Error(`at ${width} px, ${theme}, ${language}, #${panel}-panel open: ${wrong.join('; ')}`);
      await context.shot(`coriolan-${panel}-${width}-${theme}-${language}`);
      await page.key('Escape');
    }
  }
  // A long message takes two lines at 1000, all of it seen: violin1 narrowed (the notes of the source
  // pinned to it that it cannot take go to other as well), the lowest of the cello and the contrabass
  // raised above notes of the piece (no track takes those), three notes deleted by hand (said to stay
  // deleted). All of it is put back after.
  await page.size(1000, 800);
  await page.evaluate(`(async () => {
    const S = separator.S, deleted = Object.keys(S.project.placement).slice(0, 3);
    window.before = { ranges: S.project.ranges, manual: S.project.manual };
    S.project = { ...S.project, ranges: { ...S.project.ranges, vn1: [67, 79], vc: [45, S.project.ranges.vc[1]], cb: [45, S.project.ranges.cb[1]] },
                  manual: { ...S.project.manual, ...Object.fromEntries(deleted.map((id) => [id, []])) } };
    await separator.render();
    await pause(0.3);
  })()`);
  const long = await page.evaluate(`(() => { const message = document.getElementById('message'); return [message.textContent, message.clientHeight]; })()`);
  const wrong = await page.evaluate(LOOK);
  if (wrong.length || long[1] < 32) throw new Error(`the message "${long[0]}" is ${long[1]} px high: ${wrong.join('; ')}`);
  await context.shot('coriolan-long-message-1000-dark-ja');
  await page.evaluate(`(async () => {
    separator.S.project = { ...separator.S.project, ...window.before };
    await separator.render();
  })()`);
  await page.size(1500, 900);
  // a source's instrument chosen in its row: no longer the one its name says, and what is no music asked again
  await page.evaluate(COUNT_REQUESTS);
  await page.evaluate(typed('[data-key="s:12"] select.instrument', 'vc'));
  await page.evaluate(`(async () => { for (let tries = 0; window.asked.length === 0 && tries < 50; tries++) await pause(0.1); await pause(0.2); })()`);
  const chosen = await page.evaluate(`[separator.S.project.sources['12'].instrument, separator.S.project.sources['12'].named, !!document.querySelector('[data-key="s:12"] .tag')]`);
  if (chosen.join() !== 'vc,false,false' || (await asked(page, '/api/aside')) !== 1 || (await renderIs(page)) !== 'on') {
    throw new Error(`S12 as cello: [instrument, named, marked] ${chosen}, ${await asked(page, '/api/aside')} asides, #render ${await renderIs(page)}`);
  }
  // the view goes along the piece for the playhead (scrollToTick, for the sound)
  for (let times = 0; times < 4; times++) await page.click('#zoom-in');
  const scrolled = await page.evaluate(`(async () => {
    const tick = Math.round(separator.S.doc.length / 2);
    (await import('/app.js')).scrollToTick(tick);
    await pause(0.2);
    const view = separator.S.view;
    return { tick, at: view.scrollTick, off: Math.abs(view.scrollTick - tick) * view.pxPerTick, bar: Math.abs(document.getElementById('hscroll').scrollLeft - tick * view.pxPerTick) };
  })()`);
  if (scrolled.off > 1 || scrolled.bar > 1) throw new Error(`scrollToTick(${scrolled.tick}) left the view at tick ${scrolled.at}, the scroll bar ${scrolled.bar} px away`);
  await page.click('#zoom-fit');
  await page.size(1600, 950);
});
}
