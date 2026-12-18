// The page: its state S, the start, opening a file, the bar of controls (the settings, the engine chosen
// for the piece, Render and auto-arrange), how far a render or auto-arrange is and Cancel (beside the
// message line), what the rows' controls do, the borders between the rows, the
// piano roll and the score, the time axis that the ruler, the rows, the roll and the score share (scrolling
// and zooming, drawn again once a frame), and the one place where Escape is heard. The rows are rows.js, the
// piano roll roll.js, the score under it score.js (drawn by score_view.js),
// choosing its notes choosing.js, the menu of the chosen notes (with its keys) menu.js, a hand on them and
// the undo history hand.js, the two panels panels.js, playing (the transport, the listen toggles, the
// sound, the playhead) playing.js with the player sound.js, the drawing draw.js, the server api.js, the
// work on a file kept between visits keeping.js, the help balloons tips.js; the rules of the state are the
// pure modules (state.js, mix.js, geometry.js, i18n.js, soundfont.js, notation.js, engrave.js, progress.js),
// tested with node --test.
//
// The page holds what the server gave it (each answer's shape is said where it is asked for, api.js,
// and where it is made, strings_separator/server.py): the file's bytes, the document read from them,
// the project state, which notes are no music. The server keeps nothing in memory, so every request
// carries the bytes and the state; it keeps the work on a file in the user's folder (keeping.js), and
// gives it back when the file opens again (take).

import { api, toBase64 } from './api.js';
import { breakOffGesture, choose, gestureUnderWay, initChoosing } from './choosing.js';
import { formatClock, onIncremental, paneHeights, scoreShown, xToTick } from './geometry.js';
import { hand, initHand, pushStep, redo, undo } from './hand.js';
import { LANGUAGES, cancelledSentence, engineTip, firstLanguage, getLanguage, modelLine, openedSentence, progressSentence, renderSentence, setLanguage, t } from './i18n.js';
import { initKeeping, quiet, remember, sendNow, taken } from './keeping.js';
import { initMenu, showMenu } from './menu.js';
import { keptMix, listenAfterRender } from './mix.js';
import { closePanels, initPanels, panelOpen, refreshPanels } from './panels.js';
import { fileOpened, heard, initPlaying, placePlayhead, player, showSound, soundAgain, soundStatus, typedIn } from './playing.js';
import { answerApplies, cancelOn, jobName, progressView, remaining, stopDue, timed, watched } from './progress.js';
import { drawScore, drawScoreSoon, initScore, scoreContent, scoreFacts, showScore } from './score.js';
import { differsNow, drawRoll, fitHeight, fitRoll, initRoll, placeOf, showRoll, shownNotes } from './roll.js';
import { buildRows, drawRows, pieceLines, showRows } from './rows.js';
import { addTarget, autoNumber, canRedo, canUndo, clefAfterPress, differsFromFirst, engineAfter, engineChangeable, engineShown, engineUsable, escapeTakes, firstKinds, firstPage, keptClefs, keptSession, manualOf, modelNotice, numberFieldFocus, stepsNumberField,
         nothingToCompute, openedFacts, openingEngine, openingProblem, rememberResult, removeTarget, renderCounts,
         renderDue, renderedKey, resultFor, resultsAtOpen, resumedPage, saveBlock, saveFolder, setSource, setTargetInstrument, setTargetSetting,
         staleRender, unplaced, withDivisi, withRender, withResult } from './state.js';
import { balloonShown, hideBalloon, initTips, setTip, setTips } from './tips.js';

const $ = (id) => document.getElementById(id);
const light = () => document.documentElement.dataset.theme === 'light';
// What the page remembers in this browser: strings-separator.theme, .language, .tips, .sound,
// .folder (where the last save went), .split and .score (the heights the borders below the rows and below the roll were
// dragged to), and auto-arrange's settings .safe, .divisi-to and .tracks-to (for every file, not with the
// work on one). A browser that refuses to keep anything (a setting, a private window) leaves the page
// working; it only forgets.
function kept(name) {
  try {
    return localStorage.getItem(`strings-separator.${name}`);
  } catch {
    return null;
  }
}
function keep(name, value) {
  try {
    localStorage.setItem(`strings-separator.${name}`, value);
  } catch { /* not kept */ }
}

// What is listened to, and which side the roll shows, as a file opens (when its kept work does not say).
const firstListen = () => firstPage().listen;
const firstRollView = () => firstPage().rollView;

export const S = {
  file: null, // { name, folder, source, midi }: folder and source are null for a file that was dropped
  doc: null,
  aside: {},
  project: null,
  rendered: null,
  mix: {},
  clefs: {}, // { target id: 'auto' }: the targets whose staff is in treble and bass (state.withClef); kept with the work
  listen: firstListen(),
  view: { pxPerTick: 0.05, scrollTick: 0 },
  busy: null, // null | 'open' | 'render' | 'auto' | 'save'
  roll: { top: 84, pxPerKey: 10 }, // the piano roll's pitch axis (geometry.fitPitch)
  rollView: firstRollView(), // which side the roll shows (nothing of the render or the sound)
  rollKinds: firstKinds(), // which kinds of result notes the roll shows (state.KINDS): all, as every file opens; not kept
  chosen: [], // the result notes chosen, by id, in the order they were chosen
  anchor: null, // the note last pressed without Shift (where a Shift+press reaches from)
  box: null, // the box being drawn to choose notes: { tick0, tick1, low, high }
  history: { past: [], future: [] }, // undo and redo (state.pushed, undone, redone); emptied when a file opens
  // The engine chosen for the open file (#engine; as it opens: state.openingEngine): Render and auto-arrange ask
  // for it. A setting of the piece, kept with the work on the file; no step of the history. null until a file is
  // open and the server has said what it offers.
  engine: null,
  // Each engine's last result for the open file, by engine (state.rememberResult, resultsAtOpen): shown at once
  // when that engine is chosen again while it still fits the piece (state.resultFor). This visit only: emptied
  // when a file opens, never kept.
  results: {},
  // { key, count, lost }: the name the server keeps the open file's work under, the count of what it
  // keeps that a save builds on, and whether what it kept did not fit (state.keptSession, keeping.js);
  // a new object for every file opened. null: nothing is kept for the file.
  session: null,
};

// auto-arrange's settings beside its button: on and off with it. The two numbers, each with the key of
// its rule (state.autoNumber) and the name the browser keeps it by.
const AUTO_SETTINGS = ['auto-divisi-to', 'auto-tracks-to', 'auto-safe'];
const AUTO_NUMBERS = [['auto-divisi-to', 'divisiTo', 'divisi-to'], ['auto-tracks-to', 'tracksTo', 'tracks-to']];

