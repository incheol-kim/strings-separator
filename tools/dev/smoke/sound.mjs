// Sound: playing, the mix, the listen toggles, the SoundFont. (No one hears anything here: what is
// looked at is the player's state. The headless browser runs an AudioContext, muted.)

import { LOOK, typed, COUNT_REQUESTS, asked, said, message, listening } from './helpers.mjs';

export default function (step, ctx) {
const { piece } = ctx;

// Waits until the SoundFont is loaded and its samples for the tracks are ready (it loads in the background).
const loaded = 'for (let tries = 0; separator.player.state.loading && tries < 300; tries++) await pause(0.1)';
const playerIs = `(() => { const player = separator.player; return { playing: player.playing, tick: player.tick(), clock: document.getElementById('clock').textContent }; })()`;
// The gains the player has, of the tracks that sound (more than 0).
const heard = (page) => page.evaluate(`Object.entries(separator.player.state.gains).filter(([, gain]) => gain > 0).map(([key]) => key).sort().join()`);
// Counts the starts of the player from now on (window.plays): a change of the mix must not start it anew.
const COUNT_PLAYS = `(() => {
  const player = separator.player;
  if (!window.plays) {
    const play = player.play;
    player.play = function (...given) { window.plays.count += 1; return play.apply(this, given); };
  }
  window.plays = { count: 0 };
})()`;

step('a file opens listening to its sources; its first auto-arrange leaves the targets alone heard, and a later render leaves the toggles be', async (page) => {
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  const off = await page.evaluate(`['play', 'stop', 'volume', 'listen-source', 'listen-target', 'sound'].filter((id) => document.getElementById(id).disabled)`);
  if (off.length) throw new Error(`with a file open these are off: #${off.join(', #')}`);
  if ((await listening(page)) !== 'true,false,true,false') throw new Error(`opened: [#listen-source, #listen-target, S.listen.source, S.listen.target] ${await listening(page)}`);
  await page.evaluate('separator.auto()');
  if ((await listening(page)) !== 'false,true,false,true') throw new Error(`after the first auto-arrange: ${await listening(page)}`);
  await page.click('#listen-source');
  if (await page.evaluate(`document.activeElement === document.getElementById('listen-source')`)) throw new Error('#listen-source keeps the focus');
  await page.evaluate('separator.render()');
  if ((await listening(page)) !== 'true,true,true,true') throw new Error(`a later render changed the toggles: ${await listening(page)}`);
  await page.click('#listen-source');
  if ((await listening(page)) !== 'false,true,false,true') throw new Error(`#listen-source off again: ${await listening(page)}`);
});

step('#play plays, Space pauses and goes on from there, #stop goes back to the beginning; the clock and the playhead go along', async (page) => {
  await page.evaluate(`(async () => { ${loaded}; })()`); // (the SoundFont's samples for the new targets, made ready in the background)
  await page.click('#play');
  // (the first press of a page starts the audio clock, which may take a moment more to run: the clock
  // is given up to 1.5 s more to leave 0:00.0)
  const playing = await page.evaluate(`(async () => {
    await pause(0.4);
    const at = { ...${playerIs}, line: getComputedStyle(document.getElementById('playhead')).display, button: document.getElementById('play').textContent };
    for (let tries = 0; document.getElementById('clock').textContent === '0:00.0' && tries < 15; tries++) await pause(0.1);
    return { ...at, clock: document.getElementById('clock').textContent };
  })()`);
  if (!playing.playing || !(playing.tick > 0) || playing.clock === '0:00.0' || playing.line === 'none') throw new Error(`after #play (playing and tick at 400 ms, the clock within 1.9 s): ${JSON.stringify(playing)}`);
  await page.key('Space');
  const paused = await page.evaluate(`(async () => { const was = ${playerIs}; await pause(0.3); return { was, now: ${playerIs} }; })()`);
  if (paused.was.playing || paused.now.tick !== paused.was.tick || paused.was.tick < playing.tick) throw new Error(`after Space: ${JSON.stringify(paused)}`);
  await page.key('Space');
  const again = await page.evaluate(`(async () => { await pause(0.3); return ${playerIs}; })()`);
  if (!again.playing || !(again.tick > paused.was.tick)) throw new Error(`Space again, after a pause at tick ${paused.was.tick}: ${JSON.stringify(again)}`);
  await page.click('#stop');
  const stopped = await page.evaluate(playerIs);
  if (stopped.playing || stopped.tick !== 0 || stopped.clock !== '0:00.0') throw new Error(`after #stop: ${JSON.stringify(stopped)}`);
});

step('a note let go before it has begun stays silent, and one let go while it sounds only dies away: a pause or a jump makes no click', async (page) => {
  // A note of the synthesizer, its voice made and let go as the player makes and lets go of it,
  // rendered offline: its peak alone, let go 10, 50 and 150 ms before it begins, and let go while it sounds.
  const peaks = await page.evaluate(`(async () => {
    const { synthVoice, letGo } = await import('/sound.js');
    const peak = async (begin, halt) => {
      const ctx = new OfflineAudioContext(1, Math.round(44100 * 0.8), 44100);
      const voice = synthVoice(ctx, ctx.destination, 69, 127, begin, begin + 0.3);
      if (halt !== null) letGo(voice, halt);
      return (await ctx.startRendering()).getChannelData(0).reduce((most, value) => Math.max(most, Math.abs(value)), 0);
    };
    return { alone: await peak(0.11, null), ahead: [await peak(0.11, 0.10), await peak(0.15, 0.10), await peak(0.25, 0.10)], sounding: await peak(0.11, 0.25) };
  })()`);
  const round = (value) => Number(value.toFixed(4));
  console.log(`  (peaks: alone ${round(peaks.alone)}, let go 10/50/150 ms before it begins ${peaks.ahead.map(round).join('/')}, let go while it sounds ${round(peaks.sounding)})`);
  if (!(peaks.alone > 0.05) || peaks.ahead.some((value) => value > peaks.alone * 0.01) || peaks.sounding > peaks.alone * 1.01) {
    throw new Error(`the peaks of a note: ${JSON.stringify(peaks)}`);
  }
});

step("a target's S leaves it alone heard, M silences it, its volume is its gain; none of them, nor a listen toggle, starts the playing anew, and a silent track is played all the same", async (page) => {
  await page.click('#play');
  await page.evaluate(COUNT_PLAYS);
  const keys = await page.evaluate(`separator.S.project.targets.map((target) => 't:' + target.id).sort().join()`);
  if ((await heard(page)) !== keys) throw new Error(`playing with the targets listened to, these are heard: ${await heard(page)} (the targets: ${keys})`);
  // the target with a note that begins soonest after the next half second (so that it is seen to be played while muted)
  const key = await page.evaluate(`(async () => {
    const { soundTracks } = await import('/mix.js');
    const S = separator.S, now = separator.player.seconds() + 0.5;
    const soon = (track) => track.notes.find((note) => note[0] > now)?.[0] ?? Infinity;
    return soundTracks(S.doc, S.project, S.aside).filter((track) => track.key.startsWith('t:')).sort((a, b) => soon(a) - soon(b))[0].key;
  })()`);
  await page.click(`[data-key="${key}"] .solo`);
  if ((await heard(page)) !== key) throw new Error(`with ${key} solo these are heard: ${await heard(page)}`);
  await page.click(`[data-key="${key}"] .solo`);
  if ((await heard(page)) !== keys) throw new Error(`with the solo off again these are heard: ${await heard(page)}`);
  await page.click(`[data-key="${key}"] .mute`);
  const muted = await page.evaluate(`(async () => {
    const player = separator.player, gains = { ...player.state.gains };
    const begun = player.state.begun['${key}'];
    await pause(1.2);
    return { gain: gains['${key}'] ?? 0, others: Object.keys(gains).filter((one) => gains[one] > 0).length, begun, later: player.state.begun['${key}'] };
  })()`);
  if (muted.gain !== 0 || muted.others !== keys.split(',').length - 1) throw new Error(`with ${key} muted: ${JSON.stringify(muted)}`);
  if (!(muted.later > muted.begun)) throw new Error(`${key}, muted, is no longer played: ${muted.begun} notes begun, then ${muted.later}`);
  await page.click(`[data-key="${key}"] .mute`);
  const volume = await page.evaluate(`(() => {
    const slider = document.querySelector('[data-key="${key}"] .volume');
    slider.value = '0.25';
    slider.dispatchEvent(new Event('input', { bubbles: true }));
    const gain = separator.player.state.gains['${key}'];
    slider.value = '1';
    slider.dispatchEvent(new Event('input', { bubbles: true }));
    return [gain, separator.player.state.gains['${key}']];
  })()`);
  if (volume.join() !== '0.25,1') throw new Error(`${key}'s volume at 0.25 and back at 1 gave the gains ${volume}`);
  await page.click('#listen-source');
  const both = await heard(page);
  await page.click('#listen-source');
  if (!both.split(',').some((one) => one.startsWith('s:')) || (await heard(page)) !== keys) throw new Error(`listening to the sources as well: ${both}; then ${await heard(page)}`);
  const plays = await page.evaluate('[window.plays.count, separator.player.playing]');
  if (plays.join() !== '0,true') throw new Error(`[starts, playing] after the changes of the mix: ${plays}`);
});

step('a source out of use is never heard, though the sources are listened to and it is soloed; its use goes on from where the playing is', async (page) => {
  const key = await page.evaluate(`'s:' + separator.S.doc.tracks[0].id`);
  await page.click('#listen-source');
  await page.click(`[data-key="${key}"] .solo`);
  if ((await heard(page)) !== key) throw new Error(`with ${key} in use and solo these are heard: ${await heard(page)}`);
  const before = await page.evaluate(playerIs);
  await page.click(`[data-key="${key}"] .use`);
  const after = await page.evaluate(`({ gain: separator.player.state.gains['${key}'] ?? 0, use: separator.S.project.sources[separator.S.doc.tracks[0].id].use, ...${playerIs} })`);
  if (after.use || after.gain !== 0) throw new Error(`${key} out of use, solo, sources listened to: ${JSON.stringify(after)}`);
  if (!after.playing || after.tick < before.tick) throw new Error(`the playing after the use went off: ${JSON.stringify(after)} (before: ${JSON.stringify(before)})`);
  await page.click(`[data-key="${key}"] .use`);
  await page.click(`[data-key="${key}"] .solo`);
  await page.click('#listen-source');
  if ((await listening(page)) !== 'false,true,false,true') throw new Error(`the toggles back: ${await listening(page)}`);
  await page.click('#stop');
});

step('a solo on a source, then auto-arrange (the targets alone listened to from then on), then play: every target is heard', async (page) => {
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  const key = await page.evaluate(`'s:' + separator.S.doc.tracks[0].id`);
  await page.click(`[data-key="${key}"] .solo`);
  await page.evaluate('separator.auto()');
  if ((await listening(page)) !== 'false,true,false,true') throw new Error(`after the first auto-arrange: ${await listening(page)}`);
  await page.click('#play');
  const seen = await page.evaluate(`(async () => {
    for (let tries = 0; !separator.player.playing && tries < 300; tries++) await pause(0.1);
    return { playing: separator.player.playing, gains: { ...separator.player.state.gains }, targets: separator.S.project.targets.map((target) => 't:' + target.id) };
  })()`);
  await page.click('#stop');
  await page.click(`[data-key="${key}"] .solo`);
  if (!seen.playing || seen.targets.length === 0 || seen.targets.some((target) => !(seen.gains[target] > 0))) throw new Error(`${key} solo, the targets listened to: ${JSON.stringify(seen)}`);
});

step('Space plays wherever the focus is: after a select changed, after a press on a button that keeps the focus; in a field it is typed', async (page) => {
  await page.evaluate(`(() => {
    const select = document.getElementById('language');
    select.focus();
    select.value = 'en';
    select.dispatchEvent(new Event('change'));
  })()`);
  const focused = await page.evaluate('document.activeElement.id || document.activeElement.tagName');
  if (focused === 'language') throw new Error('#language keeps the focus after a change');
  await page.key('Space');
  if (!(await page.evaluate('separator.player.playing'))) throw new Error('Space after the language was chosen does not play');
  await page.key('Space');
  // a button that keeps the focus after a press (zoom in): Space plays, and does not press it again
  await page.click('#zoom-in');
  const zoom = await page.evaluate('[document.activeElement.id, separator.S.view.pxPerTick]');
  await page.key('Space');
  const after = await page.evaluate('[separator.player.playing, separator.S.view.pxPerTick]');
  if (!after[0] || after[1] !== zoom[1]) throw new Error(`Space with the focus on #${zoom[0] || 'nothing'}: [playing, px a tick] ${after}, before ${zoom[1]}`);
  await page.key('Space');
  if (await page.evaluate('separator.player.playing')) throw new Error('a second Space does not pause');
  await page.evaluate(`document.getElementById('divisi').focus()`);
  await page.key('Space');
  const typed = await page.evaluate('[separator.player.playing, document.activeElement.id]');
  await page.evaluate(`document.getElementById('divisi').blur()`);
  if (typed[0] || typed[1] !== 'divisi') throw new Error(`Space in #divisi: [playing, focus] ${typed}`);
  await page.click('#zoom-fit');
});

step('a press on the ruler moves the playing (while playing it goes on from there), the playhead on the rows; the view follows the playing; the transport holds together at 1500 and 1000 in both themes', async (page, context) => {
  // A press on the ruler at a part of its width (page.click presses the middle of an element only):
  // gives the tick the press was at.
  const press = (part) => page.evaluate(`(async () => {
    const ruler = document.getElementById('ruler'), box = ruler.getBoundingClientRect(), x = box.width * ${part};
    const tick = separator.S.view.scrollTick + x / separator.S.view.pxPerTick;
    ruler.dispatchEvent(new PointerEvent('pointerdown', { clientX: box.left + x, clientY: box.top + box.height / 2, button: 0, bubbles: true }));
    return tick;
  })()`);
  // stopped, a real press on the middle of the ruler: the playhead stands there, from the ruler down to the end of the rows
  const middle = await page.evaluate(`(() => {
    const ruler = document.getElementById('ruler').getBoundingClientRect();
    return { x: ruler.left + ruler.width / 2, tick: separator.S.view.scrollTick + (ruler.width / 2) / separator.S.view.pxPerTick, pxPerTick: separator.S.view.pxPerTick };
  })()`);
  await page.click('#ruler');
  const moved = await page.evaluate(`(() => {
    const line = document.getElementById('playhead').getBoundingClientRect(), ruler = document.getElementById('ruler').getBoundingClientRect();
    const rows = document.getElementById('tracks').getBoundingClientRect();
    return { ...${playerIs}, left: line.left, top: line.top, bottom: line.bottom, shown: getComputedStyle(document.getElementById('playhead')).display !== 'none',
             rulerTop: ruler.top, rowsBottom: rows.bottom };
  })()`);
  if (moved.playing || Math.abs(moved.tick - middle.tick) * middle.pxPerTick > 1.5 || moved.clock === '0:00.0') throw new Error(`a press on the middle of the ruler (tick ${middle.tick}): ${JSON.stringify(moved)}`);
  if (!moved.shown || Math.abs(moved.left - middle.x) > 1.5 || moved.top > moved.rulerTop + 0.5 || moved.bottom < moved.rowsBottom - 0.5) throw new Error(`the playhead: ${JSON.stringify(moved)}, the press at x ${middle.x}`);
  const looks = [[1500, 900, 'dark'], [1500, 900, 'light'], [1000, 800, 'light'], [1000, 800, 'dark']];
  for (const [width, height, theme] of looks) {
    await page.size(width, height);
    await page.evaluate(`(async () => {
      if (document.documentElement.dataset.theme !== ${JSON.stringify(theme)}) document.getElementById('theme').click();
      await pause(0.3);
    })()`);
    await press(0.5); // (the view keeps its zoom when the window narrows: the middle of the piece may be at its edge)
    await page.move(width - 5, height - 5);
    const wrong = await page.evaluate(LOOK);
    const line = await page.evaluate(`(() => {
      const line = document.getElementById('playhead').getBoundingClientRect(), ruler = document.getElementById('ruler').getBoundingClientRect();
      const x = (separator.player.tick() - separator.S.view.scrollTick) * separator.S.view.pxPerTick;
      return { shown: getComputedStyle(document.getElementById('playhead')).display !== 'none', off: Math.abs(line.left - (ruler.left + x)) };
    })()`);
    if (wrong.length || !line.shown || line.off > 1.5) throw new Error(`at ${width} px, ${theme}: ${wrong.join('; ')} ${JSON.stringify(line)}`);
    await context.shot(`sketch-playhead-${width}-${theme}`);
  }
  await page.size(1600, 950);
  // while playing, a press goes on from where it was pressed (0.3 s later: less than two quarters on)
  await page.click('#play');
  const quarter = await press(0.25);
  const went = await page.evaluate(`(async () => { await pause(0.3); return { ...${playerIs}, ppq: separator.S.doc.ppq }; })()`);
  if (!went.playing || went.tick < quarter - 1 || went.tick > quarter + 2 * went.ppq) throw new Error(`a press at a quarter of the ruler (tick ${quarter}) while playing: ${JSON.stringify(went)}`);
  // the view follows the playing past the right edge
  for (let times = 0; times < 6; times++) await page.click('#zoom-in');
  const from = await page.evaluate('separator.S.view.scrollTick');
  await press(0.98);
  const follow = await page.evaluate(`(async () => {
    await pause(1.5);
    const S = separator.S, width = document.getElementById('ruler').getBoundingClientRect().width;
    return { to: S.view.scrollTick, x: (separator.player.tick() - S.view.scrollTick) * S.view.pxPerTick, width,
             shown: getComputedStyle(document.getElementById('playhead')).display !== 'none', playing: separator.player.playing };
  })()`);
  if (!follow.playing || !(follow.to > from) || follow.x < 0 || follow.x > follow.width || !follow.shown) throw new Error(`the view while playing past the right edge (from tick ${from}): ${JSON.stringify(follow)}`);
  await page.click('#stop');
  await page.click('#zoom-fit');
});

// What #sound-status says (null: there is no such element), and whether it is marked as a problem.
const STATUS = `({ text: document.getElementById('sound-status')?.textContent ?? null, bad: document.getElementById('sound-status')?.classList.contains('bad') ?? null })`;
const soundIs = `({ chosen: document.getElementById('sound').value, sound: separator.player.state.sound, loading: separator.player.state.loading,
                   kept: localStorage.getItem('strings-separator.sound') })`;
// The sentence of the open file, in the page's language.
const OPENED = `(async () => {
  const { openedSentence } = await import('/i18n.js'), { formatClock } = await import('/geometry.js'), { openedFacts } = await import('/state.js');
  const S = separator.S;
  return openedSentence({ name: S.file.name, clock: formatClock(S.doc.seconds), ...openedFacts(S.doc, S.project, S.aside) });
})()`;

step('a first visit plays with the SoundFont: nothing is fetched at the bare start; the first file loads it in the background, without a word, once in the page; play pressed at once begins by itself when it is ready', async (page, context) => {
  await page.evaluate('localStorage.clear()');
  await page.go(`${context.base}/`);
  const start = await page.evaluate(`(async () => { await pause(0.5); return { ...${soundIs}, font: separator.player.font !== null, status: ${STATUS} }; })()`);
  if (start.chosen !== 'soundfont' || start.sound !== 'synth' || start.loading || start.font || start.status.text !== '') throw new Error(`a first visit, no file yet: ${JSON.stringify(start)}`);
  await page.evaluate(COUNT_REQUESTS);
  // (the SoundFont's answer held back, so that play is surely pressed before it is ready)
  await page.evaluate(`(async () => { separator.api.answerDelay = 800; await separator.openPath(${JSON.stringify(piece('sketch'))}); })()`);
  const opened = { ...(await message(page)), ...(await page.evaluate(soundIs)), status: await page.evaluate(STATUS) };
  if (!opened.loading || opened.text !== (await page.evaluate(OPENED)) || opened.status.text !== '') throw new Error(`just after the open, nothing said of the loading: ${JSON.stringify(opened)}`);
  await page.click('#play');
  const waits = { ...(await page.evaluate(STATUS)), message: (await message(page)).text, playing: await page.evaluate('separator.player.playing'), button: await page.evaluate(`document.getElementById('play').textContent`) };
  if (waits.text !== (await said(page, 'sound.loading')) || waits.message !== opened.text || waits.playing || waits.button === '▶') throw new Error(`play pressed while the SoundFont loads: ${JSON.stringify(waits)}`);
  const played = await page.evaluate(`(async () => {
    for (let tries = 0; !separator.player.playing && tries < 300; tries++) await pause(0.1);
    separator.api.answerDelay = 0;
    await pause(1);
    const begun = Object.values(separator.player.state.begun).reduce((sum, count) => sum + count, 0);
    return { ...${playerIs}, ...${soundIs}, begun, message: document.getElementById('message').textContent, status: ${STATUS}.text };
  })()`);
  if (!played.playing || played.sound !== 'soundfont' || played.loading || !(played.begun > 0) || played.message !== opened.text || played.status !== '') throw new Error(`once the SoundFont is ready: ${JSON.stringify(played)} (the message of the open: "${opened.text}")`);
  await page.click('#stop');
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('coriolan'))})`);
  await page.evaluate(`(async () => { ${loaded}; })()`);
  if ((await asked(page, '/api/soundfont')) !== 1) throw new Error(`/api/soundfont was asked ${await asked(page, '/api/soundfont')} times for two files`);
  await context.shot('coriolan-soundfont');
});

// The viola as auto-arrange makes it, played by the page's own player with the SoundFont: each of
// `notes` ([start, end, key, velocity], seconds) alone on a track of its own with the viola's program,
// for `seconds`. Gives what was played, and a look about every 50 ms at each track's level where its
// gain puts it out (before the room, whose echo is not the note's): { at, tracks: [{ voices, level }] }.
// `down`: for each note the decibels the SoundFont takes from it, at its velocity and at 127.
async function violaPlayed(page, context, notes, seconds) {
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  await page.evaluate('separator.auto()');
  await page.evaluate(`(async () => { ${loaded}; })()`);
  const seen = await page.evaluate(`(async () => {
    const { soundTracks } = await import('/mix.js'), { tempoMap } = await import('/geometry.js'), { voicesFor } = await import('/soundfont.js');
    const S = separator.S, player = separator.player;
    const target = S.project.targets.find((one) => one.instrument === 'va');
    if (!target) return { target: null };
    const viola = soundTracks(S.doc, S.project, S.aside).find((track) => track.key === 't:' + target.id);
    const notes = ${JSON.stringify(notes)}, keys = notes.map((note, place) => viola.key + ' ' + place);
    player.load(notes.map((note, place) => ({ key: keys[place], program: viola.program, notes: [note] })), tempoMap(S.doc.tempo, S.doc.ppq), S.doc.length);
    await player.prepare();
    player.setGains(Object.fromEntries(keys.map((key) => [key, 1])));
    player.play(0);
    // (each look takes the loudest of the last 4096 points of each track: longer than the time between looks)
    const taps = player.chains.map((chain) => {
      const tap = player.ctx.createAnalyser();
      tap.fftSize = 4096;
      chain.gain.connect(tap);
      return tap;
    });
    const data = new Float32Array(4096), looks = [];
    for (let tries = 0; player.seconds() < ${seconds} && tries < 120; tries++) {
      await pause(0.05);
      const at = player.seconds();
      looks.push({ at, tracks: player.chains.map((chain, place) => {
        taps[place].getFloatTimeDomainData(data);
        return { voices: chain.voices.size, level: data.reduce((most, value) => Math.max(most, Math.abs(value)), 0) };
      }) });
    }
    player.stop();
    const down = notes.map(([, , key, velocity]) => [velocity, 127].map((hardness) => voicesFor(player.font, 0, viola.program, key, hardness)[0].attenuation));
    return { target: target.id, sound: player.state.sound, program: viola.program, begun: keys.map((key) => player.state.begun[key]), looks, down };
  })()`);
  await page.go(`${context.base}/`); // (the page's own tracks again, for the steps after this one)
  if (!seen.target) throw new Error('auto-arrange made no viola target');
  if (seen.sound !== 'soundfont' || seen.program !== 41 || seen.begun.some((count) => count !== 1)) throw new Error(`the notes were not played with the SoundFont's viola: ${JSON.stringify({ ...seen, looks: undefined })}`);
  return seen;
}
const rounded = (value) => Number(value.toPrecision(3));
const loudest = (looks) => Math.max(0, ...looks.map((look) => look.level));
// The looks at a track of violaPlayed from `from` to `to` seconds (trackOf); looked fails when fewer
// than two fell there: a window that no look fell in would pass every check on its level (the loudest
// of nothing is 0).
const trackOf = (seen, place, from, to) => seen.looks.filter((look) => look.at >= from && look.at < to).map((look) => ({ at: rounded(look.at), ...look.tracks[place] }));
const looked = (seen, place, from, to, note) => {
  const looks = trackOf(seen, place, from, to);
  if (looks.length < 2) throw new Error(`only ${looks.length} look(s) at the ${note} fell from ${from} to ${to} s, too few to measure it: looks at ${seen.looks.map((look) => rounded(look.at)).join(', ')} s`);
  return looks;
};

