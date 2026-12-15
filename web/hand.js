// A hand on the chosen notes (fix, delete, release, restore), undo and redo, and the two reset buttons:
// each one a step of the undo history (S.history) where it changes the state. The rules are state.js's
// (menuLine, historyKey, fix, remove, release, snapshot, pushed, undone, redone); this is only their use on the
// page's state S.
//
//   initHand(S, page)   the page's state S, and what this needs of the page:
//                         page.say(text, kind), page.refresh(), page.renderAfter() (a render at once, after
//                         a change made here: cancelled, it says that the change stands),
//                         page.asideAgain() (what is no music, asked again)
//   pushStep(fields)    a step of the history, taken just before a change that undo can take back
//   hand(action)        what a line of the menu or a key does to the chosen notes
//   undo(), redo()

import { handSentence, t } from './i18n.js';
import { keptMix } from './mix.js';
import { typedIn } from './playing.js';
import { chosenNotes } from './roll.js';
import { fix, historyKey, keptClefs, menuLine, outsideCount, pushed, redone, release, remove, rowLabel, snapshot, undone, withoutManual } from './state.js';

const $ = (id) => document.getElementById(id);

let S = null;
let page = null;

// A step of the undo history, taken just before a change that undo can take back: of the target
// tracks, the hand's records or the placement (state.snapshot, with the key of the last render), or
// of the fields given (every one: the whole state, before start over). A step that holds the targets
// holds the mixer of those whose mixer is not the first one (S.mix: state.snapshot).
export function pushStep(fields) {
  S.history = pushed(S.history, snapshot(S.project, S.rendered, fields, S.mix));
}

// What a line of the menu or a key does to the chosen notes as the roll shows them (of a note on two
// tracks, the side in view): action is { kind: 'fix', target } | { kind: 'delete' } | { kind:
// 'release' } | { kind: 'restore' }. Nothing while a request runs, nor what the menu does not offer
// now. A fix and a delete change the state alone (Render comes on) and say what they did, a fix also
// how many of its notes are out of range (state.outsideCount); a release or a restore renders again
// at once, and the render's sentence then stands on the message line.
// Each is a step of the history (with its render, one step); an action that would change nothing
// (the notes are already pinned where it would put them) does nothing at all, so that what can be
// done again is kept. The notes stay chosen where the roll still shows them (showRoll lets go of the
// others), so that a second key moves them again.
export function hand(action) {
  if (!S.doc || S.busy) return;
  const chosen = chosenNotes();
  const item = menuLine(S.project, chosen, action);
  if (!item) return;
  if (item.kind === 'fix' || item.kind === 'delete') {
    const project = item.kind === 'fix' ? fix(S.project, chosen, item.target) : remove(S.project, chosen);
    if (project === S.project) return; // (every chosen note is already where it would go: nothing to take back, nothing said)
    pushStep();
    S.project = project;
    page.refresh();
    const count = chosen.length;
    if (item.kind === 'fix') {
      const target = rowLabel(`t:${item.target}`, S.doc, S.project), outside = outsideCount(S.doc, S.project, chosen.map((note) => note.id));
      page.say(() => handSentence({ kind: 'fix', count, target, outside }), 'good');
    } else page.say(() => handSentence({ kind: 'delete', count }), 'good');
    return;
  }
  const { project, rerender } = release(S.project, S.chosen);
  if (!rerender) return; // (nothing had a record of the hand: nothing changes)
  pushStep();
  S.project = project;
  page.refresh();
  page.renderAfter();
}

// Undo and redo (state.undone, redone): the target tracks with their instruments, the hand's records
// and the placement as they were before the step (or after it), with the key of the render that went
// with them; the settings changed since stay as they are, the piece's and the targets' own (Render is
// on when they differ from that render), and the engine chosen (Render is on when another made the
// placement the step brings back). A start over taken back (or done again) gives the whole
// state; when that brings other sources, what is no music is asked again. Not while a request runs.
// The mix keeps the settings of the targets there are, with the mixers of the targets a step brings
// back laid over it.
function travel(how, done, nothing) {
  if (!S.doc || S.busy) return;
  const went = how(S.history, S.project, S.rendered, S.mix);
  if (!went) {
    page.say(nothing);
    return;
  }
  const sources = S.project.sources;
  S.history = went.history;
  S.project = went.project;
  S.rendered = went.rendered;
  S.mix = keptMix({ ...S.mix, ...went.mix }, S.project);
  S.clefs = keptClefs(S.clefs, S.project); // (undo does not carry the clefs: a viola that comes back is in its own)
  page.refresh();
  page.say(done, 'good');
  if (S.project.sources !== sources) page.asideAgain();
}

export const undo = () => travel(undone, () => t('undo.done'), () => t('undo.nothing'));
export const redo = () => travel(redone, () => t('redo.done'), () => t('redo.nothing'));

export function initHand(state, answers) {
  S = state;
  page = answers;
  // reset fixed, reset deleted: the notes of that kind are let go, and the piece rendered again.
  // A step of the history, its render with it.
  for (const [id, kind] of [['reset-fixed', 'fixed'], ['reset-deleted', 'deleted']]) {
    $(id).addEventListener('click', () => {
      $(id).blur();
      pushStep();
      S.project = withoutManual(S.project, kind);
      page.refresh();
      page.renderAfter();
    });
  }
  $('undo').addEventListener('click', () => { $('undo').blur(); undo(); });
  $('redo').addEventListener('click', () => { $('redo').blur(); redo(); });
  // Ctrl+Z takes a step back, Ctrl+Shift+Z and Ctrl+Y go forward again (state.historyKey). In a field that is
  // typed in they are the field's; held, they act once.
  window.addEventListener('keydown', (event) => {
    const way = historyKey(event.code, { ctrl: event.ctrlKey, shift: event.shiftKey, alt: event.altKey, meta: event.metaKey });
    if (!way || typedIn(event.target)) return;
    event.preventDefault();
    if (event.repeat) return;
    if (way === 'undo') undo();
    else redo();
  });
}