// The first ranges of the five strings, as the server has them (GET /api/status).
let defaultRanges = null;
// The user's Downloads folder, where a file that was dropped is saved first (GET /api/status).
let downloads = '';
// The largest file the server takes from the page (GET /api/status; null until it has said).
let largestFile = null;
// What the server said of itself (GET /api/status; null until it has said): of it the page reads here the engine
// a piece opens with when none is kept for it (`engine`), the engines it offers with why one cannot be used
// (`engines`), and why it cannot use the model it was started for (`modelProblem`).
let status = null;
// Whether the page has said in this visit that the program cannot use its trained model (state.modelNotice).
let modelTold = false;

// --- saying things -----------------------------------------------------------------------------------

let said = { text: '', kind: '' };

// The one line under the controls. `text`: a sentence, or a function that says it (said again in
// the new language when the language changes); kind: 'good', 'bad' or ''.
export function say(text, kind = '') {
  said = { text, kind };
  $('message').textContent = typeof text === 'function' ? text() : text;
  $('message').className = kind;
}

function fail(error) {
  say(error.message || String(error), 'bad');
}

// That the program cannot use its trained model, and why, as the server names the problem: once a visit
// (state.modelNotice) as the page starts (the status) or as a file opens whose kept engine is the model;
// `always`, after a render or auto-arrange that asked for the model and was answered by the rules. After what
// the message line says then (the file's sentence, the render's), or alone, as i18n.modelLine joins them.
function tellModel(problem, always = false) {
  const kind = modelNotice(problem, modelTold, always);
  if (!kind) return;
  modelTold = true;
  const line = modelLine(said, kind);
  say(line.text, line.kind);
}

// Does one thing at a time with the server: `work` runs while S.busy says what it is (opening,
// Render, auto-arrange and its settings, the resets, adding a target and a target's instrument, own settings and ×,
// undo, redo and the menu of the chosen notes with its keys are off meanwhile: an answer would undo
// them), the message line says `sentence` (as say takes it), and what it throws is said there. Asked
// while busy, nothing is done.
export async function busy(kind, sentence, work) {
  if (S.busy) return;
  S.busy = kind;
  showControls();
  showMenu();
  say(sentence);
  try {
    await work();
  } catch (error) {
    fail(error);
  } finally {
    S.busy = null;
    showControls();
    showMenu();
  }
}

// --- the controls as the state has them --------------------------------------------------------------

// What is on and what is pressed: a file's controls once a file is open, the actions not while the
// page is busy, Render only while a render would give something else than the last one, or
// another engine than the one chosen made the last one, or a note has no place (state.renderDue), the
// engine (showEngine), the resets only while there is such a note, undo and redo only while there is a
// step to take. #save by its rule (saveBlock): never while busy, and its balloon says why it is off; the name and the
// folder of the save not while it runs. The bar of how far a render or auto-arrange is, while one runs, and
// Cancel on until it is pressed for it (progress.watched, cancelOn). Then the work is kept, if it changed
// (keeping.remember): every change of the state comes through here (refresh too).
function showControls() {
  const open = Boolean(S.doc), free = !S.busy;
  $('progress').hidden = !watched(S.busy);
  if (watched(S.busy)) $('message').setAttribute('aria-busy', 'true'); else $('message').removeAttribute('aria-busy');
  $('cancel').disabled = !cancelOn(S.busy, watching?.pressed ?? false);
  $('open').disabled = !free;
  for (const id of ['manage', 'divisi', 'doubling', 'pedal', 'ranges']) $(id).disabled = !open;
  for (const id of ['auto', ...AUTO_SETTINGS, 'add-target', 'start-over']) $(id).disabled = !open || !free;
  $('render').disabled = !open || !free || !renderDue(S.doc, S.project, S.rendered, S.engine, S.aside);
  showEngine();
  $('reset-fixed').disabled = !open || !free || manualOf(S.project, 'fixed').length === 0;
  $('reset-deleted').disabled = !open || !free || manualOf(S.project, 'deleted').length === 0;
  $('undo').disabled = !open || !free || !canUndo(S.history);
  $('redo').disabled = !open || !free || !canRedo(S.history);
  for (const id of ['play', 'stop', 'listen-source', 'listen-target']) $(id).disabled = !open;
  $('listen-source').checked = S.listen.source;
  $('listen-target').checked = S.listen.target;
  if (open) {
    if (document.activeElement !== $('divisi')) $('divisi').value = String(S.project.divisi);
    $('doubling').setAttribute('aria-pressed', String(S.project.doubling));
    $('pedal').setAttribute('aria-pressed', String(S.project.pedal));
  }
  for (const id of ['save-name', 'save-folder']) $(id).disabled = !open || S.busy === 'save';
  for (const id of ['incremental', 'include-deleted']) $(id).disabled = !open;
  const block = saveBlock(S.doc, S.project, S.aside, S.busy);
  $('save').disabled = block !== null;
  setTip($('save'), block ? t(`save.why.${block}`) : ''); // (on: the balloon of its own, data-tip)
  if (open) $('include-deleted').checked = S.project.includeDeleted;
  showRows();
  remember();
}

// #engine: an option for each engine the server offers, in its order, named in the language that is set; one
// the server cannot use is there but cannot be chosen, and the select's balloon says why (i18n.engineTip);
// showing the engine chosen for the open file (the server's while none is open). Off while no file is open,
// while a request runs, and until the server has said what it offers.
function showEngine() {
  const select = $('engine'), offered = status?.engines ?? [];
  if (select.options.length !== offered.length || offered.some((one, place) => select.options[place].value !== one.name)) {
    select.replaceChildren(...offered.map((one) => Object.assign(document.createElement('option'), { value: one.name })));
  }
  offered.forEach((one, place) => {
    select.options[place].textContent = t(`engine.${one.name}`);
    select.options[place].disabled = !engineUsable(status, one.name);
  });
  select.value = engineShown(S.engine, status);
  select.disabled = !S.doc || Boolean(S.busy) || offered.length === 0;
  setTip(select, engineTip(offered.find((one) => !engineUsable(status, one.name))?.problem ?? null));
}

// After the state changed, or to see it as it is: the rows made anew (and their height set), the
// controls as the state has them now, the roll's notes found again, the player given what there is
// to play now. Drawn at once.
export function refresh() {
  buildRows(S, rowAnswers);
  layOut();
  showControls();
  showRoll();
  showScore();
  soundAgain();
}

// --- what the rows' controls do (rows.js) ------------------------------------------------------------

