// The frame of the page: the start, a file opened by its path, its rows along the bars, zoom, the
// languages and the themes, a file dropped or refused, the help balloons, what the next visit remembers;
// the bar of controls with the program's name and the link to its repository at its top right, and the
// language, help, theme and zoom at the right end of the message row.

import fs from 'node:fs';
import { WINDOW } from '../browser.mjs';
import { settled, LOOK, BALLOON, language, themed } from './helpers.mjs';

export default function (step, ctx) {
const { piece } = ctx;

// The bar as it stands: what it holds first, its groups after the name group in their order with their places
// ([left, middle, right], rounded) and widths, the name group's box, what it holds and whether a line stands
// before it, the top of the first group after it, the bar's inner right edge and the room inside its padding,
// how many rows the groups take, the groups that lie over the name group, the version shown.
const BAR = `(() => {
  const box = (element) => element.getBoundingClientRect();
  const controls = document.getElementById('controls'), style = getComputedStyle(controls), bar = box(controls);
  const brand = document.getElementById('g-brand'), at = brand ? box(brand) : null;
  const groups = [...controls.querySelectorAll('.group')].filter((group) => group !== brand);
  const middle = (one) => Math.round(one.top + one.height / 2);
  return {
    first: controls.firstElementChild?.id ?? null,
    order: groups.map((group) => group.id),
    places: groups.map((group) => { const one = box(group); return [Math.round(one.left), middle(one), Math.round(one.right)]; }),
    widths: Object.fromEntries([...groups, ...(brand ? [brand] : [])].map((group) => [group.id, Math.round(box(group).width)])),
    brand: at && { top: at.top, left: at.left, right: at.right, holds: [...brand.children].map((child) => child.id), line: getComputedStyle(brand, '::before').display },
    firstTop: groups.length ? box(groups[0]).top : null,
    inner: bar.right - parseFloat(style.borderRightWidth) - parseFloat(style.paddingRight),
    room: Math.round(controls.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight)),
    rows: new Set(groups.map((group) => middle(box(group)))).size,
    over: at ? groups.filter((group) => { const one = box(group); return one.left < at.right - 0.5 && at.left < one.right - 0.5 && one.top < at.bottom - 0.5 && at.top < one.bottom - 0.5; }).map((group) => group.id) : [],
    version: document.getElementById('version').textContent,
  };
})()`;
// What is wrong with the bar as BAR saw it ('' for nothing): the name group first and at the top right of the first
// row, holding the name, the version and the link, no line before it, no group over it; the eight groups after it in
// their order, each on the row of the one before and to its right, or on a row further down.
function barWrong(seen) {
  const order = 'g-file,g-sources,g-settings,g-auto,g-render,g-hand,g-play,g-save';
  if (seen.first !== 'g-brand' || seen.order.join() !== order) return `the bar holds #${seen.first} first, then ${seen.order.join()}`;
  if (seen.brand.holds.join() !== 'brand,version,github' || !seen.version) return `the name group holds ${seen.brand.holds.join()}, the version "${seen.version}"`;
  if (Math.abs(seen.brand.top - seen.firstTop) > 0.5) return `the name group's top is at ${seen.brand.top}, the first group's at ${seen.firstTop}`;
  if (Math.abs(seen.brand.right - seen.inner) > 2) return `the name group ends at ${seen.brand.right}, the bar's inner edge at ${seen.inner}`;
  if (seen.brand.line !== 'none' || seen.over.length) return `before the name group a line (${seen.brand.line}); over it ${seen.over.join() || 'nothing'}`;
  for (let at = 1; at < seen.places.length; at++) {
    const [left, middle] = seen.places[at], [, middleBefore, rightBefore] = seen.places[at - 1];
    if (!(middle > middleBefore + 2 || (Math.abs(middle - middleBefore) <= 2 && left >= rightBefore))) return `#${seen.order[at]} (${seen.places[at]}) does not follow #${seen.order[at - 1]} (${seen.places[at - 1]})`;
  }
  return '';
}
// The top of the page down to a little below the message row (a picture of the bar and the row).
const TOP = "(() => [0, 0, innerWidth, Math.ceil(document.getElementById('message-row').getBoundingClientRect().bottom) + 30])()";
// The right group as it stands in the message row: its parent, whether it is the row's last part, its controls, its
// box, the row's and the message's, and how many lines the message takes.
const RIGHT = `(() => {
  const box = (element) => element.getBoundingClientRect();
  const right = document.getElementById('g-right'), row = document.getElementById('message-row'), message = document.getElementById('message');
  const at = box(right), line = box(row), said = box(message), style = getComputedStyle(message);
  return { parent: right.parentElement.id, last: row.lastElementChild === right, holds: [...right.querySelectorAll('select, input, button')].map((control) => control.id),
           left: at.left, right: at.right, top: at.top, rowRight: line.right, rowTop: line.top, said: said.right, text: message.textContent,
           lines: Math.round((message.clientHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom)) / parseFloat(style.lineHeight)) };
})()`;
// What is wrong with the right group as RIGHT saw it ('' for nothing): the last part of the message row, holding the
// language, help, theme and zoom, at the row's right end and top, the message to its left.
function rightWrong(seen) {
  if (seen.parent !== 'message-row' || !seen.last) return `#g-right stands in #${seen.parent}${seen.last ? '' : ', not last'}`;
  if (seen.holds.join() !== 'language,tips,theme,zoom-out,zoom-fit,zoom-in') return `#g-right holds ${seen.holds.join()}`;
  if (Math.abs(seen.right - seen.rowRight) > 2 || Math.abs(seen.top - seen.rowTop) > 1) return `#g-right ends at ${seen.right} (the row at ${seen.rowRight}), its top at ${seen.top} (the row's at ${seen.rowTop})`;
  if (seen.said > seen.left + 0.5) return `the message reaches ${seen.said}, over #g-right from ${seen.left}`;
  return '';
}
// The contrast of two colours of CSS (rgb()), as WCAG reckons it.
const CONTRAST = `((a, b) => {
  const light = (css) => css.match(/[\\d.]+/g).slice(0, 3).map(Number).map((value) => { value /= 255; return value <= 0.03928 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4; })
                           .reduce((sum, value, at) => sum + value * [0.2126, 0.7152, 0.0722][at], 0);
  const [more, less] = [light(a), light(b)].sort((x, y) => y - x);
  return (more + 0.05) / (less + 0.05);
})`;
// The mark of the link as it is drawn: its colour's contrast with the bar's ground, its size, whether it is in the bar.
const MARK = `(() => {
  const path = document.querySelector('#github svg path'), at = document.querySelector('#github svg').getBoundingClientRect(), bar = document.getElementById('controls');
  const inside = bar.getBoundingClientRect();
  return { contrast: ${CONTRAST}(getComputedStyle(path).fill, getComputedStyle(bar).backgroundColor), fill: getComputedStyle(path).fill, size: [at.width, at.height].join(),
           inside: at.left >= inside.left && at.right <= inside.right && at.top >= inside.top && at.bottom <= inside.bottom };
})()`;

step('the server starts, "/" opens and the page raises no error', async (page, context) => {
  await context.shot('opened');
  const complaints = page.complaints;
  if (complaints.length) throw new Error(`the page complained:\n  ${complaints.join('\n  ')}`);
  const state = await page.evaluate('document.readyState');
  if (state !== 'complete') throw new Error(`the page is "${state}", not complete`);
});

step('the frame of the page is there', async (page) => {
  const missing = await page.evaluate(`['controls', 'message', 'ruler', 'tracks', 'hscroll'].filter((id) => !document.getElementById(id))`);
  if (missing.length) throw new Error(`no #${missing.join(', #')}`);
});

step('a file opened by its path shows its track, its name, and a message', async (page, context) => {
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  const seen = await page.evaluate(`(() => {
    const rows = [...document.querySelectorAll('#tracks .row.source')];
    return { rows: rows.length, left: rows[0]?.querySelector('.left').innerText ?? '', targets: document.querySelectorAll('#tracks .row.target').length,
             file: document.getElementById('file-name').textContent, message: document.getElementById('message').textContent.trim() };
  })()`);
  if (seen.rows !== 1 || seen.targets !== 0) throw new Error(`${seen.rows} source rows and ${seen.targets} target rows, not 1 and 0`);
  if (!seen.left.includes('S1') || !seen.left.includes('Sketch')) throw new Error(`the row's left side says "${seen.left}"`);
  if (seen.file !== 'mozart-k525-2.one.mid') throw new Error(`#file-name says "${seen.file}"`);
  if (!seen.message) throw new Error('#message is empty');
  await context.shot(`sketch-${WINDOW.width}-${await page.evaluate('document.documentElement.dataset.theme')}`);
});

step("the row's canvas shows the notes in the track's colour", async (page) => {
  const found = await page.evaluate(`(async () => {
    const { trackColor } = await import('/geometry.js');
    const hex = trackColor(1, document.documentElement.dataset.theme === 'light');
    const want = [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16));
    const canvas = document.querySelector('#tracks .row.source canvas');
    const line = canvas.getContext('2d').getImageData(0, Math.floor(canvas.height / 2), canvas.width, 1).data;
    let count = 0;
    for (let at = 0; at < line.length; at += 4) {
      if (line[at + 3] > 0 && want.every((value, k) => Math.abs(line[at + k] - value) <= 12)) count++;
    }
    return { count, width: canvas.width };
  })()`);
  if (found.count < 3) throw new Error(`${found.count} of the ${found.width} pixels across the middle of the row have the track's colour`);
});

step('zoom: +, fit, Ctrl+wheel about the pointer, Shift+wheel scrolls', async (page) => {
  const view = () => page.evaluate('({ ...separator.S.view })');
  const before = await view();
  await page.click('#zoom-in');
  const zoomed = await view();
  if (!(zoomed.pxPerTick > before.pxPerTick)) throw new Error(`+ left ${before.pxPerTick} at ${zoomed.pxPerTick}`);
  await page.click('#zoom-fit');
  const fitted = await page.evaluate('({ view: separator.S.view, length: separator.S.doc.length, width: document.getElementById("ruler").clientWidth })');
  const span = fitted.length * fitted.view.pxPerTick;
  if (fitted.view.scrollTick !== 0 || span > fitted.width || span < fitted.width * 0.9) {
    throw new Error(`after fit the piece is ${Math.round(span)} px of ${fitted.width}, from tick ${fitted.view.scrollTick}`);
  }
  // Ctrl+wheel: the tick under the pointer stays under it (to the pixel: the scroll bar keeps whole pixels).
  const wheeled = await page.evaluate(`(async () => {
    const ruler = document.getElementById('ruler').getBoundingClientRect();
    const x = 300, view = separator.S.view;
    const under = view.scrollTick + x / view.pxPerTick, was = view.pxPerTick;
    document.querySelector('#tracks .row canvas').dispatchEvent(new WheelEvent('wheel', { deltaY: -100, ctrlKey: true, clientX: ruler.left + x, clientY: ruler.bottom + 20, bubbles: true, cancelable: true }));
    await drawn();
    return { was, now: view.pxPerTick, under, after: view.scrollTick + x / view.pxPerTick };
  })()`);
  if (!(wheeled.now > wheeled.was) || Math.abs(wheeled.after - wheeled.under) * wheeled.now > 1) {
    throw new Error(`Ctrl+wheel: ${wheeled.was} -> ${wheeled.now} px a tick, tick under the pointer ${wheeled.under} -> ${wheeled.after}`);
  }
  // Shift+wheel: on along the piece.
  const scrolled = await page.evaluate(`(async () => {
    const from = separator.S.view.scrollTick;
    document.querySelector('#tracks .row canvas').dispatchEvent(new WheelEvent('wheel', { deltaY: 200, shiftKey: true, bubbles: true, cancelable: true }));
    await drawn(); // (the scroll's event comes with the next frame)
    return { from, to: separator.S.view.scrollTick };
  })()`);
  if (!(scrolled.to > scrolled.from)) throw new Error(`Shift+wheel left the view at tick ${scrolled.from} (${scrolled.to})`);
  await page.click('#zoom-fit');
});

step('three languages, and a dark and a light theme', async (page, context) => {
  const said = {};
  for (const language of ['en', 'ja', 'ko']) {
    said[language] = await page.evaluate(`(() => {
      const select = document.getElementById('language');
      select.value = ${JSON.stringify(language)};
      select.dispatchEvent(new Event('change'));
      return document.getElementById('open').textContent.trim();
    })()`);
  }
  const texts = Object.values(said);
  if (texts.some((text) => !text) || new Set(texts).size !== 3) throw new Error(`#open says ${JSON.stringify(said)}`);
  const before = await page.evaluate('document.documentElement.dataset.theme');
  await page.click('#theme');
  const after = await page.evaluate('document.documentElement.dataset.theme');
  if (!['dark', 'light'].includes(after) || after === before) throw new Error(`the theme went from "${before}" to "${after}"`);
  await context.shot(`sketch-${WINDOW.width}-${after}-ko`);
  await page.click('#theme');
});

step("the controls drawn as signs have names a screen reader says, in the page's language", async (page) => {
  const ids = { play: 'label.play', stop: 'label.stop', 'zoom-out': 'label.zoom-out', 'zoom-in': 'label.zoom-in', language: 'label.language' };
  try {
    for (const code of ['ko', 'en', 'ja']) {
      const said = await page.evaluate(`(async () => {
        const select = document.getElementById('language');
        select.value = ${JSON.stringify(code)};
        select.dispatchEvent(new Event('change'));
        const { t } = await import('/i18n.js');
        return Object.fromEntries(Object.entries(${JSON.stringify(ids)}).map(([id, key]) => [id, [document.getElementById(id).getAttribute('aria-label'), t(key)]]));
      })()`);
      for (const [id, [label, expected]] of Object.entries(said)) {
        if (!expected || label !== expected) throw new Error(`in ${code} #${id} is named ${JSON.stringify(label)}, not ${JSON.stringify(expected)}`);
      }
    }
  } finally {
    await page.evaluate(language('ko'));
  }
});

step('a file of 8,525 notes in 12 tracks is drawn within 3 seconds', async (page) => {
  const took = await page.evaluate(`(async () => {
    const began = performance.now();
    await separator.openPath(${JSON.stringify(piece('coriolan'))});
    return { ms: performance.now() - began, rows: document.querySelectorAll('#tracks .row.source').length };
  })()`);
  if (took.rows !== 12) throw new Error(`${took.rows} source rows, not 12`);
  if (took.ms > 3000) throw new Error(`it took ${Math.round(took.ms)} ms`);
});

step('the page holds together at 1500 and 1000 pixels, in both themes and the three languages', async (page, context) => {
  const looks = [[1500, 900, 'dark', 'ko'], [1500, 900, 'light', 'en'], [1000, 800, 'light', 'ja'], [1000, 800, 'dark', 'en'],
                 [1000, 800, 'dark', 'ko'], [1500, 900, 'dark', 'ja']];
  for (const [width, height, theme, language] of looks) {
    await page.size(width, height);
    await page.evaluate(`(async () => {
      const select = document.getElementById('language');
      select.value = ${JSON.stringify(language)};
      select.dispatchEvent(new Event('change'));
      if (document.documentElement.dataset.theme !== ${JSON.stringify(theme)}) document.getElementById('theme').click();
      await drawn();
    })()`);
    const wrong = await page.evaluate(LOOK);
    if (wrong.length) throw new Error(`at ${width} px, ${theme}, ${language}: ${wrong.join('; ')}`);
    await context.shot(`coriolan-${width}-${theme}-${language}`);
  }
  // Close enough to read the number of every bar and see the beats.
  for (let times = 0; times < 7; times++) await page.click('#zoom-in');
  await context.shot('coriolan-1500-dark-ja-zoomed');
  await page.click('#zoom-fit');
  await page.size(WINDOW.width, WINDOW.height);
});

step('no element has a title attribute, and the page has complained of nothing', async (page) => {
  const titled = await page.evaluate('document.querySelectorAll("[title]").length');
  if (titled !== 0) throw new Error(`${titled} elements have a title attribute`);
  if (page.complaints.length) throw new Error(`the page complained:\n  ${page.complaints.join('\n  ')}`);
});

step('a file dropped onto the window opens, without a folder', async (page) => {
  const midi = fs.readFileSync(piece('sketch')).toString('base64');
  const seen = await page.evaluate(`(async () => {
    const bytes = Uint8Array.from(atob(${JSON.stringify(midi)}), (letter) => letter.charCodeAt(0));
    const data = new DataTransfer();
    data.items.add(new File([bytes], 'dropped sketch.mid', { type: 'audio/midi' }));
    window.dispatchEvent(new DragEvent('dragover', { dataTransfer: data, bubbles: true, cancelable: true }));
    const hinted = !document.getElementById('drop-hint').hidden;
    window.dispatchEvent(new DragEvent('drop', { dataTransfer: data, bubbles: true, cancelable: true }));
    ${settled};
    return { hinted, hidden: document.getElementById('drop-hint').hidden, file: separator.S.file,
             rows: document.querySelectorAll('#tracks .row.source').length, name: document.getElementById('file-name').textContent };
  })()`);
  if (!seen.hinted || !seen.hidden) throw new Error(`the drop hint was ${seen.hinted ? '' : 'not '}shown and is ${seen.hidden ? '' : 'not '}hidden`);
  if (seen.file?.name !== 'dropped sketch.mid' || seen.file.folder !== null || seen.file.source !== null) throw new Error(`S.file is ${JSON.stringify({ ...seen.file, midi: undefined })}`);
  if (seen.rows !== 1 || seen.name !== 'dropped sketch.mid') throw new Error(`${seen.rows} rows, #file-name "${seen.name}"`);
});

step('a file that is no MIDI is refused in the message line, and the open file stays', async (page) => {
  const complained = page.complaints.length;
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('notMidi'))})`);
  const seen = await page.evaluate(`({ kind: document.getElementById('message').className, message: document.getElementById('message').textContent,
                                       file: separator.S.file.name, rows: document.querySelectorAll('#tracks .row.source').length, busy: separator.S.busy,
                                       open: document.getElementById('open').disabled })`);
  if (seen.kind !== 'bad' || !seen.message.includes('SOURCES.md')) throw new Error(`#message is "${seen.message}" (${seen.kind || 'no class'})`);
  if (seen.file !== 'dropped sketch.mid' || seen.rows !== 1 || seen.busy !== null || seen.open) throw new Error(`after the refusal: ${JSON.stringify(seen)}`);
  // The browser logs the answer 400 as an error: that one is expected; anything else is not.
  const added = page.complaints.splice(complained);
  const others = added.filter((complaint) => !/status of 400/.test(complaint));
  if (others.length) throw new Error(`the page complained:\n  ${others.join('\n  ')}`);
});

