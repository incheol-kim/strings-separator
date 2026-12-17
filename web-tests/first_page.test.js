// The site's first page (index.html at the top of the repository) sends a visitor on to the manual in the language of
// their browser. Its own script is run here, without a browser, with stand-ins for navigator and location: as the
// program's page chooses its language, by the first two letters of navigator.language, whatever their case, and the
// English manual for any other language or none. node --test web-tests/
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

const top = new URL('../', import.meta.url);
const page = fs.readFileSync(new URL('index.html', top), 'utf8');
const scripts = [...page.matchAll(/<script>([\s\S]*?)<\/script>/g)].map((found) => found[1]);

// Where the page sends a browser that speaks `language` (the address it hands to location.replace).
function sentTo(language) {
  const went = [];
  new Function('navigator', 'location', scripts[0])({ language }, { replace: (address) => went.push(address) });
  assert.equal(went.length, 1, `one place for ${language}`);
  return went[0];
}

test('the first page sends a visitor to the manual in the language of their browser', () => {
  assert.equal(scripts.length, 1);
  const languages = ['ko', 'ko-KR', 'KO', 'ja', 'ja-JP', 'JA-jp', 'en', 'en-US', 'zh-TW', 'fr', '', undefined];
  assert.deepEqual(Object.fromEntries(languages.map((language) => [String(language), sentTo(language)])), {
    ko: 'docs/manual.html', 'ko-KR': 'docs/manual.html', KO: 'docs/manual.html',
    ja: 'docs/manual.ja.html', 'ja-JP': 'docs/manual.ja.html', 'JA-jp': 'docs/manual.ja.html',
    en: 'docs/manual.en.html', 'en-US': 'docs/manual.en.html', 'zh-TW': 'docs/manual.en.html',
    fr: 'docs/manual.en.html', '': 'docs/manual.en.html', undefined: 'docs/manual.en.html',
  });
  for (const address of new Set(languages.map(sentTo))) assert.ok(fs.existsSync(new URL(address, top)), address);
});
