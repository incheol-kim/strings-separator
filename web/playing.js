// Playing, as the page shows it: the transport (#play, #stop, Space, #clock, #volume), the listen
// toggles, the sound (#sound: the SoundFont, else the synthesizer) and what it has to say
// (#sound-status), the playhead across the ruler, the rows and the piano roll, and a press on the
// ruler. The player (sound.js) plays what mix.soundTracks says each row plays, each as loud as
// mix.sounding says (mute, solo, the rows' volumes, the listen toggles). Nothing here writes on the
// message line (#message): that is the rest of the page's, and what the sound says has a place of its own.
//
//   initPlaying(S, page)   the page's state S, and what this needs of the page:
//                            page.keep(name, value), page.kept(name): what the browser remembers;
//                            page.rightWidth(), page.lengthTicks(), page.scrollToTick(tick): the time axis;
//                            page.listenChanged(): a listen toggle changed (the roll draws pale what is not heard)
//   player                 the player (for the tools)
//   heard()                the mix as it stands, given to the player (after mute, solo, a volume)
//   soundAgain()           what there is to play, given to the player when it changed (after the state changed)
//   fileOpened()           a file was opened (S holds it): the playing stops and stands at its beginning
//   placePlayhead()        the playhead and the clock again (after the view moved)
//   showSound()            #sound's entries and balloon, and #sound-status, again (after the language changed)
//   soundStatus(status)    what the server said (GET /api/status): whether it has the SoundFont
//   typedIn(element)       whether it is a field that is typed in (there Space and the page's keys are the field's)

import { api } from './api.js';
import { formatClock, tempoMap, tickToX, xToTick } from './geometry.js';
import { t } from './i18n.js';
import { firstSound, soundTracks, sounding } from './mix.js';
import { createPlayer } from './sound.js';
import { setTip } from './tips.js';

const $ = (id) => document.getElementById(id);

let S = null;
let page = null;

export const player = createPlayer();
let loadedFrom = null; // what the player's tracks were made of: [doc, aside, sources, targets, placement]
let soundKeys = []; // the keys of those tracks

// The mix as it stands, given to the player: heard at once, while playing too.
export function heard() {
  if (S?.doc) player.setGains(sounding(soundKeys, S.mix, S.listen, S.project));
}

// The tracks to play made anew when what they are made of changed: another file, a render, a target
// added, removed or given another instrument, a source's use, what is no music. (The pure modules
// give a new object for every change, so that the parts are compared as they are; a change of
// divisi, say, keeps them.) While playing it goes on from where it is; else the SoundFont's samples
// for the new tracks are made ready in the background. The mix alone is only heard.
export function soundAgain() {
  if (!S?.doc) return;
  const from = [S.doc, S.aside, S.project.sources, S.project.targets, S.project.placement];
  if (loadedFrom && from.every((part, place) => part === loadedFrom[place])) {
    heard();
    return;
  }
  loadedFrom = from;
  const tracks = soundTracks(S.doc, S.project, S.aside);
  soundKeys = tracks.map((track) => track.key);
  player.load(tracks, tempoMap(S.doc.tempo, S.doc.ppq), S.doc.length);
  heard();
  if (player.playing || waiting) startPlaying();
  else player.prepare().catch(() => fallBack('broken'));
}

// A file that opens stops the playing and is played from its beginning; the first file of the page
// begins to load the SoundFont, in the background.
export function fileOpened() {
  pausePlaying();
  soundAgain();
  player.seek(0);
  if (soundChosen === 'soundfont') loadSoundFont();
}

// --- the sound: the SoundFont, else the synthesizer ---

let soundChosen = 'synth'; // the sound that is set, which #sound shows: the owner's last choice, else the SoundFont when there is one
let soundfontThere = null; // whether the server has the SoundFont (status.soundfont); null until it has said
let fontLoad = null; // the SoundFont's loading, once begun: resolves to whether it can be played
let fellBack = null; // why the SoundFont could not be used, since the page fell back to the synthesizer: 'network' | 'missing' | 'broken'
let waitingFor = null; // what a press of play waits for, while it waits: { done, of } (both null while the SoundFont itself comes)

function setSound(sound) {
  soundChosen = sound;
  player.setSound(sound);
  $('sound').value = sound;
}

