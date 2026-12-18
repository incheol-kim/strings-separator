// The words of the page in three languages (web/i18n.js): node --test web-tests/
//
// How the page names a key, so that these tests find it (a key named any other way, say through a
// helper that takes the key's name, or in double quotes, is not seen, and the tests fail):
//   - in a script, a literal call in single quotes: t('open'), t('opened', { name })
//   - in a script, a family put together where it is used: t(`theme.to.${to}`) names every key
//     that begins with "theme.to."
//   - in the HTML, an attribute: data-i18n="open", data-i18n-html, data-i18n-placeholder, data-i18n-label
//     (the name a screen reader says of a control drawn as a sign), data-tip
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { test } from 'node:test';

import { LANGUAGES, TEXT, cancelledSentence, engineTip, firstLanguage, getLanguage, handSentence, modelLine, modelSentence, openedSentence, progressSentence, renderSentence,
         setLanguage, t } from '../web/i18n.js';
import { MODEL_PROBLEMS } from '../web/state.js';

const webFolder = new URL('../web/', import.meta.url);
const read = (name) => fs.readFileSync(new URL(name, webFolder), 'utf8');
const scriptNames = () => fs.readdirSync(webFolder).filter((name) => name.endsWith('.js'));
const htmlNames = () => fs.readdirSync(webFolder).filter((name) => name.endsWith('.html'));
const fields = (text) => [...text.matchAll(/\{(\w+)\}/g)].map((found) => found[1]).sort().join(',');
const withoutComments = (text) => text.replace(/\/\/.*$/gm, '').replace(/\/\*[\s\S]*?\*\//g, '');

test('every sentence is there in Korean, English and Japanese, with the same words to fill in', () => {
  assert.deepEqual(Object.keys(LANGUAGES), ['ko', 'en', 'ja']);
  const keys = Object.keys(TEXT.ko).sort();
  for (const language of ['en', 'ja']) assert.deepEqual(Object.keys(TEXT[language]).sort(), keys, language);
  for (const key of keys) {
    for (const language of ['ko', 'en', 'ja']) assert.ok(key === 'render.then' || TEXT[language][key].trim().length > 0, `${language} ${key}`); // a joint may be nothing
    assert.equal(fields(TEXT.en[key]), fields(TEXT.ko[key]), `en ${key}`);
    assert.equal(fields(TEXT.ja[key]), fields(TEXT.ko[key]), `ja ${key}`);
  }
});

test('what was called unison is called doubling: no key and no sentence says unison', () => {
  for (const language of ['ko', 'en', 'ja']) {
    for (const [key, text] of Object.entries(TEXT[language])) {
      assert.ok(!/unison/i.test(key) && !/unison/i.test(text), `${language} ${key}`);
    }
    for (const key of ['doubling', 'tip.doubling']) assert.ok(TEXT[language][key], `${language} ${key}`);
  }
});

test('the engine doubles: no balloon about doubling says it does not do it yet, and no render says so either', () => {
  const NOT_YET = { ko: /아직/, en: /\byet\b/i, ja: /まだ/ };
  for (const language of ['ko', 'en', 'ja']) {
    for (const key of ['tip.doubling', 'tip.row.doubling-main', 'tip.row.doubling-sub']) {
      assert.ok(!NOT_YET[language].test(TEXT[language][key]), `${language} ${key}`);
    }
    assert.ok(!('render.doubling' in TEXT[language]), language);
  }
  // what it does now: a track that rests plays a phrase of another along with it
  assert.match(TEXT.en['tip.doubling'], /rests/);
  assert.match(TEXT.en['tip.doubling'], /phrase/);
});

test("a target row's own settings: the same words in every language, and the piece's setting with its value", () => {
  for (const language of ['ko', 'en', 'ja']) {
    setLanguage(language);
    assert.deepEqual(['row.divisi', 'row.doubling-main', 'row.doubling-sub', 'row.on', 'row.off'].map((key) => t(key)),
                     ['divisi', 'doubling main', 'doubling sub', 'on', 'off'], language);
    for (const value of ['1', '12', 'off']) {
      const said = t('row.global', { value });
      assert.ok(said.startsWith('(') && said.endsWith(')') && said.includes(value) && said.length > value.length + 3, `${language}: ${said}`);
    }
    for (const key of ['tip.row.divisi', 'tip.row.doubling-main', 'tip.row.doubling-sub']) assert.ok(t(key).length > 20, `${language} ${key}`);
  }
  setLanguage('ko');
  assert.equal(t('row.global', { value: 1 }), '(전역 1)');
  setLanguage('en');
  assert.equal(t('row.global', { value: 'off' }), '(global off)');
  setLanguage('ko');
});

test("auto-arrange's three settings: the same words in every language, each with a balloon, beside the button in a group of their own", () => {
  for (const language of ['ko', 'en', 'ja']) {
    assert.deepEqual(['auto.divisiTo', 'auto.tracksTo', 'auto.safe'].map((key) => TEXT[language][key]),
                     ['divisi extend to', 'track extend to', 'safe'], language);
    for (const key of ['tip.auto.divisiTo', 'tip.auto.tracksTo', 'tip.auto.safe']) assert.ok(TEXT[language][key].length > 20, `${language} ${key}`);
    assert.ok(TEXT[language]['tip.auto.safe'].includes('other'), `${language}: ${TEXT[language]['tip.auto.safe']}`);
  }
  const html = htmlNames().map(read).join('\n');
  const group = /<div class="group" id="g-auto">([\s\S]*?)<\/div>/.exec(html)?.[1] ?? '';
  const places = ['id="auto"', 'id="auto-divisi-to"', 'id="auto-tracks-to"', 'id="auto-safe"'].map((id) => group.indexOf(id));
  assert.ok(places.every((place, at) => place >= 0 && (at === 0 || place > places[at - 1])), `#g-auto holds ${group}`);
  for (const key of ['tip.auto.divisiTo', 'tip.auto.tracksTo', 'tip.auto.safe']) assert.ok(group.includes(`data-tip="${key}"`), key);
});

test('a sentence is said in the language that is set, its words filled in', () => {
  setLanguage('en');
  assert.equal(t('render.outOfRange', { notes: '3 notes' }), '3 notes out of range for every target track');
  setLanguage('ja');
  assert.equal(t('render.pinned', { notes: 'ノート3個' }), 'ノート3個は指定の楽器に置けず');
  setLanguage('ko');
  assert.equal(t('render.pinned', { notes: '음 3개' }), '음 3개가 지정된 악기에 놓을 수 없어서');
  assert.equal(t('no.such.key'), 'no.such.key');
  assert.equal(t('render.pinned'), '{notes}가 지정된 악기에 놓을 수 없어서'); // a word not given stays as it is
  assert.equal(setLanguage('xx'), 'en'); // a language the page has not: English
  assert.equal(getLanguage(), 'en');
  setLanguage('ko');
});

test("the language to begin with: the one chosen, else the browser's, else English", () => {
  assert.equal(firstLanguage('ja', 'ko-KR'), 'ja');
  assert.equal(firstLanguage(null, 'ko-KR'), 'ko');
  assert.equal(firstLanguage(null, 'ja'), 'ja');
  assert.equal(firstLanguage('xx', 'fr-FR'), 'en');
  assert.equal(firstLanguage(null, undefined), 'en');
});

// What a reason says apart from its numbers: the longest run of its sentence between the {fields}.
const piece = (language, key) => TEXT[language][key].split(/\{\w+\}/).sort((a, b) => b.length - a.length)[0].trim();

test('the sentence at the end of a render: the counts, and why notes went to other', () => {
  const none = { short: 0, missing: 0, outOfRange: 0, pinned: 0, divisiHint: null };
  const reasons = { short: 'render.short', outOfRange: 'render.outOfRange', pinned: 'render.pinned' };
  const numbers = { short: 12, outOfRange: 3, pinned: 2 };
  for (const language of ['ko', 'en', 'ja']) {
    setLanguage(language);
    const grouped = (1204).toLocaleString({ ko: 'ko-KR', en: 'en-US', ja: 'ja-JP' }[language]);
    const plain = renderSentence({ notes: 1204, tracks: 5 }, none);
    assert.ok(plain.includes(grouped) && plain.includes('5'), `${language}: ${plain}`);
    for (const key of Object.values(reasons)) assert.ok(!plain.includes(piece(language, key)), `${language}: ${plain}`);
    assert.ok(!plain.includes('other'), `${language}: ${plain}`);
    assert.equal(renderSentence({ notes: 1204, tracks: 5 }, null), plain);
    for (const [name, key] of Object.entries(reasons)) {
      const one = renderSentence({ notes: 1204, tracks: 5 }, { ...none, [name]: numbers[name], missing: 4 });
      assert.ok(one.startsWith(plain), `${language}: ${one}`);
      assert.ok(one.includes(String(numbers[name])) && one.includes(piece(language, key)) && one.includes('other'), `${language}: ${one}`);
      for (const [otherName, otherKey] of Object.entries(reasons)) {
        if (otherName !== name) assert.ok(!one.includes(piece(language, otherKey)), `${language} ${name}: ${one}`);
      }
    }
    const all = renderSentence({ notes: 1204, tracks: 5 }, { ...none, ...numbers, missing: 4 });
    assert.ok(all.includes('4'), all);
    for (const [name, key] of Object.entries(reasons)) assert.ok(all.includes(String(numbers[name])) && all.includes(piece(language, key)), `${language}: ${all}`);
    assert.equal(all.split('other').length, 2, 'other is named once'); // one sentence for all three
    assert.ok(all.indexOf(piece(language, 'render.short')) < all.indexOf(piece(language, 'render.outOfRange')));
    assert.ok(all.indexOf(piece(language, 'render.outOfRange')) < all.indexOf(piece(language, 'render.pinned')));
  }
  setLanguage('ko');
  assert.equal(renderSentence({ notes: 1204, tracks: 5 }, { ...none, short: 12, missing: 1 }),
    '렌더 끝. 음 1,204개를 5트랙에. 음 12개가 악기 1개가 모자라서 other로 배치되었습니다.');
  assert.equal(renderSentence({ notes: 1204, tracks: 5 }, { ...none, short: 12, missing: 1, outOfRange: 3 }),
    '렌더 끝. 음 1,204개를 5트랙에. 음 12개가 악기 1개가 모자라서, 음 3개가 모든 타겟 트랙의 음역을 벗어나서 other로 배치되었습니다.');
  // Out of range is out of the range of every target track: an instrument that is not a target may hold such a note.
  const every = { ko: ['모든 타겟 트랙', '모든 악기'], en: ['every target track', 'every instrument'], ja: ['すべてのターゲットトラック', 'すべての楽器'] };
  for (const [language, [said, unsaid]] of Object.entries(every)) {
    assert.ok(TEXT[language]['render.outOfRange'].includes(said), language);
    assert.ok(!TEXT[language]['render.outOfRange'].includes(unsaid), language);
  }
  setLanguage('en');
  assert.equal(renderSentence({ notes: 12345, tracks: 5 }, { ...none, short: 1000, missing: 2, pinned: 2 }),
    'Render done. 12,345 notes on 5 tracks. Placed on other: 1,000 notes for lack of 2 instruments, 2 notes that cannot go on the instrument they are fixed to.');
  assert.equal(renderSentence({ notes: 1, tracks: 1 }, { ...none, short: 1, missing: 1 }),
    'Render done. 1 note on 1 track. Placed on other: 1 note for lack of 1 instrument.');
  setLanguage('ja');
  assert.equal(renderSentence({ notes: 1204, tracks: 5 }, { ...none, short: 12, missing: 1 }),
    'レンダリングが終わりました。ノート1,204個を5トラックに配置しました。ノート12個は楽器が1つ足りず、otherに配置しました。');
  assert.equal(renderSentence({ notes: 1204, tracks: 5 }, { ...none, outOfRange: 3, pinned: 2 }),
    'レンダリングが終わりました。ノート1,204個を5トラックに配置しました。ノート3個はすべてのターゲットトラックの音域を外れ、ノート2個は指定の楽器に置けず、otherに配置しました。');
  setLanguage('ko');
});

test('the sentence at the end of a render names the deleted notes apart, and only when there are any', () => {
  const none = { short: 0, missing: 0, outOfRange: 0, pinned: 0, divisiHint: null };
  for (const language of ['ko', 'en', 'ja']) {
    setLanguage(language);
    const two = renderSentence({ notes: 10, tracks: 4, deleted: 2 }, none);
    assert.ok(two.startsWith(renderSentence({ notes: 10, tracks: 4 }, none)), `${language}: ${two}`);
    assert.ok(two.includes(t('render.deleted', { notes: t('render.notes', { n: 2 }) })), `${language}: ${two}`);
    const one = renderSentence({ notes: 10, tracks: 4, deleted: 1 }, none);
    assert.ok(one.includes(t('render.deleted', { notes: t('render.notes.one', { n: 1 }) })), `${language}: ${one}`);
    for (const plain of [renderSentence({ notes: 10, tracks: 4, deleted: 0 }, none), renderSentence({ notes: 10, tracks: 4 }, none)]) {
      assert.ok(!plain.includes(piece(language, 'render.deleted')), `${language}: ${plain}`);
    }
    // (after the reasons notes went to other, when there are both)
    const both = renderSentence({ notes: 10, tracks: 4, deleted: 2 }, { ...none, pinned: 3 });
    assert.ok(both.indexOf(piece(language, 'render.pinned')) < both.indexOf(piece(language, 'render.deleted')), `${language}: ${both}`);
  }
  setLanguage('ko');
  assert.equal(renderSentence({ notes: 1204, tracks: 5, deleted: 2 }, none), '렌더 끝. 음 1,204개를 5트랙에. 삭제한 음 2개는 그대로 두었습니다.');
  setLanguage('en');
  assert.equal(renderSentence({ notes: 1204, tracks: 5, deleted: 1 }, none), 'Render done. 1,204 notes on 5 tracks. Still deleted: 1 note.');
  assert.equal(renderSentence({ notes: 1204, tracks: 5, deleted: 2 }, { ...none, pinned: 2 }),
    'Render done. 1,204 notes on 5 tracks. Placed on other: 2 notes that cannot go on the instrument they are fixed to. Still deleted: 2 notes.');
  setLanguage('ko');
});

test('the sentence at the end of a render names the divisi that would seat the notes short of a seat, when it is known', () => {
  const none = { short: 0, missing: 0, outOfRange: 0, pinned: 0, divisiHint: null };
  for (const language of ['ko', 'en', 'ja']) {
    setLanguage(language);
    const short = { ...none, short: 12, missing: 1 };
    const plain = renderSentence({ notes: 1204, tracks: 5 }, short);
    assert.ok(!plain.includes(piece(language, 'render.hint')), `${language}: ${plain}`);
    // right after why notes went to other
    assert.equal(renderSentence({ notes: 1204, tracks: 5 }, { ...short, divisiHint: 3 }),
      plain + t('render.then') + t('render.hint', { divisi: 3 }));
    // and before the deleted notes
    const both = renderSentence({ notes: 10, tracks: 4, deleted: 2 }, { ...short, divisiHint: 2 });
    assert.ok(both.indexOf(piece(language, 'render.overflow')) < both.indexOf(piece(language, 'render.hint')), `${language}: ${both}`);
    assert.ok(both.indexOf(piece(language, 'render.hint')) < both.indexOf(piece(language, 'render.deleted')), `${language}: ${both}`);
    // nothing of it with no note short of a seat (the notes on other only out of range or pinned), or none known
    const withoutShort = renderSentence({ notes: 10, tracks: 4 }, { ...none, outOfRange: 2, pinned: 1, divisiHint: 2 });
    assert.ok(!withoutShort.includes(piece(language, 'render.hint')), `${language}: ${withoutShort}`);
    assert.ok(t('render.hint', { divisi: 2 }).includes('divisi'), language); // the control's name in every language
  }
  setLanguage('ko');
  assert.equal(renderSentence({ notes: 1204, tracks: 5 }, { ...none, short: 12, missing: 1, divisiHint: 2 }),
    '렌더 끝. 음 1,204개를 5트랙에. 음 12개가 악기 1개가 모자라서 other로 배치되었습니다. divisi가 2이면 자리가 없던 음이 모두 놓입니다.');
  setLanguage('en');
  assert.equal(renderSentence({ notes: 1204, tracks: 5 }, { ...none, short: 12, missing: 2, divisiHint: 3 }),
    'Render done. 1,204 notes on 5 tracks. Placed on other: 12 notes for lack of 2 instruments. With a divisi of 3 every note that lacked a seat would have one.');
  setLanguage('ja');
  assert.equal(renderSentence({ notes: 1204, tracks: 5 }, { ...none, short: 12, missing: 1, divisiHint: 2 }),
    'レンダリングが終わりました。ノート1,204個を5トラックに配置しました。ノート12個は楽器が1つ足りず、otherに配置しました。divisi を 2 にすると、置き場所のなかったノートがすべて置けます。');
  setLanguage('ko');
});

test('what a hand on the notes says: how many notes, and the track they were fixed to', () => {
  for (const language of ['ko', 'en', 'ja']) {
    setLanguage(language);
    assert.equal(handSentence({ kind: 'fix', count: 3, target: 'T2' }), t('hand.fixed', { notes: t('render.notes', { n: 3 }), track: 'T2' }));
    assert.equal(handSentence({ kind: 'fix', count: 1, target: 'T2' }), t('hand.fixed', { notes: t('render.notes.one', { n: 1 }), track: 'T2' }));
    assert.equal(handSentence({ kind: 'delete', count: 2 }), t('hand.deleted', { notes: t('render.notes', { n: 2 }) }));
    assert.ok(handSentence({ kind: 'fix', count: 8525, target: 'T1' }).includes((8525).toLocaleString({ ko: 'ko-KR', en: 'en-US', ja: 'ja-JP' }[language])), language);
  }
  setLanguage('ko');
  assert.equal(handSentence({ kind: 'fix', count: 3, target: 'T2' }), '음 3개를 T2에 고정했습니다.');
  assert.equal(handSentence({ kind: 'delete', count: 1 }), '음 1개를 지웠습니다.');
  setLanguage('en');
  assert.equal(handSentence({ kind: 'fix', count: 1, target: 'T2' }), 'Fixed 1 note to T2.');
  assert.equal(handSentence({ kind: 'delete', count: 8525 }), 'Deleted 8,525 notes.');
  setLanguage('ja');
  assert.equal(handSentence({ kind: 'fix', count: 3, target: 'T2' }), 'ノート3個をT2に固定しました。');
  setLanguage('ko');
});

test("the menu of the chosen notes speaks the page's language, in the words its balloons use for the four acts", () => {
  assert.deepEqual(['menu.fix', 'menu.release', 'menu.delete', 'menu.restore'].map((key) => TEXT.ko[key]),
    ['{track} ({instrument})에 고정', '고정 풀기', '삭제', '되살리기']);
  assert.deepEqual(['menu.fix', 'menu.release', 'menu.delete', 'menu.restore'].map((key) => TEXT.ja[key]),
    ['{track}（{instrument}）に固定', '固定を解除', '削除', '復元']);
  for (const word of ['고정', '삭제', '풀기', '되살리기']) assert.ok(TEXT.ko['tip.undo'].includes(word), word);
  for (const word of ['固定', '削除', '解除', '復元']) assert.ok(TEXT.ja['tip.undo'].includes(word), word);
  assert.ok(!TEXT.ja['menu.restore'].includes('戻'));  // 元に戻す is undo's
});

test('a fix that puts notes out of range says how many, and says nothing of it when none is', () => {
  for (const language of ['ko', 'en', 'ja']) {
    setLanguage(language);
    const plain = handSentence({ kind: 'fix', count: 3, target: 'T1' });
    assert.equal(handSentence({ kind: 'fix', count: 3, target: 'T1', outside: 0 }), plain, language);
    const two = handSentence({ kind: 'fix', count: 3, target: 'T1', outside: 2 });
    assert.equal(two, plain + t('render.then') + t('hand.outside', { notes: t('render.notes', { n: 2 }) }), language);
    const oneOfThree = handSentence({ kind: 'fix', count: 3, target: 'T1', outside: 1 });
    assert.equal(oneOfThree, plain + t('render.then') + t('hand.outside.one', { notes: t('render.notes.one', { n: 1 }) }), language);
    assert.equal(handSentence({ kind: 'delete', count: 2, outside: 2 }), handSentence({ kind: 'delete', count: 2 }), language); // (a deleted note has no range)
  }
  setLanguage('ko');
  assert.equal(handSentence({ kind: 'fix', count: 3, target: 'T1', outside: 2 }), '음 3개를 T1에 고정했습니다. 그 가운데 음 2개는 음역 밖입니다.');
  assert.equal(handSentence({ kind: 'fix', count: 3, target: 'T1', outside: 1 }), '음 3개를 T1에 고정했습니다. 그 가운데 음 1개는 음역 밖입니다.');
  setLanguage('en');
  assert.equal(handSentence({ kind: 'fix', count: 3, target: 'T1', outside: 2 }), 'Fixed 3 notes to T1. 2 notes are out of range.');
  assert.equal(handSentence({ kind: 'fix', count: 3, target: 'T1', outside: 1 }), 'Fixed 3 notes to T1. 1 note is out of range.');
  setLanguage('ja');
  assert.equal(handSentence({ kind: 'fix', count: 3, target: 'T1', outside: 2 }), 'ノート3個をT1に固定しました。そのうちノート2個は音域外です。');
  assert.equal(handSentence({ kind: 'fix', count: 3, target: 'T1', outside: 1 }), 'ノート3個をT1に固定しました。そのうちノート1個は音域外です。');
  setLanguage('ko');
});

test('a single note fixed out of range is said to be so as one note, without "among them" or a count', () => {
  for (const language of ['ko', 'en', 'ja']) {
    setLanguage(language);
    const alone = handSentence({ kind: 'fix', count: 1, target: 'T1', outside: 1 });
    assert.equal(alone, handSentence({ kind: 'fix', count: 1, target: 'T1' }) + t('render.then') + t('hand.outside.alone'), language);
  }
  setLanguage('ko');
  assert.equal(handSentence({ kind: 'fix', count: 1, target: 'T1', outside: 1 }), '음 1개를 T1에 고정했습니다. 이 음은 음역 밖입니다.');
  setLanguage('en');
  assert.equal(handSentence({ kind: 'fix', count: 1, target: 'T1', outside: 1 }), 'Fixed 1 note to T1. It is out of range.');
  setLanguage('ja');
  assert.equal(handSentence({ kind: 'fix', count: 1, target: 'T1', outside: 1 }), 'ノート1個をT1に固定しました。このノートは音域外です。');
  setLanguage('ko');
});

test("the page never says outside: out of range is said instead; the kinds' switches keep their seven words, each with a balloon", () => {
  for (const [key, text] of Object.entries(TEXT.en)) assert.ok(!/\boutside\b/i.test(text), `en ${key}: ${text}`);
  const html = htmlNames().map(read).join('\n');
  assert.ok(!/>[^<]*\boutside\b/i.test(html), 'the HTML says outside');
  assert.ok(TEXT.en['render.outOfRange'].includes('out of range') && TEXT.en['tip.manage.sift'].includes('out of'));
  const words = { normal: 'normal', divisi: 'divisi', doubled: 'doubled', fixed: 'fixed', out: 'out', deleted: 'deleted', differs: 'differs' };
  const outWords = { ko: '음역 밖', en: 'out of range', ja: '音域外' };
  for (const language of ['ko', 'en', 'ja']) {
    for (const [kind, word] of Object.entries(words)) {
      assert.equal(TEXT[language][`roll.kind.${kind}`], word, `${language} ${kind}`);
      assert.ok(TEXT[language][`tip.roll.kind.${kind}`].length > 20, `${language} tip ${kind}`);
      assert.ok(html.includes(`id="roll-kind-${kind}"`) && html.includes(`data-tip="tip.roll.kind.${kind}"`), `the switch of ${kind} and its balloon`);
    }
    // differs has a second balloon, for when there is nothing to compare, and says why
    assert.ok(TEXT[language]['tip.roll.kind.differs.none'].length > 20, language);
    assert.notEqual(TEXT[language]['tip.roll.kind.differs.none'], TEXT[language]['tip.roll.kind.differs'], language);
    assert.ok(TEXT[language]['tip.roll.kind.out'].includes(outWords[language]), `${language}: ${TEXT[language]['tip.roll.kind.out']}`);
    // normal is a note of none of the other kinds: its balloon names the two the engine gives as well
    for (const kind of ['divisi', 'doubled']) assert.ok(TEXT[language]['tip.roll.kind.normal'].includes(kind), `${language}: ${TEXT[language]['tip.roll.kind.normal']}`);
    // and not one the two engines place differently (which counts only while both have rendered)
    assert.ok(TEXT[language]['tip.roll.kind.normal'].includes({ ko: '두 엔진', en: 'the two engines', ja: '2つのエンジン' }[language]), `${language}: ${TEXT[language]['tip.roll.kind.normal']}`);
  }
});

test('the sentence when a file opens: what it is, then what to do next, or why nothing can be computed; the pedal once', () => {
  const plain = { name: 'a.mid', tracks: 3, clock: '1:02.5', nothing: false, pedal: false };
  for (const language of ['ko', 'en', 'ja']) {
    setLanguage(language);
    const said = openedSentence(plain);
    assert.ok(said.startsWith(t('opened', plain)) && said.includes(t('opened.next')) && !said.includes(t('nothing')), `${language}: ${said}`);
    const nothing = openedSentence({ ...plain, nothing: true });
    assert.ok(nothing.startsWith(t('opened', plain)) && nothing.includes(t('nothing')), `${language}: ${nothing}`);
    assert.ok(!nothing.includes(t('opened.next')) && !nothing.includes('other'), `${language}: ${nothing}`); // (no instruction that cannot work)
    assert.ok(openedSentence({ ...plain, tracks: 1 }).startsWith(t('opened.one', { ...plain, tracks: 1 })));
    assert.ok(openedSentence({ ...plain, pedal: true }).endsWith(t('opened.pedal')));
    assert.equal(openedSentence({ ...plain, pedal: true }).split(t('opened.pedal')).length, 2);
    // the result tracks of an earlier save, left out: how many, and where they are
    assert.ok(!said.includes(t('opened.earlier', { n: 0 }).slice(-12)), `${language}: ${said}`);
    const two = openedSentence({ ...plain, earlier: 2 });
    assert.ok(two.startsWith(t('opened', plain)) && two.includes(t('opened.earlier', { n: 2 })) && two.endsWith(t('opened.next')), `${language}: ${two}`);
    assert.ok(openedSentence({ ...plain, earlier: 1 }).includes(t('opened.earlier.one', { n: 1 })));
  }
  setLanguage('en');
  assert.equal(openedSentence(plain), 'a.mid: 3 tracks, 1:02.5. Press Auto-arrange, or make target tracks with +.');
  assert.equal(openedSentence({ ...plain, tracks: 1 }), 'a.mid: 1 track, 1:02.5. Press Auto-arrange, or make target tracks with +.');
  assert.equal(openedSentence({ ...plain, tracks: 1, earlier: 1 }),
    'a.mid: 1 track, 1:02.5. 1 result track this program saved earlier is left out; it is under Source tracks. Press Auto-arrange, or make target tracks with +.');
  setLanguage('ko');
  assert.equal(openedSentence(plain), 'a.mid: 트랙 3개, 1:02.5. 자동 구성을 누르거나 +로 타겟 트랙을 만드세요.');
  setLanguage('ja');
  assert.equal(openedSentence(plain), 'a.mid: トラック3個、1:02.5。自動構成を押すか、+ でターゲットトラックを作ってください。');
  setLanguage('ko');
});

test('the sentence of a file taken up again says so, and one whose kept work no longer fits says that', () => {
  const plain = { name: 'a.mid', tracks: 3, clock: '1:02.5', nothing: false, pedal: false };
  for (const language of ['ko', 'en', 'ja']) {
    setLanguage(language);
    const said = openedSentence(plain);
    assert.ok(!said.includes(t('opened.resumed')) && !said.includes(t('opened.lost')), `${language}: ${said}`);
    // taken up again with its targets: no word of making them
    const resumed = openedSentence({ ...plain, resumed: true, targets: 4 });
    assert.ok(resumed.startsWith(t('opened', plain)) && resumed.includes(t('opened.resumed')), `${language}: ${resumed}`);
    assert.ok(!resumed.includes(t('opened.next')) && !resumed.includes(t('opened.lost')), `${language}: ${resumed}`);
    // taken up again without targets (all of them deleted by hand): how to make them
    assert.ok(openedSentence({ ...plain, resumed: true, targets: 0 }).endsWith(t('opened.next')), language);
    // what the earlier results, nothing to compute and the pedal say holds for a file taken up again
    const all = openedSentence({ ...plain, resumed: true, targets: 2, earlier: 2, nothing: true, pedal: true });
    for (const part of [t('opened.resumed'), t('opened.earlier', { n: 2 }), t('nothing'), t('opened.pedal')]) assert.ok(all.includes(part), `${language}: ${all}`);
    // the kept work did not fit: said, and what to do next as for any file just opened
    const lost = openedSentence({ ...plain, lost: true });
    assert.ok(lost.startsWith(t('opened', plain)) && lost.includes(t('opened.lost')) && lost.endsWith(t('opened.next')), `${language}: ${lost}`);
    assert.ok(!lost.includes(t('opened.resumed')), `${language}: ${lost}`);
  }
  setLanguage('en');
  assert.equal(openedSentence({ ...plain, resumed: true, targets: 4 }), 'a.mid: 3 tracks, 1:02.5. The earlier work on this file is taken up again.');
  assert.equal(openedSentence({ ...plain, lost: true }),
    'a.mid: 3 tracks, 1:02.5. The work kept for this file no longer fits it, so the file opens fresh. Press Auto-arrange, or make target tracks with +.');
  setLanguage('ko');
  assert.equal(openedSentence({ ...plain, resumed: true, targets: 4 }), 'a.mid: 트랙 3개, 1:02.5. 지난 작업을 이어서 엽니다.');
  setLanguage('ko');
});

test('the sentence of a file whose kept work a newer version of the program wrote says so, and how to make targets', () => {
  const plain = { name: 'a.mid', tracks: 3, clock: '1:02.5', nothing: false, pedal: false };
  for (const language of ['ko', 'en', 'ja']) {
    setLanguage(language);
    const newer = openedSentence({ ...plain, newer: true });
    assert.ok(newer.startsWith(t('opened', plain)) && newer.includes(t('opened.newer')) && newer.endsWith(t('opened.next')), `${language}: ${newer}`);
    assert.ok(!newer.includes(t('opened.resumed')) && !newer.includes(t('opened.lost')), `${language}: ${newer}`);
    assert.ok(!openedSentence(plain).includes(t('opened.newer')), language);
    // the piece is the piece, and the work kept for it is that: never "this file" for either
    const words = { ko: ['이 곡', '이 파일'], en: ['this piece', 'this file'], ja: ['この曲', 'このファイル'] }[language];
    assert.ok(t('opened.newer').includes(words[0]) && !t('opened.newer').includes(words[1]), `${language}: ${t('opened.newer')}`);
  }
  setLanguage('ko');
});

test("the sentence of a model the program cannot use says why, for every problem the server names, and that the rules place the notes", () => {
  const words = { ko: ['학습된 모델', 'rules'], en: ['trained model', 'rules'], ja: ['学習済みモデル', 'rules'] };
  for (const language of ['ko', 'en', 'ja']) {
    setLanguage(language);
    const said = MODEL_PROBLEMS.map((problem) => modelSentence(problem));
    for (const [place, problem] of MODEL_PROBLEMS.entries()) {
      assert.ok(said[place].includes(t(`model.why.${problem}`)) && words[language].every((word) => said[place].includes(word)), `${language} ${problem}: ${said[place]}`);
    }
    assert.equal(new Set(said).size, MODEL_PROBLEMS.length, language);
  }
  setLanguage('ko');
});

test("the line with the model's sentence: alone it is bad; joined after a sentence it is bad only when that sentence was, else plain", () => {
  for (const language of ['ko', 'en', 'ja']) {
    setLanguage(language);
    const then = t('render.then');
    // alone (nothing was said): a problem
    for (const before of [{ text: '', kind: '' }, { text: () => '', kind: 'good' }]) {
      const line = modelLine(before, 'missing');
      assert.equal(line.text(), modelSentence('missing'), language);
      assert.equal(line.kind, 'bad', language);
    }
    // after a success (a render, a file opened): no green that says something failed, no red for what worked
    const done = modelLine({ text: 'Render done.', kind: 'good' }, 'runtime');
    assert.equal(done.text(), `Render done.${then}${modelSentence('runtime')}`, language);
    assert.equal(done.kind, '', language);
    // after a plain sentence: plain
    assert.equal(modelLine({ text: 'Opening…', kind: '' }, 'broken').kind, '', language);
    // after a problem: a problem
    const bad = modelLine({ text: 'The file cannot be read.', kind: 'bad' }, 'version');
    assert.equal(bad.text(), `The file cannot be read.${then}${modelSentence('version')}`, language);
    assert.equal(bad.kind, 'bad', language);
  }
  // a sentence said by a function, and the model's, are said again in the language set later
  setLanguage('ko');
  const line = modelLine({ text: () => t('render.running'), kind: 'good' }, 'missing');
  setLanguage('en');
  assert.equal(line.text(), `${t('render.running')}${t('render.then')}${modelSentence('missing')}`);
  setLanguage('ko');
});

test('the engine chosen on the page: its label and its options in every language, deal named deal in all', () => {
  const words = { ko: ['엔진', '규칙', '신경망'], en: ['Engine', 'Rules', 'Neural network'], ja: ['エンジン', 'ルール', 'ニューラルネット'] };
  for (const language of ['ko', 'en', 'ja']) {
    setLanguage(language);
    assert.deepEqual(['engine', 'engine.rules', 'engine.model'].map((key) => t(key)), words[language], language);
    assert.equal(t('engine.deal'), 'deal', language);
    assert.ok(t('tip.engine').length > 20, `${language}: ${t('tip.engine')}`);
  }
  setLanguage('ko');
});

test("the engine's balloon says why the neural network cannot be chosen, for every problem the server names; nothing of its own while it can", () => {
  for (const language of ['ko', 'en', 'ja']) {
    setLanguage(language);
    assert.equal(engineTip(null), '', language);
    const said = MODEL_PROBLEMS.map((problem) => engineTip(problem));
    // what the select is for, a full stop (balloons end without one), then why not
    const stop = { ko: '. ', en: '. ', ja: '。' }[language];
    for (const [place, problem] of MODEL_PROBLEMS.entries()) {
      assert.ok(said[place].startsWith(`${t('tip.engine')}${stop}`) && said[place].includes(t(`model.why.${problem}`)) && said[place].includes(t('engine.model')),
                `${language} ${problem}: ${said[place]}`);
      assert.ok(!/[.。]$/.test(said[place]), `${language} ${problem}: ${said[place]}`);
    }
    assert.equal(new Set(said).size, MODEL_PROBLEMS.length, language);
  }
  setLanguage('ko');
});

test('how far a render is: a sentence for each phase and part with its numbers, the time that remains, Cancel named cancel', () => {
  const fieldsOf = { 'progress.search': 'done,total', 'progress.scores': 'done,total', 'progress.hint': '', 'progress.choice': 'step,steps',
                     'progress.extend': 'step,steps', 'progress.remaining': 'seconds', 'render.cancelled': '', 'auto.cancelled': '',
                     'render.cancelled.changed': '', 'render.cancelled.unplaced': 'count' };
  for (const [key, wanted] of Object.entries(fieldsOf)) assert.equal(fields(TEXT.ko[key] ?? ''), wanted, key);
  const words = { ko: '취소', en: 'Cancel', ja: 'キャンセル' };
  // (a stop of the work is a cancel: never a rest or a pause, which are music's, nor a stop, which is the transport's ■)
  // (nor an extension, which is the double bass's low notes or a chord's added notes: auto-arrange extends)
  const music = { ko: /쉼|멈/, en: /\b(rest|pause|stop|extension)/i, ja: /休|停止|拡張/ };
  for (const language of ['ko', 'en', 'ja']) {
    assert.equal(TEXT[language].cancel, words[language], language);
    assert.ok(TEXT[language]['tip.cancel'].length > 20 && !/[.。]$/.test(TEXT[language]['tip.cancel']), `${language}: ${TEXT[language]['tip.cancel']}`);
    for (const key of [...Object.keys(fieldsOf), 'cancel', 'tip.cancel']) assert.ok(!music[language].test(TEXT[language][key]), `${language} ${key}: ${TEXT[language][key]}`);
  }
  const html = read('index.html');
  const row = html.slice(html.indexOf('<div id="message-row"'), html.indexOf('<main'));
  for (const part of ['id="message"', 'id="progress"', 'id="progress-bar"', 'id="progress-time"', 'id="cancel"', 'data-i18n="cancel"', 'data-tip="tip.cancel"']) {
    assert.ok(row.includes(part), `the message row has ${part}`);
  }
});

test("a render's search is counted without naming a unit: the onsets it counts are no chords; no sentence of how far a render is calls a count a chord", () => {
  assert.equal(TEXT.ko['progress.search'], '렌더하는 중: {done} / {total}');
  assert.equal(TEXT.en['progress.search'], 'Rendering: {done} of {total}');
  assert.equal(TEXT.ja['progress.search'], 'レンダリング中: {done} / {total}');
  // the network's count is of the windows it reads: it does not stand after "the notes"
  assert.equal(TEXT.ko['progress.scores'], '신경망이 곡을 읽는 중: {done} / {total}');
  assert.equal(TEXT.en['progress.scores'], 'The neural network is reading the piece: {done} of {total}');
  assert.equal(TEXT.ja['progress.scores'], 'ニューラルネットが曲を読んでいます: {done} / {total}');
  // (and the words of the line it takes the place of: render.running without its dots)
  for (const language of ['ko', 'en', 'ja']) assert.ok(TEXT[language]['progress.search'].startsWith(TEXT[language]['render.running'].replace('…', '')), language);
  const chord = { ko: /화음/, en: /chord/i, ja: /和音/ };
  for (const language of ['ko', 'en', 'ja']) {
    for (const key of Object.keys(TEXT[language]).filter((one) => one.startsWith('progress.'))) assert.ok(!chord[language].test(TEXT[language][key]), `${language} ${key}: ${TEXT[language][key]}`);
  }
});

test('the numbers of how far a render or auto-arrange is are grouped as in the other sentences, in every language', () => {
  const grouped = (value, language) => value.toLocaleString({ ko: 'ko-KR', en: 'en-US', ja: 'ja-JP' }[language]);
  for (const language of ['ko', 'en', 'ja']) {
    setLanguage(language);
    for (const key of Object.keys(TEXT[language]).filter((one) => one.startsWith('progress.'))) {
      const name = key.slice('progress.'.length), fields = [...TEXT[language][key].matchAll(/\{(\w+)\}/g)].map((found) => found[1]);
      const values = Object.fromEntries(fields.map((field, place) => [field, 12345 + place]));
      assert.equal(progressSentence(name, values), t(key, Object.fromEntries(Object.entries(values).map(([field, value]) => [field, grouped(value, language)]))), `${language} ${key}`);
    }
  }
  setLanguage('ko');
  assert.equal(progressSentence('search', { done: 4800, total: 7848 }), '렌더하는 중: 4,800 / 7,848');
  assert.equal(progressSentence('remaining', { seconds: 12 }), '약 12초 남음');
  setLanguage('en');
  assert.equal(progressSentence('search', { done: 4800, total: 7848 }), 'Rendering: 4,800 of 7,848');
  assert.equal(progressSentence('choice', { step: 3, steps: 1026 }), 'Auto-arranging: choosing the ensemble, 3 of at most 1,026');
  assert.equal(progressSentence('remaining', { seconds: 1230 }), 'about 1,230 s left');
  setLanguage('ja');
  assert.equal(progressSentence('search', { done: 4800, total: 7848 }), 'レンダリング中: 4,800 / 7,848');
  setLanguage('ko');
});

test('what a cancel says: of a render the person asked for, that the placement is as it was; of one that followed a change, that the change stands, what Render places and that Ctrl+Z takes it back; of auto-arrange, its own', () => {
  for (const language of ['ko', 'en', 'ja']) {
    setLanguage(language);
    assert.equal(cancelledSentence({ kind: 'render' }), t('render.cancelled'), language);
    assert.equal(cancelledSentence({ kind: 'render', after: false, unplaced: 12 }), t('render.cancelled'), language);
    assert.equal(cancelledSentence({ kind: 'auto' }), t('auto.cancelled'), language);
    const changed = cancelledSentence({ kind: 'render', after: true, unplaced: 0 }), unplaced = cancelledSentence({ kind: 'render', after: true, unplaced: 1234 });
    assert.equal(changed, t('render.cancelled.changed'), language);
    assert.equal(unplaced, t('render.cancelled.unplaced', { count: (1234).toLocaleString({ ko: 'ko-KR', en: 'en-US', ja: 'ja-JP' }[language]) }), language);
    assert.equal(cancelledSentence({ kind: 'render', after: true }), changed, language); // (none left without a place)
    // (it begins as a cancelled render does, and does not say the placement is as it was)
    const [first, ...rest] = t('render.cancelled').split(/(?<=[.。])\s*/);
    for (const said of [changed, unplaced]) {
      assert.ok(said.includes('Ctrl+Z') && said !== t('render.cancelled'), `${language}: ${said}`);
      assert.ok(said.startsWith(first) && rest.every((part) => !said.includes(part)), `${language}: ${said}`);
    }
    // (both name the Render button, which is on after such a cancel: state.staleRender)
    for (const said of [changed, unplaced]) assert.ok(said.slice(first.length).includes('Render'), `${language}: ${said}`);
  }
  setLanguage('ko');
  assert.equal(cancelledSentence({ kind: 'render' }), '렌더를 취소했습니다. 배치는 그대로입니다.');
  assert.equal(cancelledSentence({ kind: 'render', after: true, unplaced: 1234 }),
    '렌더를 취소했습니다. 방금 한 변경은 그대로입니다. 지금 어느 행에도 없는 음은 1,234개이고, Render를 누르면 놓입니다. Ctrl+Z로 변경을 되돌릴 수 있습니다.');
  setLanguage('en');
  assert.equal(cancelledSentence({ kind: 'render', after: true, unplaced: 0 }),
    'Render cancelled. The change just made stands. The notes are where they were; Render places them anew. Ctrl+Z takes the change back.');
  assert.equal(cancelledSentence({ kind: 'render', after: true, unplaced: 1 }),
    'Render cancelled. The change just made stands. Notes in no row now: 1. Render places them. Ctrl+Z takes the change back.');
  setLanguage('ko');
});

test("Cancel's balloon says what holds whatever began the render: everything as it was when the work began, not before a press", () => {
  const began = { ko: '시작될 때', en: 'when it began', ja: '始まったとき' };
  const pressed = { ko: /누르기 전/, en: /before (it began|the press)/, ja: /押す前|始める前/ };
  for (const language of ['ko', 'en', 'ja']) {
    const tip = TEXT[language]['tip.cancel'];
    assert.ok(tip.includes(began[language]) && !pressed[language].test(tip), `${language}: ${tip}`);
  }
});

test("the switches of what the roll shows (a row's view, the roll's source and target) say that the score follows them", () => {
  const words = { ko: ['피아노롤', '악보'], en: ['piano roll', 'score'], ja: ['ピアノロール', '楽譜'] };
  for (const language of ['ko', 'en', 'ja']) {
    for (const key of ['tip.row.view', 'tip.roll.source', 'tip.roll.target']) {
      assert.ok(words[language].every((word) => TEXT[language][key].includes(word)), `${language} ${key}: ${TEXT[language][key]}`);
    }
  }
});

test('the Japanese sentences name the score, a staff and rendering with one word each: 楽譜, 譜表, レンダリング', () => {
  for (const [key, text] of Object.entries(TEXT.ja)) assert.ok(!/譜面|五線|レンダー/.test(text), `ja ${key}: ${text}`);
  for (const word of ['楽譜', '譜表', 'レンダリング']) assert.ok(TEXT.ja['tip.clef'].includes(word), `ja tip.clef: ${TEXT.ja['tip.clef']}`);
});

test("the name group: the program's name as it is in every language, its version, whose balloon sends to the Releases beside it, and the link to the repository with a balloon of its own; language, help, theme and zoom in the message row", () => {
  for (const language of ['ko', 'en', 'ja']) {
    const version = TEXT[language]['tip.version'], link = TEXT[language]['tip.github'];
    for (const word of ['Strings Separator', 'GitHub', 'Releases']) assert.ok(version.includes(word), `${language}: ${version}`);
    assert.ok(link.includes('GitHub') && link.length > 20, `${language}: ${link}`);
    for (const tip of [version, link]) assert.ok(!/[.。]$/.test(tip), `${language}: ${tip}`); // (balloons end without a full stop)
  }
  const html = read('index.html');
  const bar = html.slice(html.indexOf('<header id="controls">'), html.indexOf('</header>'));
  const brand = bar.slice(bar.indexOf('id="g-brand"'));
  assert.ok(bar.indexOf('id="g-brand"') >= 0 && bar.indexOf('id="g-brand"') < bar.indexOf('id="g-file"'), 'the name group comes first in the bar');
  const places = ['<span id="brand">Strings Separator</span>', '<span id="version" data-tip="tip.version">', '<a id="github" ', 'data-tip="tip.github"', '<svg '].map((part) => brand.indexOf(part));
  assert.ok(places.every((place, at) => place >= 0 && (at === 0 || place > places[at - 1])) && places.at(-1) < brand.indexOf('</div>'), `the name group holds ${brand.slice(0, 400)}`);
  assert.ok(!bar.includes('id="g-right"') && !bar.includes('id="language"'), 'the bar still holds the right group');
  const row = html.slice(html.indexOf('<div id="message-row"'), html.indexOf('<main'));
  const right = row.slice(row.indexOf('id="g-right"'));
  assert.ok(row.indexOf('id="g-right"') > row.indexOf('id="progress"'), 'the right group comes after the progress in the message row');
  const controls = ['id="language"', 'id="tips"', 'id="theme"', 'id="zoom-out"', 'id="zoom-fit"', 'id="zoom-in"'].map((id) => right.indexOf(id));
  assert.ok(controls.every((place, at) => place >= 0 && (at === 0 || place > controls[at - 1])) && !right.includes('id="version"'), `the right group holds ${right.slice(0, 600)}`);
});

// The keys the page names (data-i18n and the like in the HTML, t('…') in the scripts) are what is in the list,
// today and as later tasks add pages and scripts.
test('every key the page names is in the list, and every key of the list is named by the page', () => {
  const html = htmlNames().map(read).join('\n');
  const scripts = scriptNames().map(read).join('\n');
  const named = new Set();
  for (const found of html.matchAll(/data-(?:i18n|i18n-html|i18n-placeholder|i18n-label|tip)="([^"]+)"/g)) named.add(found[1]);
  for (const found of scripts.matchAll(/\bt\(\s*'([^']+)'/g)) named.add(found[1]);
  for (const key of named) assert.ok(key in TEXT.ko, `the page names '${key}', which is not in the list`);
  // keys that are put together where they are used: t(`family.${…}`)
  const families = [...scripts.matchAll(/\bt\(\s*`([a-z.-]+\.)\$\{/g)].map((found) => found[1]);
  for (const key of Object.keys(TEXT.ko)) {
    assert.ok(named.has(key) || families.some((family) => key.startsWith(family)), `'${key}' is in the list and nowhere in the page`);
  }
});

test('the controls drawn as signs have names in the three languages, and the page names each', () => {
  const html = read('index.html');
  for (const [id, key] of [['play', 'label.play'], ['stop', 'label.stop'], ['zoom-out', 'label.zoom-out'],
                           ['zoom-in', 'label.zoom-in'], ['language', 'label.language']]) {
    assert.match(html, new RegExp(`id="${id}"[^>]*data-i18n-label="${key}"`), id);
    for (const language of ['ko', 'en', 'ja']) assert.ok(TEXT[language][key].trim(), `${language} ${key}`);
  }
});

test('no sentence is written into a script, and no browser tooltip is used', () => {
  for (const name of scriptNames().filter((script) => script !== 'i18n.js')) {
    assert.ok(!/[가-힣ぁ-んァ-ヶ]/.test(withoutComments(read(name))), `a sentence is written into ${name}`);
  }
  for (const name of htmlNames()) assert.ok(!/\btitle=/.test(read(name)), `title= in ${name}`);
  for (const name of scriptNames()) {
    assert.ok(!/\.title\s*=|setAttribute\(\s*['"]title['"]/.test(read(name).replace(/document\.title/g, '')), `a tooltip is set in ${name}`);
  }
});

test('the balloon of start over says the roll shows every kind of note again, divisi, doubled and out of range among them', () => {
  const words = { ko: ['모든 종류', 'divisi', 'doubled', '음역 밖'], en: ['every kind', 'divisi', 'doubled', 'out of range'], ja: ['すべての種類', 'divisi', 'doubled', '音域外'] };
  for (const language of ['ko', 'en', 'ja']) {
    const tip = TEXT[language]['tip.start-over'];
    assert.ok(words[language].every((word) => tip.includes(word)), `${language}: ${tip}`);
  }
});

test("the balloon of start over says what it does: the sources are listened to again; the mix and the roll's view stay", () => {
  const words = { ko: ['소스', '믹서', 'view'], en: ['sources', 'mix', "view"], ja: ['ソース', 'ミキサー', 'view'] };
  const stayingListen = { ko: '믹서와 듣기', en: 'listening and', ja: 'ミキサー、試聴' };
  for (const language of ['ko', 'en', 'ja']) {
    const tip = TEXT[language]['tip.start-over'];
    assert.ok(words[language].every((word) => tip.includes(word)), `${language}: ${tip}`);
    assert.ok(!tip.includes(stayingListen[language]), `${language}: ${tip}`);
  }
});

test('the sentence of a render ends with how many notes the two engines place differently, when they can be compared', () => {
  const counts = { notes: 5, tracks: 2, deleted: 0 };
  for (const language of ['ko', 'en', 'ja']) {
    setLanguage(language);
    const plain = renderSentence(counts, null);
    assert.equal(renderSentence(counts, null, null), plain, language);
    assert.equal(renderSentence(counts, null, undefined), plain, language);
    for (const count of [0, 1, 2, 8525]) {
      const said = renderSentence(counts, null, count);
      assert.equal(said, plain + t('render.then') + t('engines.differ', { count: count.toLocaleString({ ko: 'ko-KR', en: 'en-US', ja: 'ja-JP' }[language]) }), `${language} ${count}`);
      assert.ok(!said.includes('{'), said);
    }
    // after a render that left notes deleted, it still comes last
    assert.ok(renderSentence({ ...counts, deleted: 2 }, null, 3).endsWith(t('engines.differ', { count: 3 })), language);
  }
  setLanguage('ko');
  assert.equal(renderSentence(counts, null, 0), '렌더 끝. 음 5개를 2트랙에. 두 엔진이 다르게 놓은 음 0개.');
  setLanguage('en');
  assert.equal(renderSentence(counts, null, 1), 'Render done. 5 notes on 2 tracks. Notes the two engines place differently: 1.');
  assert.equal(renderSentence(counts, null, 8525), 'Render done. 5 notes on 2 tracks. Notes the two engines place differently: 8,525.');
  setLanguage('ja');
  assert.equal(renderSentence(counts, null, 2), 'レンダリングが終わりました。ノート5個を2トラックに配置しました。2つのエンジンが異なるトラックに置いたノート: 2個。');
  setLanguage('ko');
});

test('a cancelled render counts the notes that are in no row now, not those a change just cost; the Japanese says the notes are where they are now', () => {
  const said = { ko: '그 변경으로', en: 'it left', ja: 'その変更で' };
  for (const language of ['ko', 'en', 'ja']) {
    setLanguage(language);
    const sentence = t('render.cancelled.unplaced', { count: '7' });
    assert.ok(sentence.includes('7') && !sentence.includes(said[language]), `${language}: ${sentence}`);
  }
  setLanguage('ja');
  assert.ok(!t('render.cancelled.changed').includes('元の場所'));
  setLanguage('ko');
});