step('with the SoundFont a viola note is let go when it ends, a soft one on the keys whose zone has an attack of its own and one shorter than its attack: each silent within its release, not seconds later', async (page, context) => {
  // Two notes of the viola, each alone (violaPlayed):
  // - The E above middle C (key 64), soft (velocity 40), 0.1 to 0.4 s. MuseScore_General plays keys
  //   63-65 of its viola with the sample "Viola E3", whose zone switches the instrument's global
  //   velocity-to-attack off and has an attack of its own, about 0.1 s here; the note is longer. Read
  //   with the two added, its attack was 7.3 s and the note swelled on for seconds. This note guards
  //   the reader (soundfont.modulatorsOf).
  // - Middle C (key 60), as soft as can be (velocity 1), 0.1 to 0.2 s: shorter than its attack, which
  //   is 0.465 s (the global velocity-to-attack, on every key but those three). It must be let go when
  //   it ends, from the level it has reached by then; let go only once its attack was over, it rose to
  //   its full level at 0.565 s and sounded past a second. This note guards the player's use of the
  //   envelope (soundfont.envelopeOf in sound.js).
  // The velocity also takes from the loudness (16.7 dB at 40, 70 dB at 1 on this viola): whether a
  // note was heard is judged with that given back, and the rest by its own level while it sounds.
  const seen = await violaPlayed(page, context, [[0.1, 0.4, 64, 40], [0.1, 0.2, 60, 1]], 2.6);
  for (const [place, note] of [[0, 'E (key 64), from 0.1 to 0.4 s'], [1, 'C (key 60), from 0.1 to 0.2 s']]) {
    const during = loudest(looked(seen, place, 0.15, place === 0 ? 0.45 : 0.3, note)), after = looked(seen, place, 1.5, Infinity, note);
    const lastVoice = Math.max(0, ...trackOf(seen, place, 0, Infinity).filter((look) => look.voices > 0).map((look) => look.at));
    const later = place === 1 ? loudest(looked(seen, 1, 0.55, 0.8, note)) : null; // (0.45 to 0.7 s after the short note began)
    const velocityDown = seen.down[place][0] - seen.down[place][1], heard = during * 10 ** (velocityDown / 20);
    console.log(`  (the ${note}: its level at most ${rounded(during)} while it sounds (${rounded(heard)} with the ${rounded(velocityDown)} dB its velocity takes given back)${later === null ? '' : `, ${rounded(later)} from 0.55 to 0.8 s`}; its voice last seen at ${lastVoice} s; from 1.5 s on its level at most ${rounded(loudest(after))})`);
    if (!(heard > 0.001)) throw new Error(`the ${note} was not heard while it sounded: its level at most ${during}, ${heard} with the ${velocityDown} dB its velocity takes given back`);
    // (measured from 0.55 to 0.8 s: about 0 when it is let go as it ends, since the browser cuts a
    // release short from so low a gain; 3.7 times its level while it sounds when it is let go only
    // after its attack)
    if (later !== null && later > during * 0.3) throw new Error(`the ${note} is not let go when it ends: its level ${later} from 0.55 to 0.8 s, ${during} while it sounded: ${JSON.stringify(trackOf(seen, 1, 0.1, 1.5))}`);
    if (!after.length || after.some((look) => look.voices > 0 || look.level > during * 0.001)) {
      throw new Error(`the ${note} still sounds well after its end and release: ${JSON.stringify(after.slice(0, 6))}`);
    }
  }
});