// #sound-status: what a press of play waits for, else why the SoundFont is not used (a problem:
// marked `bad`), else that the server has no SoundFont and the synthesizer plays (a plain notice),
// else nothing. Said from what is so, in the language that is set (so said again when it changes).
function showSoundStatus() {
  const box = $('sound-status');
  let text = '';
  if (waitingFor) text = waitingFor.of ? t('sound.preparing', waitingFor) : t('sound.loading');
  else if (fellBack) text = t('sound.fallback', { why: t(`sound.why.${fellBack}`) });
  else if (soundfontThere === false) text = t('sound.none');
  box.textContent = text;
  box.classList.toggle('bad', !waitingFor && Boolean(fellBack));
}

// #sound: the SoundFont's entry is off once the server has said it has none, and the balloon of
// #sound says why; and #sound-status.
export function showSound() {
  $('sound').querySelector('option[value="soundfont"]').disabled = soundfontThere === false;
  setTip($('sound'), soundfontThere === false ? t('tip.sound.none') : '');
  showSoundStatus();
}

// The sound, now that the server has said whether it has the SoundFont (mix.firstSound; the
// SoundFont is loaded when a file opens).
export function soundStatus(status) {
  soundfontThere = status.soundfont === true;
  showSound();
  setSound(firstSound(page.kept('sound'), soundfontThere));
}

// Begins to load the SoundFont in the background, once in a page (a later file plays with what was
// loaded): fetched, read and its samples for the tracks there are decoded, which needs no press of
// the user. Nothing is said while it loads unless a press of play waits for it (startPlaying).
function loadSoundFont() {
  if (!fontLoad) {
    let fetched = false;
    const bytes = api.soundfont().then((read) => {
      fetched = true;
      return read;
    });
    fontLoad = player.loadFont(bytes).then(() => {
      fellBack = null;
      showSoundStatus();
      return true;
    }, (error) => {
      fontLoad = null; // (chosen again, it is asked for again)
      fallBack(fetched ? 'broken' : error.reason ?? 'network');
      return false;
    });
  }
  return fontLoad;
}

// The SoundFont cannot be played (not fetched, not read, a sample not decoded): the synthesizer
// instead, and #sound-status says why until the sound is chosen again or the SoundFont is loaded.
// This is not kept as the owner's choice: the next visit tries the SoundFont again.
function fallBack(why) {
  if (soundChosen !== 'soundfont') return;
  setSound('synth');
  fellBack = why;
  showSoundStatus();
}

// --- the transport ---

let starts = 0; // counts the starts and the pauses: a start that had to wait knows by it whether it is still wanted
let waiting = null; // a start that waits: { tick } (null: where the playing is when it begins)

// Begins to play at a tick (none: where the playing is when it begins; for a start that waits
// already, at its tick). With the SoundFont chosen, playing begins once it is loaded and the samples
// the tracks need are ready; a press of play that waits for that (nothing sounds meanwhile) is said in
// #sound-status, a replay while playing (the playing goes on meanwhile) is not. A SoundFont that
// fails leaves the synthesizer, and the playing begins all the same. A pause or another start
// meanwhile takes this one back.
async function startPlaying(fromTick = null) {
  const mine = ++starts;
  const pressed = !player.playing;
  waiting = { tick: fromTick ?? waiting?.tick ?? null };
  waitingFor = null;
  showPlaying();
  const waits = (done, of) => {
    if (mine !== starts || !pressed) return;
    waitingFor = { done, of };
    showSoundStatus();
  };
  if (soundChosen === 'soundfont' && player.state.sound !== 'soundfont') {
    waits(null, null);
    await loadSoundFont();
  }
  if (mine === starts) {
    try {
      await player.prepare(waits);
    } catch {
      fallBack('broken');
    }
  }
  if (mine !== starts) return;
  const { tick } = waiting;
  waiting = null;
  waitingFor = null;
  player.play(tick ?? player.tick());
  showPlaying();
  if (!animating) {
    animating = true;
    requestAnimationFrame(frame);
  }
}

function pausePlaying() {
  starts += 1;
  waiting = null;
  waitingFor = null;
  player.stop();
  showPlaying();
  placePlayhead();
}

// A change the playing must hear that the tracks' gains cannot give (other tracks, another sound):
// while playing it begins again where it is.
function replay() {
  if (player.playing || waiting) startPlaying();
}

function togglePlaying() {
  if (!S.doc) return;
  if (player.playing || waiting) pausePlaying();
  else startPlaying(player.tick() >= S.doc.length ? 0 : player.tick());
}

