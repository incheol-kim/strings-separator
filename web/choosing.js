// Choosing result notes on the piano roll: the gestures of the pointer over #roll. What
// is chosen is S.chosen (the notes' ids, in the order they were chosen) and S.anchor (the note last
// pressed without Shift, where a press with Shift reaches from); a box being drawn is S.box, in
// ticks and pitches, so that it stays on the notes if the view moves meanwhile. Only the result
// notes the roll shows can be chosen (roll.shownNotes), never the sources' notes. What a gesture
// chooses is geometry's rule (picked, boxOf, boxFrom, notesIn, chooseMode, chosenAfter):
//
//   a press      the left button let go within 5 pixels of where it went down, however long it
//                was held. On a note: that note alone; with Ctrl it is taken out or added; with
//                Shift the notes in the box between the anchor and it instead (Ctrl+Shift: added).
//                Without Shift the note becomes the anchor; with Shift and no anchor in the roll, as
//                without Shift's box. On empty ground every note is let go, and the anchor; with
//                Ctrl or Shift nothing changes.
//   a drag       a box from where the button went down to the pointer: what sounds in it is chosen
//                as it is drawn (with Shift added, with Ctrl taken out or added), and stays chosen
//                when the button is let go. The anchor stays.
// Escape is heard in one place (app.js, state.escapeTakes), which breaks a gesture under way off
// (breakOffGesture: what was chosen before it comes back, the anchor too) or lets every note go
// (choose([], null)).
// A gesture is the left button alone, from its press to its release. It is broken off as by Escape
// when the browser calls the pointer off or takes it from the roll, when another button is pressed
// meanwhile (the menu that button would open is not opened), when a move says the left button is no
// longer down (it was let go where its release did not reach the roll), and when the window loses
// the focus (its release may never come). While one is under way another pointer is not heard.
//
// Choosing changes nothing that is rendered or saved and asks the server nothing: it works while a
// request runs, and Render stays as it was.
//
//   initChoosing(S, page)   the page's state S, and what this needs of the page:
//                             page.chosenChanged(): what is chosen, or the box, changed
//   gestureUnderWay()       whether a press is not yet let go; breakOffGesture() breaks it off
//   choose(ids, anchor)     the notes chosen (those of them the roll shows, each once) and the
//                           anchor (none if the roll does not show it; S.anchor if not given); the
//                           roll drawn again and the page told

import { boxFrom, boxOf, chooseMode, chosenAfter, notesIn, picked, pitchToY, tickToX, xToTick, yToPitch } from './geometry.js';
import { drawRoll, shownNote, shownNotes } from './roll.js';

const $ = (id) => document.getElementById(id);
const STILL = 5; // the pixels the pointer may move with the button down, the gesture still a press

let S = null;
let page = null;
// The gesture under way, from the left button down until it is let go or broken off:
//   pointer     the pointer's id (a second pointer meanwhile is not heard)
//   doc         the file it began on (another file opened meanwhile ends it, without a word)
//   from        where the button went down, in the window's pixels
//   tick, pitch the same place on the piece (where a box begins, wherever the view goes meanwhile)
//   keys        { shift, ctrl } as the button went down
//   note        the id of the result note pressed, or null
//   had, anchor what was chosen before it, and the anchor (what Escape gives back)
//   boxing      whether it has become a drag
let drag = null;
// Whether the next context menu is refused: another button broke a gesture off, and the menu it asks
// for when it is let go is not wanted. Any press after that ends it.
let menuRefused = false;