step('a help balloon comes under the pointer in the page\'s language, and not when switched off', async (page, context) => {
  const expected = async (language) => page.evaluate(`(async () => {
    const select = document.getElementById('language');
    select.value = ${JSON.stringify(language)};
    select.dispatchEvent(new Event('change'));
    return (await import('/i18n.js')).t('tip.open');
  })()`);
  for (const language of ['ja', 'en']) {
    const want = await expected(language);
    await page.move(0, 400);
    await page.hover('#open');
    const shown = await page.evaluate(BALLOON);
    if (shown !== want) throw new Error(`in ${language} the balloon of #open says ${JSON.stringify(shown)}, not ${JSON.stringify(want)}`);
  }
  await context.shot('balloon-en');
  await page.move(0, 400);
  await page.click('#tips');
  await page.hover('#open');
  // (none comes: its time is what is tested, longer than the 450 ms a balloon waits for)
  const off = await page.evaluate(`(async () => { await pause(0.7); const box = document.getElementById('balloon'); return box.hidden ? null : box.textContent; })()`);
  await page.click('#tips');
  if (off !== null) throw new Error(`with the balloons off, #open still shows ${JSON.stringify(off)}`);
});

step('the language, the theme and the balloons are remembered for the next visit', async (page, context) => {
  await page.evaluate(`(() => {
    const select = document.getElementById('language');
    select.value = 'ja';
    select.dispatchEvent(new Event('change'));
    if (document.documentElement.dataset.theme !== 'light') document.getElementById('theme').click();
    document.getElementById('tips').click();
  })()`);
  await page.go(`${context.base}/`);
  const kept = await page.evaluate(`(async () => {
    for (let tries = 0; document.getElementById('language').options.length === 0 && tries < 50; tries++) await pause(0.1); // (the page has begun)
    return { language: document.getElementById('language').value, lang: document.documentElement.lang,
             theme: document.documentElement.dataset.theme, tips: document.getElementById('tips').checked,
             open: document.getElementById('open').textContent };
  })()`);
  // (and back to what a first visit sees, for the steps that follow)
  await page.evaluate('localStorage.clear()');
  await page.go(`${context.base}/`);
  if (kept.language !== 'ja' || kept.lang !== 'ja' || kept.theme !== 'light' || kept.tips !== false || kept.open !== '開く') {
    throw new Error(`after a reload: ${JSON.stringify(kept)}`);
  }
});