step('with the SoundFont a soft note is quieter than a loud one: the same key of the viola at velocity 30 and at 110, each alone, the loud one at least twice as loud', async (page, context) => {
  // The G above middle C (key 67) at velocity 30 from 0.1 to 0.7 s, then at 110 from 1 to 1.6 s, each
  // on a track of its own (violaPlayed). The same sample plays both; MuseScore_General's viola takes
  // 800 centibels from a note on the standard's curve of its velocity, 18.8 dB more at 30 than at 110
  // (8.7 times quieter). Each is measured from 0.2 to 0.65 s after it begins: past the soft one's
  // attack (0.11 s), at the same place of the envelope for both.
  const seen = await violaPlayed(page, context, [[0.1, 0.7, 67, 30], [1, 1.6, 67, 110]], 2);
  const soft = loudest(looked(seen, 0, 0.3, 0.75, 'G at velocity 30')), loud = loudest(looked(seen, 1, 1.2, 1.65, 'G at velocity 110'));
  console.log(`  (the G at velocity 30: its level at most ${rounded(soft)}; at 110: ${rounded(loud)}, ${rounded(loud / soft)} times as loud; the SoundFont takes ${rounded(seen.down[0][0])} and ${rounded(seen.down[1][0])} dB)`);
  if (!(soft > 0) || !(loud >= 2 * soft)) throw new Error(`the G at velocity 110 is not twice as loud as at 30: levels ${loud} and ${soft}`);
});

