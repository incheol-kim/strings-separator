// Saving from the page; a file with nothing to compute; what is dropped or chosen, what is saved,
// what can be copied.

import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { WINDOW } from '../browser.mjs';
import { PIECES } from './machinery.mjs';
import { settled, LOOK, renderIs, typed, COUNT_REQUESTS, asked, sentence, dropped, drumMidi, messageNow, balloonOf, saveInto, pressSave } from './helpers.mjs';

export default function (step, ctx) {
const { piece, scratch, root } = ctx;

const savedFiles = () => (fs.existsSync(`${scratch}/saved`) ? fs.readdirSync(`${scratch}/saved`).sort() : []);
const saveIsOn = (page) => page.evaluate('!document.getElementById("save").disabled');
// The tracks of a written file, by the command line (the names, in order).
function tracksOf(file) {
  const command = process.platform === 'win32' ? 'uv.exe' : 'uv';
  const run = spawnSync(command, ['run', 'strings-separator', 'list', file, '--json'], { cwd: root, encoding: 'utf8' });
  if (run.status !== 0) throw new Error(`list of ${file} failed: ${run.stderr}`);
  return JSON.parse(run.stdout).tracks.map((track) => track.name);
}

step('a file just opened cannot be saved, and the balloon of #save says why; after auto-arrange it can; the name field holds the name the server gave, the folder field the file\'s folder', async (page) => {
  await page.evaluate('localStorage.clear()');
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  if (await saveIsOn(page)) throw new Error('#save is on with no target track');
  const seen = await page.evaluate('({ name: document.getElementById("save-name").value, folder: document.getElementById("save-folder").value })');
  if (seen.name !== 'mozart-k525-2.one_sep.mid') throw new Error(`#save-name holds "${seen.name}"`);
  if (seen.folder.replaceAll('\\', '/').toLowerCase() !== path.dirname(piece('sketch')).toLowerCase()) throw new Error(`#save-folder holds "${seen.folder}"`);
  await page.hover('#save');
  const shown = await balloonOf(page);
  if (shown !== await sentence(page, 'save.why.targets')) throw new Error(`the balloon of #save says ${JSON.stringify(shown)}`);
  await page.evaluate('separator.auto()');
  if (!(await saveIsOn(page))) throw new Error('#save is off after auto-arrange');
  await page.hover('#save');
  if ((await balloonOf(page)) !== await sentence(page, 'tip.save')) throw new Error('the balloon of #save, which is on, is not its own');
  // a render that was not asked for: the notes without a place switch it off, the balloon says to render
  await page.evaluate(`(() => { delete separator.S.project.placement[Object.keys(separator.S.project.placement)[0]]; separator.refresh(); })()`);
  if (await saveIsOn(page)) throw new Error('#save is on while a note that plays has no place');
  await page.hover('#save');
  if ((await balloonOf(page)) !== await sentence(page, 'save.why.render')) throw new Error('the balloon of #save does not say to render first');
  await page.evaluate('separator.render()');
  if (!(await saveIsOn(page))) throw new Error('#save is off after Render');
});

step('#save writes the file into the folder, beside and not over the original, and the message says the path; the folder is remembered', async (page) => {
  const folder = saveInto();
  await page.evaluate(typed('#save-folder', folder));
  await pressSave(page);
  const files = savedFiles();
  if (files.join() !== 'mozart-k525-2.one_sep.mid') throw new Error(`the folder holds ${files}`);
  const bytes = fs.readFileSync(`${folder}/${files[0]}`);
  if (bytes.subarray(0, 4).toString('latin1') !== 'MThd') throw new Error('the written file does not begin with MThd');
  const said = await messageNow(page);
  if (said.kind !== 'good' || !said.text.includes('mozart-k525-2.one_sep.mid') || !said.text.replaceAll('\\', '/').includes(folder)) throw new Error(`the message: ${JSON.stringify(said)}`);
  if ((await page.evaluate('localStorage.getItem("strings-separator.folder")')) !== folder) throw new Error('the folder was not remembered');
  const names = tracksOf(`${folder}/${files[0]}`);
  if (names[0] !== 'Sketch' || names.length < 2 || names.includes('Deleted')) throw new Error(`the written tracks: ${names}`);
  if (fs.readFileSync(piece('sketch')).subarray(0, 4).toString('latin1') !== 'MThd') throw new Error('the original is not a MIDI file any more');
});

step('incremental puts _001 into the name, a save puts the next number into the field, and pressing again writes a second file', async (page) => {
  await page.click('#incremental');
  const first = await page.evaluate('document.getElementById("save-name").value');
  if (first !== 'mozart-k525-2.one_sep_001.mid') throw new Error(`the name is "${first}"`);
  await pressSave(page);
  const next = await page.evaluate('document.getElementById("save-name").value');
  if (next !== 'mozart-k525-2.one_sep_002.mid') throw new Error(`after a save the name is "${next}"`);
  await pressSave(page);
  const files = savedFiles().join();
  if (files !== 'mozart-k525-2.one_sep.mid,mozart-k525-2.one_sep_001.mid,mozart-k525-2.one_sep_002.mid') throw new Error(`the folder holds ${files}`);
  const after = await page.evaluate('document.getElementById("save-name").value');
  if (after !== 'mozart-k525-2.one_sep_003.mid') throw new Error(`after the second save the name is "${after}"`);
  // switched off, the name stays as it is
  await page.click('#incremental');
  if ((await page.evaluate('document.getElementById("save-name").value')) !== after) throw new Error('the name changed when incremental was switched off');
});

step('a setting changed after the render leaves #save on; a source taken out and brought back, with notes without a place, switches it off; deleted notes are saved only when #include-deleted is on', async (page) => {
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketchTwo'))})`);
  await page.evaluate('separator.auto()');
  await page.click('#doubling');
  if ((await renderIs(page)) !== 'on') throw new Error('#render is off after doubling');
  if (!(await saveIsOn(page))) throw new Error('#save went off with a setting');
  await page.click('#doubling');
  // one of the two sources out of the render, then back: its notes have no place (with no source
  // left there would be nothing to compute, and Render would ask nothing)
  const id = await page.evaluate('separator.S.doc.tracks[0].id');
  await page.evaluate(`(async () => { separator.S.project.sources[${JSON.stringify(id)}].removed = true; separator.refresh(); await separator.render(); })()`);
  await page.evaluate(`(() => { separator.S.project.sources[${JSON.stringify(id)}].removed = false; separator.refresh(); })()`);
  if (await saveIsOn(page)) throw new Error('#save is on with notes that play and have no place');
  await page.evaluate('separator.render()');
  if (!(await saveIsOn(page))) throw new Error('#save is off after Render');
  // a deleted note (nothing deletes by hand yet): written only with the toggle
  await page.evaluate(`(() => { separator.S.project.placement[Object.keys(separator.S.project.placement)[0]] = []; separator.refresh(); })()`);
  const folder = saveInto();
  await page.evaluate(typed('#save-folder', folder)); // (savedFiles and tracksOf look there)
  await page.evaluate(typed('#save-name', 'plain.mid'));
  await pressSave(page);
  await page.click('#include-deleted');
  if (!(await page.evaluate('separator.S.project.includeDeleted'))) throw new Error('the toggle did not set includeDeleted');
  await page.evaluate(typed('#save-name', 'with-deleted.mid'));
  await pressSave(page);
  if (tracksOf(`${folder}/plain.mid`).includes('Deleted')) throw new Error('the Deleted track is in the file with the toggle off');
  if (!tracksOf(`${folder}/with-deleted.mid`).includes('Deleted')) throw new Error('the Deleted track is not in the file with the toggle on');
  await page.click('#include-deleted');
});

step('a folder that is not there says so in the message (bad), and the page stays usable; #save is off while the request runs', async (page) => {
  const was = savedFiles().length;
  await page.evaluate(typed('#save-folder', `${saveInto()}/not/there`));
  await pressSave(page);
  const said = await messageNow(page);
  if (said.kind !== 'bad' || !said.text) throw new Error(`the message: ${JSON.stringify(said)}`);
  if (savedFiles().length !== was) throw new Error('a file was written');
  if (!(await saveIsOn(page)) || (await page.evaluate('separator.S.busy')) !== null) throw new Error('the page is not usable after the refusal');
  if ((await page.evaluate('localStorage.getItem("strings-separator.folder")')) !== saveInto()) throw new Error('a folder that failed was remembered');
  // while a request runs
  await page.evaluate(typed('#save-folder', saveInto()));
  await page.evaluate('separator.api.answerDelay = 1500');
  try {
    await page.evaluate(`document.getElementById('save').click()`);
    await page.evaluate('pause(0.3)');
    if (await saveIsOn(page)) throw new Error('#save is on while the request runs');
    await page.move(0, 400);
    await page.hover('#save');
    if ((await balloonOf(page)) !== await sentence(page, 'save.why.busy')) throw new Error('the balloon of #save, while it runs, does not say so');
  } finally {
    await page.evaluate('separator.api.answerDelay = 0');
  }
  await page.evaluate(`(async () => { ${settled} })()`);
  if (!(await saveIsOn(page))) throw new Error('#save is off after the request');
});

step('text dropped into a field of the page is not blocked; only a drop of files is taken', async (page) => {
  const seen = await page.evaluate(`(() => {
    const text = new DataTransfer();
    text.setData('text/plain', 'abc');
    const dropped = new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: text });
    document.getElementById('save-name').dispatchEvent(dropped);
    const file = new DataTransfer();
    file.items.add(new File([new Uint8Array(4)], 'x.mid'));
    const files = new DragEvent('dragover', { bubbles: true, cancelable: true, dataTransfer: file });
    document.getElementById('save-name').dispatchEvent(files);
    const shown = !document.getElementById('drop-hint').hidden;
    window.dispatchEvent(new DragEvent('dragleave')); // (the drag ends: the hint goes)
    return { text: dropped.defaultPrevented, files: files.defaultPrevented, shown };
  })()`);
  if (seen.text) throw new Error('a drop of text was prevented');
  if (!seen.files || !seen.shown) throw new Error('a drag of files was not taken');
  if (await page.evaluate('!document.getElementById("drop-hint").hidden')) throw new Error('the drop hint stays');
});

step('the save group holds together with a long folder, at 1500 and 1000, in both themes and the three languages; the message after a save', async (page, context) => {
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('coriolan'))})`);
  await page.evaluate('separator.auto()');
  const long = `${saveInto()}/a-very-long-folder-name-for-the-results/of-the-strings-separator/and-another-one-below-it`;
  fs.mkdirSync(long, { recursive: true });
  const looks = [[1500, 900, 'dark', 'ko'], [1500, 900, 'light', 'en'], [1000, 800, 'light', 'ja'], [1000, 800, 'dark', 'en']];
  for (const [width, height, theme, language] of looks) {
    await page.size(width, height);
    await page.evaluate(`(async () => {
      const select = document.getElementById('language');
      select.value = ${JSON.stringify(language)};
      select.dispatchEvent(new Event('change'));
      if (document.documentElement.dataset.theme !== ${JSON.stringify(theme)}) document.getElementById('theme').click();
      document.getElementById('save-folder').value = ${JSON.stringify(long)};
      await pause(0.3);
    })()`);
    await page.move(width - 5, height - 5);
    await pressSave(page);
    await page.move(width - 5, height - 5);
    const wrong = await page.evaluate(LOOK);
    if (wrong.length) throw new Error(`at ${width} px, ${theme}, ${language}: ${wrong.join('; ')}`);
    const said = await messageNow(page);
    if (said.kind !== 'good' || !said.text.includes('coriolan')) throw new Error(`the message: ${JSON.stringify(said)}, #save ${await saveIsOn(page) ? "on" : "off: " + await page.evaluate("document.getElementById(\"save\").dataset.tipText")}`);
    await context.shot(`save-${width}-${theme}-${language}`);
  }
  // the balloon on #save while it is off
  await page.evaluate(`(() => { delete separator.S.project.placement[Object.keys(separator.S.project.placement)[0]]; separator.refresh(); })()`);
  await page.hover('#save');
  await page.evaluate('pause(0.8)');
  await context.shot('save-balloon-off');
  await page.move(0, 400);
  await page.evaluate('separator.render()');
});

