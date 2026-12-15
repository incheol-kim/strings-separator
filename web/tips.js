// Help balloons: what a control is for, shown beside it when the pointer rests on it (or the
// keyboard comes to it), in the page's language. They take the place of the browser's own
// tooltips, so that they can be switched off, and look the same everywhere.
//
// An element has a balloon when it says so: data-tip="key" (a sentence of i18n.js, looked up when
// the balloon is shown, so it follows the language), or a text of its own that the page set with
// setTip (a track's whole name, why a button is switched off).

import { t } from './i18n.js';

const WAIT = 450; // milliseconds the pointer rests on a thing before its balloon comes
let on = true;
let timer = null;
let shownFor = null;

const balloon = () => document.getElementById('balloon');
const holder = (target) => (target instanceof Element ? target.closest('[data-tip], [data-tip-text]') : null);
const textOf = (element) => element.dataset.tipText || (element.dataset.tip ? t(element.dataset.tip) : '');

// Gives an element a balloon with a text of its own (nothing: takes it away).
export function setTip(element, text) {
  if (text) element.dataset.tipText = text;
  else delete element.dataset.tipText;
}

export function setTips(value) {
  on = value;
  if (!on) hide();
}

// Whether a balloon is shown now, and putting it away (Escape does that first: app.js).
export const balloonShown = () => !balloon().hidden;
export const hideBalloon = () => hide();

function hide() {
  clearTimeout(timer);
  timer = null;
  shownFor = null;
  balloon().hidden = true;
}

function show(element) {
  const text = textOf(element);
  if (!on || !text || !element.isConnected) return;
  const box = balloon();
  box.querySelector('.text').textContent = text;
  box.hidden = false;
  shownFor = element;
  const at = element.getBoundingClientRect(), size = box.getBoundingClientRect();
  const below = at.bottom + size.height + 12 <= window.innerHeight || at.top < size.height + 12;
  const left = Math.max(6, Math.min(window.innerWidth - size.width - 6, at.left + at.width / 2 - size.width / 2));
  box.style.left = `${left}px`;
  box.style.top = `${below ? at.bottom + 9 : at.top - size.height - 9}px`;
  box.classList.toggle('above', !below);
  box.style.setProperty('--arrow', `${Math.max(12, Math.min(size.width - 12, at.left + at.width / 2 - left))}px`); // its point shows at the thing
}

export function initTips() {
  document.addEventListener('pointerover', (event) => {
    const element = holder(event.target);
    if (element && element === shownFor) return;
    hide();
    if (element && on) timer = setTimeout(() => show(element), WAIT);
  });
  document.addEventListener('pointerout', (event) => {
    const element = holder(event.target);
    if (element && !element.contains(event.relatedTarget)) hide();
  });
  document.addEventListener('pointerdown', hide, true);
  document.addEventListener('focusin', (event) => { // the keyboard came to it: at once
    const element = holder(event.target);
    hide();
    if (element && on && event.target.matches(':focus-visible')) show(element);
  });
  document.addEventListener('focusout', hide);
  window.addEventListener('scroll', hide, true);
  window.addEventListener('resize', hide);
}