step('a press that waits for the SoundFont is said in #sound-status, never on the message line: also with the ruler pressed, the language changed, or play pressed three times meanwhile', async (page, context) => {
  for (const meanwhile of ['ruler', 'language', 'pause and play']) {
    await page.evaluate('localStorage.clear()');
    await page.go(`${context.base}/`);
    await page.evaluate(`(async () => { separator.api.answerDelay = 1500; await separator.openPath(${JSON.stringify(piece('sketch'))}); })()`);
    await page.click('#play');
    const waits = await page.evaluate(`(async () => {
      if (${JSON.stringify(meanwhile)} === 'ruler') {
        const ruler = document.getElementById('ruler'), box = ruler.getBoundingClientRect();
        ruler.dispatchEvent(new PointerEvent('pointerdown', { clientX: box.left + box.width * 0.3, clientY: box.top + 5, button: 0, bubbles: true }));
      } else if (${JSON.stringify(meanwhile)} === 'language') {
        const select = document.getElementById('language');
        select.value = 'ja';
        select.dispatchEvent(new Event('change'));
      } else {
        document.getElementById('play').click(); // (a pause, and play again: three presses within 0.2 s)
        document.getElementById('play').click();
      }
      return { playing: separator.player.playing, message: document.getElementById('message').textContent, status: ${STATUS}.text, opened: await ${OPENED} };
    })()`);
    if (waits.playing || waits.status !== (await said(page, 'sound.loading')) || waits.message !== waits.opened) throw new Error(`${meanwhile} while the press waits: ${JSON.stringify(waits)}`);
    const played = await page.evaluate(`(async () => {
      for (let tries = 0; !separator.player.playing && tries < 300; tries++) await pause(0.1);
      separator.api.answerDelay = 0;
      return { playing: separator.player.playing, sound: separator.player.state.sound, message: document.getElementById('message').textContent, status: ${STATUS}.text, opened: await ${OPENED} };
    })()`);
    await page.click('#stop');
    if (!played.playing || played.sound !== 'soundfont' || played.message !== played.opened || played.status !== '') throw new Error(`once it plays, after ${meanwhile}: ${JSON.stringify(played)}`);
  }
  await page.evaluate('localStorage.clear()');
});

