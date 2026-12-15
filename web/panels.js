// The two panels under the bar of controls:
// - the source tracks (#manage → #manage-panel): for every track of the file whether it is shown
//   (unchecked = removed: off the page and out of the work) and whether its key switches are sifted
//   out. The result tracks of an earlier save are in the list too, unchecked at first;
// - the ranges (#ranges → #ranges-panel): the lowest and the highest note of the five strings, as
//   pitch names. A range that is none (a lowest above the highest, a name that is no pitch) marks
//   its field `bad` and is not taken; "Defaults" puts the first ranges back.
// A panel opens under its button and closes with a second press, a press elsewhere, or Escape (app.js
// hears the key and closes them: panelOpen, closePanels).
//
//   initPanels(S, on)  S: the page's state. on.source(id, change): a source's {removed} or {sift};
//                      on.ranges(project): the state with a range set; on.defaults(): the first ranges
//   refreshPanels()    the open panel again (after the language changed)
//   panelOpen()        whether a panel is open
//   closePanels()

import { trackColor } from './geometry.js';
import { t } from './i18n.js';
import { INSTRUMENTS, pitchName, pitchNumber, rowLabel, setRange } from './state.js';
import { setTip } from './tips.js';

const STRINGS = INSTRUMENTS.slice(0, 5);
const PANELS = { manage: 'manage-panel', ranges: 'ranges-panel' }; // the button's id -> its panel's

let S = null;
let on = {};

const $ = (id) => document.getElementById(id);
const light = () => document.documentElement.dataset.theme === 'light';

function element(tag, className, text) {
  const made = document.createElement(tag);
  if (className) made.className = className;
  if (text !== undefined) made.textContent = text;
  return made;
}

// A checkbox with a balloon; a change does `change(checked)` and lets go of the focus.
function checkbox(className, checked, tip, change) {
  const box = element('input', className);
  box.type = 'checkbox';
  box.checked = checked;
  setTip(box, tip);
  box.addEventListener('change', () => {
    box.blur();
    change(box.checked);
  });
  return box;
}

function fillManage() {
  const panel = $('manage-panel');
  const list = element('div', 'list');
  const shown = element('span', 'head', t('manage.shown'));
  const sift = element('span', 'head', t('manage.sift'));
  setTip(shown, t('tip.manage.shown'));
  setTip(sift, t('tip.manage.sift'));
  list.append(shown, element('span'), element('span'), sift);
  for (const track of S.doc.tracks) {
    const source = S.project.sources[track.id];
    const number = element('span', 'number', rowLabel(`s:${track.id}`, S.doc, S.project));
    number.style.setProperty('--track', trackColor(track.number, light()));
    const name = element('span', `name${source.removed ? ' removed' : ''}`, track.name || t('noname'));
    setTip(name, track.name);
    const about = element('span', 'about');
    about.append(name);
    if (track.madeHere) {
      const tag = element('span', 'tag', t('manage.madeHere'));
      setTip(tag, t('tip.manage.madeHere'));
      about.append(tag);
    }
    const boxes = [
      checkbox('shown', !source.removed, t('tip.manage.shown'), (checked) => { on.source(track.id, { removed: !checked }); fillManage(); }),
      checkbox('sift', source.sift, t('tip.manage.sift'), (checked) => { on.source(track.id, { sift: checked }); fillManage(); }),
    ];
    for (const box of boxes) box.dataset.id = track.id;
    list.append(boxes[0], number, about, boxes[1]);
  }
  panel.replaceChildren(list);
}

// A range as its two fields say it: taken when it is one, else the field that is wrong marked.
function takeRange(instrument, edited) {
  const fields = Object.fromEntries(['low', 'high'].map((end) => [end, $('ranges-panel').querySelector(`input[data-instrument="${instrument}"][data-end="${end}"]`)]));
  const low = pitchNumber(fields.low.value), high = pitchNumber(fields.high.value);
  const made = setRange(S.project, instrument, low, high);
  if (made === S.project) {
    const wrong = low === null || high === null ? Object.keys(fields).filter((end) => pitchNumber(fields[end].value) === null) : [edited];
    for (const end of wrong) fields[end].classList.add('bad');
    return;
  }
  for (const [end, field] of Object.entries(fields)) {
    field.classList.remove('bad');
    field.value = pitchName(made.ranges[instrument][end === 'low' ? 0 : 1]);
  }
  on.ranges(made);
}

function fillRanges() {
  const panel = $('ranges-panel');
  const grid = element('div', 'grid');
  grid.append(element('span'), element('span', 'head', t('ranges.low')), element('span', 'head', t('ranges.high')));
  for (const instrument of STRINGS) {
    grid.append(element('span', 'instrument', t(`instrument.${instrument}`)));
    S.project.ranges[instrument].forEach((pitch, place) => {
      const field = element('input');
      Object.assign(field, { type: 'text', spellcheck: false, value: pitchName(pitch) });
      field.dataset.instrument = instrument;
      field.dataset.end = place === 0 ? 'low' : 'high';
      setTip(field, t('tip.ranges.field'));
      field.addEventListener('change', () => takeRange(instrument, field.dataset.end));
      field.addEventListener('keydown', (event) => { if (event.code === 'Enter' || event.code === 'NumpadEnter') field.blur(); });
      grid.append(field);
    });
  }
  const defaults = element('button', 'default', t('ranges.default'));
  setTip(defaults, t('tip.ranges.default'));
  defaults.addEventListener('click', () => {
    on.defaults();
    fillRanges();
  });
  panel.replaceChildren(element('p', 'intro', t('ranges.intro')), grid, defaults);
}

const FILL = { manage: fillManage, ranges: fillRanges };

export const panelOpen = () => Object.values(PANELS).some((panel) => !$(panel).hidden);

export function closePanels() {
  for (const panel of Object.values(PANELS)) $(panel).hidden = true;
}

// Opens the panel of a button under it (within the window), or closes it when it is open.
function toggle(button) {
  const panel = $(PANELS[button]);
  const open = !panel.hidden;
  closePanels();
  if (open || !S.doc) return;
  FILL[button]();
  panel.hidden = false;
  const at = $(button).getBoundingClientRect();
  panel.style.left = `${Math.max(6, Math.min(window.innerWidth - panel.offsetWidth - 6, at.left))}px`;
  panel.style.top = `${at.bottom + 4}px`;
}

export function refreshPanels() {
  for (const [button, panel] of Object.entries(PANELS)) if (!$(panel).hidden && S?.doc) FILL[button]();
}

export function initPanels(state, answers) {
  S = state;
  on = answers;
  for (const button of Object.keys(PANELS)) {
    $(button).addEventListener('click', () => {
      toggle(button);
      $(button).blur();
    });
  }
  window.addEventListener('pointerdown', (event) => {
    for (const [button, panel] of Object.entries(PANELS)) {
      if (!$(panel).hidden && !$(panel).contains(event.target) && !$(button).contains(event.target)) $(panel).hidden = true;
    }
  });
}