// ---- nothing to compute (the fixes after the final review) ---------------------------------------

// Auto-arrange and Render pressed with nothing to compute: each says why and what to do, asks the
// server nothing, and Save is off with its balloon saying the same.
async function nothingIsComputed(page, nothing) {
  await page.evaluate(COUNT_REQUESTS);
  for (const id of ['auto', 'render']) {
    await page.evaluate(`separator.${id}()`);
    const said = await messageNow(page);
    if (said.text !== nothing) throw new Error(`after ${id} the message says "${said.text}"`);
    await page.click(`#${id}`); // (the button as well, where it is on)
    if ((await messageNow(page)).text !== nothing) throw new Error(`after #${id} pressed the message says "${(await messageNow(page)).text}"`);
  }
  const requests = await page.evaluate(`window.asked.filter((one) => one === '/api/auto' || one === '/api/render').length`);
  if (requests !== 0) throw new Error(`${requests} requests of auto-arrange or Render with nothing to compute`);
  if (await saveIsOn(page)) throw new Error('#save is on with nothing to compute');
  await page.move(0, 400);
  await page.hover('#save');
  const balloon = await balloonOf(page);
  if (balloon !== await sentence(page, 'save.why.nothing')) throw new Error(`the balloon of #save says ${JSON.stringify(balloon)}`);
}