step("a render's sentence stays on the message line while the SoundFont's samples of its new tracks are made ready, and the playing goes on", async (page, context) => {
  await page.go(`${context.base}/`);
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  await page.evaluate(`(async () => { ${loaded}; })()`);
  await page.click('#play');
  const seen = await page.evaluate(`(async () => {
    for (let tries = 0; !separator.player.playing && tries < 100; tries++) await pause(0.1);
    await separator.auto();
    const said = document.getElementById('message').textContent, messages = new Set(), statuses = new Set();
    let looks = 0;
    for (; separator.player.state.loading && looks < 600; looks++) {
      messages.add(document.getElementById('message').textContent);
      statuses.add(${STATUS}.text);
      await pause(0.05);
    }
    await pause(0.5);
    messages.add(document.getElementById('message').textContent);
    statuses.add(${STATUS}.text);
    return { said, messages: [...messages], statuses: [...statuses], looks, playing: separator.player.playing, sound: separator.player.state.sound };
  })()`);
  await page.click('#stop');
  const done = (await said(page, 'render.done')).split('{')[0];
  if (!seen.said.startsWith(done) || seen.messages.length !== 1 || seen.messages[0] !== seen.said) throw new Error(`the message line after auto-arrange: ${JSON.stringify(seen)}`);
  if (seen.looks === 0 || seen.statuses.join() !== '' || !seen.playing || seen.sound !== 'soundfont') throw new Error(`while the new tracks' samples were made ready: ${JSON.stringify(seen)}`);
});