const rowAnswers = {
  // A source's instrument, use or removal. What is no music depends on its instrument and sifting.
  source(id, change) {
    S.project = setSource(S.project, id, change);
    refresh();
    if ('instrument' in change || 'sift' in change) asideAgain();
  },
  target(id, instrument) {
    S.project = setTargetInstrument(S.project, id, instrument);
    S.clefs = keptClefs(S.clefs, S.project); // (no longer a viola: in its instrument's own clef)
    refresh();
  },
  // A target's own divisi, doubling main or doubling sub: a setting like its instrument, used from the
  // next render on (nothing is asked; Render comes on). No step of the history.
  targetSetting(id, change) {
    S.project = setTargetSetting(S.project, id, change);
    refresh();
  },
  // A target that had notes leaves them without a place: they are rendered again at once. A
  // step of the history, its render with it.
  removeTarget(id) {
    pushStep();
    const { project, rerender } = removeTarget(S.project, id);
    S.project = project;
    S.mix = keptMix(S.mix, S.project); // (a target added later may get its id)
    S.clefs = keptClefs(S.clefs, S.project);
    refresh();
    if (rerender) renderAfter();
  },
  // Mute, solo, volume and view: how a row sounds (heard at once) and whether the roll and the score show
  // it (a mute or a solo draws pale in the roll); no render. Kept with the work.
  mix(key, change) {
    S.mix[key] = { ...S.mix[key], ...change };
    heard();
    if (!('volume' in change)) showRoll();
    if ('view' in change) showScore();
    remember();
  },
  // The clef button of a viola's row: its staff in its own clef or in treble and bass by its notes. Only the
  // score changes (no render, no step of the history); kept with the work.
  clef(id) {
    S.clefs = clefAfterPress(S.clefs, id);
    showScore();
    remember();
  },
};

// The notes that are no music, asked of the server again. An answer that comes after a later
// question, after a start over, or after another file was opened, is not taken. (A render's answer
// brings them too, for the state it was sent: it is not taken either when a question was asked after
// it was sent.)
let asideAsked = 0;
async function asideAgain() {
  const question = ++asideAsked, file = S.file;
  try {
    const { aside } = await api.aside({ midi: file.midi, state: S.project });
    if (question !== asideAsked || file !== S.file) return;
    S.aside = aside;
    refresh();
  } catch (error) {
    if (question === asideAsked && file === S.file) fail(error);
  }
}

// --- how far a render or auto-arrange is, and Cancel -------------------------------------------------

// The render or auto-arrange that runs, watched (null while none does): its job's name (progress.jobName),
// whether a question of how far it is waits for its answer, the samples of the time that remains, the
// seconds said last (null: none), the sentence it said last on the message line (`line`: what say was
// given), whether Cancel was pressed for it, whether the server took its stop and whether a stop waits for
// its answer, and the timer that asks.
let watching = null;
const ASKED_EVERY = 300; // milliseconds

// A request watched from now on (separate, until unwatch; busy has said the sentence it begins with): the
// server is asked how far it is every 300 ms, a turn skipped while the question before has no answer yet,
// and asked again to stop while a stop is due (askStop); the bar stands empty until an answer fills it.
function watch() {
  const job = { name: jobName(crypto.getRandomValues(new Uint8Array(16))), asking: false, samples: [], seconds: null, line: said.text,
                pressed: false, taken: false, stopping: false, timer: null };
  job.timer = setInterval(() => {
    ask(job);
    askStop(job);
  }, ASKED_EVERY);
  watching = job;
  showProgress(null);
  return job;
}

// The request's answer has come, or it failed: nothing more is asked, nothing more is shown of it (the bar
// goes with S.busy: showControls).
function unwatch(job) {
  clearInterval(job.timer);
  if (watching === job) watching = null;
  showProgress(null);
}

// How far the job is, asked. A question that fails says nothing and changes nothing (the request itself says
// what failed); an answer that comes after the request has ended, or was asked for a job before, changes
// nothing (progress.answerApplies); one that says nothing (progress.progressView: null) leaves what is shown.
// Else the bar is filled, and during a render's search the time that remains is said beside it
// (progress.timed, remaining: the samples begin anew with each job); and the message line says the phase or
// the part (i18n.progressSentence; said again in the language set later), but only while it still holds the
// job's own last sentence (the one the request began with, or one said here): another sentence said
// meanwhile (a file dropped that has to wait, a failure) stays until the request's own end says its sentence.
async function ask(job) {
  if (job.asking) return;
  job.asking = true;
  let answer;
  try {
    answer = await api.progress(job.name);
  } catch {
    return;
  } finally {
    job.asking = false;
  }
  if (!answerApplies(job.name, watching?.name ?? null)) return;
  const now = performance.now();
  if (timed(answer)) job.samples.push({ at: now, done: answer.done, total: answer.total });
  const view = progressView(answer);
  if (!view) return;
  job.seconds = timed(answer) ? remaining(job.samples, now) : null;
  showProgress(view.fraction);
  if (said.text !== job.line) return;
  job.line = () => progressSentence(view.name, view.values);
  say(job.line);
}

// The job asked to stop, when a stop is due (progress.stopDue): Cancel pressed, the server not having taken a
// stop yet, none waiting for its answer. A stop answered {asked: false} (the server did not hold the job yet:
// it was still reading the request) or that failed is asked again at the next turn of the timer, while the
// job is watched. Nothing is shown of the stop's own answer: the request's answer says it (separate).
function askStop(job) {
  if (!stopDue(job.pressed, job.taken, job.stopping)) return;
  job.stopping = true;
  api.stop(job.name)
    .then((answer) => { job.taken = answer?.asked === true; }, () => {})
    .finally(() => { job.stopping = false; });
}

// The bar filled to a fraction (null: its track empty), and the time that remains as the watched job said it last.
function showProgress(fraction) {
  const bar = $('progress-bar');
  bar.firstElementChild.style.width = `${(fraction ?? 0) * 100}%`;
  if (fraction === null) bar.removeAttribute('aria-valuenow');
  else bar.setAttribute('aria-valuenow', String(Math.round(fraction * 100)));
  showTime();
}
function showTime() {
  const seconds = watching?.seconds ?? null;
  $('progress-time').textContent = seconds === null ? '' : progressSentence('remaining', { seconds });
}

// Cancel: the request watched is asked to stop, and again until the server takes it (askStop). Off from then
// on for this job; the focus let go, so that Space plays. Escape does not cancel.
$('cancel').addEventListener('click', () => {
  $('cancel').blur();
  if (!watching || !cancelOn(S.busy, watching.pressed)) return;
  watching.pressed = true;
  showControls();
  askStop(watching);
});
// A request that runs as the page goes away (closed, read again) is asked to stop: nobody waits for it any more.
window.addEventListener('pagehide', () => {
  if (watching) api.stopLeaving(watching.name);
});

// --- Render and auto-arrange -------------------------------------------------------------------------