// #play as playing is (⏸ also while a start waits), and #sound-status.
function showPlaying() {
  $('play').textContent = player.playing || waiting ? '⏸' : '▶';
  showSoundStatus();
}

export function placePlayhead() {
  if (!S) return;
  const line = $('playhead');
  const x = Math.round(tickToX(player.tick(), S.view));
  const shown = Boolean(S.doc) && x >= 0 && x <= page.rightWidth();
  line.style.display = shown ? 'block' : 'none';
  if (shown) { // (from the top of the ruler down through the rows, the roll and the score, above the scroll bar)
    line.style.left = `${$('ruler').getBoundingClientRect().left - $('stage').getBoundingClientRect().left + x}px`;
    line.style.bottom = `${$('scroll-row').offsetHeight}px`;
  }
  $('clock').textContent = formatClock(player.seconds());
}

let animating = false; // one loop moves the playhead, however often the playing begins again

function frame() {
  if (!player.playing) {
    animating = false;
    placePlayhead();
    return;
  }
  const tick = player.tick(), width = page.rightWidth();
  const x = tickToX(tick, S.view);
  if (x > width - 20 || x < 0) { // the view follows the playing, as far as there is piece to show
    const most = Math.max(0, page.lengthTicks() - width / S.view.pxPerTick);
    const to = Math.min(most, Math.max(0, tick - 40 / S.view.pxPerTick));
    if (Math.abs(to - S.view.scrollTick) > 1) page.scrollToTick(to);
  }
  placePlayhead();
  requestAnimationFrame(frame);
}

// --- the controls ---

export const typedIn = (target) => target instanceof Element && target.matches('input[type=text], input[type=number], textarea');

export function initPlaying(state, answers) {
  S = state;
  page = answers;
  player.onEnd = () => {
    showPlaying();
    placePlayhead();
  };

  $('play').addEventListener('click', () => {
    $('play').blur();
    togglePlaying();
  });
  // ■ stops and goes back to the beginning.
  $('stop').addEventListener('click', () => {
    $('stop').blur();
    pausePlaying();
    player.seek(0);
    placePlayhead();
  });

  // A press on the ruler moves the playing there (while playing, it goes on from there).
  $('ruler').addEventListener('pointerdown', (event) => {
    if (!S.doc || event.button !== 0) return;
    const tick = Math.max(0, Math.min(S.doc.length, xToTick(event.clientX - $('ruler').getBoundingClientRect().left, S.view)));
    if (player.playing || waiting) startPlaying(tick);
    else {
      player.seek(tick);
      placePlayhead();
    }
  });

  // Space plays and pauses wherever the focus is, but in a field that is typed in. What it would do
  // to what has the focus (press a button, open a select, tick a checkbox) is not done, neither as
  // the key goes down nor as it comes up.
  window.addEventListener('keydown', (event) => {
    if (event.code !== 'Space' || typedIn(event.target)) return;
    event.preventDefault();
    if (!event.repeat) togglePlaying();
  });
  window.addEventListener('keyup', (event) => {
    if (event.code === 'Space' && !typedIn(event.target)) event.preventDefault();
  });

  // The volume of what is heard (the file that is saved has nothing to do with it).
  $('volume').addEventListener('input', () => player.setVolume(Number($('volume').value)));
  $('volume').addEventListener('change', () => $('volume').blur());

  // Listening to the sources, to the targets: heard at once.
  for (const side of ['source', 'target']) {
    const box = $(`listen-${side}`);
    box.addEventListener('change', () => {
      box.blur();
      S.listen = { ...S.listen, [side]: box.checked };
      heard();
      page.listenChanged();
    });
  }

  // The owner's choice in #sound, kept for the next visit; what #sound-status said of an earlier
  // fallback is over. The SoundFont, chosen with a file open, is loaded at once (a playing goes on
  // with the synthesizer until it is ready).
  $('sound').addEventListener('change', () => {
    $('sound').blur();
    page.keep('sound', $('sound').value);
    fellBack = null;
    setSound($('sound').value);
    showSoundStatus();
    if (soundChosen === 'soundfont' && S.doc) loadSoundFont();
    replay();
  });

  // The volume and the sound may be set before a file is open. Until the server says whether it has
  // the SoundFont, the sound is mix.firstSound's with nothing said yet (soundStatus decides then).
  $('volume').disabled = false;
  $('sound').disabled = false;
  player.setVolume(Number($('volume').value));
  setSound(firstSound(page.kept('sound'), null));
}
