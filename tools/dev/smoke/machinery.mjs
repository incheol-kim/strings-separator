// The machinery of the page's smoke test (tools/dev/page_smoke.mjs): the tool's temporary folder and
// the pieces in it, the servers, the browser, and the run of the groups' steps.
//
// A group is a file of this folder that gives its steps, in the order they are to run:
//
//   export default function (step, ctx) {
//   const { piece } = ctx;
//
//   step('what the step shows', async (page, context) => { ... });
//   }
//
// (the function's body stands at the left edge, as the steps do). A step fails by throwing; its
// `context` is ctx. Before the first step of every group the tool's temporary folder holds the copies
// of the pieces and nothing else, and ctx.begin() gives the page the state of a first visit, so that a
// group runs alone (--only) as it runs after the others; its first step opens the file it works on.
// What ctx holds:
//   ctx.page()       the page (browser.mjs) the steps work in, once the run has begun
//   ctx.base         the server's address, e.g. http://127.0.0.1:5960, once the run has begun
//   ctx.root         the repository's top, absolute, with forward slashes
//   ctx.scratch      the tool's temporary folder (see `scratch` below)
//   ctx.piece(name)  the path of a copy of a sample to open (see PIECES): never open the files of samples/
//   ctx.shot(name, part)  `await ctx.shot("name")` saves <folder>/name.png (nothing without --shots);
//                    `ctx.shot("name", { clip: [x, y, width, height] })` only that part of the window
//   ctx.startExtra(name, words, env), ctx.endExtra(started)  more servers (below)
//   ctx.openPage(url)  a second page, in a browser of its own (browser.mjs)
//   ctx.begin()      a first visit: nothing kept in the browser, the page loaded anew at WINDOW's size
//                    (browser.mjs), then the dark theme and Korean
// The server keeps what it remembers of a file in <scratch>/home, emptied before every step.
// The server is the one this test started (`uv run strings-separator serve`); it is ended when
// the test ends, also after a failure or an interrupt, and the port is checked to be free again.
// A step may start more servers (startExtra: other words for serve, such as --engine model, and
// more of the environment), each on a free port of 127.0.0.1 with a user's folder of its own,
// <scratch>/home-<name>, ended by the step (endExtra) or, after a failure or an interrupt, at the end.
// STRINGS_SEPARATOR_MODEL, for tests only, names another file as the program's model: a server given
// one that is not there is the program without its model.
//
// Another tool that works on the page as this test does (tools/dev/manual_shots.mjs, the manual's
// pictures) takes its parts from here: makeScratch() and freshScratch() (the temporary folder and the
// copies of the pieces: piece(name), PIECES, scratch), freePort(), spawnServer() and ended() (a server
// of the program, and its end), firstVisit() (the state of a first visit, in a language and at a size).

import { spawn } from 'node:child_process';
import fs from 'node:fs';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { openPage, closeAll, killTree, waitUntil, WINDOW } from '../browser.mjs';

export const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../..').replaceAll('\\', '/');

let shotsFolder = null;
let server = null;
let page = null;
let status = 1;
let finishing = null;

// The pieces the steps open: copies made anew as every group begins, in the tool's own temporary folder
// (removed by finish, also after a failure or an interrupt), never the files of samples/, so that a save into
// "the file's own folder" cannot write into the repository, even from a step that forgets to set the
// folder. piece(name) is the copy's path, absolute, with forward slashes.
export const PIECES = { sketch: 'samples/sketches/mozart-k525-2.one.mid', sketchTwo: 'samples/sketches/mozart-k525-2.two.mid',
                        coriolan: 'samples/beethoven-coriolan.mid', coriolanSketch: 'samples/sketches/beethoven-coriolan.one.mid',
                        notMidi: 'samples/SOURCES.md' };
// The tool's temporary folder: pieces/ (the copies), saved/ and kept/ (what the save steps write) and
// home/ (the user's folder of the server it starts).
export let scratch = null;
export const piece = (name) => `${scratch}/pieces/${path.basename(PIECES[name])}`;

// The tool's temporary folder made, in the system's, its name beginning with `prefix`.
export function makeScratch(prefix = 'separator-smoke-') {
  scratch = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), prefix))).replaceAll('\\', '/');
}
// The tool's temporary folder as every group finds it: the copies of the pieces and nothing else
// (nothing a step saved, and nothing a server kept).
export function freshScratch() {
  for (const entry of fs.readdirSync(scratch)) fs.rmSync(`${scratch}/${entry}`, { recursive: true, force: true });
  fs.mkdirSync(`${scratch}/pieces`);
  for (const name of Object.keys(PIECES)) fs.copyFileSync(`${root}/${PIECES[name]}`, piece(name));
}