// The sentence at the end of a render, or of a switch of engine that shows the engine's last one: where the
// notes went (how many on the targets, the overflow and the divisi that would seat what had no seat, how many
// deleted notes stayed deleted), how many notes the two engines place differently when their last results can be
// compared (`differs`: that count, null when they cannot; the roll has just worked it out, roll.differsNow, so
// refresh() must come before this is made), after a render, after auto-arrange (which ends in one) and after a
// switch of engine that showed a remembered result, and,
// after a render with no targets (`bare`), how to make them.
const renderSaid = (counts, overflow, bare, differs) => () => [renderSentence(counts, overflow, differs), bare ? t('render.noTargets') : '']
  .filter(Boolean).join(t('render.then'));
const differsCount = () => differsNow()?.size ?? null;

// Asks the server to render (or to choose the targets and then render: 'auto') with the engine chosen
// (S.engine; none while it is not known: the server's own), lays the answer over the state, and keeps the
// key of what was sent with the answer: a setting changed while the request ran leaves Render on. The
// answer is remembered as the last result of the engine that ran, for the state as it was sent with the
// answer laid over (state.rememberResult), and that engine is the one chosen from then on (state.engineAfter):
// a render that asked for the model and was answered by the rules leaves the rules chosen, Render off, and the
// message line says why after the render's sentence, every time (tellModel). The message line says the
// render's sentence (renderSaid). What is listened to after it is mix.listenAfterRender's. The notes that are
// no music come with the answer (those of the state sent). With no note to compute nothing is asked: the
// message line says why and what to do instead (never that a render placed nothing). A render is no step of
// the undo history: a step taken back gives the placement of before it, rendered or not.
// Auto-arrange is asked with its three settings (autoSettings); when safe refuses, the server's
// sentence says why on the message line, and nothing of the page changes (busy); when the refusal also says why
// the model did not make the render it rests on (its modelProblem, as a render's answer says it), that follows
// (tellModel, every time), and the engine chosen stays as it was.
// The request carries a job's name and is watched while it runs (watch: the bar, how far it is, Cancel).
// Cancelled, it is answered {stopped: true}: nothing of the state is touched (the project, the placement, the
// targets, the undo history, the engine and each engine's last result: all as when the request began), and the
// message line says so, plainly (i18n.cancelledSentence): of a render that followed a change the page had just
// made (`after`: renderAfter), that the change stands, where its notes are, and that Ctrl+Z takes it back. Such a
// render that lays nothing, cancelled or failed (its failure said as any), leaves the last render stale
// (state.staleRender): what is shown is no render of the piece as it stands, and Render is on until one is laid.
// A stop that came too late leaves the answer a result, laid as any.
function separate(kind, after = false) {
  if (!S.doc || S.busy) return Promise.resolve();
  if (nothingToCompute(S.doc, S.project, S.aside)) {
    say(() => t('nothing'), 'bad');
    return Promise.resolve();
  }
  return busy(kind, kind === 'auto' ? () => t('auto.running') : () => t('render.running'), async () => {
    const sent = S.project, asked = S.engine, question = asideAsked;
    const naming = asked === null ? {} : { engine: asked };
    const job = watch();
    let answer = null;
    try {
      answer = await (kind === 'auto' ? api.auto({ midi: S.file.midi, state: sent, ...naming, ...autoSettings(), job: job.name })
        : api.render({ midi: S.file.midi, state: sent, ...naming, job: job.name }));
    } catch (error) {
      // (safe refused, and the model did not make the render it rests on: the refusal, then why not the model, as after
      // a render; the engine chosen stays. Any other failure busy says.)
      if (kind !== 'auto' || !error.modelProblem) throw error;
      fail(error);
      tellModel(error.modelProblem, true);
      return;
    } finally {
      unwatch(job);
      // (a render that followed a change and lays nothing, cancelled or failed: Render is on until one is laid)
      if (after && (answer === null || answer.stopped === true)) S.rendered = staleRender(S.rendered);
    }
    if (answer.stopped === true) {
      const facts = { kind, after, unplaced: unplaced(S.doc, S.project, S.aside) };
      say(() => cancelledSentence(facts));
      return;
    }
    laid(withRender(S.project, answer), { key: renderedKey(S.doc, sent, answer), overflow: answer.overflow, engine: answer.engine });
    if (question === asideAsked) S.aside = answer.aside;
    S.engine = engineAfter(asked, answer);
    const bare = kind === 'render' && sent.targets.length === 0;
    S.results = rememberResult(S.results, S.doc, sent, answer, bare);
    refresh();
    // (refresh() above has made the roll work the comparison out: differsCount reads it)
    say(renderSaid(renderCounts(answer), answer.overflow, bare, differsCount()), 'good');
    tellModel(answer.modelProblem, true);
  });
}

// A render's placement (the state with it, and the key of what it was made from) laid over the state: what
// is listened to as after a render (mix.listenAfterRender, from the render shown before), the project and
// the render's key, and the mix without the targets the project dropped (the others keep theirs). The
// answer of a render and the remembered result of an engine come to the page through here.
function laid(project, rendered) {
  S.listen = listenAfterRender(S.listen, S.rendered);
  S.project = project;
  S.rendered = rendered;
  S.mix = keptMix(S.mix, S.project);
  S.clefs = keptClefs(S.clefs, S.project);
}

// The engine chosen for the piece (#engine), a setting like divisi and no step of the undo history; nothing is
// asked of the server, and auto-arrange is never run by it. When the engine's remembered result still fits the
// piece as it stands (state.resultFor), it is shown at once (state.withResult): its placement and the targets
// it left, Render off, the message line saying that render's sentence, what is listened to as after a render,
// and what is kept for the file is that result; notes chosen in the roll stay chosen where the roll still shows
// them (showRoll), and what plays goes on with the new placement (soundAgain), as after a render. Else nothing
// of the screen changes, and Render comes on (state.renderDue). Not while a request runs, nor an engine the
// server cannot use.
function chooseEngine(name) {
  if (!engineChangeable(S.doc, S.busy, S.engine, name, status)) {
    showControls();
    return;
  }
  S.engine = name;
  const found = resultFor(S.doc, S.project, S.results, name);
  if (!found) {
    showControls();
    return;
  }
  const shown = withResult(S.doc, S.project, found);
  laid(shown.project, shown.rendered);
  refresh();
  // (refresh() above has made the roll work the comparison out: differsCount reads it)
  say(renderSaid(renderCounts(found), found.overflow, found.bare, differsCount()), 'good');
}

// (the select lets go of the focus, so that Space plays)
$('engine').addEventListener('change', () => {
  $('engine').blur();
  chooseEngine($('engine').value);
});

export const render = () => separate('render');
export const auto = () => separate('auto');
// The render that follows a change the page has just made, a step of the undo history taken before it (a target
// that held notes removed, notes released or restored, reset fixed, reset deleted): cancelled, it says so, and
// laying nothing it leaves Render on.
const renderAfter = () => separate('render', true);

