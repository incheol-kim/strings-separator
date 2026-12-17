// The rules of the page's state: when a render is due (the key a render leaves, what its end counts,
// the engine chosen after it, and what is said when the program cannot use its trained model), the
// engine chosen for a piece (the one a file opens with, which the server offers and can use) and each
// engine's last result (remembered, whether it still fits the piece as it stands, laid over it), adding and
// removing target tracks and their names, a target's own divisi, doubling main and doubling sub, the
// notes handled by hand (fix, delete, release, the menu of
// the chosen notes and the keys that do the same), the undo history, divisi, auto-arrange's two
// numbers, ranges and pitch names,
// which notes play (and whether any does), the result notes, which notes the piano roll shows (and of
// which kinds), which of them sound with another note on their track (divisi), whether the sustain
// pedal goes unheard, what the opening sentence says, what of the
// work on a file is kept between visits and how it is taken up again, why Save is off and where it
// saves. The state
// has the shape the server sends (project.state_to_json); every function gives a new object and
// leaves what it was given as it was.
// The same rules as the program's (project.py: playing, new_target_id, the ranges and the targets'
// own settings of state_from_json; instruments.py: pitch_name, pitch_number; separate/prepare.py and
// separate/decode.py: what sounds together on a target track). No document here, so that it is tested with node --test
// (web-tests/state.test.js). This module and mix.js import each other: neither may use the other
// while it is being loaded, only inside its functions.

import { tempoMap } from './geometry.js';
import { MIX_DEFAULT, keptMix, mixOf } from './mix.js';
import { CLEFS, spelled } from './notation.js';

export const INSTRUMENTS = ['vn1', 'vn2', 'va', 'vc', 'cb', 'other'];

// The names of the result tracks as a save writes them (instruments.TRACK_NAMES; tests/test_instruments.py
// holds the two the same); not translated.
export const TRACK_NAMES = { vn1: 'Violin 1', vn2: 'Violin 2', va: 'Viola', vc: 'Cello', cb: 'Contrabass', other: 'Other', deleted: 'Deleted' };

// The targets' names as a save writes them (midi_io.write_midi): { target id: name }, top to bottom;
// a second target of an instrument is "Violin 1 (2)".
export function targetNames(targets) {
  const seen = {};
  return Object.fromEntries(targets.map((target) => {
    seen[target.instrument] = (seen[target.instrument] ?? 0) + 1;
    const count = seen[target.instrument];
    return [target.id, TRACK_NAMES[target.instrument] + (count > 1 ? ` (${count})` : '')];
  }));
}

// The folder a save goes into when a file opens: the file's own (none for a file that was dropped),
// else the one a save was last made into (kept by the browser), else the Downloads folder.
export function saveFolder(fileFolder, lastFolder, downloads) {
  return fileFolder ?? lastFolder ?? downloads;
}

// Serialised with the keys in order, so that the order of keys makes no difference.
function canonical(value) {
  if (Array.isArray(value)) return `[${value.map(canonical).join(',')}]`;
  if (value && typeof value === 'object') {
    return `{${Object.keys(value).sort().map((key) => `${JSON.stringify(key)}:${canonical(value[key])}`).join(',')}}`;
  }
  return JSON.stringify(value);
}

const inComputation = (source) => !source.removed && source.use;

// A string that is the same exactly when a render would give the same result: of the sources only
// what the computation reads (a source that is out, removed or not in use, is not in it at all,
// whatever its instrument or sifting: so the result file of a piece, which has the result tracks of
// the save as more sources, removed, gives the key of the piece), of the targets their order, ids,
// instruments and own settings (one that is not there is null: none of its own), then divisi,
// doubling, pedal, ranges and manual. Not the placement (the answer), includeDeleted (the save),
// named and auto (only labels).
export function renderKey(doc, project) {
  const sources = {};
  for (const [id, source] of Object.entries(project.sources)) {
    if (inComputation(source)) sources[id] = { instrument: source.instrument, sift: source.sift };
  }
  return canonical({
    sources,
    targets: project.targets.map((target) => [target.id, target.instrument, ...Object.keys(TARGET_SETTINGS).map((key) => targetSetting(target, key))]),
    divisi: project.divisi, doubling: project.doubling, pedal: project.pedal, ranges: project.ranges, manual: project.manual,
  });
}

// The state with a render's answer ({targets, placement}) laid over it.
export function withRender(project, answer) {
  return { ...project, targets: answer.targets, placement: answer.placement };
}

// What the sentence at the end of a render counts (i18n.renderSentence), of the answer alone: the notes
// placed on a target (one the engine doubled, on two tracks, is one note), the target tracks, and the
// notes placed on none (deleted by hand, and left deleted).
export function renderCounts(answer) {
  const places = Object.values(answer.placement);
  const deleted = places.filter((ids) => ids.length === 0).length;
  return { notes: places.length - deleted, tracks: answer.targets.length, deleted };
}

// The key a render leaves behind: that of the state as it was sent, with the answer laid over it.
// So a target the render made or took away (an `other`) does not make Render due again, and a
// change made while the request ran does.
export function renderedKey(doc, sent, answer) {
  return renderKey(doc, withRender(sent, answer));
}

// Whether Render is due: there is no last render (`rendered` null), or the state is not what it saw
// (its key differs), or another engine made it than the one chosen for the piece now (`engine`, the
// page's select): a switch of engine whose remembered result no longer fits, or work kept from an
// earlier version of the program, shows its placement as it was until Render is pressed. A kept render
// that names no engine counts as another's. While no engine is chosen yet (null: the server has not said
// what it offers) the engine does not count. Due as well, whatever the key and the engine, while a note that
// is computed has no placement (unplaced; `aside`, the notes that are no music as the state has them; not
// given, the places are not looked at): a change that took places away and whose render was cancelled may
// leave the state as the last render saw it (deleted notes let go again), and only Render gives them a place
// (Save refuses meanwhile). A last render made stale (staleRender: its key '', which no state has) is due.
export function renderDue(doc, project, rendered, engine, aside = null) {
  if (!rendered || renderKey(doc, project) !== rendered.key) return true;
  if (aside && unplaced(doc, project, aside) > 0) return true;
  return engine !== null && engine !== undefined && rendered.engine !== engine;
}

// The last render (`rendered`, as the page holds it) once a render that followed a change the page had just made
// laid no result (it was cancelled, or it failed): what the page shows is no render of the piece as it stands any
// more, whatever the key says (released notes stand where the hand put them, with the records that render saw).
// Its key is taken away (''): Render is due until a render is laid (renderDue), and it is no engine's result to
// remember (resultsAtOpen). Its engine and overflow stay, so that what is listened to after the next render is as
// after any render (mix.listenAfterRender), and it is kept with the work and taken up again as it is
// (resumedPage). The undo history holds the render of before the change. No last render (null) stays none.
export function staleRender(rendered) {
  return rendered ? { ...rendered, key: '' } : rendered;
}

// The engine chosen for the piece after a render's answer (`engine`: the one it was asked with): the one
// the answer names, when it names one. A render that asked for the model and was answered by the rules (the
// model failed while it scored the piece, or could not be used after all) leaves the rules chosen: kept at
// the model, Render would stay on for ever (renderDue).
export function engineAfter(engine, answer) {
  return typeof answer?.engine === 'string' ? answer.engine : engine;
}

// Why the program cannot use its trained model, as the server names it (`modelProblem` of GET
// /api/status and of a render's answer, `problem` of the model in the status's `engines`): its file is not
// there, cannot be read, was made for another version of the program, or ONNX Runtime could not run it
// (also while it scored a piece). The rules render instead.
export const MODEL_PROBLEMS = ['missing', 'broken', 'version', 'runtime'];

// What the page says of the program's model (i18n model.problem, with model.why.<problem>; i18n.modelLine
// joins it): the problem named, or null. Said once a visit (`told`: something of it was said already): as the
// page starts on a server that was started for the model and cannot use it (the status), or as the first file
// opens whose kept engine is the model and it cannot be used (openingProblem). `always`: it answers what the
// person just did (a render or auto-arrange that asked for the model and was answered by the rules), and is
// said every time.
export function modelNotice(problem, told, always = false) {
  return (always || !told) && MODEL_PROBLEMS.includes(problem) ? problem : null;
}

// ---- the engine chosen for the piece, and each engine's last result --------------------------------
//
// The engines the page offers are those of GET /api/status (`engines`: [{ name, problem }], the rules and the
// model in that order, then the server's own when it is neither, deal; `problem` why it cannot be used, or
// null). The engine is a setting of the piece (S.engine): Render asks for it, and auto-arrange. Each engine's
// last result is remembered for the open file in this visit of the page (S.results: { engine: result }), so
// that a switch shows it at once while it still fits the piece as it stands; it is never kept between visits.

const autoOther = (target) => target.instrument === 'other' && target.auto === true;