export const freePort = () => new Promise((resolve, reject) => {
  const probe = net.createServer();
  probe.on('error', reject);
  probe.listen(0, '127.0.0.1', () => {
    const { port } = probe.address();
    probe.close(() => resolve(port));
  });
});

const answers = async (base) => {
  try {
    return (await fetch(`${base}/api/status`, { signal: AbortSignal.timeout(2000) })).ok;
  } catch {
    return false;
  }
};

// A server of the program on that port of 127.0.0.1 (`uv run strings-separator serve`), with the words
// given after serve and the environment given, its user's folder `home`. `keep` is given the server
// ({ base, stop, said }: said() is what it printed so far) at once, before the wait, so that an interrupt
// can end what was spawned.
export async function spawnServer(port, { words = [], env = {}, home = `${scratch}/home` } = {}, keep = () => {}) {
  const command = process.platform === 'win32' ? 'uv.exe' : 'uv';
  const child = spawn(command, ['run', 'strings-separator', 'serve', ...words, '--port', String(port), '--no-open'],
    { cwd: root, stdio: ['ignore', 'pipe', 'pipe'], detached: process.platform !== 'win32',
      env: { ...process.env, STRINGS_SEPARATOR_HOME: home, ...env } });
  let said = '';
  let ended = null;
  child.stdout.on('data', (chunk) => { said += chunk; });
  child.stderr.on('data', (chunk) => { said += chunk; });
  child.on('error', (error) => { ended = `could not start: ${error.message}`; });
  child.on('exit', (code) => { ended = `ended with status ${code}`; });
  const base = `http://127.0.0.1:${port}`;
  const stop = () => {
    if (process.platform === 'win32') killTree(child);
    else if (child.pid) { try { process.kill(-child.pid, 'SIGTERM'); } catch { /* already gone */ } }
  };
  const started = { base, stop, said: () => said };
  keep(started);
  const answered = await waitUntil(async () => ended !== null || await answers(base), { seconds: 30, every: 0.25 });
  if (answered && ended === null) return started;
  stop();
  throw new Error(ended !== null ? `the server ${ended}:\n${said.slice(-800)}` : `the server did not answer in 30 seconds:\n${said.slice(-800)}`);
}

// The server the steps work with.
const startServer = (port) => spawnServer(port, {}, (started) => { server = started; });

// Servers a step starts besides it (startExtra), each on a free port with a user's folder of its own,
// <scratch>/home-<name>: ended by the step (endExtra), or by finish after a failure or an interrupt.
const extras = new Set();
async function startExtra(name, words, env = {}) {
  return spawnServer(await freePort(), { words, env, home: `${scratch}/home-${name}` }, (started) => extras.add(started));
}
// Ends a server and waits until nothing answers on its port; false when something still does.
export async function ended({ base, stop }) {
  stop();
  return waitUntil(async () => !(await answers(base)), { seconds: 10, every: 0.25 });
}
async function endExtra(started) {
  extras.delete(started);
  if (!(await ended(started))) throw new Error(`something still answers on ${started.base}`);
}

// Ends the browser and the servers, once: a second call (a second interrupt) gets the same run.
const finish = () => finishing ??= (async () => {
  await closeAll().catch(() => {});
  page = null;
  // (the servers before the folder: one still running may hold a file there)
  for (const started of [...extras, ...(server ? [server] : [])]) {
    extras.delete(started);
    if (started === server) server = null;
    // Nothing may listen on that port any more.
    if (await ended(started)) console.log(`the server on ${started.base} is ended: nothing answers there`);
    else {
      console.log(`! something still answers on ${started.base}`);
      status = 1;
    }
  }
  if (scratch) fs.rmSync(scratch, { recursive: true, force: true }); // (the copies of the pieces, and what the save steps wrote)
})();

// The state of a first visit, which every group begins with: nothing kept in the browser (the theme,
// the language, the settings), the page loaded anew at WINDOW's size; then the dark theme and Korean, set
// with the page's own controls where the browser prefers another (the headless browser prefers light).
const begin = () => firstVisit(page, server.base);

// A first visit of the page (browser.mjs) to the server at `base`: nothing kept in the browser, the page
// loaded anew at the size given (WINDOW's when none is), then the dark theme and the language given, set
// with the page's own controls.
export async function firstVisit(page, base, { language = 'ko', width = WINDOW.width, height = WINDOW.height } = {}) {
  await page.evaluate('localStorage.clear()');
  await page.size(width, height);
  await page.go(`${base}/`);
  const seen = await page.evaluate(`(async () => {
    for (let tries = 0; document.getElementById('language').options.length === 0 && tries < 50; tries++) await pause(0.1); // (the page has begun)
    if (document.documentElement.dataset.theme !== 'dark') document.getElementById('theme').click();
    const select = document.getElementById('language');
    if (select.value !== ${JSON.stringify(language)}) {
      select.value = ${JSON.stringify(language)};
      select.dispatchEvent(new Event('change'));
    }
    await pause(0.3);
    return { theme: document.documentElement.dataset.theme, language: document.documentElement.lang, file: window.separator?.S.file ?? null };
  })()`);
  if (seen.theme !== 'dark' || seen.language !== language || seen.file !== null) throw new Error(`a first visit is not dark, in ${language} and empty: ${JSON.stringify(seen)}`);
}