// A number field of the bar (#divisi, #auto-divisi-to, #auto-tracks-to): `take` is its own work when a value is
// taken (made whole within its limits, kept, what follows from it); when the field lets go of the focus, so that
// Space plays, is state.numberFieldFocus's. Two holds are followed here, since the browsers send different events:
// a pointer held on an arrow (Chromium sends one change at its release, as measured in headless Edge; another browser
// may send one at each step) and an arrow key held (a change at each repeat; letting go of the focus at the first
// would send the repeats to the window). Either ends at its release, at the press being broken off, or at the window
// losing the focus (a key also at the field losing it); the end asks the rule, and nothing stays listening after it.
function numberField(id, take) {
  const field = $(id);
  let pointer = false, key = false, stepped = false;
  const held = () => pointer || key;
  const ended = () => {
    if (held()) return;
    window.removeEventListener('blur', windowLost);
    window.removeEventListener('pointerup', pointerEnded, true);
    window.removeEventListener('pointercancel', pointerEnded, true);
    if (numberFieldFocus('release', true, stepped) === 'drop') field.blur();
    stepped = false;
  };
  const pointerEnded = () => { pointer = false; ended(); };
  // (the window losing the focus ends whatever is held: the key-up or pointer-up would go elsewhere)
  const windowLost = () => { pointer = false; key = false; ended(); };
  field.addEventListener('pointerdown', () => {
    pointer = true;
    stepped = false;
    window.addEventListener('pointerup', pointerEnded, true);
    window.addEventListener('pointercancel', pointerEnded, true);
    window.addEventListener('blur', windowLost);
  });
  field.addEventListener('change', () => {
    take();
    if (held()) stepped = true;
    if (numberFieldFocus('change', held()) === 'drop') field.blur();
  });
  field.addEventListener('keydown', (event) => {
    if (event.code === 'Enter' || event.code === 'NumpadEnter') {
      if (numberFieldFocus('enter', held()) === 'drop') field.blur();
    } else if (stepsNumberField(event.code) && !key) {
      key = true;
      if (!pointer) stepped = false;
      window.addEventListener('blur', windowLost);
    }
  });
  field.addEventListener('keyup', (event) => {
    if (!stepsNumberField(event.code) || !key) return;
    key = false;
    ended();
  });
  // (the field losing the focus by other means ends a held key: its key-up goes elsewhere)
  field.addEventListener('blur', () => {
    if (!key) return;
    key = false;
    ended();
  });
}

// What auto-arrange is asked with besides the piece: its three settings as their controls hold them.
function autoSettings() {
  return { safe: $('auto-safe').checked, divisi_to: autoNumber('divisiTo', $('auto-divisi-to').value),
           tracks_to: autoNumber('tracksTo', $('auto-tracks-to').value) };
}

$('render').addEventListener('click', () => { $('render').blur(); render(); });
$('auto').addEventListener('click', () => { $('auto').blur(); auto(); });
// auto-arrange's settings, used by its next press: a number made whole within its limits as it is
// changed (the field shows the number used), safe on or off; each kept by the browser, and the
// control let go so that Space plays. Enter leaves a number's field.
for (const [id, key, name] of AUTO_NUMBERS) {
  numberField(id, () => {
    $(id).value = String(autoNumber(key, $(id).value));
    keep(name, $(id).value);
  });
}
$('auto-safe').addEventListener('change', () => {
  keep('safe', $('auto-safe').checked ? 'on' : 'off');
  $('auto-safe').blur();
});
// Escape is heard here and nowhere else, and does one thing a press (state.escapeTakes, which decides from
// the facts gathered here): a help balloon put away, or a box being drawn broken off (what was chosen
// before it comes back), or a panel closed, or the notes chosen let go. The key held down, a field typed in
// and no file open let no note go; the first three they do as a plain press does. Whatever the press takes,
// a balloon still waiting to come (its pointer rests on something) is called off.
window.addEventListener('keydown', (event) => {
  if (event.code !== 'Escape') return;
  const takes = escapeTakes({ balloon: balloonShown(), box: gestureUnderWay(), panel: panelOpen(), chosen: S.chosen.length, anchor: S.anchor,
                              repeat: event.repeat, typed: typedIn(event.target), open: Boolean(S.doc) });
  hideBalloon();
  if (!takes) return;
  event.preventDefault();
  if (takes === 'box') breakOffGesture();
  else if (takes === 'panel') closePanels();
  else if (takes === 'chosen') choose([], null);
});

// --- the settings, and the target tracks -------------------------------------------------------------

numberField('divisi', () => {
  S.project = withDivisi(S.project, $('divisi').value);
  $('divisi').value = String(S.project.divisi); // (below 1 is 1)
  showControls();
});
for (const id of ['doubling', 'pedal']) {
  $(id).addEventListener('click', () => {
    $(id).blur();
    S.project = { ...S.project, [id]: !S.project[id] };
    showControls();
  });
}

// A new target is a violin1, at the bottom, where the rows are scrolled to. A step of the history.
$('add-target').addEventListener('click', () => {
  $('add-target').blur();
  pushStep();
  S.project = addTarget(S.project, 'vn1');
  refresh();
  $('tracks').scrollTop = $('tracks').scrollHeight;
});

// A range changed: a note outside its string's range is marked in the roll, fixed or not.
initPanels(S, {
  source: rowAnswers.source,
  ranges(project) {
    S.project = project;
    showControls();
    showRoll();
  },
  defaults() {
    if (!defaultRanges) return;
    S.project = { ...S.project, ranges: structuredClone(defaultRanges) };
    showControls();
    showRoll();
  },
});

// --- opening -----------------------------------------------------------------------------------------