step('the synth chosen while a press waits for the SoundFont: #sound-status is empty at once, and the synth plays', async (page, context) => {
  await page.evaluate('localStorage.clear()');
  await page.go(`${context.base}/`);
  await page.evaluate(`(async () => { separator.api.answerDelay = 1500; await separator.openPath(${JSON.stringify(piece('sketch'))}); })()`);
  await page.click('#play');
  const seen = await page.evaluate(`(async () => {
    const waits = ${STATUS}.text;
    const select = document.getElementById('sound');
    select.value = 'synth';
    select.dispatchEvent(new Event('change', { bubbles: true }));
    const then = ${STATUS}.text;
    for (let tries = 0; !separator.player.playing && tries < 50; tries++) await pause(0.1);
    separator.api.answerDelay = 0;
    return { waits, then, playing: separator.player.playing, sound: separator.player.state.sound, status: ${STATUS}.text, message: document.getElementById('message').textContent, opened: await ${OPENED} };
  })()`);
  await page.click('#stop');
  await page.evaluate('localStorage.clear()');
  if (seen.waits !== (await said(page, 'sound.loading')) || seen.then !== '' || !seen.playing || seen.sound !== 'synth' || seen.status !== '' || seen.message !== seen.opened) throw new Error(`the synth chosen while the press waited: ${JSON.stringify(seen)}`);
});

