// The menu of the chosen notes: a small panel over the piano roll beside the notes chosen there
// (#menu, in the roll's right side), and the keys that do what its lines do. Its lines are what
// state.menuItems offers for the chosen notes as the roll shows them (roll.chosenNotes): "fix to T2
// (viola)" for every target track, numbered from the top, then release when a chosen note was
// handled by hand, then delete; for deleted notes alone, restore. A line or a key asks the page to
// do it (page.hand); what that does to the state is the page's and state.js's.
//
// Where it stands is geometry.menuPlace's: beside the box around what is seen of the chosen notes
// (geometry.boundsOf of their noteBoxes), inside the roll, where it lies over the fewest of the other
// result notes. It is placed again whenever the roll is drawn (the view scrolled or zoomed, a new
// size, the wheel, the state changed) and whenever what is chosen changes. It is hidden while
// nothing is chosen, while a box is drawn to choose notes, while none of the chosen notes is in
// sight (the keys still act on them then), and while Shift or Ctrl is held (a selection being
// extended: the notes under it can be pressed). While a request runs its lines are off and the keys
// do nothing. It is never higher than the roll less a gap above and below: what is more scrolls
// inside it, and then the plain wheel over it is its own.
//
// The menu never takes the focus (Space still plays, the keys still reach the page): a press on it
// keeps the focus where it was, and its lines are not in the order of Tab. A press on it begins no
// gesture on the roll under it (the roll hears its own element only); the wheel over a menu that
// does not scroll moves the roll as over the roll beside it.
//
// The keys, read by their code (so with a Korean input method too): a digit (above the letters or on
// the keypad) fixes to the track of that number, Delete deletes, R releases or restores
// (state.keyAction: only what the menu offers). Not in a field that is typed in, nor while a select
// has the focus (a digit or a letter chooses one of its options there; a press on the roll takes the
// focus from it, and Space still plays), not with Ctrl, Alt or Meta held (Ctrl+R is the browser's),
// not again as a key repeats while it is held, and not while a box is being drawn (what is chosen is
// not settled yet).
//
//   initMenu(S, page)   the page's state S, and what this needs of the page:
//                         page.hand(action): do that to the chosen notes ({ kind: 'fix', target } |
//                         { kind: 'delete' } | { kind: 'release' } | { kind: 'restore' })
//   showMenu()          the menu as S has it now: its lines made anew when what they show changed,
//                       on or off, placed beside the chosen notes or hidden

import { MENU_GAP, boundsOf, menuPlace, noteBox, trackColor } from './geometry.js';
import { getLanguage, t } from './i18n.js';
import { typedIn } from './playing.js';
import { chosenNotes, resultsWithin, shownNotes } from './roll.js';
import { actionOf, keyAction, menuItems, rowLabel } from './state.js';
import { setTip } from './tips.js';

const $ = (id) => document.getElementById(id);
const light = () => document.documentElement.dataset.theme === 'light';

let S = null;
let page = null;
// What the lines were last made from: the project, what is chosen, the notes the roll shows, the
// language and the theme. Made anew only when one of them is another (not at every drawing).
let madeFrom = [];
// Whether Shift or Ctrl is held down, as the last key or pointer event said.
let held = false;
// The chosen ids as a set, and the list it was made from (made again only when that is another).
let chosenSet = new Set();
let setFrom = null;

function holding(now) {
  if (now === held) return;
  held = now;
  showMenu();
}

export function initMenu(state, answers) {
  S = state;
  page = answers;
  const menu = $('menu');
  // (the click that follows the press does the line's work)
  menu.addEventListener('pointerdown', (event) => event.preventDefault());
  // (a menu that scrolls inside itself keeps the plain wheel from the roll under it)
  menu.addEventListener('wheel', (event) => {
    if (menu.scrollHeight > menu.clientHeight && !event.ctrlKey && !event.shiftKey) event.stopPropagation();
  });
  // Shift or Ctrl held or let go, as every key and pointer event says (a key pressed while the
  // window had no focus is known by the next move); the window losing the focus lets go of both.
  for (const type of ['keydown', 'keyup', 'pointerdown', 'pointermove', 'pointerup']) {
    window.addEventListener(type, (event) => holding(event.shiftKey || event.ctrlKey), true);
  }
  window.addEventListener('blur', () => holding(false));
  window.addEventListener('keydown', (event) => {
    if (event.repeat || event.ctrlKey || event.altKey || event.metaKey || typedIn(event.target) || event.target instanceof HTMLSelectElement
        || !S.doc || S.busy || S.box) return;
    const action = keyAction(event.code, S.project, chosenNotes());
    if (!action) return;
    event.preventDefault();
    page.hand(action);
  });
}

// A line of the menu for an item of state.menuItems. A fix line has its track's colour as a square
// before its words (the words say the track: the colour only helps to find its row).
function line(item) {
  const button = document.createElement('button');
  button.type = 'button';
  button.tabIndex = -1;
  if (item.kind === 'fix') {
    button.className = 'fix';
    button.style.setProperty('--track', trackColor(item.number, light()));
    button.textContent = t('menu.fix', { track: rowLabel(`t:${item.target}`, S.doc, S.project), instrument: t(`instrument.${item.instrument}`) });
  } else {
    button.textContent = t(`menu.${item.kind}`);
  }
  setTip(button, t(`tip.menu.${item.kind}`));
  button.addEventListener('click', () => page.hand(actionOf(item)));
  return button;
}

export function showMenu() {
  if (!S) return;
  const menu = $('menu'), roll = $('roll');
  const chosen = S.doc && !S.box && !held ? chosenNotes() : [];
  const pane = { w: roll.clientWidth, h: roll.clientHeight };
  const around = chosen.length > 0 ? boundsOf(chosen.map((note) => noteBox(note, S.view, S.roll)), pane.w, pane.h) : null;
  if (!around) {
    menu.hidden = true;
    return;
  }
  const from = [S.project, S.chosen, shownNotes(), getLanguage(), light()];
  if (from.some((part, place) => part !== madeFrom[place])) {
    madeFrom = from;
    menu.replaceChildren(...menuItems(S.project, chosen).map(line));
  }
  for (const button of menu.children) button.disabled = Boolean(S.busy);
  menu.style.maxHeight = `${Math.max(0, pane.h - 2 * MENU_GAP)}px`;
  menu.hidden = false;
  const size = { w: menu.offsetWidth, h: menu.offsetHeight };
  const at = menuPlace(around, size, pane, takenNear(around, size));
  menu.style.left = `${Math.round(at.x)}px`;
  menu.style.top = `${Math.round(at.y)}px`;
}

// The boxes of the result notes shown and not chosen that the menu (of `size`) could lie over in a
// place beside `around`: those within its size and the gap from `around` on every side, found by
// their ticks as the drawing finds them (not every note of a long piece at every frame).
function takenNear(around, size) {
  if (S.chosen !== setFrom) {
    setFrom = S.chosen;
    chosenSet = new Set(S.chosen);
  }
  const reachX = size.w + MENU_GAP, reachY = size.h + MENU_GAP;
  return resultsWithin(around.x - reachX, around.y - reachY, around.x + around.w + reachX, around.y + around.h + reachY)
    .filter((note) => !chosenSet.has(note.id))
    .map((note) => noteBox(note, S.view, S.roll));
}