step("the program's name, its version and the link to its repository stand at the top right of the bar's first row at 1600, 1500 and 1000 pixels in the three languages, the other groups around them in their order; at 1600 pixels in Korean the bar takes two rows", async (page, context) => {
  await page.evaluate(`(async () => {
    for (let tries = 0; document.getElementById('version').textContent === '' && tries < 100; tries++) await pause(0.1); // (the server has answered)
  })()`);
  await page.evaluate(themed('dark'));
  await page.evaluate(language('ko'));
  const empty = await page.evaluate(BAR);
  console.log(`  (with no file open, at ${WINDOW.width} px in ko the bar takes ${empty.rows} rows: ${JSON.stringify(empty.widths)})`);
  if (barWrong(empty)) throw new Error(`with no file open: ${barWrong(empty)}`);
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  const rows = {};
  for (const [width, height] of [[1600, 950], [1500, 900], [1000, 800]]) {
    await page.size(width, height);
    for (const code of ['ko', 'en', 'ja']) {
      await page.evaluate(language(code));
      await page.move(width / 2, height - 5);
      const seen = await page.evaluate(BAR);
      const wrong = barWrong(seen);
      if (wrong) throw new Error(`at ${width} px in ${code}: ${wrong}`);
      const look = await page.evaluate(LOOK);
      if (look.length) throw new Error(`at ${width} px in ${code}: ${look.join('; ')}`);
      rows[`${width} ${code}`] = seen.rows;
      console.log(`  (at ${width} px in ${code} the bar takes ${seen.rows} rows; the room inside it ${seen.room} px, the groups ${JSON.stringify(seen.widths)})`);
      if (['1600 ko', '1600 en', '1500 ko', '1000 ja'].includes(`${width} ${code}`)) await context.shot(`bar-${width}-${code}`, { clip: await page.evaluate(TOP) });
    }
  }
  if (rows['1600 ko'] !== 2) throw new Error(`at 1600 px in Korean the bar takes ${rows['1600 ko']} rows`);
  await page.size(WINDOW.width, WINDOW.height);
  await page.evaluate(language('ko'));
});

