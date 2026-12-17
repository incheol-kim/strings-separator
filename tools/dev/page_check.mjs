// Looks at the page in a headless browser (Edge or Chrome on this computer): a picture, values,
// and whatever the page's console complained of.
//
//   node tools/dev/page_check.mjs <url> [--wait=2] [--size=<width>x<height>] [--shot=<png>]
//        [--eval=<expression>] [--click=<selector>] [--key=<code>] ...
//
// --size: the window's size (without it, browser.mjs's WINDOW). --eval, --click and --key are done in
// the order they are written, after the wait. An --eval is a JavaScript expression run in the page;
// a promise is awaited and the value printed as JSON.
// `window.separator` holds the page's state (S) and its player; `await pause(0.5)` waits inside an
// expression. --click presses the real mouse on the middle of the element, --key presses a real
// key (Space, Enter, ArrowLeft, KeyZ ...): what a key or a press does where the focus is cannot
// be seen with events a script makes. The picture is taken last (.png, .webp or .jpg by its name).
// The command ends with status 1 when the page threw an error or logged one.
//
// The server to look at is one started for it, with a user's folder of its own:
//   STRINGS_SEPARATOR_HOME=temp/check-home uv run strings-separator serve --port N --no-open
// The work kept for a piece is found by the file's content: a sample opened through a server with
// the real folder writes over what the owner kept on that sample.

import { openPage, WINDOW } from './browser.mjs';

const args = process.argv.slice(2);
const url = args.find((word) => !word.startsWith('--'));
const option = (name, otherwise) => {
  const found = args.find((word) => word.startsWith(`--${name}=`));
  return found ? found.slice(name.length + 3) : otherwise;
};
if (!url) {
  console.error('usage: node tools/dev/page_check.mjs <url> [--wait=2] [--size=<width>x<height>] [--shot=<png>] [--eval=<expression>]...');
  process.exit(2);
}
const steps = args.filter((word) => /^--(eval|click|key)=/.test(word))
  .map((word) => ({ kind: word.slice(2, word.indexOf('=')), what: word.slice(word.indexOf('=') + 1) }));
const [width, height] = option('size', `${WINDOW.width}x${WINDOW.height}`).split('x').map(Number);

let page;
try {
  page = await openPage(url, { width, height, wait: Number(option('wait', '2')) });
} catch (error) {
  console.error(error.message);
  process.exit(2);
}
let status = 0;
try {
  for (const { kind, what } of steps) {
    if (kind === 'key') {
      await page.key(what);
    } else if (kind === 'click') {
      await page.click(what);
    } else {
      try {
        console.log(JSON.stringify(await page.evaluate(what)));
      } catch (error) {
        console.log(`! ${what}\n  ${error.message}`);
        status = 1;
      }
    }
  }
  const shot = option('shot', null);
  if (shot) await page.shot(shot);
  for (const complaint of page.complaints) console.log(`! ${complaint}`);
  if (page.complaints.length) status = 1;
} finally {
  await page.close();
}
process.exit(status);