const USAGE = 'node tools/dev/page_smoke.mjs [--shots=<folder>] [--only=<group>,<group>] [--list]';

// Runs the steps of these groups ({ name: the group file's function }, in the order they are to run)
// as the command's words say, and ends the process: status 0 when every step passed, else 1.
export async function run(groups) {
  const words = process.argv.slice(2);
  const valueOf = (name) => words.find((word) => word.startsWith(`--${name}=`))?.slice(name.length + 3) ?? null;
  const unknown = words.filter((word) => word !== '--list' && !/^--(shots|only)=./.test(word));
  const only = valueOf('only')?.split(',') ?? null;
  const strange = only?.filter((name) => !Object.hasOwn(groups, name)) ?? [];
  if (unknown.length || strange.length) {
    console.log(unknown.length ? `unknown: ${unknown.join(' ')}` : `no group ${strange.join(', ')}: the groups are ${Object.keys(groups).join(', ')}`);
    console.log(USAGE);
    process.exit(1);
  }
  shotsFolder = valueOf('shots');

  const ctx = {
    page: () => page,
    base: null,
    root,
    scratch: null,
    piece,
    async shot(name, part = {}) {
      if (!shotsFolder) return;
      await page.shot(`${shotsFolder}/${name}.png`, part);
    },
    startExtra,
    endExtra,
    openPage,
    begin,
  };
  // Every group's steps, in order; the first of each marked (ctx.scratch is set before: a group takes it as it gives its steps).
  const stepsOf = () => Object.entries(groups).filter(([name]) => !only || only.includes(name)).flatMap(([group, give]) => {
    const given = [];
    give((name, run) => given.push({ group, name, run, first: given.length === 0 }), ctx);
    return given;
  });

  if (words.includes('--list')) {
    for (const { name } of stepsOf()) console.log(name);
    process.exit(0);
  }

  for (const signal of ['SIGINT', 'SIGTERM']) {
    process.on(signal, () => {
      console.log(`${signal}: ending the server and the browser`);
      finish().finally(() => process.exit(1));
    });
  }

  try {
    makeScratch();
    ctx.scratch = scratch;
    const steps = stepsOf();
    const port = await freePort();
    await startServer(port);
    page = await openPage(`${server.base}/`);
    ctx.base = server.base;
    status = 0;
    for (const { group, name, run, first } of steps) {
      if (finishing) break;
      // What the server keeps of the work on a file is the steps' own: each begins with none of it. What
      // the page still had to keep of the step before is dropped first, and what it was sending is
      // waited for (it keeps a change half a second after it); the file still open then counts nothing
      // as kept, so that its next save is not refused as built on what is gone.
      await page.evaluate('window.separator?.keeping?.quiet()').catch(() => {});
      const complained = page.complaints.length;
      try {
        if (first) {
          try {
            freshScratch();
            await begin();
          } catch (error) {
            throw new Error(`as the group ${group} began: ${error.message}`);
          }
        }
        fs.rmSync(`${scratch}/home`, { recursive: true, force: true });
        // (in front and in focus, as after a navigation: a page left some seconds without one may
        // draw a frame a second, and a step that waits a fraction of a second for it fails; the page
        // is kept so every second during the step too, browser.mjs)
        await page.awake();
        await run(page, ctx);
        console.log(`${name}: ok`);
      } catch (error) {
        console.log(`${name}: FAILED: ${error.message}`);
        // What the page was like when the step failed, and what it complained of meanwhile: a script
        // that did not load, say, leaves a page that is complete and has no `separator`.
        const then = await page.evaluate('({ at: location.href, ready: document.readyState, separator: typeof window.separator })')
          .catch((unreadable) => ({ unreadable: unreadable.message }));
        console.log(`  (the page then: ${JSON.stringify(then)}; its complaints during the step: ${JSON.stringify(page.complaints.slice(complained))})`);
        // And what the server has said last (a page that could not reach it says only that).
        if (server) console.log(`  (the server then: ${JSON.stringify(server.said().slice(-800))})`);
        status = 1;
        break;
      }
    }
  } catch (error) {
    console.log(`FAILED: ${error.message}`);
    status = 1;
  }
  await finish();
  console.log(status === 0 ? 'ok' : 'FAILED');
  process.exit(status);
}
