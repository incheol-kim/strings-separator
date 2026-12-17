// A page in a headless browser (Edge or Chrome on this computer), driven over the DevTools
// protocol: what page_check.mjs (a look at the page) and
// page_smoke.mjs (the checks of the whole page) both stand on.
//
//   const page = await openPage(url, { width: 1600, height: 950, wait: 2 });   (WINDOW: the size when none is given)
//   const page = await openPage(url, { scale: 2 })           the same window drawn with twice the pixels (a device scale
//                                                            factor: 1 when none is given), for pictures that are enlarged
//   await page.evaluate('separator.S.doc.tracks.length')     the value of an expression in the page (a promise is awaited)
//   await page.size(1000, 800)                               the window's size, waited for until the page has drawn a frame at it
//   await page.size(1000, 800, { scale: 2 })                 the same, and the device scale factor from now on (kept when not given)
//   await page.click('#render')                              the real mouse, on the middle of the element (it throws,
//                                                            pressing nothing, when another element lies over that middle)
//   await page.mouse('down', x, y, { shift, ctrl, button })  the real mouse: 'down', 'move', 'up' (a drag), the left button or another
//   await page.key('Escape', { shift, ctrl, key, repeats })  a real key, by its code
//   await page.keyDown('ShiftLeft'), page.keyUp('ShiftLeft')  Shift or Ctrl held down, and let go (keyUp lets go any key page.key knows)
//   await page.key('ArrowUp', { repeats: 4, hold: true }), page.keyUp('ArrowUp')  a key held down (it repeats), and let go
//   await page.shot('out.webp', { selector: '#controls' })   a picture: of the window, or of an element's box
//   const undo = await page.beforeEveryLoad(source)          a script run in every page loaded from now on, before its own
//   await page.awake()                                       the page kept in front and in focus again (see awake below)
//   page.complaints                                          what the page threw or logged as an error
//   await page.close()
//   await waitUntil(() => condition, { seconds: 5 })         (here, outside the page) until a condition holds, at most so long
//
// Inside an expression `window.separator` holds the page's state, and three ways to wait are at hand:
// `await until(() => condition, 5)` until a condition holds (at most 5 seconds: then what it gave last),
// `await drawn()` until the page has drawn its next frame and the one after it (what a frame began, such
// as a drawing put off to the next frame, is then drawn too), and `await pause(0.5)` half a second, for
// a step whose time is what it tests.