step('language, help, theme and zoom stand at the right end of the message row, at its top; a long message wraps beside them and never runs under them', async (page, context) => {
  await page.evaluate(language('ko'));
  const seen = await page.evaluate(RIGHT);
  const wrong = rightWrong(seen);
  if (wrong) throw new Error(`at ${WINDOW.width} px in Korean: ${wrong}`);
  // the opening sentence of the Coriolan sketch, in Japanese: beside the group at 1000 pixels (on one line there),
  // and wrapping beside it at 760, the narrowest window the bar is looked at in
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('coriolanSketch'))})`);
  await page.evaluate(language('ja'));
  for (const [width, height] of [[1000, 800], [760, 800]]) {
    await page.size(width, height); // (waited for until the page has drawn a frame at that size)
    const long = await page.evaluate(RIGHT);
    const wrongLong = rightWrong(long);
    if (wrongLong) throw new Error(`at ${width} px in Japanese, the message "${long.text}": ${wrongLong}`);
    if (width === 760 && long.lines < 2) throw new Error(`at ${width} px in Japanese the message "${long.text}" takes ${long.lines} line`);
    const look = await page.evaluate(LOOK);
    if (look.length) throw new Error(`at ${width} px in Japanese: ${look.join('; ')}`);
    console.log(`  (at ${width} px the message takes ${long.lines} line${long.lines === 1 ? '' : 's'} beside the right group)`);
    await context.shot(width === 760 ? 'bar-long-message-ja' : 'bar-message-1000-ja', { clip: await page.evaluate(TOP) });
  }
  await page.size(WINDOW.width, WINDOW.height);
  await page.evaluate(language('ko'));
});

step("the link to the repository: its address and attributes as written; its balloon over the mark, and the version's; the mark seen in both themes and clearer under the pointer; a press, and Enter, let go of the focus (the press kept here from going anywhere)", async (page, context) => {
  const link = await page.evaluate(`(() => {
    const link = document.getElementById('github'), svg = link.querySelector('svg'), path = svg?.querySelector('path');
    return { href: link.getAttribute('href'), target: link.getAttribute('target'), rel: link.getAttribute('rel'), label: link.getAttribute('aria-label'),
             tip: link.dataset.tip ?? null, title: link.hasAttribute('title'), hidden: svg?.getAttribute('aria-hidden') ?? null,
             size: [svg?.getAttribute('width'), svg?.getAttribute('height')].join(), fill: path?.getAttribute('fill') ?? null };
  })()`);
  const want = { href: 'https://github.com/incheol-kim/strings-separator', target: '_blank', rel: 'noopener noreferrer', label: 'GitHub',
                 tip: 'tip.github', title: false, hidden: 'true', size: '18,18', fill: 'currentColor' };
  if (JSON.stringify(link) !== JSON.stringify(want)) throw new Error(`the link is ${JSON.stringify(link)}`);
  const balloon = `(() => { const box = document.getElementById('balloon'); return box.hidden ? null : { text: box.textContent, at: box.getBoundingClientRect().toJSON() }; })()`;
  for (const theme of ['dark', 'light']) {
    await page.evaluate(themed(theme));
    await page.move(800, 900);
    const rest = await page.evaluate(MARK);
    if (rest.contrast < 3 || rest.size !== '18,18' || !rest.inside) throw new Error(`in ${theme} the mark is ${JSON.stringify(rest)}`);
    if (theme === 'light') await context.shot(`bar-${WINDOW.width}-ko-light`, { clip: await page.evaluate(TOP) });
    await page.hover('#github');
    const under = await page.evaluate(MARK);
    if (!(under.contrast > rest.contrast)) throw new Error(`in ${theme} under the pointer the mark's contrast is ${under.contrast}, at rest ${rest.contrast}`);
    await page.evaluate(BALLOON);
    const shown = await page.evaluate(balloon), mark = await page.evaluate("document.getElementById('github').getBoundingClientRect().toJSON()");
    const tip = await page.evaluate(`(async () => (await import('/i18n.js')).t('tip.github'))()`);
    if (shown?.text !== tip) throw new Error(`in ${theme} the balloon of the mark says ${JSON.stringify(shown?.text)}, not ${JSON.stringify(tip)}`);
    if (shown.at.top < mark.bottom || shown.at.left > mark.right || shown.at.right < mark.left || shown.at.right > WINDOW.width) throw new Error(`in ${theme} the balloon ${JSON.stringify(shown.at)} is not under the mark ${JSON.stringify(mark)}`);
    console.log(`  (in ${theme} the mark's contrast with the bar is ${rest.contrast.toFixed(2)}, under the pointer ${under.contrast.toFixed(2)})`);
    await context.shot(theme === 'dark' ? 'bar-github-tip' : 'bar-github-tip-light', { clip: [WINDOW.width - 440, 0, 440, Math.ceil(shown.at.bottom) + 8], scale: 3 });
    await page.hover('#version');
    await page.evaluate(BALLOON);
    const version = await page.evaluate(balloon), versionTip = await page.evaluate(`(async () => (await import('/i18n.js')).t('tip.version'))()`);
    if (version?.text !== versionTip) throw new Error(`in ${theme} the balloon of the version says ${JSON.stringify(version?.text)}, not ${JSON.stringify(versionTip)}`);
    await page.move(800, 900);
  }
  await page.evaluate(themed('dark'));
  // A press on the link and Enter on it: kept from going anywhere by a listener of this step, which counts them.
  await page.evaluate(`(() => {
    window.linkPressed = [];
    window.keptHere = (event) => { if (event.target instanceof Element && event.target.closest('#github')) { event.preventDefault(); window.linkPressed.push(event.type); } };
    window.addEventListener('click', window.keptHere, true);
  })()`);
  const FOCUS = `({ pressed: window.linkPressed.join(), focused: document.activeElement === document.body ? '' : document.activeElement.id || document.activeElement.tagName,
                    at: location.href, visible: document.getElementById('github').matches(':focus-visible'),
                    outline: getComputedStyle(document.getElementById('github')).outlineStyle })`;
  try {
    const at = await page.evaluate('location.href');
    await page.click('#github');
    const pressed = await page.evaluate(FOCUS);
    if (pressed.pressed !== 'click' || pressed.focused !== '' || pressed.at !== at) throw new Error(`after a press on the link: ${JSON.stringify(pressed)}`);
    // the keyboard comes to it (a key pressed, then the focus given): the focus is shown; Enter presses it
    await page.key('Escape');
    await page.evaluate("document.getElementById('github').focus()");
    const focused = await page.evaluate(FOCUS);
    if (focused.focused !== 'github' || !focused.visible || focused.outline === 'none') throw new Error(`the link with the keyboard's focus: ${JSON.stringify(focused)}`);
    await context.shot('bar-github-focus', { clip: [WINDOW.width - 260, 0, 260, 40], scale: 3 });
    await page.key('Enter');
    const entered = await page.evaluate(FOCUS);
    if (entered.pressed !== 'click,click' || entered.focused !== '' || entered.at !== at) throw new Error(`after Enter on the link: ${JSON.stringify(entered)}`);
  } finally {
    await page.evaluate("window.removeEventListener('click', window.keptHere, true)");
  }
});
}