export function initChoosing(state, answers) {
  S = state;
  page = answers;
  const roll = $('roll');
  roll.addEventListener('pointerdown', (event) => {
    if (underWay() || !S.doc || event.button !== 0) return;
    const at = roll.getBoundingClientRect(), x = event.clientX - at.left, y = event.clientY - at.top;
    roll.setPointerCapture(event.pointerId);
    drag = {
      pointer: event.pointerId, doc: S.doc, from: { x: event.clientX, y: event.clientY },
      tick: xToTick(x, S.view), pitch: yToPitch(y, S.roll), keys: { shift: event.shiftKey, ctrl: event.ctrlKey },
      note: picked(shownNotes().results, x, y, S.view, S.roll), had: S.chosen, anchor: S.anchor, boxing: false,
    };
  });
  roll.addEventListener('pointermove', (event) => {
    if (!ours(event)) return;
    // (a second button pressed comes as a move; so does the left let go while another is held)
    if (event.buttons !== 1) {
      menuRefused = (event.buttons & ~1) !== 0;
      breakOff();
      return;
    }
    if (!drag.boxing && Math.hypot(event.clientX - drag.from.x, event.clientY - drag.from.y) <= STILL) return;
    drag.boxing = true;
    boxTo(event, drag);
    drawRoll();
    page.chosenChanged();
  });
  roll.addEventListener('pointerup', (event) => {
    if (!ours(event)) return;
    const done = drag;
    drag = null;
    if (!done.boxing) {
      pressed(done);
      return;
    }
    boxTo(event, done);
    S.box = null;
    choose(S.chosen);
  });
  roll.addEventListener('pointercancel', (event) => { if (ours(event)) breakOff(); });
  roll.addEventListener('lostpointercapture', (event) => { if (ours(event)) breakOff(); });
  window.addEventListener('blur', () => { if (underWay()) breakOff(); });
  window.addEventListener('pointerdown', () => { menuRefused = false; }, true);
  window.addEventListener('contextmenu', (event) => {
    if (!menuRefused) return;
    menuRefused = false;
    event.preventDefault();
  });
}

// Whether a gesture is under way (a press not let go), and breaking it off: what Escape does when
// one is (app.js decides, state.escapeTakes).
export const gestureUnderWay = () => underWay() !== null;
export function breakOffGesture() {
  if (underWay()) breakOff();
}

// The gesture under way, or null. One begun on another file than the one open now is dropped as it
// is: what it had chosen named that file's notes, so nothing is given back.
function underWay() {
  if (drag && drag.doc !== S.doc) {
    drag = null;
    S.box = null;
  }
  return drag;
}

// Whether a pointer's event belongs to the gesture under way.
const ours = (event) => underWay()?.pointer === event.pointerId;

export function choose(ids, anchor = S.anchor) {
  S.chosen = [...new Set(ids)].filter((id) => shownNote(id));
  S.anchor = anchor !== null && shownNote(anchor) ? anchor : null;
  drawRoll();
  page.chosenChanged();
}

// The box of a gesture from where the button went down to the pointer of an event (S.box), and
// what is chosen with it (S.chosen). Nothing drawn.
function boxTo(event, gesture) {
  const at = $('roll').getBoundingClientRect();
  // (where the button went down, as the view stands now: the middle of its pitch's row)
  const x0 = tickToX(gesture.tick, S.view), y0 = pitchToY(gesture.pitch, S.roll) + S.roll.pxPerKey / 2;
  S.box = boxFrom(x0, y0, event.clientX - at.left, event.clientY - at.top, S.view, S.roll);
  const picked = notesIn(shownNotes().results, S.box).map((note) => note.id);
  S.chosen = chosenAfter(gesture.had.filter((id) => shownNote(id)), picked, chooseMode('box', gesture.keys));
}

// A press let go: on a note, that note (or the box between the anchor and it) chosen as the keys
// say; on empty ground every note let go, unless Ctrl or Shift is held. A note the roll no longer
// shows (a render answered meanwhile) is passed over.
function pressed({ note: id, keys, had }) {
  if (id === null) {
    if (!keys.shift && !keys.ctrl) choose([], null);
    return;
  }
  const note = shownNote(id);
  if (!note) return;
  const from = keys.shift && S.anchor !== null ? shownNote(S.anchor) : null;
  const picked = from ? notesIn(shownNotes().results, boxOf(from, note)).map((one) => one.id) : [id];
  choose(chosenAfter(had, picked, chooseMode('press', keys)), from ? S.anchor : id);
}

// The gesture under way broken off: what was chosen before it, and the anchor, given back; the
// roll lets go of the pointer.
function breakOff() {
  const done = drag;
  drag = null;
  const roll = $('roll');
  if (roll.hasPointerCapture(done.pointer)) roll.releasePointerCapture(done.pointer);
  S.box = null;
  choose(done.had, done.anchor);
}