step('a file of drums alone opens with its source out of use; the message says there is nothing to compute and what to do, and so do auto-arrange, Render and the balloon of Save', async (page, context) => {
  await page.evaluate(dropped('drums.mid', drumMidi()));
  const looks = [[1500, 900, 'dark', 'ko'], [1500, 900, 'light', 'en'], [1000, 800, 'light', 'ja'], [1000, 800, 'dark', 'en'],
                 [1000, 800, 'dark', 'ko'], [1500, 900, 'dark', 'ja']];
  for (const [width, height, theme, language] of looks) {
    await page.size(width, height);
    await page.evaluate(`(async () => {
      const select = document.getElementById('language');
      select.value = ${JSON.stringify(language)};
      select.dispatchEvent(new Event('change'));
      if (document.documentElement.dataset.theme !== ${JSON.stringify(theme)}) document.getElementById('theme').click();
      await pause(0.3);
    })()`);
    await page.move(width - 5, height - 5);
    const seen = await page.evaluate(`({ file: separator.S.file.name, use: Object.values(separator.S.project.sources).map((source) => source.use).join(),
                                         message: document.getElementById('message').textContent })`);
    if (seen.file !== 'drums.mid' || seen.use !== 'false') throw new Error(`opened ${seen.file}, its sources in use: ${seen.use}`);
    const nothing = await sentence(page, 'nothing');
    if (!seen.message.includes(nothing) || seen.message.includes(await sentence(page, 'opened.next'))) throw new Error(`in ${language} the message of the open says "${seen.message}"`);
    const wrong = await page.evaluate(LOOK);
    if (wrong.length) throw new Error(`at ${width} px, ${theme}, ${language}: ${wrong.join('; ')}`);
    await context.shot(`drums-opened-${width}-${theme}-${language}`);
  }
  await page.size(WINDOW.width, WINDOW.height);
  await nothingIsComputed(page, await sentence(page, 'nothing'));
});