// Whether the server offers an engine and can use it (`status`: GET /api/status, null until it answered).
export function engineUsable(status, name) {
  const offered = Array.isArray(status?.engines) ? status.engines.find((engine) => engine.name === name) : undefined;
  return Boolean(offered) && offered.problem === null;
}

// The engine a file opens with: the one kept for it (`kept`: resumedPage's engine, null when none is kept),
// when the server offers it and can use it; else the server's (`engine` of the status: what serve --engine
// named, the rules when that was the model and it cannot be used). Before the server has said (status null),
// the one kept, or null (a request then names none, and the server renders with its own): when the status
// comes, the open file's engine is judged again by this rule.
export function openingEngine(kept, status) {
  if (!status) return typeof kept === 'string' ? kept : null;
  return engineUsable(status, kept) ? kept : status.engine ?? null;
}

// The engine the select shows: the one chosen for the open file, else the server's (`status.engine`),
// else none (an empty select).
export function engineShown(engine, status) {
  return engine ?? status?.engine ?? '';
}

// Whether the engine may be changed to `name` now: a file is open (`doc`), no request runs (`busy`), it is
// another engine than the one chosen (`engine`) and one the server can use.
export function engineChangeable(doc, busy, engine, name, status) {
  return Boolean(doc) && !busy && name !== engine && engineUsable(status, name);
}

// Why a file does not open with the engine kept for it: the problem of the model, when that was kept and the
// server cannot use it now (said once a visit, modelNotice); else null.
export function openingProblem(kept, status) {
  if (kept !== 'model' || !Array.isArray(status?.engines)) return null;
  return status.engines.find((engine) => engine.name === kept)?.problem ?? null;
}

// The piece as it stands, for a remembered result: what a render reads (renderKey), but for an other track
// the engine made (`auto`). One engine may leave such a track where another takes it away (separate/: it is
// made when notes find no seat, and taken away when it holds none), and the engines never read it: two states
// that differ only in it are the same piece.
export function pieceKey(doc, project) {
  return renderKey(doc, { ...project, targets: project.targets.filter((target) => !autoOther(target)) });
}

// A result as it is remembered: the piece it is the result of (pieceKey), the key of the render (renderKey,
// what `rendered` holds), the targets it left and the placement by note id (so that the engines' placements
// can be compared), the overflow, the engine, and whether it had no targets to place on (the render's sentence
// then says how to make them).
function result(doc, project, overflow, engine, bare) {
  return { piece: pieceKey(doc, project), key: renderKey(doc, project), targets: project.targets, placement: project.placement,
           overflow, engine, bare };
}

// The results with a render's answer remembered as the last result of the engine that ran (the answer's
// `engine`; one that names none is not remembered): of the state as it was sent with the answer laid over, not
// of the state now (a setting changed while the request ran is not in it). `bare`: the render had no targets.
export function rememberResult(results, doc, sent, answer, bare) {
  if (typeof answer.engine !== 'string') return results;
  return { ...results, [answer.engine]: result(doc, withRender(sent, answer), answer.overflow, answer.engine, bare) };
}

// What is remembered as a file opens: its placement, as the result of the engine that made it (the kept
// render's), when the state is still that render's (its key); else nothing. A render that names no engine
// (kept by an earlier version of the program) is no engine's.
export function resultsAtOpen(doc, project, rendered) {
  if (!rendered || typeof rendered.engine !== 'string' || renderKey(doc, project) !== rendered.key) return {};
  return { [rendered.engine]: result(doc, project, rendered.overflow, rendered.engine, project.targets.every(autoOther)) };
}

// The remembered result of an engine when it is still the result of the piece as it stands (pieceKey: the same
// sources in use, targets, settings, ranges and records of the hand as when it was made, an other track the
// engine made or took away aside); else null.
export function resultFor(doc, project, results, engine) {
  const found = results[engine];
  return found && pieceKey(doc, project) === found.piece ? found : null;
}

// The ids of the notes the two engines place differently, as a Set, when the last result of the rules and that
// of the model both fit the piece as it stands (resultFor); else null (there is nothing to compare). A note's
// place is the set of the target ids it is on (the order of the list does not count), each other track an
// engine made (`auto`, in that result's own targets) read as 'other': two engines that seat a note on an
// other track of their own put it in the same place. A note one placement holds and the other does not
// differs; one neither holds, or both hold with no target (deleted), does not. The notes fixed by hand are
// never in it, since both engines keep them where they were fixed. Worked out when the state can have
// changed, not at every drawing.
export function differing(doc, project, results) {
  const rules = resultFor(doc, project, results, 'rules'), model = resultFor(doc, project, results, 'model');
  if (!rules || !model) return null;
  const read = (found) => {
    const made = new Set(found.targets.filter(autoOther).map((target) => target.id));
    return (id) => {
      const placed = found.placement[id];
      if (!placed) return null;
      return placed.map((target) => (made.has(target) ? 'other' : target)).sort().join(',');
    };
  };
  const ofRules = read(rules), ofModel = read(model);
  const differs = new Set();
  const seen = new Set();
  for (const id of [...Object.keys(rules.placement), ...Object.keys(model.placement)]) {
    if (seen.has(id)) continue;
    seen.add(id);
    if (ofRules(id) !== ofModel(id)) differs.add(id);
  }
  return differs;
}

// What the switch of the differs kind is, given the set `differing` gave (null: nothing to compare) and
// whether the person has it on: { usable, checked, tip }. Without a comparison it cannot be used and shows no check
// (the person's own setting is kept as it is, for when there is one again), and its balloon is the one that says
// why ('none': tip.roll.kind.differs.none); else tip is null, the balloon whose key stands in the page.
export function differsSwitch(differs, on) {
  const usable = differs !== null;
  return { usable, checked: usable && on !== false, tip: usable ? null : 'none' };
}

// { project, rendered }: a result that fits the piece (resultFor) laid over the state: its placement, and the
// targets it left (an other track the engine made, or none where it took one away); a target that is there now
// stays as it is now (its labels: a label set since the result was made is kept, `auto`), the rest of the state
// too. `rendered` is that of the result: Render is off while its engine is chosen (renderDue).
export function withResult(doc, project, found) {
  const now = new Map(project.targets.map((target) => [target.id, target]));
  const laid = { ...project, targets: found.targets.map((target) => now.get(target.id) ?? target), placement: found.placement };
  return { project: laid, rendered: { key: renderKey(doc, laid), overflow: found.overflow, engine: found.engine } };
}

// The notes handled by hand, of one kind: 'fixed' (to one target or more) or 'deleted' (to none).
export function manualOf(project, kind) {
  return Object.keys(project.manual).filter((id) => (project.manual[id].length > 0) === (kind === 'fixed'));
}

// The state without the records of that kind (reset fixed, reset deleted). The deleted notes it lets
// go lose their empty placement too: they have no place until the next render.
export function withoutManual(project, kind) {
  const gone = new Set(manualOf(project, kind));
  const placement = kind === 'deleted'
    ? Object.fromEntries(Object.entries(project.placement).filter(([id]) => !gone.has(id)))
    : project.placement;
  return { ...project, manual: Object.fromEntries(Object.entries(project.manual).filter(([id]) => !gone.has(id))), placement };
}

// divisi as it is set: a whole number, 1 at least; anything else is 1.
export function withDivisi(project, value) {
  const divisi = Math.trunc(Number(value));
  return { ...project, divisi: Number.isFinite(divisi) && divisi >= 1 ? divisi : 1 };
}

// One of auto-arrange's two numbers ('divisiTo': divisi extend to, 'tracksTo': track extend to) as it
// is typed, or as the browser kept it: a whole number, the fraction cut; empty (what a number field
// holds when what is typed is no number), no number, or below 0 is 0, which is off. divisi extend to
// goes no higher than the largest divisi a target is offered (DIVISI_OFFERED, the server's limit too);
// track extend to has no limit of its own, but a number too large to be sent exactly is the largest
// that is. The fields show the number used, and the request sends it.
export function autoNumber(key, value) {
  const number = Math.trunc(Number(value ?? ''));
  if (Number.isNaN(number) || number <= 0) return 0;
  return Math.min(number, key === 'divisiTo' ? DIVISI_OFFERED : Number.MAX_SAFE_INTEGER);
}

// Whether a number field (the piece's divisi, auto-arrange's two numbers) lets go of the focus, so that Space
// plays afterwards, or keeps it: 'drop' or 'keep'. `moment` is 'change' (a value was taken: a step, a number
// typed and a press elsewhere or Tab), 'enter', or 'release' (what was held on the field ended: the pointer let
// go, its press broken off, the arrow key let go, the field or the window losing the focus). `held`: a pointer
// is held down on the field or an arrow key is (to the rule it is the same); `stepped`: a change came while
// something was held. What the browsers send: a held spin arrow sends input at each step and change once, at
// the release, in Chromium (measured in headless Edge), but another browser may send change at each step; a
// held arrow key sends change at each repeat. A change while held keeps the focus, since the next step of the
// hold goes only to a field that has it; the end of the hold drops it, but only after a change: a press that
// put the cursor in the number's text, or a key at the field's limit, leaves the field as it was, to be typed in.
export function numberFieldFocus(moment, held, stepped = false) {
  if (moment === 'change') return held ? 'keep' : 'drop';
  if (moment === 'enter') return 'drop';
  if (moment === 'release') return stepped ? 'drop' : 'keep';
  throw new Error(`a number field's focus is asked at "change", "enter" or "release", not "${moment}"`);
}