step("with no SoundFont on the server the page plays with the synth: the SoundFont's entry is off, the balloon of #sound says why, and #sound-status says so plainly in the page's language", async (page, context) => {
  // (the page made to believe, from its first moment, that the server has no SoundFont)
  const undo = await page.beforeEveryLoad(`(() => {
    const fetched = window.fetch;
    window.fetch = async (address, ...rest) => {
      const answer = await fetched(address, ...rest);
      if (String(address) !== '/api/status') return answer;
      return new Response(JSON.stringify({ ...(await answer.json()), soundfont: false }), { status: 200, headers: { 'Content-Type': 'application/json' } });
    };
  })()`);
  await page.go(`${context.base}/`);
  await undo();
  await page.evaluate(COUNT_REQUESTS);
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  const seen = await page.evaluate(`(async () => {
    await pause(0.5);
    return { ...${soundIs}, off: document.querySelector('#sound option[value="soundfont"]').disabled,
             faded: getComputedStyle(document.getElementById('sound').parentElement.querySelector('span')).opacity !== '1' };
  })()`);
  if (seen.chosen !== 'synth' || seen.sound !== 'synth' || seen.loading || !seen.off || (await asked(page, '/api/soundfont')) !== 0) throw new Error(`no SoundFont on the server: ${JSON.stringify(seen)}, /api/soundfont asked ${await asked(page, '/api/soundfont')} times`);
  if (seen.faded) throw new Error('#sound is on, yet its word is faded as if it were off');
  await page.move(0, 400);
  await page.hover('#sound');
  const balloon = await page.evaluate(`(async () => { await pause(0.7); const box = document.getElementById('balloon'); return box.hidden ? null : box.textContent; })()`);
  if (balloon !== (await said(page, 'tip.sound.none'))) throw new Error(`the balloon of #sound says ${JSON.stringify(balloon)}`);
  await context.shot('no-soundfont-balloon');
  // #sound-status: a notice, not a problem (no `bad`), said again in another language
  const looks = [[1500, 900, 'dark', 'ko'], [1500, 900, 'light', 'en'], [1000, 800, 'light', 'ja'], [1000, 800, 'dark', 'en'],
                 [1000, 800, 'dark', 'ko'], [1500, 900, 'dark', 'ja']];
  for (const [width, height, theme, language] of looks) {
    await page.size(width, height);
    await page.evaluate(`(async () => {
      const select = document.getElementById('language');
      select.value = ${JSON.stringify(language)};
      select.dispatchEvent(new Event('change'));
      if (document.documentElement.dataset.theme !== ${JSON.stringify(theme)}) document.getElementById('theme').click();
      await pause(0.3);
    })()`);
    await page.move(width - 5, height - 5);
    const status = await page.evaluate(STATUS);
    const wrong = await page.evaluate(LOOK);
    if (status.text !== (await said(page, 'sound.none')) || status.bad || wrong.length) throw new Error(`at ${width} px, ${theme}, ${language}: #sound-status ${JSON.stringify(status)}; ${wrong.join('; ')}`);
    await context.shot(`no-soundfont-${width}-${theme}-${language}`);
  }
  await page.size(1600, 950);
  await page.move(0, 400);
  await page.click('#play');
  const played = await page.evaluate(`(async () => { await pause(0.4); return ${playerIs}; })()`);
  if (!played.playing || !(played.tick > 0)) throw new Error(`playing with the synth: ${JSON.stringify(played)}`);
  await page.click('#stop');
});

step('a SoundFont that cannot be had: the page falls back to the synth by itself and plays; #sound-status says so in the page\'s language, marked, through a render and the languages, until the SoundFont is chosen again and loaded', async (page, context) => {
  await page.evaluate('localStorage.clear()');
  await page.go(`${context.base}/`);
  await page.evaluate(`(() => {
    window.realFetch = window.fetch;
    window.fetch = (address, ...rest) => (String(address) === '/api/soundfont' ? Promise.reject(new TypeError('refused')) : window.realFetch(address, ...rest));
  })()`);
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  const seen = await page.evaluate(`(async () => {
    for (let tries = 0; document.getElementById('sound').value !== 'synth' && tries < 100; tries++) await pause(0.1);
    return { ...${soundIs}, status: ${STATUS}, message: document.getElementById('message').textContent, opened: await ${OPENED} };
  })()`);
  const fallback = async () => said(page, 'sound.fallback', { why: await said(page, 'sound.why.network') });
  if (seen.chosen !== 'synth' || seen.sound !== 'synth' || seen.loading || seen.kept !== null) throw new Error(`the SoundFont refused: ${JSON.stringify(seen)}`);
  if (seen.status.text !== (await fallback()) || !seen.status.bad || seen.message !== seen.opened) throw new Error(`after the fallback: ${JSON.stringify(seen)}`);
  await page.click('#play');
  const played = await page.evaluate(`(async () => { await pause(0.4); return ${playerIs}; })()`);
  if (!played.playing || !(played.tick > 0)) throw new Error(`playing after the fallback: ${JSON.stringify(played)}`);
  await page.click('#stop');
  // a render says what it says on the message line; #sound-status keeps saying its own
  const rendered = await page.evaluate(`(async () => { await separator.auto(); return { message: document.getElementById('message').textContent, status: ${STATUS} }; })()`);
  if (!rendered.message.startsWith((await said(page, 'render.done')).split('{')[0]) || rendered.status.text !== (await fallback())) throw new Error(`after auto-arrange: ${JSON.stringify(rendered)}`);
  // in the three languages, both themes, at 1500 and 1000: said in the page's language, the bar of controls holding together
  const looks = [[1500, 900, 'dark', 'ko'], [1500, 900, 'light', 'en'], [1000, 800, 'light', 'ja'], [1000, 800, 'dark', 'en'],
                 [1000, 800, 'dark', 'ko'], [1500, 900, 'dark', 'ja']];
  for (const [width, height, theme, language] of looks) {
    await page.size(width, height);
    await page.evaluate(`(async () => {
      const select = document.getElementById('language');
      select.value = ${JSON.stringify(language)};
      select.dispatchEvent(new Event('change'));
      if (document.documentElement.dataset.theme !== ${JSON.stringify(theme)}) document.getElementById('theme').click();
      await pause(0.3);
    })()`);
    await page.move(width - 5, height - 5);
    const now = await page.evaluate(STATUS);
    const wrong = await page.evaluate(LOOK);
    const room = await page.evaluate(`(() => { const box = document.getElementById('sound-status').getBoundingClientRect(), group = document.getElementById('g-play').getBoundingClientRect();
      return box.left >= group.left - 0.5 && box.right <= group.right + 0.5 && box.top >= group.top - 0.5 && box.bottom <= group.bottom + 0.5; })()`);
    if (now.text !== (await fallback()) || !now.bad || wrong.length || !room) throw new Error(`at ${width} px, ${theme}, ${language}: #sound-status ${JSON.stringify(now)}, within #g-play ${room}; ${wrong.join('; ')}`);
    await context.shot(`sound-status-${width}-${theme}-${language}`);
  }
  await page.size(1600, 950);
  // the SoundFont chosen again, and had this time: nothing more to say
  const again = await page.evaluate(`(async () => {
    window.fetch = window.realFetch;
    const select = document.getElementById('sound');
    select.value = 'soundfont';
    select.dispatchEvent(new Event('change', { bubbles: true }));
    const then = ${STATUS}.text;
    await pause(0.2);
    ${loaded};
    return { then, ...${soundIs}, status: ${STATUS}.text };
  })()`);
  if (again.then !== '' || again.sound !== 'soundfont' || again.status !== '') throw new Error(`the SoundFont chosen again: ${JSON.stringify(again)}`);
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  if ((await message(page)).text.includes(await fallback())) throw new Error('the fallback is said at the next file');
  await page.evaluate('localStorage.clear()');
});