step('a file whose every source is switched off: auto-arrange, Render and the balloon of Save say there is nothing to compute; one on again, all is as before', async (page) => {
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  await page.evaluate('separator.auto()');
  const id = await page.evaluate('separator.S.doc.tracks[0].id');
  await page.click(`[data-key="s:${id}"] .use`);
  await nothingIsComputed(page, await sentence(page, 'nothing'));
  await page.move(0, 400);
  await page.click(`[data-key="s:${id}"] .use`);
  if (!(await saveIsOn(page))) throw new Error('#save is off with the source in use again');
  await page.evaluate('separator.render()');
  const done = (await sentence(page, 'render.done')).split('{')[0];
  if (!(await messageNow(page)).text.startsWith(done)) throw new Error(`after Render the message says "${(await messageNow(page)).text}"`);
});

// ---- what is dropped or chosen, what is saved, what can be copied (the fixes after the final review) ----

step('a file too large to be a MIDI file, dropped or chosen, is refused before it is read, in a sentence of its own; the open file stays', async (page) => {
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  await page.evaluate(COUNT_REQUESTS);
  const seen = await page.evaluate(`(async () => {
    const { largestFile } = await separator.api.status(); // (the server's own limit)
    const { t } = await import('/i18n.js');
    const data = new DataTransfer();
    data.items.add(new File([new Uint8Array(largestFile + 1)], 'a recording.wav', { type: 'audio/wav' }));
    const said = () => ({ text: document.getElementById('message').textContent, kind: document.getElementById('message').className });
    window.dispatchEvent(new DragEvent('drop', { dataTransfer: data, bubbles: true, cancelable: true }));
    await pause(0.2);
    const dropped = said();
    document.getElementById('message').textContent = '';
    const input = document.getElementById('file');
    input.files = data.files;
    input.dispatchEvent(new Event('change'));
    await pause(0.2);
    return { largestFile, dropped, chosen: said(), want: t('open.tooLarge', { name: 'a recording.wav' }), file: separator.S.file.name, busy: separator.S.busy };
  })()`);
  if (!(seen.largestFile > 40e6)) throw new Error(`the server takes files up to ${seen.largestFile} bytes`);
  for (const how of ['dropped', 'chosen']) {
    if (seen[how].text !== seen.want || seen[how].kind !== 'bad') throw new Error(`a file too large, ${how}: the message ${JSON.stringify(seen[how])}`);
  }
  if (seen.file !== 'mozart-k525-2.one.mid' || seen.busy !== null || (await asked(page, '/api/open')) !== 0) throw new Error(`after the refusal: ${JSON.stringify(seen)}, ${await asked(page, '/api/open')} opens asked`);
});