// A file that opens stops the playing, from its beginning. With work kept for it (opened.session) it
// is taken up again: its state with what is no music for it, and the page's own part where it has the
// right shape (state.resumedPage): the rows' mix, what is listened to, which side the roll shows, the
// key of its last render and the engine that made it, and the engine chosen for it (state.openingEngine:
// the server's when it offers that one no more, or cannot use it now, and then the model's sentence is
// said, once a visit). So Render is off when that render is still good and made by the engine chosen,
// and on when another engine made it: its placement is shown until Render. Else it opens as it first
// does: listened to by its sources, the roll showing both sides, with the server's engine. All of it is
// set at once, nothing of one and the rest of the other. Nothing of another file's results is remembered:
// only its own last render, as its engine's (state.resultsAtOpen). The roll shows every kind of result
// note (that is never kept). Nothing is chosen and there is nothing to undo. It is seen whole, along and
// up and down, at once.
function take(opened) {
  const session = opened.session;
  const own = session ? resumedPage(session.page, session.state) : firstPage();
  S.file = { name: opened.name, folder: opened.folder, source: opened.source, midi: opened.midi };
  S.doc = opened.doc;
  S.project = session ? session.state : opened.state;
  S.aside = session ? session.aside : opened.aside;
  S.rendered = own.rendered;
  S.engine = openingEngine(own.engine, status);
  S.results = resultsAtOpen(S.doc, S.project, S.rendered);
  S.mix = own.mix;
  S.clefs = own.clefs;
  S.listen = own.listen ?? firstListen();
  S.rollView = own.rollView ?? firstRollView();
  S.rollKinds = firstKinds();
  S.session = keptSession(opened);
  S.chosen = [];
  S.anchor = null;
  S.box = null;
  S.history = { past: [], future: [] };
  taken(); // (kept work that did not fit is set aside and replaced by this state: said once)
  // The name to save under, and the folder (state.saveFolder).
  $('save-name').value = $('incremental').checked ? onIncremental(opened.saveName) : opened.saveName;
  $('save-folder').value = saveFolder(opened.folder, kept('folder'), downloads);
  fileOpened();
  closePanels();
  const name = $('file-name');
  delete name.dataset.i18n; // (from now on it shows the file's name, in no language)
  name.textContent = opened.name;
  name.classList.remove('dim');
  setTip(name, opened.source || opened.name);
  document.title = `${opened.name} · Strings Separator`;
  for (const id of ['zoom-out', 'zoom-fit', 'zoom-in']) $(id).disabled = false;
  fitTime();
  refresh();
  fitRoll();
  drawRoll();
  placePlayhead();
  // The message says whether the work kept was taken up again (only when it differs from the file as
  // it first opens: state.differsFromFirst), or did not fit the file and was let go, or was written by
  // a newer version of the program and is left alone;
  // with no target tracks, how to make them (or why nothing can be computed); and, once, that the
  // sustain pedal is not heard when a source in use has it and pedal is off.
  const values = { name: opened.name, clock: formatClock(S.doc.seconds), ...openedFacts(S.doc, S.project, S.aside),
                   resumed: Boolean(session) && differsFromFirst(S.doc, session.state, opened.state, own, status?.engine ?? null),
                   lost: opened.sessionLost === true, newer: opened.sessionNewer === true };
  say(() => openedSentence(values), 'good');
  tellModel(openingProblem(own.engine, status));
}

// Opens a file of this computer by its path (the file the server was started with; the tools). What
// was not kept yet of the file open now goes first.
export function openPath(path) {
  const name = path.split(/[\\/]/).pop();
  return busy('open', t('opening', { name }), async () => {
    await sendNow();
    take(await api.open({ path }));
  });
}

// Opens a file chosen or dropped in the browser: its bytes go to the server, its folder is not known.
// Not while a request runs (the message says to wait for it), nor a file larger than the server
// takes, which is not even read (an audio file dropped by mistake).
function openFile(file) {
  if (S.busy) {
    say(() => t('open.wait'), 'bad');
    return Promise.resolve();
  }
  if (largestFile !== null && file.size > largestFile) {
    say(() => t('open.tooLarge', { name: file.name }), 'bad');
    return Promise.resolve();
  }
  return busy('open', t('opening', { name: file.name }), async () => {
    await sendNow();
    take(await api.open({ name: file.name, midi: toBase64(await file.arrayBuffer()) }));
  });
}

// The open file as it first opens (the server asked to give it without the work kept), a step of the
// undo history that holds the whole state: Ctrl+Z gives the work back, the targets' own settings too.
// The bytes the page holds are sent, so that it is this very file even if the one on the disk has
// changed since. What is no music comes with it: an answer to a question asked before is not taken
// (the question is counted on). What is listened to goes back to what a file opens with (the
// sources; with the targets gone, the targets alone would sound nothing), and a start over taken back
// leaves it as it then is. Which side the roll shows stays; so does the mix, but for the targets that
// are gone; so does the engine chosen, and what is remembered of each engine's last result (it is shown
// again only while it fits the piece). The roll shows every kind of result note again. Nothing is
// chosen, no render is the last one. What is kept from then on is this state (keeping.remember,
// through refresh), on the count of what is kept that the fresh open answers (what was not kept yet of
// the work before goes first).
function startOver() {
  if (!S.doc || S.busy) return Promise.resolve();
  const file = S.file;
  return busy('open', t('start-over.running'), async () => {
    await sendNow();
    const opened = await api.open({ name: file.name, midi: file.midi, fresh: true });
    pushStep(Object.keys(S.project));
    asideAsked += 1;
    S.project = opened.state;
    S.aside = opened.aside;
    S.rendered = null;
    S.listen = firstListen();
    S.mix = keptMix(S.mix, S.project);
    S.clefs = keptClefs(S.clefs, S.project);
    S.rollKinds = firstKinds();
    S.chosen = [];
    S.anchor = null;
    S.box = null;
    S.session = keptSession(opened);
    taken(false);
    refresh();
    say(() => t('started-over'), 'good');
  });
}

$('start-over').addEventListener('click', () => { $('start-over').blur(); startOver(); });
$('open').addEventListener('click', () => $('file').click());
$('file').addEventListener('change', () => {
  const file = $('file').files[0];
  $('file').value = '';
  if (file) openFile(file);
});
// A drag of files is taken (else the browser would open the file in place of the page); the hint
// that invites the drop is not shown while a request runs.
window.addEventListener('dragover', (event) => {
  if (!event.dataTransfer?.types.includes('Files')) return;
  event.preventDefault();
  $('drop-hint').hidden = Boolean(S.busy);
});
window.addEventListener('dragleave', (event) => { if (!event.relatedTarget) $('drop-hint').hidden = true; });
window.addEventListener('drop', (event) => {
  if (!event.dataTransfer?.types.includes('Files')) return; // (text dragged into a field is the field's)
  event.preventDefault();
  $('drop-hint').hidden = true;
  const file = event.dataTransfer?.files[0];
  if (file) openFile(file);
});

// --- saving ---------------------------------------------------------------------------------------------

// Asks the server to write the result file beside the original (never over it). What is saved is the
// state as it is shown. The path goes on the message line; the answer's next name goes into the name
// field (the next number when incremental). The folder is kept for the next visit once a save into it worked.
function save() {
  if (saveBlock(S.doc, S.project, S.aside, S.busy)) return Promise.resolve();
  return busy('save', t('save.running'), async () => {
    const folder = $('save-folder').value;
    const answer = await api.save({ midi: S.file.midi, state: S.project, folder, name: $('save-name').value,
                                    incremental: $('incremental').checked, source: S.file.source });
    keep('folder', folder);
    $('save-name').value = answer.next;
    say(() => t('saved', { path: answer.path }), 'good');
  });
}