step("a SoundFont that cannot be read: #sound-status says why wholly in the page's language", async (page, context) => {
  await page.go(`${context.base}/`);
  await page.evaluate(`(() => {
    const select = document.getElementById('language');
    select.value = 'ko';
    select.dispatchEvent(new Event('change'));
    const fetched = window.fetch; // (what comes is no SoundFont)
    window.fetch = (address, ...rest) => (String(address) === '/api/soundfont' ? Promise.resolve(new Response(new Uint8Array(64), { status: 200 })) : fetched(address, ...rest));
  })()`);
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  await page.evaluate(`(async () => { for (let tries = 0; document.getElementById('sound').value !== 'synth' && tries < 100; tries++) await pause(0.1); })()`);
  const told = await page.evaluate(STATUS);
  const want = await said(page, 'sound.fallback', { why: await said(page, 'sound.why.broken') });
  if (told.text !== want || !told.bad) throw new Error(`#sound-status says ${JSON.stringify(told)}, not "${want}"`);
  await page.evaluate('localStorage.clear()');
});

step("the owner's choice of the synth is kept: the next visit fetches nothing; chosen again, the SoundFont loads and plays", async (page, context) => {
  await page.evaluate(typed('#sound', 'synth'));
  if ((await page.evaluate(soundIs)).kept !== 'synth') throw new Error(`the synth chosen is kept as ${(await page.evaluate(soundIs)).kept}`);
  await page.go(`${context.base}/`);
  await page.evaluate(COUNT_REQUESTS);
  await page.evaluate(`separator.openPath(${JSON.stringify(piece('sketch'))})`);
  const next = await page.evaluate(`(async () => { await pause(1); return ${soundIs}; })()`);
  if (next.chosen !== 'synth' || next.sound !== 'synth' || next.loading || (await asked(page, '/api/soundfont')) !== 0) throw new Error(`the next visit: ${JSON.stringify(next)}, /api/soundfont asked ${await asked(page, '/api/soundfont')} times`);
  await page.evaluate(typed('#sound', 'soundfont'));
  const chosen = await page.evaluate(`(async () => { await pause(0.2); ${loaded}; return { ...${soundIs}, focus: document.activeElement === document.getElementById('sound') }; })()`);
  if (chosen.sound !== 'soundfont' || chosen.kept !== 'soundfont' || chosen.focus || (await asked(page, '/api/soundfont')) !== 1) throw new Error(`the SoundFont chosen again: ${JSON.stringify(chosen)}`);
  await page.evaluate('localStorage.clear()');
});

step('#sound shows the sound that is set from the first moment, and nothing of "no SoundFont" before the server has said so', async (page, context) => {
  // (the server's status held back for 3 seconds, so that the page is seen before it has answered)
  const undo = await page.beforeEveryLoad(`(() => {
    const fetched = window.fetch;
    window.fetch = async (address, ...rest) => {
      if (String(address) === '/api/status') await new Promise((resolve) => setTimeout(resolve, 3000));
      return fetched(address, ...rest);
    };
  })()`);
  const look = `({ shown: document.getElementById('sound').value, set: separator.player.wanted, answered: document.getElementById('version').textContent !== '',
                  off: document.querySelector('#sound option[value="soundfont"]').disabled, balloon: document.getElementById('sound').dataset.tipText ?? null })`;
  try {
    for (const kept of [null, 'synth']) {
      await page.evaluate(kept ? `localStorage.setItem('strings-separator.sound', '${kept}')` : 'localStorage.clear()');
      await page.go(`${context.base}/`, 0.5);
      const early = await page.evaluate(look);
      if (early.answered || early.shown !== early.set || early.off || early.balloon !== null) throw new Error(`before the status answered (kept: ${kept}): ${JSON.stringify(early)}`);
      const later = await page.evaluate(`(async () => { for (let tries = 0; document.getElementById('version').textContent === '' && tries < 100; tries++) await pause(0.1); return ${look}; })()`);
      if (!later.answered || later.shown !== later.set || later.shown !== (kept ?? 'soundfont') || later.off) throw new Error(`once the status answered (kept: ${kept}): ${JSON.stringify(later)}`);
    }
  } finally {
    await undo();
    await page.evaluate('localStorage.clear()');
  }
});
}
