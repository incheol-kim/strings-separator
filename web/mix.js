// A track's mix (mute, solo, volume, view), which settings remain, which tracks sound, how loud, which
// rows are drawn pale, and what each plays; what is listened to after a render, and the sound played with at first. No audio
// here, so that it is tested with node --test (web-tests/mix.test.js); sound.js plays what this says.
// This module and state.js import each other: neither may use the other while it is being loaded, only
// inside its functions.

import { tempoMap } from './geometry.js';
import { copies, playing } from './state.js';

// A track's mix before anything is changed: heard, at full volume, shown.
export const MIX_DEFAULT = Object.freeze({ mute: false, solo: false, volume: 1, view: true });

// A track's mix as it stands: what was set for it (mix: { key: {...} }) over the defaults.
export function mixOf(mix, key) {
  return { ...MIX_DEFAULT, ...mix[key] };
}

// The mix without the settings of targets that are gone (removed by hand, or dropped by a render),
// so that a target added later with the same id begins with the defaults. The settings of the targets
// there are, of every source (a removed one may come back) and of the deleted row stay as they are.
export function keptMix(mix, project) {
  const targets = new Set(project.targets.map((target) => `t:${target.id}`));
  return Object.fromEntries(Object.entries(mix).filter(([key]) => !key.startsWith('t:') || targets.has(key)));
}

// The rows that can be heard at all: on a side that is listened to, and not the deleted row, nor a
// source that is removed or out of use.
function audibleKeys(keys, listen, project) {
  const heard = { s: listen.source, t: listen.target };
  return keys.filter((key) => {
    if (key === 'deleted' || !heard[key[0]]) return false;
    if (key.startsWith('s:')) {
      const source = project.sources[key.slice(2)];
      return Boolean(source) && !source.removed && source.use;
    }
    return key.startsWith('t:');
  });
}

// keys: the rows' keys ("s:<source id>", "t:<target id>", "deleted"); mix: { key: { mute, solo, volume } };
// listen: { source, target }. The answer is { key: gain } of the tracks that sound, gain 0..1.
// Mute, solo and volume work within what is listened to: a track that cannot be heard at all
// (the deleted row, a source out of use or removed) or whose side is not listened to neither sounds
// nor counts for solo. Among the rest any solo leaves only the solo tracks sounding (the way of a
// mixing desk); a mute silences a track, a solo one too.
export function sounding(keys, mix, listen, project) {
  const audible = audibleKeys(keys, listen, project);
  const anySolo = audible.some((key) => mixOf(mix, key).solo);
  const gains = {};
  for (const key of audible) {
    if (leftOut(mix, key, anySolo)) continue;
    gains[key] = Math.min(Math.max(mixOf(mix, key).volume, 0), 1);
  }
  return gains;
}

// The rows drawn pale (the keys): those that are muted, and those left out by a solo among what
// sounds (a solo on a side that is not listened to counts for nothing, as in sounding). Never the
// deleted row.
export function faded(keys, mix, listen, project) {
  const anySolo = audibleKeys(keys, listen, project).some((key) => mixOf(mix, key).solo);
  return keys.filter((key) => {
    return key !== 'deleted' && leftOut(mix, key, anySolo);
  });
}

// Whether a row is left out of what sounds: muted, or not a solo while one is on (`anySolo`: among what
// is heard, as sounding and faded find it). The one rule of both.
export function leftOut(mix, key, anySolo) {
  const own = mixOf(mix, key);
  return own.mute || (anySolo && !own.solo);
}

// Whether a result note is drawn pale: it is shown on rows (`targets`: target ids, or 'deleted') that
// are all pale (`pale`: a set of row keys, as faded makes them). A deleted note never is.
export function paleResult(targets, pale) {
  return targets[0] !== 'deleted' && targets.every((id) => pale.has(`t:${id}`));
}

// What is listened to after a render: after the first render of a file (rendered, the last
// render's S.rendered, is null) the targets alone, the result rather than it and its sources
// doubled; a later render leaves the listen toggles as they are.
export function listenAfterRender(listen, rendered) {
  return rendered === null ? { source: false, target: true } : listen;
}

// The sound to play with at first: the owner's last choice (kept: 'synth', 'soundfont' or null),
// else the SoundFont; never the SoundFont once the server has said it has none (there: true, false,
// or null before it has said).
export function firstSound(kept, there) {
  return there === false || kept === 'synth' ? 'synth' : 'soundfont';
}

// The General MIDI program a target is played with (by the SoundFont), by its instrument: the
// violins 40, the viola 41, the cello 42, the contrabass 43, other the string ensemble 48.
const TARGET_PROGRAMS = { vn1: 40, vn2: 40, va: 41, vc: 42, cb: 43, other: 48 };

// What each track plays: [{ key, program, notes: [[startSec, endSec, pitch, vel]] in the order of
// their starts }], the sources first (in the file's order), then the targets (top to bottom). A
// source that is not removed and in use plays its notes that are music (state.playing), with its own
// program (none: the piano, 0); a target plays the result notes placed on it (state.copies), a note
// on two targets on both. The deleted notes are not played, nor anything of a source out of use.
// A target without notes is a track all the same. Seconds by the file's tempo map.
export function soundTracks(doc, project, aside) {
  const tempo = tempoMap(doc.tempo, doc.ppq);
  const tracks = new Map();
  for (const track of doc.tracks) {
    const source = project.sources[track.id];
    if (source && !source.removed && source.use) tracks.set(`s:${track.id}`, { key: `s:${track.id}`, program: track.program ?? 0, notes: [] });
  }
  for (const target of project.targets) tracks.set(`t:${target.id}`, { key: `t:${target.id}`, program: TARGET_PROGRAMS[target.instrument], notes: [] });
  const timed = ({ tick, dur, pitch, vel }) => [tempo.seconds(tick), tempo.seconds(tick + dur), pitch, vel];
  for (const note of playing(doc, project, aside)) tracks.get(`s:${note.track}`).notes.push(timed(note));
  for (const note of copies(doc, project, aside)) tracks.get(`t:${note.target}`)?.notes.push(timed(note)); // (deleted: no track)
  for (const track of tracks.values()) track.notes.sort((a, b) => a[0] - b[0]);
  return [...tracks.values()];
}