$('save').addEventListener('click', () => { $('save').blur(); save(); });
$('incremental').addEventListener('change', () => {
  if ($('incremental').checked) $('save-name').value = onIncremental($('save-name').value);
  $('incremental').blur();
});
$('include-deleted').addEventListener('change', () => {
  S.project = { ...S.project, includeDeleted: $('include-deleted').checked };
  $('include-deleted').blur();
  remember();
});
// Enter in the name or the folder leaves the field (it does not save); one that ends a word being
// composed (a Korean input method) is the composition's.
for (const id of ['save-name', 'save-folder']) {
  $(id).addEventListener('keydown', (event) => {
    if ((event.code === 'Enter' || event.code === 'NumpadEnter') && !event.isComposing) $(id).blur();
  });
}

// --- the rows above, the roll, the score below: the borders between ----------------------------------

// The height the rows take as they are built: the rows and the button below them.
const rowsContent = () => [...$('tracks').children].reduce((sum, child) => sum + child.offsetHeight, 0);
// The height the three panes share: the stage without the ruler, the scroll bar and the borders.
const sharedRoom = () => $('stage').clientHeight - $('ruler-row').offsetHeight - $('scroll-row').offsetHeight
  - $('split').offsetHeight - $('split-score').offsetHeight;
// The height kept in the browser under a name, for every file (null: never kept).
function keptHeight(name) {
  const stored = kept(name);
  const value = Number(stored);
  return stored !== null && Number.isFinite(value) ? value : null;
}
// The heights the borders were dragged to, as geometry.paneHeights takes them.
const keptHeights = () => ({ rows: keptHeight('split'), score: keptHeight('score') });

// The panes' heights (geometry.paneHeights): `wanted` (the kept ones: as the borders were dragged),
// else as high as the rows and the staves need; the roll takes the rest, and its pitch axis is kept
// to its new height (roll.fitHeight). Set again whenever the rows are built and when the stage
// changes its size. A score without staves is not there at all; one folded by its border is a pane of
// no height, its border still there.
function layOut(wanted = keptHeights()) {
  const content = { rows: rowsContent(), score: scoreContent() };
  $('score-row').hidden = $('split-score').hidden = !scoreShown(content);
  const heights = paneHeights(wanted, content, sharedRoom());
  $('tracks').style.height = `${heights.rows}px`;
  $('score-row').style.height = `${heights.score}px`;
  fitHeight();
}

// A border dragged by the pointer, which it holds until it lets go: the pane it sizes as high as it
// was moved (the others drawn again at the next frame), and once let go, that height kept. The rows'
// border moves down to make its pane higher, the score's up.
// id: the border; pane: the pane it sizes; sizes: that pane's field in paneHeights' kept heights;
// store: the name the browser keeps its height under; sign: which way the pointer makes the pane higher.
const BORDERS = [
  { id: 'split', pane: 'tracks', sizes: 'rows', store: 'split', sign: 1 },
  { id: 'split-score', pane: 'score-row', sizes: 'score', store: 'score', sign: -1 },
];
let dragged = null; // { border, y, height }: where the pointer was pressed, and the pane's height then
function dragTo(event) {
  const { border, y, height } = dragged;
  layOut({ ...keptHeights(), [border.sizes]: height + border.sign * (event.clientY - y) });
  drawSoon();
}
function letGo() {
  if (!dragged) return;
  const { border } = dragged;
  dragged = null;
  $(border.id).classList.remove('dragging');
  keep(border.store, String(Math.round($(border.pane).getBoundingClientRect().height)));
}
for (const border of BORDERS) {
  const handle = $(border.id);
  handle.addEventListener('pointerdown', (event) => {
    if (event.button !== 0) return;
    event.preventDefault();
    handle.setPointerCapture(event.pointerId);
    handle.classList.add('dragging');
    dragged = { border, y: event.clientY, height: $(border.pane).getBoundingClientRect().height };
  });
  handle.addEventListener('pointermove', (event) => { if (dragged) dragTo(event); });
  handle.addEventListener('pointerup', (event) => {
    if (dragged) dragTo(event);
    letGo();
  });
  handle.addEventListener('lostpointercapture', letGo);
}

// --- across: scrolling and zooming -------------------------------------------------------------------

const rightWidth = () => $('ruler').clientWidth;
const lengthTicks = () => (S.doc ? S.doc.length + S.doc.ppq * 2 : 0); // (without a file nothing to scroll)

// The scroll bar as long as the piece at this zoom, and where the view begins.
export function syncScroll() {
  $('hscroll-inner').style.width = `${Math.round(lengthTicks() * S.view.pxPerTick)}px`;
  $('hscroll').scrollLeft = S.view.scrollTick * S.view.pxPerTick;
}

// The ruler, the rows, the roll, the score and the playhead drawn again at the next frame, once however often
// the view moved meanwhile (scrolled, zoomed, the window or the border moved). A change of the state
// is drawn at once instead (refresh).
let drawing = false;
function drawSoon() {
  if (drawing) return;
  drawing = true;
  requestAnimationFrame(() => {
    drawing = false;
    drawRows();
    drawRoll();
    drawScore();
    placePlayhead();
  });
}

// The view begun at a tick (the playhead going on past the right edge), the zoom as it is.
export function scrollToTick(tick) {
  S.view.scrollTick = Math.max(0, tick);
  syncScroll();
  drawSoon();
}

// Zooms so that the tick at `aroundX` (pixels from the left of the ruler) stays where it is.
function zoomTo(pxPerTick, aroundX = rightWidth() / 2) {
  if (!S.doc) return;
  const fit = rightWidth() / lengthTicks();
  const tick = xToTick(aroundX, S.view);
  S.view.pxPerTick = Math.min(Math.max(pxPerTick, fit / 2), 0.9);
  S.view.scrollTick = Math.max(0, tick - aroundX / S.view.pxPerTick);
  syncScroll();
  drawSoon();
}

// The whole piece across (nothing drawn).
function fitTime() {
  S.view.scrollTick = 0;
  S.view.pxPerTick = rightWidth() / lengthTicks();
  syncScroll();
}

// #zoom-fit: the whole piece across, and the roll fitted to its notes up and down.
export function zoomFit() {
  fitTime();
  fitRoll();
  drawSoon();
}

$('hscroll').addEventListener('scroll', () => {
  S.view.scrollTick = $('hscroll').scrollLeft / S.view.pxPerTick;
  drawSoon();
});

// Ctrl+wheel zooms about the pointer; Shift+wheel and a sideways wheel scroll along the piece (the
// browser may give Shift+wheel as a sideways one). The plain wheel scrolls the rows up and down.
$('stage').addEventListener('wheel', (event) => {
  if (!S.doc) return;
  if (event.ctrlKey) {
    event.preventDefault();
    const x = event.clientX - $('ruler').getBoundingClientRect().left;
    zoomTo(S.view.pxPerTick * (event.deltaY < 0 ? 1.25 : 0.8), Math.max(0, x));
  } else if (event.shiftKey || Math.abs(event.deltaX) > Math.abs(event.deltaY)) {
    event.preventDefault();
    $('hscroll').scrollLeft += Math.abs(event.deltaX) > Math.abs(event.deltaY) ? event.deltaX : event.deltaY;
  }
}, { passive: false });