import { spawn, spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

// Ends a process and what it started (a browser has many processes).
export function killTree(child) {
  if (child.exitCode !== null || child.pid === undefined) return;
  if (process.platform === 'win32') spawnSync('taskkill', ['/PID', String(child.pid), '/T', '/F'], { stdio: 'ignore' });
  else child.kill('SIGKILL');
}

// The window a page opens in when openPage is given no size (and the one a first visit of the smoke test has).
export const WINDOW = Object.freeze({ width: 1600, height: 950 });

// A wait of so many seconds: the turn of a poll (waitUntil, arrived), the moment the page is given to answer an
// input or a navigation, and a step whose time is what it tests (page.pause).
const pause = (seconds) => new Promise((resolve) => setTimeout(resolve, seconds * 1000));

// Waits until a process has ended, at most `seconds` long: true once it has (or when it never started), false when
// the time ran out first.
function ended(child, seconds) {
  return new Promise((resolve) => {
    if (child.pid === undefined || child.exitCode !== null || child.signalCode !== null) { resolve(true); return; }
    const late = setTimeout(() => resolve(false), seconds * 1000);
    child.once('exit', () => { clearTimeout(late); resolve(true); });
  });
}

// Waits until `test()` (it may give a promise) gives something true, asking it again every `every` seconds, at most
// `seconds` long: what it gave last.
export async function waitUntil(test, { seconds = 30, every = 0.1 } = {}) {
  const end = Date.now() + seconds * 1000;
  for (;;) {
    const value = await test();
    if (value || Date.now() >= end) return value;
    await pause(every);
  }
}

// What a key gives, by its code: Windows' virtual key code, the event's key (Shift held: the key of
// a US keyboard), the character it types ('' for none) and whether it lies on the number pad. null
// for a code page.key does not know.
const NAMED = { Escape: 27, Delete: 46, Enter: 13, ArrowLeft: 37, ArrowUp: 38, ArrowRight: 39, ArrowDown: 40 };
const SHIFTED_DIGITS = ')!@#$%^&*(';
// The keys that are held while others are pressed: their key, virtual key code, the bit of the
// events' modifiers they set, and the side of the keyboard (the event's location: 1 left, 2 right).
const MODIFIER_KEYS = {
  ShiftLeft: { key: 'Shift', virtual: 16, bit: 8, location: 1 }, ShiftRight: { key: 'Shift', virtual: 16, bit: 8, location: 2 },
  ControlLeft: { key: 'Control', virtual: 17, bit: 2, location: 1 }, ControlRight: { key: 'Control', virtual: 17, bit: 2, location: 2 },
};
// The mouse's buttons as the events' `buttons` count them.
const MOUSE_BUTTONS = { left: 1, right: 2, middle: 4 };
function keyOf(code, shift) {
  if (code === 'Space') return { virtual: 32, key: ' ', text: ' ', keypad: false };
  if (code === 'Minus') return { virtual: 189, key: shift ? '_' : '-', text: shift ? '_' : '-', keypad: false };
  if (code in NAMED) return { virtual: NAMED[code], key: code, text: code === 'Enter' ? '\r' : '', keypad: false };
  let found = /^Key([A-Z])$/.exec(code);
  if (found) {
    const key = shift ? found[1] : found[1].toLowerCase();
    return { virtual: found[1].charCodeAt(0), key, text: key, keypad: false };
  }
  found = /^Digit([0-9])$/.exec(code);
  if (found) {
    const key = shift ? SHIFTED_DIGITS[found[1]] : found[1];
    return { virtual: 48 + Number(found[1]), key, text: key, keypad: false };
  }
  found = /^Numpad([0-9])$/.exec(code);
  if (found) return { virtual: 96 + Number(found[1]), key: found[1], text: found[1], keypad: true };
  return null;
}

function browserFile() {
  const found = [
    process.env.BROWSER,
    'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
    'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
    'C:/Program Files/Google/Chrome/Application/chrome.exe',
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    '/usr/bin/google-chrome', '/usr/bin/chromium',
  ].filter((file) => file && fs.existsSync(file));
  if (!found.length) throw new Error('no Edge or Chrome was found (BROWSER names one)');
  return found[0];
}

// What is started and not yet closed: an interrupted tool ends it all with closeAll().
const live = new Set();
export async function closeAll() {
  await Promise.all([...live].map((dispose) => dispose()));
}

export async function openPage(url, { width = WINDOW.width, height = WINDOW.height, wait = 2, scale = 1 } = {}) {
  const file = browserFile();
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'page-check-'));
  let browser = null;
  // The temporary profile goes with the page, also when the start fails or is interrupted. The browser holds its
  // files until it has ended, so its end is waited for (a few seconds at most) before they are removed. A folder
  // that still cannot be removed (held a little longer on a slow computer) is named on stderr and left: ending the
  // page never fails a tool whose checks are done, whose status is theirs.
  let disposing = null;
  const dispose = () => disposing ??= (async () => {
    live.delete(dispose);
    if (browser) {
      const gone = ended(browser, 5);
      killTree(browser);
      await gone;
    }
    try {
      fs.rmSync(profile, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 });
    } catch (error) {
      console.error(`the browser's temporary folder could not be removed (${error.code ?? error.message}), and is left: ${profile}`);
    }
  })();
  live.add(dispose);
  try {
    browser = spawn(file, [
      '--headless=new', '--remote-debugging-port=0', `--user-data-dir=${profile}`, '--no-first-run', '--disable-gpu',
      '--autoplay-policy=no-user-gesture-required', '--mute-audio', `--window-size=${width},${height}`, 'about:blank',
    ], { stdio: ['ignore', 'ignore', 'pipe'] });
    return await attach(browser, dispose, url, { width, height, wait, scale });
  } catch (error) {
    await dispose();
    throw error;
  }
}