step('while a request runs no drop hint is shown, and a file dropped or chosen meanwhile is told to wait; the request ends as it would', async (page, context) => {
  const looks = [[1500, 900, 'dark', 'ko'], [1500, 900, 'light', 'en'], [1000, 800, 'light', 'ja'], [1000, 800, 'dark', 'en'],
                 [1000, 800, 'dark', 'ko'], [1500, 900, 'dark', 'ja']];
  const midi = drumMidi().toString('base64');
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  try {
    for (const [width, height, theme, language] of looks) {
      await page.size(width, height);
      await page.evaluate(`(async () => {
        const select = document.getElementById('language');
        select.value = ${JSON.stringify(language)};
        select.dispatchEvent(new Event('change'));
        if (document.documentElement.dataset.theme !== ${JSON.stringify(theme)}) document.getElementById('theme').click();
        await pause(0.3);
      })()`);
      await page.move(width - 5, height - 5);
      await page.evaluate(`(async () => {
        separator.api.answerDelay = 2000;
        window.running = separator.render();
        await pause(0.1);
        const bytes = Uint8Array.from(atob(${JSON.stringify(midi)}), (letter) => letter.charCodeAt(0));
        window.waiting = new DataTransfer();
        window.waiting.items.add(new File([bytes], 'another.mid', { type: 'audio/midi' }));
        window.dispatchEvent(new DragEvent('dragover', { dataTransfer: window.waiting, bubbles: true, cancelable: true }));
      })()`);
      const seen = await page.evaluate(`(async () => {
        const said = () => ({ text: document.getElementById('message').textContent, kind: document.getElementById('message').className });
        const hinted = !document.getElementById('drop-hint').hidden;
        const drop = new DragEvent('drop', { dataTransfer: window.waiting, bubbles: true, cancelable: true });
        window.dispatchEvent(drop);
        await pause(0.05);
        const dropped = said();
        return { hinted, taken: drop.defaultPrevented, dropped, busy: separator.S.busy, want: (await import('/i18n.js')).t('open.wait') };
      })()`);
      await context.shot(`drop-while-busy-${width}-${theme}-${language}`);
      const after = await page.evaluate(`(async () => {
        const input = document.getElementById('file');
        input.files = window.waiting.files;
        input.dispatchEvent(new Event('change'));
        await pause(0.05);
        const chosen = { text: document.getElementById('message').textContent, kind: document.getElementById('message').className };
        await window.running;
        return { chosen, file: separator.S.file.name, message: document.getElementById('message').textContent, done: (await import('/i18n.js')).t('render.done').split('{')[0] };
      })()`);
      if (seen.hinted || !seen.taken) throw new Error(`a drag while busy: the hint ${seen.hinted ? 'shown' : 'hidden'}, the drop ${seen.taken ? 'taken' : 'left to the browser'}`);
      if (seen.busy !== 'render' || seen.dropped.text !== seen.want || seen.dropped.kind !== 'bad') throw new Error(`a drop while busy: ${JSON.stringify(seen)}`);
      if (after.chosen.text !== seen.want || after.chosen.kind !== 'bad') throw new Error(`a file chosen while busy: ${JSON.stringify(after.chosen)}`);
      if (after.file !== 'mozart-k525-2.one.mid' || !after.message.startsWith(after.done)) throw new Error(`after the request: ${JSON.stringify(after)}`);
    }
  } finally {
    await page.evaluate('separator.api.answerDelay = 0');
    await page.size(WINDOW.width, WINDOW.height);
  }
});