$('zoom-in').addEventListener('click', () => zoomTo(S.view.pxPerTick * 1.5));
$('zoom-out').addEventListener('click', () => zoomTo(S.view.pxPerTick / 1.5));
$('zoom-fit').addEventListener('click', zoomFit);
new ResizeObserver(() => {
  layOut();
  syncScroll();
  drawSoon();
}).observe($('stage'));

// (the listen toggles change which rows are drawn pale in the roll: mix.faded; they are kept with the work)
initPlaying(S, { keep, kept, rightWidth, lengthTicks, scrollToTick, listenChanged() { drawRoll(); remember(); } });
// The menu of the chosen notes, and the score, follow what is chosen (choosing.js; roll.showRoll letting
// go of notes it no longer shows); the menu is placed again whenever the roll is drawn, the score alone at
// the next frame (a box drawn over a long piece changes what is chosen at every move of the pointer, and
// the roll is drawn at once by what chose them). The roll's view toggles change the staves of the score, and
// are kept with the work.
const chosenChanged = () => {
  showMenu();
  drawScoreSoon();
};
initRoll(S, { lines: pieceLines, drawSoon, chosenChanged, drawn: showMenu, viewChanged() { showScore(); remember(); } });
initChoosing(S, { chosenChanged });
initMenu(S, { hand });
initHand(S, { say, refresh, renderAfter, asideAgain });
initKeeping(S, { say });
initScore(S, { drawSoon, layOut });

// --- the page's language, and its help balloons ------------------------------------------------------

// Everything the page shows, said in the language that is set: what the HTML names by key, the
// theme button, the rows ("(no name)", the controls), an open panel, and the message when the page
// said it. A sentence of the server cannot be said again in the new language: it goes.
function applyLanguage() {
  document.documentElement.lang = getLanguage();
  $('language').value = getLanguage();
  for (const item of document.querySelectorAll('[data-i18n]')) item.textContent = t(item.dataset.i18n);
  for (const item of document.querySelectorAll('[data-i18n-placeholder]')) item.placeholder = t(item.dataset.i18nPlaceholder);
  for (const item of document.querySelectorAll('[data-i18n-label]')) item.setAttribute('aria-label', t(item.dataset.i18nLabel));
  showTheme();
  showSound();
  showEngine();
  showTime();
  if (S.doc) refresh();
  else showRoll(); // (the switch of differs and its balloon, in the new language)
  refreshPanels();
  if (typeof said.text === 'function') say(said.text, said.kind);
  else say('');
}

$('language').addEventListener('change', () => {
  setLanguage($('language').value);
  keep('language', getLanguage());
  applyLanguage();
  $('language').blur(); // (so that Space plays)
});

$('tips').addEventListener('change', () => {
  setTips($('tips').checked);
  keep('tips', $('tips').checked ? 'on' : 'off');
  $('tips').blur();
});

// The link to the program's repository opens it in a new tab (the browser does that, for a press and for
// Enter alike); the link lets go of the focus, so that Space plays.
$('github').addEventListener('click', () => $('github').blur());

// --- dark or light -----------------------------------------------------------------------------------

function showTheme() {
  const to = light() ? 'dark' : 'light'; // (the button says what a press changes to)
  $('theme').textContent = t(`theme.to.${to}`);
  setTip($('theme'), t(`tip.theme.to.${to}`));
}

// The page in the other theme: the rows (and an open panel of source tracks) are made anew, since a
// track's colour is another on the other ground. `remember`: kept for the next visit.
function setTheme(theme, remember) {
  document.documentElement.dataset.theme = theme;
  if (remember) keep('theme', theme);
  showTheme();
  refresh();
  refreshPanels();
}

$('theme').addEventListener('click', () => {
  setTheme(light() ? 'dark' : 'light', true);
  $('theme').blur();
});
// Until a theme is chosen here the page goes with the system, also when the system changes.
window.matchMedia('(prefers-color-scheme: light)').addEventListener('change', (event) => {
  if (!['light', 'dark'].includes(kept('theme'))) setTheme(event.matches ? 'light' : 'dark', false);
});

// --- beginning ---------------------------------------------------------------------------------------

// For looking at the page from outside (tools/dev): the state, the server, the player, opening a
// file by its path, Render and auto-arrange (each resolves once the answer is on the page), the
// page shown anew after the state was changed from outside, the notes chosen set (choose), a hand on
// them (hand), undo and redo, the roll: where a result note is seen, the notes it shows, a drawing of
// it; and keeping the work: what waits to be kept dropped, before the tools empty the user's folder
// (quiet; resolves once nothing is under way, the page then counting nothing as kept); the score: its
// staves, the bars it drew, its scroll, how many staves it worked out, what it says (score.scoreFacts); the
// name of the job of the render or auto-arrange that runs (null: none runs).
window.separator = { S, api, player, openPath, render, auto, refresh, save, choose, hand, undo, redo,
                     roll: { placeOf, shown: shownNotes, draw: drawRoll },
                     score: scoreFacts,
                     keeping: { quiet },
                     job: () => watching?.name ?? null };

async function begin() {
  for (const [code, name] of Object.entries(LANGUAGES)) {
    const option = document.createElement('option');
    option.value = code;
    option.textContent = name;
    $('language').append(option);
  }
  // The language: the one chosen here before, else the browser's, else English. The help balloons: on, unless switched off.
  setLanguage(firstLanguage(kept('language'), navigator.language));
  initTips();
  $('tips').checked = kept('tips') !== 'off';
  setTips($('tips').checked);
  // auto-arrange's settings as they were left (one that is not kept, or not readable: its default)
  $('auto-safe').checked = kept('safe') === 'on';
  for (const [id, key, name] of AUTO_NUMBERS) $(id).value = String(autoNumber(key, kept(name)));
  applyLanguage();
  refresh();
  syncScroll();
  try {
    status = await api.status();
    $('version').textContent = status.version; // (the one the server is, which is the one pyproject.toml says)
    defaultRanges = status.ranges;
    downloads = status.downloads;
    largestFile = status.largestFile ?? null;
    // A file taken before this answer came opened with the engine kept for it, or none: judged now as a file opens.
    if (S.doc) {
      const kept = S.engine;
      S.engine = openingEngine(kept, status);
      tellModel(openingProblem(kept, status));
    }
    showControls(); // (the engine's options, and Render, which follows the engine too)
    soundStatus(status);
    if (status.path) await openPath(status.path);
    tellModel(status.modelProblem); // (after the file's sentence, so that the one does not hide the other)
  } catch (error) {
    fail(error);
  }
}

begin();