async function attach(browser, dispose, url, { width, height, wait, scale }) {
  let late;
  const listening = await new Promise((resolve, reject) => {
    let said = '';
    browser.stderr.on('data', (chunk) => {
      said += chunk;
      const found = /DevTools listening on (ws:\/\/[^\s]+)/.exec(said);
      if (found) resolve(found[1]);
    });
    browser.on('error', (error) => reject(new Error(`the browser could not be started: ${error.message}`)));
    browser.on('exit', () => reject(new Error(`the browser ended: ${said.slice(0, 400)}`)));
    late = setTimeout(() => reject(new Error('the browser did not start in 20 seconds')), 20000); // (a bound, not a wait)
  }).finally(() => clearTimeout(late));
  const port = new URL(listening).port;
  const pages = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  const socket = new WebSocket(pages.find((page) => page.type === 'page').webSocketDebuggerUrl);
  await new Promise((resolve) => socket.addEventListener('open', resolve));

  let last = 0;
  const waiting = new Map();
  const complaints = [];
  socket.addEventListener('message', ({ data }) => {
    const message = JSON.parse(data);
    if (message.id && waiting.has(message.id)) {
      const { resolve, reject } = waiting.get(message.id);
      waiting.delete(message.id);
      if (message.error) reject(new Error(message.error.message)); else resolve(message.result);
    } else if (message.method === 'Runtime.exceptionThrown') {
      const details = message.params.exceptionDetails;
      complaints.push(`threw: ${details.exception?.description || details.text} (${details.url || ''}:${details.lineNumber})`);
    } else if (message.method === 'Runtime.consoleAPICalled' && ['error', 'warning'].includes(message.params.type)) {
      complaints.push(`console.${message.params.type}: ${message.params.args.map((a) => a.value ?? a.description).join(' ')}`);
    } else if (message.method === 'Log.entryAdded' && message.params.entry.level === 'error') {
      complaints.push(`log: ${message.params.entry.text} (${message.params.entry.url || ''})`);
    }
  });
  // (An answer that does not come within a minute is an error here, not a wait without end. A call made on a
  // closed connection is refused at once, and the calls waiting when it closes are refused with it.)
  const send = (method, params = {}) => new Promise((resolve, reject) => {
    if (socket.readyState !== WebSocket.OPEN) { reject(new Error('the connection to the browser is closed')); return; }
    const id = ++last;
    const late = setTimeout(() => { waiting.delete(id); reject(new Error(`${method} was not answered within a minute`)); }, 60000);
    waiting.set(id, { resolve: (value) => { clearTimeout(late); resolve(value); }, reject: (error) => { clearTimeout(late); reject(error); } });
    socket.send(JSON.stringify({ id, method, params }));
  });

  // (the device scale factor: how many of the picture's pixels one of the page's is drawn with; 1 unless asked)
  let factor = scale;
  const resize = (w, h) => send('Emulation.setDeviceMetricsOverride', { width: w, height: h, deviceScaleFactor: factor, mobile: false });
  // The ways to wait inside an expression (see the head of the file), given to every document anew.
  const prepare = () => send('Runtime.evaluate', { expression: `(() => {
    window.pause = (seconds) => new Promise((resolve) => setTimeout(resolve, seconds * 1000));
    window.until = async (test, seconds = 10) => {
      const end = performance.now() + seconds * 1000;
      for (;;) {
        const value = await test();
        if (value || performance.now() >= end) return value;
        await pause(0.05);
      }
    };
    window.drawn = () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve())));
  })()` });
  // Kept in front and in focus: a headless page goes "hidden" after some seconds, and then its
  // timers run once a second, it draws no frame, and a picture is waited for without end. Said
  // after every navigation (another site is another process, which knows nothing of it), every
  // second while the page is open (keepingAwake: so that a step that waits a fraction of a second
  // never meets a hidden page, mid-step either), and by a tool whenever it likes (page.awake).
  const awake = async () => {
    await send('Emulation.setFocusEmulationEnabled', { enabled: true });
    await send('Page.bringToFront');
  };
  const keepingAwake = setInterval(() => { if (socket.readyState === WebSocket.OPEN) awake().catch(() => {}); }, 1000);
  keepingAwake.unref();
  socket.addEventListener('close', () => {
    clearInterval(keepingAwake);
    for (const { reject } of [...waiting.values()]) reject(new Error('the connection to the browser is closed'));
    waiting.clear();
  });
  // A navigation is over when the new document says it is complete: its module scripts have run by
  // then (they run before the document's load event). The wait after it is for what the page begins
  // on its own; alone it was once too short on a busy computer, and a step used the page's
  // `separator` before the page had made it. The document that is left is marked, so that its own
  // "complete" is never taken for the new one's.
  const arrived = async (to) => {
    const ask = 'document.readyState === "complete" && !window.__left';
    for (let tries = 0; tries < 300; tries++) {
      // (asked while one document gives way to the next, the page may not answer: ask again)
      const answer = await send('Runtime.evaluate', { expression: ask, returnByValue: true }).catch(() => null);
      if (answer?.result?.value === true) return;
      await pause(0.1);
    }
    throw new Error(`${to} was not loaded within 30 seconds`);
  };
  const go = async (to, seconds = wait) => {
    await send('Runtime.evaluate', { expression: 'window.__left = true' });
    const { errorText } = await send('Page.navigate', { url: to });
    if (errorText) throw new Error(`${to} could not be opened: ${errorText}`);
    await awake();
    await arrived(to);
    await pause(seconds);
    await prepare();
  };

  // The value of an expression in the page. What it throws is thrown here, as the page describes it.
  const evaluate = async (expression) => {
    const { result, exceptionDetails } = await send('Runtime.evaluate', {
      expression: `(async () => (${expression}))()`, awaitPromise: true, returnByValue: true,
    });
    if (exceptionDetails) throw new Error(exceptionDetails.exception?.description || exceptionDetails.text);
    return result.value;
  };
  // The window made w × h, waited for until the page has that size and has drawn a frame at it (what the
  // new size makes the page draw at its next frame, a ResizeObserver's, is drawn by then). `scale`: the device
  // scale factor from now on (as it was when not given).
  const size = async (w, h, { scale: to = factor } = {}) => {
    factor = to;
    await resize(w, h);
    // (written out, not with `until` and `drawn`: a document the page went to by itself has not been given them)
    const reached = await evaluate(`(async () => {
      for (const end = performance.now() + 5000; innerWidth !== ${w} || innerHeight !== ${h};) {
        if (performance.now() > end) return false;
        await new Promise((resolve) => setTimeout(resolve, 20));
      }
      await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve())));
      return true;
    })()`);
    if (!reached) throw new Error(`the window did not become ${w} × ${h}: the page is ${await evaluate('[innerWidth, innerHeight].join(" × ")')}`);
  };
  const middle = (selector) => evaluate(`(() => { const r = document.querySelector(${JSON.stringify(selector)}).getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })()`);
  let held = 0; // the buttons page.mouse holds down, counted as the events' `buttons` count them
  // A modifier key (MODIFIER_KEYS) going down or up, the events' modifiers being `modifiers` (its own
  // bit set as it goes down, cleared as it comes up).
  const modifier = (code, down, modifiers) => {
    const { key, virtual, location } = MODIFIER_KEYS[code];
    return send('Input.dispatchKeyEvent', { type: down ? 'rawKeyDown' : 'keyUp', code, key, windowsVirtualKeyCode: virtual, location, modifiers });
  };

  const page = {
    complaints,
    pause,
    evaluate,
    go,
    size,
    awake,
    // The mouse moved to a place (what hovering shows), and pressed there. What is pressed is first
    // scrolled into view where it lies in a pane that scrolls (a row's control, the button below the
    // rows), as a hand scrolls to what it presses. What a hand would press at its middle must be it
    // or within it: when something else lies there (the menu of the chosen notes, a panel), nothing
    // is pressed and the error names what lies there.
    async move(x, y) { await send('Input.dispatchMouseEvent', { type: 'mouseMoved', x, y }); },
    async hover(selector) { const [x, y] = await middle(selector); await page.move(x, y); },
    async click(selector) {
      await evaluate(`document.querySelector(${JSON.stringify(selector)}).scrollIntoView({ block: 'nearest', inline: 'nearest' })`);
      const [x, y] = await middle(selector);
      const over = await evaluate(`(() => {
        const chosen = document.querySelector(${JSON.stringify(selector)}), top = document.elementFromPoint(${x}, ${y});
        if (top && chosen.contains(top)) return null;
        if (!top) return 'nothing of the page lies at its middle (outside the window)';
        return top.tagName.toLowerCase() + (top.id ? '#' + top.id : '') + [...top.classList].map((name) => '.' + name).join('') + ' lies over its middle';
      })()`);
      if (over) throw new Error(`page.click(${JSON.stringify(selector)}): ${over}, at ${Math.round(x)}, ${Math.round(y)}`);
      for (const type of ['mousePressed', 'mouseReleased']) {
        await send('Input.dispatchMouseEvent', { type, x, y, button: 'left', clickCount: 1 });
      }
      await pause(0.15);
    },
    // The real mouse at a place of the window (x, y), Shift or Ctrl held: 'down' presses a button
    // (the left one, or `button`: 'right', 'middle'), 'move' moves the pointer (carrying the
    // buttons that are down: a drag, which a hand makes in several moves), 'up' lets a button go.
    // A second button may be pressed while one is held, and they may be let go in any order.
    // `buttons`, for a move: the buttons the page is told are held instead (0 while one is: as
    // when it was let go where the page never heard it).
    async mouse(type, x, y, { shift = false, ctrl = false, button = 'left', buttons = null } = {}) {
      const kind = { down: 'mousePressed', move: 'mouseMoved', up: 'mouseReleased' }[type];
      if (!kind) throw new Error(`page.mouse knows "down", "move" and "up", not "${type}"`);
      const bit = MOUSE_BUTTONS[button];
      if (!bit) throw new Error(`page.mouse knows the buttons ${Object.keys(MOUSE_BUTTONS).join(', ')}, not "${button}"`);
      if (type === 'down') held |= bit;
      if (type === 'up') held &= ~bit;
      const down = buttons ?? held;
      const moving = Object.keys(MOUSE_BUTTONS).find((name) => down & MOUSE_BUTTONS[name]) ?? 'none';
      const event = { type: kind, x, y, modifiers: (ctrl ? 2 : 0) | (shift ? 8 : 0), button: type === 'move' ? moving : button, buttons: down };
      if (type !== 'move') event.clickCount = 1;
      await send('Input.dispatchMouseEvent', event);
    },
    // A real key, pressed and let go, by its code (see keyOf), Shift or Ctrl held (what a key does
    // where the focus is cannot be seen with events a script makes). A key that types types its
    // character, unless Ctrl is held. `key`: the event's key instead of the key's own, typing
    // nothing; 'Process' is what a Korean input method gives while it holds the key, with the
    // virtual key code 229. `repeats`: how many times the key repeats by itself (held down) before
    // it is let go. `hold`: the key is not let go (page.keyUp(code) does it later), as a key held down while
    // other things are looked at.
    async key(code, { shift = false, ctrl = false, key = null, repeats = 0, hold = false } = {}) {
      const known = keyOf(code, shift);
      if (!known) throw new Error(`page.key knows Escape, Delete, Enter, Space, Minus, the arrows, Digit0-9, Numpad0-9 and KeyA-KeyZ, not "${code}"`);
      const common = { code, key: key ?? known.key, windowsVirtualKeyCode: key === 'Process' ? 229 : known.virtual,
                       modifiers: (ctrl ? 2 : 0) | (shift ? 8 : 0), isKeypad: known.keypad };
      const text = ctrl || key !== null ? '' : known.text;
      const down = text ? { type: 'keyDown', ...common, text, unmodifiedText: text } : { type: 'rawKeyDown', ...common };
      // (Ctrl and Shift go down before the key and come up after it, as a hand presses them)
      if (ctrl) await modifier('ControlLeft', true, 2);
      if (shift) await modifier('ShiftLeft', true, common.modifiers);
      for (let time = 0; time <= repeats; time++) await send('Input.dispatchKeyEvent', { ...down, autoRepeat: time > 0 });
      if (!hold) await send('Input.dispatchKeyEvent', { type: 'keyUp', ...common });
      if (shift) await modifier('ShiftLeft', false, ctrl ? 2 : 0);
      if (ctrl) await modifier('ControlLeft', false, 0);
      await pause(0.15);
    },
    // A key that is held while other things are done (ShiftLeft, ShiftRight, ControlLeft,
    // ControlRight), pressed down and later let go. While it is held page.mouse and page.key are
    // told of it as ever ({ shift: true }, { ctrl: true }).
    async keyDown(code) {
      if (!MODIFIER_KEYS[code]) throw new Error(`page.keyDown knows ${Object.keys(MODIFIER_KEYS).join(', ')}, not "${code}"`);
      await modifier(code, true, MODIFIER_KEYS[code].bit);
      await pause(0.1);
    },
    async keyUp(code) {
      const plain = !MODIFIER_KEYS[code] && keyOf(code, false);
      if (plain) {
        await send('Input.dispatchKeyEvent', { type: 'keyUp', code, key: plain.key, windowsVirtualKeyCode: plain.virtual, modifiers: 0, isKeypad: plain.keypad });
        await pause(0.15);
        return;
      }
      if (!MODIFIER_KEYS[code]) throw new Error(`page.keyUp knows ${Object.keys(MODIFIER_KEYS).join(', ')} and the keys page.key knows, not "${code}"`);
      await modifier(code, false, 0);
      await pause(0.1);
    },
    // A picture into `file` (.png, .webp or .jpg by its name). `selector`: only that element's box,
    // `pad` pixels more on every side; `clip`: [x, y, width, height] of the window; `scale`: how many
    // times larger the part is taken (with a selector or a clip). Returns the picture's size in the
    // page's pixels; the file holds `scale` times the device scale factor as many pixels each way (the
    // device scale factor alone for the whole window).
    async shot(file, { selector = null, pad = 0, clip = null, quality = 82, scale = 1 } = {}) {
      const kind = /\.webp$/i.test(file) ? 'webp' : /\.jpe?g$/i.test(file) ? 'jpeg' : 'png';
      let box = clip;
      if (selector) {
        box = await evaluate(`(() => { const r = document.querySelector(${JSON.stringify(selector)}).getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })()`);
        box = [box[0] - pad, box[1] - pad, box[2] + 2 * pad, box[3] + 2 * pad];
      }
      const params = { format: kind };
      if (kind !== 'png') params.quality = quality;
      if (box) {
        const [x, y] = [Math.max(0, Math.floor(box[0])), Math.max(0, Math.floor(box[1]))];
        params.clip = { x, y, width: Math.ceil(box[0] + box[2]) - x, height: Math.ceil(box[1] + box[3]) - y, scale };
      }
      await send('Page.bringToFront');
      const { data } = await send('Page.captureScreenshot', params);
      fs.mkdirSync(path.dirname(path.resolve(file)), { recursive: true });
      fs.writeFileSync(file, Buffer.from(data, 'base64'));
      return params.clip ? [params.clip.width, params.clip.height] : await evaluate('[innerWidth, innerHeight]');
    },
    // A script that runs in every page loaded from now on, before the page's own scripts (to make
    // the page believe something from its first moment: an answer of the server, say). Gives back a
    // function that takes it away again (for the pages loaded after that).
    async beforeEveryLoad(source) {
      const { identifier } = await send('Page.addScriptToEvaluateOnNewDocument', { source });
      return () => send('Page.removeScriptToEvaluateOnNewDocument', { identifier });
    },
    async close() {
      socket.close();
      await dispose();
    },
  };

  await send('Runtime.enable');
  await send('Log.enable');
  await send('Page.enable');
  await resize(width, height); // (on the blank page the browser opens with, where nothing is drawn to wait for)
  await go(url);
  return page;
}