step('what is saved is what the rows show: after auto-arrange, a second violin 1 and Save, every result track of the written file has the name and the notes of its row; the original is unchanged', async (page) => {
  const before = fs.readFileSync(piece('sketch'));
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  await page.evaluate('separator.auto()');
  await page.click('#add-target'); // (a violin 1 beside the first: "Violin 1 (2)")
  await page.evaluate('separator.render()');
  const folder = saveInto();
  await page.evaluate(typed('#save-folder', folder));
  await page.evaluate(typed('#save-name', 'read-back.mid'));
  await pressSave(page);
  const seen = await page.evaluate(`(async () => {
    const { copies } = await import('/state.js');
    const S = separator.S, order = (a, b) => a[0] - b[0] || a[2] - b[2] || a[1] - b[1] || a[3] - b[3];
    const shown = S.project.targets.map((target) => ({
      name: document.querySelector('[data-key="t:' + target.id + '"] .name').textContent,
      notes: copies(S.doc, S.project, S.aside).filter((note) => note.target === target.id).map((note) => [note.tick, note.dur, note.pitch, note.vel]).sort(order),
    }));
    const written = await separator.api.open({ path: ${JSON.stringify(`${folder}/read-back.mid`)} }); // (every track, the result tracks included)
    const results = written.doc.tracks.filter((track) => track.madeHere).map((track) => ({ name: track.name, notes: [...track.notes].sort(order) }));
    return { shown, results, sources: written.doc.tracks.filter((track) => !track.madeHere).map((track) => track.name) };
  })()`);
  const names = seen.shown.map((row) => row.name);
  if (!names.includes('Violin 1 (2)')) throw new Error(`the target rows are named ${names}`);
  if (seen.sources.join() !== 'Sketch') throw new Error(`the written file's other tracks: ${seen.sources}`);
  if (JSON.stringify(seen.results.map((track) => track.name)) !== JSON.stringify(names)) throw new Error(`the written result tracks are ${seen.results.map((track) => track.name)}, the rows ${names}`);
  seen.shown.forEach((row, place) => {
    const written = seen.results[place].notes;
    if (JSON.stringify(written) !== JSON.stringify(row.notes)) {
      const first = row.notes.findIndex((note, at) => JSON.stringify(note) !== JSON.stringify(written[at]));
      throw new Error(`${row.name}: the row shows ${row.notes.length} notes, the file has ${written.length}; the first that differs: ${JSON.stringify(row.notes[first])} / ${JSON.stringify(written[first])}`);
    }
  });
  const after = fs.readFileSync(piece('sketch'));
  if (!after.equals(before) || !after.equals(fs.readFileSync(`${root}/${PIECES.sketch}`))) throw new Error('the original file changed');
  console.log(`  (${seen.shown.map((row) => `${row.name} ${row.notes.length}`).join(', ')})`);
});

step('the message line and #sound-status can be selected: the path of a save is copied from there', async (page) => {
  const seen = await page.evaluate(`(() => {
    const message = document.getElementById('message'), status = document.getElementById('sound-status');
    const selection = getSelection();
    selection.selectAllChildren(message);
    const selected = selection.toString();
    selection.removeAllRanges();
    return { text: message.textContent, selected, styles: [getComputedStyle(message).userSelect, getComputedStyle(status).userSelect] };
  })()`);
  if (!seen.text.includes('read-back.mid') || seen.selected !== seen.text) throw new Error(`#message says "${seen.text}"; selected: "${seen.selected}"`);
  if (seen.styles.join() !== 'text,text') throw new Error(`user-select of #message and #sound-status: ${seen.styles}`);
});

step('still no element has a title attribute, and the page has complained of nothing', async (page) => {
  const titled = await page.evaluate('document.querySelectorAll("[title]").length');
  if (titled !== 0) throw new Error(`${titled} elements have a title attribute`);
  const others = page.complaints.filter((complaint) => !/status of 400/.test(complaint));
  if (others.length) throw new Error(`the page complained:\n  ${others.join('\n  ')}`);
});
}