// Whether a key (its code) steps a number field when held: the up and down arrows.
export function stepsNumberField(code) {
  return code === 'ArrowUp' || code === 'ArrowDown';
}

// Pitches by name, as the program writes and reads them (instruments.pitch_name, pitch_number):
// "C4" is 60, sharps are written "#", a name may have "#" or "b"; a number alone is a pitch too.
const PITCH_NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'];
const SEMITONES = { c: 0, d: 2, e: 4, f: 5, g: 7, a: 9, b: 11 };

export function pitchName(number) {
  return `${PITCH_NAMES[number % 12]}${Math.floor(number / 12) - 1}`;
}

// The pitch a text names, or null when it names none within 0..127.
export function pitchNumber(text) {
  const said = String(text ?? '').trim();
  let number = null;
  if (/^\d+$/.test(said)) {
    number = Number(said);
  } else {
    const found = /^([A-Ga-g])([#b]?)(-?\d+)$/.exec(said);
    if (found) number = (Number(found[3]) + 1) * 12 + SEMITONES[found[1].toLowerCase()] + { '': 0, '#': 1, b: -1 }[found[2]];
  }
  return number !== null && number >= 0 && number <= 127 ? number : null;
}

// A range of one of the five strings, set: pitches within 0..127, the lowest first. A range that is
// not one is not taken: the project is given back as it is.
export function setRange(project, instrument, low, high) {
  const pitch = (value) => Number.isInteger(value) && value >= 0 && value <= 127;
  if (!INSTRUMENTS.slice(0, 5).includes(instrument) || !pitch(low) || !pitch(high) || low > high) return project;
  return { ...project, ranges: { ...project.ranges, [instrument]: [low, high] } };
}

// Whether a source that is computed has sustain pedal events while pedal is off (the page says so
// when the file opens).
export function pedalIgnored(doc, project) {
  return !project.pedal && doc.tracks.some((track) => track.pedal.length > 0 && project.sources[track.id] && inComputation(project.sources[track.id]));
}

const hasOther = (targets) => targets.some((target) => target.instrument === 'other');

// A target track's own settings, each with the setting of the piece it follows while it is null: its
// divisi (how many notes it may sound at once), its doubling main (whether its notes may be doubled
// onto another track) and its doubling sub (whether a note of another track may be doubled onto it).
export const TARGET_SETTINGS = { divisi: 'divisi', doublingMain: 'doubling', doublingSub: 'doubling' };
// The values each may have of its own: divisi a whole number, 1 at least; the others on or off.
const OWN_VALUES = {
  divisi: (value) => Number.isInteger(value) && value >= 1,
  doublingMain: (value) => typeof value === 'boolean',
  doublingSub: (value) => typeof value === 'boolean',
};
// The most a target's own divisi is offered up to (a larger one, from elsewhere, is offered as well).
const DIVISI_OFFERED = 6;

// Whether a target has settings of its own: the other track has none.
export function hasOwnSettings(target) {
  return target.instrument !== 'other';
}

// A target's own value of a setting; null while it follows the piece's, also when the target has no
// such key (made by a tool, or sent by an older server).
export function targetSetting(target, key) {
  return target[key] ?? null;
}

const noneOfItsOwn = () => Object.fromEntries(Object.keys(TARGET_SETTINGS).map((key) => [key, null]));

// A target's own setting set, used from the next render on. change: { divisi } | { doublingMain } |
// { doublingSub }, a value or null (the piece's setting again). A value of another kind, a target that
// is not there or is other, a change of anything else or of two at once, and a value the target has
// already: the project is given back as it is.
export function setTargetSetting(project, targetId, change) {
  const keys = Object.keys(change);
  if (keys.length !== 1 || !(keys[0] in TARGET_SETTINGS)) return project;
  const [key] = keys;
  const value = change[key];
  if (value !== null && !OWN_VALUES[key](value)) return project;
  const target = project.targets.find((one) => one.id === targetId);
  if (!target || !hasOwnSettings(target) || targetSetting(target, key) === value) return project;
  return { ...project, targets: project.targets.map((one) => (one === target ? { ...one, [key]: value } : one)) };
}

// What the select of a target's own divisi offers: null (the piece's divisi), then 1 to 6, and the
// target's own at the end when it is larger.
export function divisiChoices(project, targetId) {
  const choices = [null, ...Array.from({ length: DIVISI_OFFERED }, (_, place) => place + 1)];
  const target = project.targets.find((one) => one.id === targetId);
  const own = target ? targetSetting(target, 'divisi') : null;
  return own !== null && own > DIVISI_OFFERED ? [...choices, own] : choices;
}

// What the select of a target's own setting offers, in order: null (the piece's setting) first, then
// divisiChoices' numbers, or on and off (true, false).
export function settingChoices(project, targetId, key) {
  return key === 'divisi' ? divisiChoices(project, targetId) : [null, true, false];
}

// A new target at the bottom: "t" and the largest number there is plus one, following the piece's
// settings. A second `other` is not added: the project is given back as it is.
export function addTarget(project, instrument) {
  if (instrument === 'other' && hasOther(project.targets)) return project;
  const next = Math.max(0, ...project.targets.map((target) => Number(target.id.slice(1)))) + 1;
  return { ...project, targets: [...project.targets, { id: `t${next}`, instrument, auto: false, ...noneOfItsOwn() }] };
}

// { project, rerender }: the target is taken out, and so is what pointed at it. A note fixed only to it
// is let go (its line of manual goes); a note placed only on it has no place until the next render
// (rerender is true when any note was placed on it).
export function removeTarget(project, targetId) {
  const manual = {};
  for (const [id, ids] of Object.entries(project.manual)) {
    if (!ids.includes(targetId)) { manual[id] = ids; continue; }
    const rest = ids.filter((other) => other !== targetId);
    if (rest.length > 0) manual[id] = rest;
  }
  const placement = {};
  let rerender = false;
  for (const [id, ids] of Object.entries(project.placement)) {
    if (!ids.includes(targetId)) { placement[id] = ids; continue; }
    rerender = true;
    const rest = ids.filter((other) => other !== targetId);
    if (rest.length > 0) placement[id] = rest;
  }
  const targets = project.targets.filter((target) => target.id !== targetId);
  return { project: { ...project, targets, manual, placement }, rerender };
}

// A target's instrument set by hand (so it is no longer one the engine made). It keeps its own
// settings, unless it becomes other, which has none. `other` is for one target only: asked for a
// second, the project is given back as it is.
export function setTargetInstrument(project, targetId, instrument) {
  if (instrument === 'other' && hasOther(project.targets.filter((target) => target.id !== targetId))) return project;
  const targets = project.targets.map((target) => {
    if (target.id !== targetId) return target;
    const made = { id: target.id, instrument, auto: false, ...noneOfItsOwn() };
    if (hasOwnSettings(made)) for (const key of Object.keys(TARGET_SETTINGS)) made[key] = targetSetting(target, key);
    return made;
  });
  return { ...project, targets };
}

// change: {use} | {removed} | {instrument} | {sift}. An instrument set here is not from the name.
export function setSource(project, sourceId, change) {
  const was = project.sources[sourceId];
  const made = { ...was };
  for (const key of ['use', 'removed', 'instrument', 'sift']) if (key in change) made[key] = change[key];
  if ('instrument' in change) made.named = false;
  return { ...project, sources: { ...project.sources, [sourceId]: made } };
}

// The instruments a target's select offers: `other` is left out when another target has it.
export function instrumentChoices(project, targetId) {
  const taken = hasOther(project.targets.filter((target) => target.id !== targetId));
  return INSTRUMENTS.filter((instrument) => !(instrument === 'other' && taken));
}

// The notes that play: those of sources that are not removed and in use, without the notes that are
// no music (aside: { track id: [index] }).
export function playing(doc, project, aside) {
  const notes = [];
  for (const track of doc.tracks) {
    const source = project.sources[track.id];
    if (!source || !inComputation(source)) continue;
    const skipped = new Set(aside[track.id] ?? []);
    track.notes.forEach(([tick, dur, pitch, vel], index) => {
      if (!skipped.has(index)) notes.push({ id: `${track.id}:${index}`, track: track.id, tick, dur, pitch, vel });
    });
  }
  return notes;
}

// The result notes: a copy for every target a note is placed on; a note placed on none ([]) is
// deleted, and has the target "deleted". A note with no placement at all is not here (see unplaced).
export function copies(doc, project, aside) {
  const made = [];
  for (const { id, tick, dur, pitch, vel } of playing(doc, project, aside)) {
    const ids = project.placement[id];
    if (!ids) continue;
    for (const target of ids.length > 0 ? ids : ['deleted']) made.push({ id, target, tick, dur, pitch, vel });
  }
  return made;
}

// How many notes that are computed have no placement.
export function unplaced(doc, project, aside) {
  return playing(doc, project, aside).filter((note) => !project.placement[note.id]).length;
}

// Whether no note enters the computation: every source is out of use or removed, or every note of
// those in use is no music. Then a render or auto-arrange has nothing to do, and the page says so.
export function nothingToCompute(doc, project, aside) {
  return playing(doc, project, aside).length === 0;
}

// What the sentence of a file just opened says (i18n.openedSentence): how many source rows it shows,
// how many result tracks of an earlier save were left out (they open removed: they are in the
// panel of source tracks), whether no note can be computed, whether the sustain pedal goes unheard,
// and how many target tracks it has (none as a file first opens; the work taken up again may have them).
export function openedFacts(doc, project, aside) {
  const removed = (track) => project.sources[track.id]?.removed ?? true;
  return {
    tracks: doc.tracks.filter((track) => !removed(track)).length,
    earlier: doc.tracks.filter((track) => track.madeHere && removed(track)).length,
    nothing: nothingToCompute(doc, project, aside),
    pedal: pedalIgnored(doc, project),
    targets: project.targets.length,
  };
}

// The track a note's id names: all of it before the last colon ("3:17" is of "3", "0:2:5" of "0:2").
const trackOfNote = (id) => id.slice(0, id.lastIndexOf(':'));

// The state as it is kept for the file between visits (the server finds it by the file's content,
// which the result tracks of this program's saves do not change). The result tracks of an earlier
// save are left out: whether one was taken back into the work, and the records of the hand and the
// places of its notes. Each result file has its own, and the piece itself has none, so that what is
// kept while a result file is open still fits the piece it was saved from. The rest as it is.
export function sessionOf(doc, project) {
  const earlier = new Set(doc.tracks.filter((track) => track.madeHere).map((track) => track.id));
  if (earlier.size === 0) return project;
  const own = (entries) => Object.fromEntries(entries.filter(([id]) => !earlier.has(trackOfNote(id))));
  return {
    ...project,
    sources: Object.fromEntries(Object.entries(project.sources).filter(([id]) => !earlier.has(id))),
    manual: own(Object.entries(project.manual)),
    placement: own(Object.entries(project.placement)),
  };
}

// What the page keeps of the work on a file an open answered (S.session): the file's key, the count of
// what is kept for it that a save builds on (0 when the answer has none that is one), and whether what
// was kept did not fit the file (the next save says so, and the server sets it aside); null when what
// is kept was written by a newer version of the program: then nothing is kept for the file.
export function keptSession(opened) {
  if (opened.sessionNewer === true) return null;
  const count = Number.isInteger(opened.kept) && opened.kept >= 0 ? opened.kept : 0;
  return { key: opened.key, count, lost: opened.sessionLost === true };
}

// What a row's mix may hold, and the values each may have.
const MIX_VALUES = {
  mute: (value) => typeof value === 'boolean',
  solo: (value) => typeof value === 'boolean',
  volume: (value) => typeof value === 'number' && value >= 0 && value <= 1,
  view: (value) => typeof value === 'boolean',
};
const isObject = (value) => value !== null && typeof value === 'object' && !Array.isArray(value);
const twoSwitches = (value) => isObject(value) && typeof value.source === 'boolean' && typeof value.target === 'boolean';

// The page's own part of the work on a file as the file first opens, when nothing is kept for it: no
// row's mix set, the sources listened to, the roll showing both sides, no render, no engine of its own
// (the server's: openingEngine). A new object every time.
export function firstPage() {
  return { mix: {}, listen: { source: true, target: false }, rollView: { source: true, target: true }, rendered: null, engine: null, clefs: {} };
}

// Whether the work kept for a file differs from the file as it first opens, so that the page says it
// is taken up again (after a start over, or after kept work that did not fit was replaced, what is
// kept is the file as it first opens: it opens as new). The kept state against the state the file
// first opens with, both as sessionOf has them (the order of keys makes no difference); the page's
// own part as resumedPage took it up (`own`) against firstPage, where a row's mix that is the default
// all through, and a part that is not there (null), are as a file first opens; and the engine kept
// against the one a file opens with when nothing is kept for it (`opensWith`: the server's). A clef
// set for any target (`own.clefs`) is work too.
export function differsFromFirst(doc, kept, first, own, opensWith = null) {
  if (canonical(sessionOf(doc, kept)) !== canonical(sessionOf(doc, first))) return true;
  const start = firstPage();
  const asFirst = (part, name) => part === null || canonical(part) === canonical(start[name]);
  const plainMix = Object.keys(own.mix).every((key) => canonical(mixOf(own.mix, key)) === canonical(MIX_DEFAULT));
  const ownEngine = (own.engine ?? null) !== null && own.engine !== opensWith;
  const clefsSet = Object.keys(own.clefs ?? {}).length > 0;
  return !plainMix || clefsSet || !asFirst(own.listen, 'listen') || !asFirst(own.rollView, 'rollView') || own.rendered !== null || ownEngine;
}

// The page's own part of the work kept for a file ({ mix, listen, rollView, rendered, engine, clefs } as the
// page stored it), as the page takes it up with the state `project`: each part only where it has the
// right shape, else what a file opens with (mix: {}; listen, rollView, rendered and engine: null, for the
// page's first values). Of the mix, the settings of the rows that are not one are left out, and the
// rows of targets the state does not have (mix.keptMix). The engine is a name, whichever: whether the
// server offers it and can use it is judged as the file opens (openingEngine). The clefs are those
// of targets the state has and whose instrument has the toggle (keptClefs); work kept by version 2
// has none. A page part that is no object has nothing (work kept by version 1 of what is kept has no engine).
export function resumedPage(given, project) {
  const page = isObject(given) ? given : {};
  const mix = {};
  if (isObject(page.mix)) {
    for (const [key, own] of Object.entries(page.mix)) {
      if (!isObject(own)) continue;
      const kept = Object.fromEntries(Object.entries(own).filter(([name, value]) => MIX_VALUES[name]?.(value)));
      if (Object.keys(kept).length > 0) mix[key] = kept;
    }
  }
  const rendered = isObject(page.rendered) && typeof page.rendered.key === 'string'
    ? { key: page.rendered.key, overflow: page.rendered.overflow ?? null, engine: page.rendered.engine ?? null }
    : null;
  const clefs = {};
  if (isObject(page.clefs)) {
    for (const [id, mode] of Object.entries(page.clefs)) if (mode === 'auto') clefs[id] = mode;
  }
  return {
    mix: keptMix(mix, project),
    listen: twoSwitches(page.listen) ? { source: page.listen.source, target: page.listen.target } : null,
    rollView: twoSwitches(page.rollView) ? { source: page.rollView.source, target: page.rollView.target } : null,
    rendered,
    engine: typeof page.engine === 'string' && page.engine !== '' ? page.engine : null,
    clefs: keptClefs(clefs, project),
  };
}

// A row's label by its key ("s:<source id>", "t:<target id>", "deleted"): S and the source's track number,
// T and the target's place among the targets, or T alone for the deleted row (it has no number).
export function rowLabel(key, doc, project) {
  if (key === 'deleted') return 'T';
  const id = key.slice(2);
  if (key.startsWith('s:')) return `S${doc.tracks.find((one) => one.id === id).number}`;
  return `T${project.targets.findIndex((target) => target.id === id) + 1}`;
}

// The rows of the page, top to bottom: the sources that are not removed, the targets, and the deleted
// row when a note is deleted.
export function trackKeys(doc, project, aside) {
  const keys = doc.tracks.filter((track) => project.sources[track.id] && !project.sources[track.id].removed)
    .map((track) => `s:${track.id}`);
  for (const target of project.targets) keys.push(`t:${target.id}`);
  if (copies(doc, project, aside).some((note) => note.target === 'deleted')) keys.push('deleted');
  return keys;
}

// Why Save is off, or null when it is on: 'busy' (a request runs), 'open' (no file), 'nothing' (no
// note to compute), 'targets' (no target track), 'render' (a note that plays has no placement). A
// setting changed after the last render does not switch it off: what is shown is what is saved.
export function saveBlock(doc, project, aside, busy) {
  if (busy) return 'busy';
  if (!doc) return 'open';
  if (nothingToCompute(doc, project, aside)) return 'nothing';
  if (project.targets.length === 0) return 'targets';
  return unplaced(doc, project, aside) > 0 ? 'render' : null;
}

// The notes the piano roll shows: { sources, results }. sources (when rollView.source is on): every
// note, in the file's order, of the source tracks that are not removed, in use and viewed, as
// { track, tick, dur, pitch, music } (music: not in aside). results (when rollView.target is on): the
// notes that are computed and have a placement, one entry a note (a doubled note is one), as
// { id, tick, dur, pitch, vel, targets, doubled, divisi, fixed, outside, differs }: targets are the ids of the viewed
// targets it is on, in the targets' order (a deleted note: ['deleted'] when the deleted row is viewed,
// else it is not here); doubled whether it is on two targets or more, viewed or not; divisi whether
// another note sounds with it on a viewed string target it is on (divisiNotes); fixed whether it
// has a record of the hand with a target; outside whether the range of a viewed string target it is
// on does not hold its pitch, fixed or not (right after a render only a fixed note can be; after a
// range or a target's instrument changed, until the next render, others can too); differs whether `differs`
// (the set differing gives; null or not given: none) holds its id. Of those, only the
// notes with a kind (kindsOf) that `kinds` has on: { normal, divisi, doubled, fixed, out, deleted, differs },
// each on unless it is false (not given: all on). The kinds come after the rows' view and touch no
// source note. Deleted notes come first, then those whose first viewed target is lower down, then by
// start, then by pitch (what comes later is drawn above).
const STRINGS = INSTRUMENTS.slice(0, 5);

// The kinds a result note of the roll is sorted by, each with a switch on the page that shows or
// hides the notes of that kind: the engine's first, then the hand's and the range's, and last the notes
// the two engines place differently.
export const KINDS = ['normal', 'divisi', 'doubled', 'fixed', 'out', 'deleted', 'differs'];

// The kinds of a result note of rollNotes: a deleted note is deleted alone; any other is divisi,
// doubled, fixed (by hand), out (of its range) and differs (the two engines place it differently) as it
// is, as many of them as it is, and normal when it is none of them.
export function kindsOf(note) {
  if (note.targets[0] === 'deleted') return ['deleted'];
  const kinds = [];
  if (note.divisi) kinds.push('divisi');
  if (note.doubled) kinds.push('doubled');
  if (note.fixed) kinds.push('fixed');
  if (note.outside) kinds.push('out');
  if (note.differs) kinds.push('differs');
  return kinds.length > 0 ? kinds : ['normal'];
}

// The kinds the roll shows as a file opens (and after start over): all of them. A new object every time.
export function firstKinds() {
  return Object.fromEntries(KINDS.map((kind) => [kind, true]));
}

// Whether a note of that pitch, on those of the targets that `placed` names, is outside the range of
// one of them that is a string.
function outOfRange(project, targets, placed, pitch) {
  return targets.some((target) => {
    const range = project.ranges[target.instrument];
    return placed.includes(target.id) && STRINGS.includes(target.instrument) && range && (pitch < range[0] || pitch > range[1]);
  });
}

// How many of these notes (by id; one named twice is one) are outside the range of a string target
// they are on: the rule rollNotes marks `outside` by, with every row viewed. A note that is not
// computed or has no placement is none.
export function outsideCount(doc, project, noteIds) {
  const wanted = new Set(noteIds);
  let count = 0;
  for (const track of doc.tracks) {
    const source = project.sources[track.id];
    if (!source || !inComputation(source)) continue;
    track.notes.forEach(([, , pitch], index) => {
      const id = `${track.id}:${index}`;
      if (wanted.has(id) && outOfRange(project, project.targets, project.placement[id] ?? [], pitch)) count += 1;
    });
  }
  return count;
}

// ---- What sounds together on a target track, as the rules engine counts it -----------------------
// (separate/prepare.py: the end the pedal holds a note to, and the two-note legato rule;
// separate/decode.py, its rule 3: on its track a note sounds from its start to that end, or to the
// start of a later note of the same track that the legato rule takes.)

// The bounds of what sounds together, as the rules engine has them (prepare.py; tools/dev/pin_divisi.py
// pins its values, which the tests hold these to): a later note may begin no earlier than LEGATO_SHARE
// of the earlier note's length before its end (in ticks); it overlaps the earlier for less than
// LEGATO_FREE seconds, or for less than LEGATO_MOST and goes on longer than it overlapped. A time within
// EDGE seconds of a bound is on it: neither shorter nor longer. A sustain pedal's value from PEDAL_DOWN up
// holds the notes.
export const SOUNDING = Object.freeze({ LEGATO_SHARE: 0.5, LEGATO_FREE: 0.10, LEGATO_MOST: 0.25, EDGE: 1e-9, PEDAL_DOWN: 64 });
const { LEGATO_SHARE, LEGATO_FREE, LEGATO_MOST, EDGE, PEDAL_DOWN } = SOUNDING;

// The place in a sorted list, between lo and hi, before the first value at or above (bisectLeft) or
// above (bisectRight) `value`: Python's bisect, step for step.
function bisectLeft(list, value, lo = 0, hi = list.length) {
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (list[mid] < value) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

function bisectRight(list, value, lo = 0, hi = list.length) {
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (value < list[mid]) hi = mid;
    else lo = mid + 1;
  }
  return lo;
}

// The stretches in which a track's pedal is down, [down, up) each, as two lists in order (prepare._down):
// the value an event sets holds until the next event; one never lifted holds to `length`.
function pedalDown(events, length) {
  const downs = [], ups = [];
  for (const [tick, value] of events) {
    if (value >= PEDAL_DOWN && downs.length === ups.length) downs.push(tick);
    else if (value < PEDAL_DOWN && downs.length > ups.length) ups.push(tick);
  }
  if (downs.length > ups.length) ups.push(length);
  return { downs, ups };
}

// The tick each of the notes (as playing gives them, all of them) is held to (prepare.Sounding.held):
// its written end; with the piece's pedal on, a note whose end falls while the pedal of its own track
// is down sounds until the pedal is lifted, or until the same key of that track is struck again
// before that (prepare._pedalled).
function heldEnds(doc, project, notes) {
  if (!project.pedal) return notes.map((note) => note.tick + note.dur);
  const pedals = new Map(doc.tracks.map((track) => [track.id, pedalDown(track.pedal ?? [], doc.length)]));
  const struck = new Map(); // a track and a pitch → the starts of its notes, in order
  const key = (note) => `${note.track} ${note.pitch}`;
  for (const note of notes) {
    if (!struck.has(key(note))) struck.set(key(note), []);
    struck.get(key(note)).push(note.tick);
  }
  for (const starts of struck.values()) starts.sort((a, b) => a - b);
  return notes.map((note) => {
    const end = note.tick + note.dur;
    const { downs, ups } = pedals.get(note.track);
    const at = bisectRight(downs, end) - 1; // the last stretch that begins by the end
    if (at < 0 || end >= ups[at]) return end;
    const starts = struck.get(key(note));
    const again = bisectLeft(starts, end); // the same key struck again from the end on
    return again < starts.length ? Math.min(ups[at], starts[again]) : ups[at];
  });
}

// The part of the legato rule measured in seconds (prepare.legato_pair): whether the overlap of a note
// held to `end` with a later note that begins at `laterStart` and goes on to `laterEnd` is legato.
function legatoPair(end, laterStart, laterEnd) {
  const overlap = end - laterStart, outlast = laterEnd - end;
  return overlap < LEGATO_FREE - EDGE || (overlap < LEGATO_MOST - EDGE && outlast > overlap + EDGE);
}

// The ids of the notes that sound with another note on a string target of `targetIds` they are on
// (never other; a deleted note is on none): divisi, as a Set. On its target a note sounds from its
// start to its held end (heldEnds), or to the start of the first later note of the same target, by
// start, that the legato rule takes (prepare.Prepared.legato): one that begins after its start,
// before its held end and no earlier than half its length before it (ticks), with legatoPair of their
// held ends and the later start (seconds, of the file's tempo map). Legato is never taken between notes
// of two targets, so a hand's legato overlap within a part is no divisi. Two notes sound together when
// each begins before the other has ended. tools/dev/pin_divisi.py pins the rules engine's reading of
// the same, which the tests hold this to.
export function divisiNotes(doc, project, aside, targetIds) {
  const notes = playing(doc, project, aside), marked = divisiMarks(doc, project, targetIds, notes);
  return new Set(notes.filter((note, place) => marked[place]).map((note) => note.id));
}

// The same of the notes as playing gives them (`notes`): 1 at the place of each that is divisi, else 0.
function divisiMarks(doc, project, targetIds, notes) {
  const strings = new Set(project.targets.filter((target) => STRINGS.includes(target.instrument) && targetIds.includes(target.id)).map((target) => target.id));
  const found = new Uint8Array(notes.length);
  const on = new Map(); // a target → the places in `notes` of the notes on it
  notes.forEach((note, place) => {
    for (const id of project.placement[note.id] ?? []) {
      if (!strings.has(id)) continue;
      if (!on.has(id)) on.set(id, []);
      on.get(id).push(place);
    }
  });
  if (on.size === 0) return found;
  const held = heldEnds(doc, project, notes);
  let tempo = null; // (made when a pair is first measured in seconds)
  const seconds = (tick) => (tempo ??= tempoMap(doc.tempo, doc.ppq)).seconds(tick);
  for (const places of on.values()) {
    places.sort((a, b) => notes[a].tick - notes[b].tick); // (stable)
    const starts = places.map((place) => notes[place].tick);
    const until = places.map((place) => {
      const start = notes[place].tick, end = held[place];
      // the later notes that begin while it is held, from half its length before its end on
      const last = bisectLeft(starts, end);
      for (let j = bisectLeft(starts, end - LEGATO_SHARE * (end - start), bisectRight(starts, start)); j < last; j++) {
        if (legatoPair(seconds(end), seconds(starts[j]), seconds(held[places[j]]))) return starts[j];
      }
      return end;
    });
    // each note with the notes that begin, from its start on, before it ends: together unless that one
    // ended before this one began
    for (let p = 0; p < places.length; p++) {
      const ending = bisectLeft(starts, until[p], p + 1);
      for (let q = p + 1; q < ending; q++) {
        if (starts[p] < until[q]) found[places[p]] = found[places[q]] = 1;
      }
    }
  }
  return found;
}

export function rollNotes(doc, project, aside, mix, rollView, kinds, differs) {
  const shownKind = (kind) => kinds?.[kind] !== false;
  const shown = shownTracks(doc, project, aside, mix, rollView);
  const sources = [];
  const shownSources = new Set(shown.sources);
  for (const track of doc.tracks) {
    if (!shownSources.has(track.id)) continue;
    const skipped = new Set(aside[track.id] ?? []);
    track.notes.forEach(([tick, dur, pitch], index) => sources.push({ track: track.id, tick, dur, pitch, music: !skipped.has(index) }));
  }
  const results = [];
  if (rollView.target) {
    const shownTargets = project.targets.filter((target) => shown.targets.includes(target.id));
    const depth = new Map();
    const notes = playing(doc, project, aside);
    const divisi = divisiMarks(doc, project, shownTargets.map((target) => target.id), notes);
    for (let place = 0; place < notes.length; place++) {
      const { id, tick, dur, pitch, vel } = notes[place];
      const placed = project.placement[id];
      if (!placed) continue;
      let targets;
      let first = -1;
      if (placed.length === 0) {
        if (!shown.deleted) continue;
        targets = ['deleted'];
      } else {
        const on = shownTargets.filter((target) => placed.includes(target.id));
        if (on.length === 0) continue;
        targets = on.map((target) => target.id);
        first = project.targets.findIndex((target) => target.id === on[0].id);
      }
      const fixed = (project.manual[id]?.length ?? 0) > 0;
      const note = { id, tick, dur, pitch, vel, targets, doubled: placed.length > 1, divisi: divisi[place] === 1, fixed, outside: outOfRange(project, shownTargets, placed, pitch), differs: differs?.has(id) === true };
      if (!kindsOf(note).some(shownKind)) continue;
      depth.set(id, first);
      results.push(note);
    }
    results.sort((a, b) => {
      const deleted = Number(b.targets[0] === 'deleted') - Number(a.targets[0] === 'deleted');
      return deleted || depth.get(b.id) - depth.get(a.id) || a.tick - b.tick || a.pitch - b.pitch;
    });
  }
  return { sources, results };
}

// The tracks the piano roll shows (its rows' view, and its own two view toggles), the one rule of the
// roll (rollNotes) and of the score under it (staffList), so that the two cannot disagree:
// { sources: the ids of the source tracks shown (rollView.source on, the source not removed, in use and
// viewed), in the file's order; targets: the ids of the targets shown (rollView.target on, viewed), in
// their order, a target without notes as well; deleted: whether the deleted row is shown (rollView.target
// on, viewed, and a note that is computed deleted) }. The kinds the roll's switches show do not count.
export function shownTracks(doc, project, aside, mix, rollView) {
  const viewed = (key) => mixOf(mix, key).view;
  const sources = rollView.source ? doc.tracks.filter((track) => {
    const source = project.sources[track.id];
    return Boolean(source) && inComputation(source) && viewed(`s:${track.id}`);
  }).map((track) => track.id) : [];
  const targets = rollView.target ? project.targets.filter((target) => viewed(`t:${target.id}`)).map((target) => target.id) : [];
  const deleted = Boolean(rollView.target) && viewed('deleted') && playing(doc, project, aside).some((note) => project.placement[note.id]?.length === 0);
  return { sources, targets, deleted };
}

// The clef of a target's staff in the score (notation.js's CLEFS, by its instrument): 'G' for the violins,
// 'C3' for the viola, 'F' for the cello, 'F8' for the contrabass (the bass clef, its notes written an
// octave above where they sound), null for other (treble or bass by its notes, bar by bar). clefs: what
// the page has set for the targets' clefs ({ target id: 'auto' }; a target without a key is in its own):
// a target that has the toggle and is set to 'auto' has none, treble and bass by its notes.
export function clefOf(target, clefs) {
  if (clefs?.[target.id] === 'auto' && clefToggle(target.instrument)) return null;
  return CLEFS[target.instrument] ?? null;
}

// Whether the row of a target of this instrument has the clef button: only the viola, whose own clef
// (alto) is not treble or bass, which the others' staves are in, or are in by their notes.
export function clefToggle(instrument) {
  return instrument === 'va';
}

// The mode a target's clef is in: 'auto' (treble and bass by its notes) or 'own' (its instrument's);
// the button shows pressed in 'auto'.
export function clefMode(clefs, targetId) {
  return clefs[targetId] === 'auto' ? 'auto' : 'own';
}

// The clefs after the button of a target is pressed: its mode turned over (withClef).
export function clefAfterPress(clefs, targetId) {
  return withClef(clefs, targetId, clefMode(clefs, targetId) === 'auto' ? 'own' : 'auto');
}

// The clefs with one target's clef set: mode 'auto' (treble and bass by its notes) or 'own' (its
// instrument's: the key is erased). A new object.
export function withClef(clefs, targetId, mode) {
  const { [targetId]: gone, ...rest } = clefs;
  return mode === 'auto' ? { ...rest, [targetId]: 'auto' } : rest;
}

// The clefs without the keys that mean nothing: a key lives while its target is there and its
// instrument has the toggle (a target removed, or made a cello, drops it; made a viola again it
// begins in its own clef), as keptMix does for the mixer. A new object.
export function keptClefs(clefs, project) {
  const toggled = new Set(project.targets.filter((target) => clefToggle(target.instrument)).map((target) => target.id));
  return Object.fromEntries(Object.entries(clefs).filter(([id, mode]) => mode === 'auto' && toggled.has(id)));
}

// The staves of the score under the roll, top to bottom: one for each track the roll shows (shownTracks),
// whatever kinds of result notes the roll's switches show. [{ key, name, staves, clef, notes }]:
//   - while a source is shown, first { key: 'source', staves: 2, clef: null }: a grand staff of every note
//     that is music of the sources shown (in the file's order);
//   - for each target shown, in their order, { key: 't:<id>', staves: 1, clef: clefOf(target, clefs) }:
//     the notes placed on it (a note on several targets is on each of their staves), none at all too;
//   - while the deleted row is shown, last { key: 'deleted', staves: 1, clef: null }: the deleted notes.
// name: a target's row label and its name as a save writes it ("T2 Viola"); null for the grand staff and
// the deleted notes' staff (the page names them in its language). notes: [{ id, tick, dur, pitch }].
export function staffList(doc, project, aside, mix, rollView, clefs) {
  const shown = shownTracks(doc, project, aside, mix, rollView);
  const staves = [];
  if (shown.sources.length > 0) {
    const sources = new Set(shown.sources), notes = [];
    for (const track of doc.tracks) {
      if (!sources.has(track.id)) continue;
      const skipped = new Set(aside[track.id] ?? []);
      track.notes.forEach(([tick, dur, pitch], index) => {
        if (!skipped.has(index)) notes.push({ id: `${track.id}:${index}`, tick, dur, pitch });
      });
    }
    staves.push({ key: 'source', name: null, staves: 2, clef: null, notes });
  }
  const on = new Map(shown.targets.map((id) => [id, []]));
  const deleted = [];
  if (on.size > 0 || shown.deleted) {
    for (const { id, tick, dur, pitch } of playing(doc, project, aside)) {
      const placed = project.placement[id];
      if (!placed) continue;
      if (placed.length === 0) deleted.push({ id, tick, dur, pitch });
      for (const target of placed) on.get(target)?.push({ id, tick, dur, pitch });
    }
  }
  const names = targetNames(project.targets);
  for (const target of project.targets) {
    if (!on.has(target.id)) continue;
    const key = `t:${target.id}`;
    staves.push({ key, name: `${rowLabel(key, doc, project)} ${names[target.id]}`, staves: 1, clef: clefOf(target, clefs), notes: on.get(target.id) });
  }
  if (shown.deleted) staves.push({ key: 'deleted', name: null, staves: 1, clef: null, notes: deleted });
  return staves;
}

// The names of a file's notes and their times, for the score: { seconds: Map(id -> where the note
// sounds, by the file's tempo map), names: Map(id -> { step, alter, octave }: notation.spelled of all the
// notes at once) }, of every note of every track, whatever is used, viewed, removed or no music (what is no
// music may change while the file is open; the file does not). So a note has one name on every staff, and
// a staff's score depends on its notes and the file alone. bars: notation.barsOf's, of the file.
export function namedNotes(doc, bars) {
  const tempo = tempoMap(doc.tempo, doc.ppq);
  const seconds = new Map(), notes = [];
  for (const track of doc.tracks) {
    track.notes.forEach(([tick, dur, pitch], index) => {
      const id = `${track.id}:${index}`;
      seconds.set(id, tempo.seconds(tick));
      notes.push({ id, tick, dur, pitch, seconds: seconds.get(id) });
    });
  }
  return { seconds, names: spelled(notes, bars) };
}

// A staff's sign (a staff of staffList): the same exactly while its notes (their ids, places, lengths and
// pitches, in order) and its clef are, whatever else changes. The score keeps what it worked out for a
// staff until its sign or the file's bars change.
export function staffSign(staff) {
  return `${staff.clef}|${staff.notes.map((note) => `${note.id}@${note.tick}+${note.dur}:${note.pitch}`).join(',')}`;
}

// The target ids put in the order of project.targets, each once, and none that is not a target.
function inTargetOrder(project, wanted) {
  return project.targets.map((target) => target.id).filter((id) => wanted.includes(id));
}

// What a chosen note ({ id, targets }) has on it that the hand does not touch: its placement without
// the targets that are shown (a deleted note has none).
function otherSide(project, chosen) {
  return (project.placement[chosen.id] ?? []).filter((id) => !chosen.targets.includes(id));
}

// Whether two lists of target ids are the same, in the same order (a list that is not there is none).
const sameIds = (had, now) => Array.isArray(had) && had.length === now.length && had.every((id, place) => id === now[place]);

// The chosen notes with the placement of each set to what `sideOf` says, and pinned there (manual
// and placement alike). A note with no placement at all is passed over, as is one already pinned
// exactly there; when that is every note, the project given is given back (the same object: nothing
// changed).
function pinned(project, chosen, sideOf) {
  const manual = { ...project.manual };
  const placement = { ...project.placement };
  let changed = false;
  for (const entry of chosen) {
    if (!(entry.id in project.placement)) continue;
    const now = inTargetOrder(project, sideOf(entry));
    if (sameIds(project.manual[entry.id], now) && sameIds(project.placement[entry.id], now)) continue;
    changed = true;
    manual[entry.id] = now;
    placement[entry.id] = [...now];
  }
  return changed ? { ...project, manual, placement } : project;
}

// Fix: the shown side of every chosen note goes to the target and the note is pinned where it now is
// (its other side, when it is on two, stays pinned where it was). A target that is none of the
// project's, or chosen notes all pinned there already: the project is given back as it is.
export function fix(project, chosen, targetId) {
  if (!project.targets.some((target) => target.id === targetId)) return project;
  return pinned(project, chosen, (entry) => [...otherSide(project, entry), targetId]);
}

// Delete: the shown side of every chosen note is taken away; with no side left the note is deleted,
// else it is pinned on what is left. Notes all deleted already: the project is given back as it is.
export function remove(project, chosen) {
  return pinned(project, chosen, (entry) => otherSide(project, entry));
}

// { project, rerender }: the hand's records of the notes are forgotten. A pinned note stays where it
// is until the next render; a deleted one loses its (empty) placement too, so it has none. rerender
// is false, and the project the one given, when no note had a record. A note given twice is one.
export function release(project, noteIds) {
  const handled = [...new Set(noteIds)].filter((id) => id in project.manual);
  if (handled.length === 0) return { project, rerender: false };
  const manual = { ...project.manual };
  const placement = { ...project.placement };
  for (const id of handled) {
    if (manual[id].length === 0) delete placement[id];
    delete manual[id];
  }
  return { project: { ...project, manual, placement }, rerender: true };
}

// What the menu of the chosen notes ({ id, targets } each) offers: fix to every target (numbered
// from 1, top to bottom), release when any chosen note has a record of the hand, delete; for deleted
// notes alone, restore only; for no note, nothing.
export function menuItems(project, chosen) {
  if (chosen.length === 0) return [];
  if (chosen.every((entry) => entry.targets[0] === 'deleted')) return [{ kind: 'restore' }];
  const items = project.targets.map((target, index) => ({ kind: 'fix', target: target.id, number: index + 1, instrument: target.instrument }));
  if (chosen.some((entry) => entry.id in project.manual)) items.push({ kind: 'release' });
  items.push({ kind: 'delete' });
  return items;
}

// The action of the hand that a line of the menu stands for ({ kind, target? }: a fix names its track).
export function actionOf(item) {
  return item.kind === 'fix' ? { kind: 'fix', target: item.target } : { kind: item.kind };
}

// The menu's item a key does ({ kind, target? }), or null: a digit (above the letters or on the
// keypad) fixes to the track of that number, Delete deletes, R releases or restores. Only what the
// menu offers.
export function keyAction(code, project, chosen) {
  const items = menuItems(project, chosen);
  const digit = /^(?:Digit|Numpad)(\d)$/.exec(code);
  let item;
  if (digit) item = items.find((one) => one.kind === 'fix' && one.number === Number(digit[1]));
  else if (code === 'Delete') item = items.find((one) => one.kind === 'delete');
  else if (code === 'KeyR') item = items.find((one) => one.kind === 'release' || one.kind === 'restore');
  return item ? actionOf(item) : null;
}

// The undo history: each step is a snapshot of the target tracks, the hand's records and the
// placement, with the key of the last render that went with it. The settings are no steps: the
// piece's are not in it, and the targets' own settings in it are only for a target that a step
// brings back (see laidOver). A step that has to give back the whole state (start over) is a snapshot
// of every field of the project.
//
// { past, future }, each a list of steps, the newest last. Only the newest step of each is held whole
// ({ fields, rendered, mix? }, as snapshot makes it): a step under it holds only how it differs from the
// step above it ({ rendered, kept, mix? }, see reduced; its `mix` as it is), and is made whole again from that one as the one
// above is taken off (madeWhole). What a step changed cannot be known as it is taken: it is taken
// before the change, and a render may follow the change at once. So a step stays whole until the
// next step goes on top of it, which is the state that followed it. A step of the whole state (start
// over) is held whole all the way down. (A long piece has its placement held once, not once a step:
// 200 one-note fixes of a piece of 8,525 notes held 79 MB when every step was whole.)
export const HAND_FIELDS = ['targets', 'manual', 'placement'];
export const HISTORY_MOST = 200;

// A step that holds `targets` holds the mixers of the targets whose mixer is not the first one, whether or
// not it removes one: a render, which is no step, may drop a target between two undos, and it comes back
// with its own mixer only if the steps under it hold it. A step that holds no targets holds none.
// (`mix`: the page's, { key: {...} }; each one held whole, so that undo can give it back with a target it
// brings back, see undone.)
export function snapshot(project, rendered, fields = HAND_FIELDS, mix = {}) {
  const shot = { fields: Object.fromEntries(fields.map((field) => [field, project[field]])), rendered };
  if (!fields.includes('targets')) return shot;
  const mixed = {};
  for (const target of project.targets) {
    const key = `t:${target.id}`, own = mixOf(mix, key);
    if (Object.keys(MIX_DEFAULT).some((name) => own[name] !== MIX_DEFAULT[name])) mixed[key] = own;
  }
  return Object.keys(mixed).length > 0 ? { ...shot, mix: mixed } : shot;
}

// The mixer a step gives back: that of the targets it brings back (those it holds that `project` has not).
function mixBack(shot, project) {
  if (!shot.mix || !shot.fields.targets) return {};
  const present = new Set(project.targets.map((target) => `t:${target.id}`));
  const back = {};
  for (const target of shot.fields.targets) {
    const key = `t:${target.id}`;
    if (!present.has(key) && key in shot.mix) back[key] = shot.mix[key];
  }
  return back;
}

// Whether two lists of target ids are the same, in the same order.
const sameList = (one, other) => one === other
  || (Array.isArray(one) && Array.isArray(other) && one.length === other.length && one.every((id, place) => id === other[place]));

// How the records of `had` (manual or placement: { note id: [target ids] }) differ from those of
// `base`: { set: the ids whose list differs or only `had` has, with `had`'s list; gone: the ids only
// `base` has; added: each id only `had` has, as [the id before it in `had` (null: none), the id] };
// or null when the ids both have come in another order, so that `had` cannot be made again from
// `base` in its own order of keys (idsMadeWhole). A step comes back to the letter, the JSON of what is
// kept between visits too. (One walk along both lists of ids, which mostly meet the same id at the
// same place: on a long piece every pass over its notes counts, and a lookup costs more than a
// comparison.)
function idsAgainst(had, base) {
  const baseIds = Object.keys(base);
  const set = {}, gone = [], added = [];
  let next = 0; // the place in baseIds of the next id both may have
  let last = null; // the id of `had` before this one
  // An id of base passed over is one `had` has not (else `had` has it in another order).
  const passOver = (id) => {
    if (Object.hasOwn(had, id)) return false;
    gone.push(id);
    return true;
  };
  for (const id of Object.keys(had)) {
    if (baseIds[next] !== id) {
      if (!Object.hasOwn(base, id)) {
        added.push([last, id]);
        set[id] = had[id];
        last = id;
        continue;
      }
      while (next < baseIds.length && baseIds[next] !== id) if (!passOver(baseIds[next++])) return null;
    }
    next += 1;
    if (!sameList(had[id], base[id])) set[id] = had[id];
    last = id;
  }
  while (next < baseIds.length) if (!passOver(baseIds[next++])) return null;
  return { set, gone, added };
}

// The records made again from `base` and what idsAgainst found: base's ids but those gone, each id
// only the step had right after the one before it. (Made one id after the other: on a long piece
// that is twice as fast as a copy of the whole.)
function idsMadeWhole(base, { set, gone, added }) {
  const away = new Set(gone);
  const follows = new Map(added); // an id (null: the start) → the id only the step had right after it
  const made = {};
  const putFollowing = (id) => {
    for (let at = follows.get(id); at !== undefined; at = follows.get(at)) made[at] = set[at];
  };
  putFollowing(null);
  for (const id of Object.keys(base)) {
    if (away.has(id)) continue;
    made[id] = base[id];
    if (follows.size > 0) putFollowing(id);
  }
  for (const id of Object.keys(set)) made[id] = set[id]; // (the lists that differ: every id is in its place already)
  return made;
}

const isRecords = (value) => value !== null && typeof value === 'object' && !Array.isArray(value);

// A whole step reduced against the whole step above it: of each field, { same: true } when it is the
// above one's, { ids } (idsAgainst) for the hand's records and the placement, else { whole: value }
// (the targets when they differ, a few lines; records whose ids come in another order, which only a
// render can do). A step that holds a field the hand does not touch, or one the step above has not,
// stays whole.
function reduced(step, above) {
  const fields = Object.keys(step.fields);
  if (!fields.every((field) => HAND_FIELDS.includes(field) && field in above.fields)) return step;
  const kept = {};
  for (const field of fields) {
    const value = step.fields[field], base = above.fields[field];
    const byIds = field !== 'targets' && isRecords(value) && isRecords(base);
    const ids = byIds && value !== base ? idsAgainst(value, base) : null;
    const none = ids !== null && ids.gone.length === 0 && Object.keys(ids.set).length === 0;
    if (value === base || none || (!byIds && JSON.stringify(value) === JSON.stringify(base))) kept[field] = { same: true };
    else kept[field] = ids ? { ids } : { whole: value };
  }
  return step.mix ? { rendered: step.rendered, kept, mix: step.mix } : { rendered: step.rendered, kept };
}

// A step made whole again from the whole step that was above it.
function madeWhole(step, above) {
  if ('fields' in step) return step;
  const fields = {};
  for (const [field, kept] of Object.entries(step.kept)) {
    const base = above.fields[field];
    fields[field] = 'whole' in kept ? kept.whole : 'ids' in kept ? idsMadeWhole(base, kept.ids) : base;
  }
  return step.mix ? { fields, rendered: step.rendered, mix: step.mix } : { fields, rendered: step.rendered };
}

// A side of the history with a whole step put on: the one that was the newest is reduced against it.
function putOn(steps, shot) {
  return steps.length === 0 ? [shot] : [...steps.slice(0, -1), reduced(steps[steps.length - 1], shot), shot];
}

// A side of the history whose newest step (`taken`, whole) was taken off: the one now the newest is
// made whole again from it.
function takenOff(steps, taken) {
  return steps.length === 0 ? steps : [...steps.slice(0, -1), madeWhole(steps[steps.length - 1], taken)];
}

// A new step: what was taken back is forgotten, the oldest step goes after HISTORY_MOST.
export function pushed(history, shot) {
  return { past: putOn(history.past, shot).slice(-HISTORY_MOST), future: [] };
}

// A step's fields laid over the project as it is now. A step that holds more than the hand's fields
// is a whole state, and comes back whole, the targets' own settings as it has them. A step of the
// hand gives back the target tracks as it has them, their order, ids, instruments and auto; but a
// target that is there now as well keeps its own settings as they are now, and one that only the
// step has (a deletion taken back) comes with the step's. A target that is other in the step has
// none. A key neither side has stays away.
function laidOver(project, fields) {
  const whole = Object.keys(fields).some((field) => !HAND_FIELDS.includes(field));
  if (whole || !('targets' in fields)) return { ...project, ...fields };
  const present = new Map(project.targets.map((target) => [target.id, target]));
  const targets = fields.targets.map((target) => {
    const now = present.get(target.id);
    if (!now) return target;
    const made = { ...target };
    for (const key of Object.keys(TARGET_SETTINGS)) {
      const value = hasOwnSettings(target) && hasOwnSettings(now) ? targetSetting(now, key) : null;
      if (value !== null || key in made) made[key] = value;
    }
    return made;
  });
  return { ...project, ...fields, targets };
}

// { history, project, rendered, mix }: the last step's fields laid over the project as it is now (laidOver),
// with the key of the render that went with that step, and the way things are now kept to do again;
// null when there is nothing to take back. Render is due again when a setting kept differs from what
// that render saw: the render key says so by itself. `mix` is the mixer of the targets the step brings
// back, { key: { mute, solo, volume, view } } (none for one whose mixer was the first one); `current` is
// the page's mix as it is now, which the step to do again holds.
export function undone(history, project, rendered, current = {}) {
  if (history.past.length === 0) return null;
  const shot = history.past[history.past.length - 1];
  const now = snapshot(project, rendered, Object.keys(shot.fields), current);
  return { history: { past: takenOff(history.past.slice(0, -1), shot), future: putOn(history.future, now) }, project: laidOver(project, shot.fields), rendered: shot.rendered, mix: mixBack(shot, project) };
}

// The same the other way: null when there is nothing to do again.
export function redone(history, project, rendered, current = {}) {
  if (history.future.length === 0) return null;
  const shot = history.future[history.future.length - 1];
  const now = snapshot(project, rendered, Object.keys(shot.fields), current);
  return { history: { past: putOn(history.past, now).slice(-HISTORY_MOST), future: takenOff(history.future.slice(0, -1), shot) }, project: laidOver(project, shot.fields), rendered: shot.rendered, mix: mixBack(shot, project) };
}

// Whether undone, and redone, would give something rather than null, told without doing it: doing it
// makes a step whole again, which on a long piece is worth its time only when the step is taken.
export function canUndo(history) {
  return history.past.length > 0;
}

export function canRedo(history) {
  return history.future.length > 0;
}

// What one press of Escape does, and only that: the first of a help balloon shown, a box being drawn to
// choose notes, a panel open (source or ranges), and notes chosen (`chosen`: how many; `anchor` too, the
// note last pressed, let go with them). 'balloon' | 'box' | 'panel' | 'chosen', or null when there is
// nothing for it. The key held down (`repeat`), a field typed in (`typed`: there it is the field's) and no
// file open (`open` false) let no note go; the other three they take as a plain press does.
export function escapeTakes({ balloon, box, panel, chosen, anchor = null, repeat = false, typed = false, open = true }) {
  if (balloon) return 'balloon';
  if (box) return 'box';
  if (panel) return 'panel';
  if (repeat || typed || !open) return null;
  if (chosen > 0 || anchor !== null) return 'chosen';
  return null;
}

// What a key does to the undo history, as it is pressed with the modifiers `{ ctrl, shift, alt, meta }`:
// 'undo' (Ctrl+Z), 'redo' (Ctrl+Shift+Z, Ctrl+Y), or null. By the key's code, so with a Korean input
// method too; Alt or Meta held makes it another key's.
export function historyKey(code, { ctrl = false, shift = false, alt = false, meta = false } = {}) {
  if (!ctrl || alt || meta) return null;
  if (code === 'KeyZ') return shift ? 'redo' : 'undo';
  if (code === 'KeyY' && !shift) return 'redo';
  return null;
}

// The line of the menu (state.menuItems of the chosen notes) that an action of the hand asks for ({ kind,
// target? }: a fix names its track), or null when the menu does not offer it now.
export function menuLine(project, chosen, action) {
  return menuItems(project, chosen).find((one) => one.kind === action.kind && (one.kind !== 'fix' || one.target === action.target)) ?? null;
}
