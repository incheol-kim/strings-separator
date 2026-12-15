// Playback: the source tracks and the result tracks, each heard as the mix says. This knows nothing
// of sources, targets or the project: it is given tracks and a gain for each (mix.soundTracks and
// mix.sounding decide them). Two sounds to choose from:
//
// - "soundfont": the samples of a SoundFont (MuseScore_General, which comes with the program), the
//   General MIDI program each track names (bank 0);
// - "synth": a small synthesizer (two sawtooth oscillators a note), the same for every track, for
//   when the SoundFont is not chosen or cannot be had.
//
// Each track plays through its own chain: its notes -> (the synthesizer's low-pass filter) -> its
// gain, which the mix moves at once, while playing too -> a compressor, the room, the listener's
// volume. A track at gain 0 is played all the same, unheard, so that it is heard from the moment it
// is turned up again. The notes are scheduled a little ahead of the clock (_look).
//
// The String Emotizer's player, without its three curves (E, M, V) and their controllers, its
// vibrato and "with CC".
//
//   const player = createPlayer()
//   player.load(tracks, tempo, length)  what to play: [{ key, program, notes: [[startSec, endSec,
//                                       pitch, vel]] in the order of their starts }]; tempo: the
//                                       file's geometry.tempoMap; length: the piece's end in ticks.
//                                       While playing, the next play() takes them.
//   player.setSound(sound)              the sound wanted, 'soundfont' or 'synth'
//   player.wanted                       ... as it was set (state.sound is the one in use)
//   await player.loadFont(bytes)        a SoundFont's bytes (or a promise of them) read, and its samples
//                                       for the loaded tracks made ready; throws when that cannot be
//                                       done (the SoundFont is then none)
//   await player.prepare(said)          the SoundFont's samples the loaded tracks need, made ready
//                                       (nothing to do without a SoundFont); said(done, of) is told how far
//   player.play(fromTick)               begins at a tick
//   player.stop()                       stops; the playing stands where it stopped
//   player.seek(tick)                   where it stands from now on (while playing: goes on from there)
//   player.tick(), player.seconds()     where the playing is
//   player.playing
//   player.setGains({ key: gain })      the gain of every track, 0..1 (a key not given: 0)
//   player.setVolume(level)             the listener's volume, 0..1 (USUAL_VOLUME: the sound as it is made)
//   player.state                        { sound: the sound play() uses ('soundfont' once it is wanted and
//                                       loaded, else 'synth'), loading: whether the SoundFont is being
//                                       loaded or its samples made ready, gains, volume,
//                                       begun: { key: notes begun since play() } }
//   player.onEnd                        called when the playing ran to the end (it stands at the beginning again)
//
//   synthVoice(ctx, into, pitch, velocity, begin, finish)   a note of the synthesizer into a node of
//                                       any context: { begin, gains, sources } (the player's own, and
//                                       the page test's, which renders it offline)
//   letGo(voice, now)                   a voice let go: let down from where it is, or never begun
//
// No AudioContext is made before the first play(): a browser wants a press of the user before
// sound. The SoundFont's samples are decoded without one (by an OfflineAudioContext, which a browser
// allows at any time), so that the SoundFont can be loaded in the background before anything is
// played.

import { firstAtOrAfter } from './geometry.js';
import { envelopeOf, parseSoundFont, samplesOf, voicesFor } from './soundfont.js';

const AHEAD = 0.35; // seconds scheduled ahead of the clock
const AHEAD_HIDDEN = 2.5; // the same while the page is hidden: a browser lets a hidden page's timers run once a second only
const EVERY = 60; // milliseconds between looks ahead
const ATTACK = 0.07, RELEASE = 0.14; // of a synthesizer's note, seconds (a sampled note is held as long at the least: soundfont.js, SHORTEST)
const TAIL = 0.6; // seconds the playing goes on past the end of the piece, while the last notes die away
const GLIDE = 0.02; // seconds: how fast a track's gain or the volume goes where it is set (so that it does not click)
export const USUAL_VOLUME = 0.7; // where the volume slider stands when nothing was chosen: the sound as it is made
// How loud a track stands before its own gain, and how bright the synthesizer is: where the String
// Emotizer's tracks stood with its curves at the values it played "without CC" (E 100, M 84).
const LEVEL = 0.36;
const CUTOFF = 2400; // hertz
// How loud a sample is played before what the SoundFont takes from it (voice.attenuation). A sample
// at 0.5 with nothing taken stands about where the synthesizer does; the standard's velocity-to-
// loudness, at its 960 centibels, takes 40 * log10(127 / 100) = 4.2 dB from a note of velocity 100,
// which this gives back, so that such a note still stands there, louder notes above it, softer ones
// below. A SoundFont that sets less takes less: the strings of the one shipped (800 centibels) take
// 3.5 dB at velocity 100, so they stand 0.7 dB above where they were.
const SAMPLE_LEVEL = 0.5 * (127 / 100) ** 2;
const BANK = 0; // the SoundFont's General MIDI presets

function impulse(ctx, seconds) {
  // A room: noise that dies away, made once.
  const length = Math.round(ctx.sampleRate * seconds);
  const buffer = ctx.createBuffer(2, length, ctx.sampleRate);
  for (let channel = 0; channel < 2; channel++) {
    const data = buffer.getChannelData(channel);
    for (let i = 0; i < length; i++) data[i] = (Math.random() * 2 - 1) * (1 - i / length) ** 3;
  }
  return buffer;
}

class Player {
  constructor() {
    this.ctx = null;
    this.playing = false;
    this.state = { sound: 'synth', loading: false, gains: {}, volume: USUAL_VOLUME, begun: {} };
    this.wanted = 'synth';
    this.font = null; // the SoundFont as it is read (soundfont.js)
    this.fontBytes = null;
    this.fontReady = false; // read, and its first samples ready
    this.buffers = new Map(); // the SoundFont's samples that were made ready, by their place in the font
    this.decoding = new Map(); // ... and the promises of those being made ready
    this.decoders = new Map(); // sample rate -> the OfflineAudioContext that decodes samples of that rate
    this.works = 0; // how many loadings and preparings run
    this.tracks = [];
    this.tempo = null;
    this.end = 0; // seconds of the piece at which the playing ends by itself
    this.from = 0; // seconds of the piece at which the playing began, or stands while stopped
    this.chains = [];
    this.onEnd = () => {};
    // A page that is hidden has its timers slowed: what is coming is looked at once more as it goes.
    document.addEventListener('visibilitychange', () => this._look());
  }

  // The audio context and what every chain plays into, made at the first use.
  _context() {
    if (!this.ctx) {
      this.ctx = new AudioContext();
      this.out = this.ctx.createDynamicsCompressor();
      const master = this.ctx.createGain();
      master.gain.value = 0.3;
      const room = this.ctx.createConvolver();
      room.buffer = impulse(this.ctx, 1.9);
      const wet = this.ctx.createGain();
      wet.gain.value = 0.22;
      this.volume = this.ctx.createGain(); // the listener's own volume, after everything
      this.volume.gain.value = (this.state.volume / USUAL_VOLUME) ** 2;
      this.volume.connect(this.ctx.destination);
      this.out.connect(master).connect(this.volume);
      this.out.connect(room).connect(wet).connect(this.volume);
    }
    this.ctx.resume();
    return this.ctx;
  }

  load(tracks, tempo, length) {
    this.tracks = tracks;
    this.tempo = tempo;
    this.end = tempo.seconds(length) + TAIL;
  }

  setSound(sound) {
    this.wanted = sound === 'soundfont' ? 'soundfont' : 'synth';
    this._showSound();
  }

  _showSound() {
    this.state.sound = this.wanted === 'soundfont' && this.fontReady ? 'soundfont' : 'synth';
  }

  get _sampled() {
    return this.state.sound === 'soundfont';
  }

  // Runs a loading or a preparing, with state.loading true while any runs.
  async _working(work) {
    this.works += 1;
    this.state.loading = true;
    try {
      return await work();
    } finally {
      this.works -= 1;
      this.state.loading = this.works > 0;
    }
  }

  async loadFont(bytes) {
    await this._working(async () => {
      try {
        const read = await bytes;
        this.font = parseSoundFont(read);
        this.fontBytes = read;
        await this._prepare(() => {});
        this.fontReady = true;
      } catch (error) {
        Object.assign(this, { font: null, fontBytes: null, fontReady: false });
        this.buffers.clear();
        this.decoding.clear();
        throw error;
      } finally {
        this._showSound();
      }
    });
  }

  async prepare(said = () => {}) {
    if (this.wanted !== 'soundfont' || !this.font) return;
    await this._prepare(said);
  }

  // The samples of the loaded tracks' presets that are not ready yet, made ready a few at a time
  // (with a preparing that runs already, what it makes ready is waited for, not made twice).
  async _prepare(said) {
    const missing = new Set();
    for (const track of this.tracks) {
      for (const place of samplesOf(this.font, BANK, track.program)) if (!this.buffers.has(place)) missing.add(place);
    }
    if (!missing.size) return;
    const places = [...missing];
    await this._working(async () => {
      for (let first = 0; first < places.length; first += 8) {
        said(first, places.length);
        await Promise.all(places.slice(first, first + 8).map((place) => this._ready(place)));
      }
    });
  }

  _ready(place) {
    if (!this.decoding.has(place)) {
      this.decoding.set(place, this._decode(place).then((buffer) => { this.buffers.set(place, buffer); }, (error) => {
        this.decoding.delete(place); // (asked again, it is tried again)
        throw error;
      }));
    }
    return this.decoding.get(place);
  }

  // A sample of the SoundFont as sound, at its own rate: an Ogg Vorbis stream decoded by the
  // browser, or 16-bit points.
  async _decode(place) {
    const sample = this.font.samples[place], [offset] = this.font.smpl;
    const rate = sample.rate >= 3000 && sample.rate <= 384000 ? sample.rate : 44100;
    if (this.font.compressed) {
      if (!this.decoders.has(rate)) this.decoders.set(rate, new OfflineAudioContext(1, 1, rate));
      return this.decoders.get(rate).decodeAudioData(this.fontBytes.slice(offset + sample.start, offset + sample.end));
    }
    const points = new Int16Array(this.fontBytes.slice(offset + 2 * sample.start, offset + 2 * sample.end));
    const buffer = new AudioBuffer({ length: Math.max(points.length, 1), sampleRate: rate });
    const data = buffer.getChannelData(0);
    for (let i = 0; i < points.length; i++) data[i] = points[i] / 32768;
    return buffer;
  }

  play(fromTick) {
    if (!this.tempo) return;
    this._halt();
    this._context();
    this.from = this.tempo.seconds(fromTick);
    this.startedAt = this.ctx.currentTime + 0.08;
    this.state.begun = {};
    this.chains = this.tracks.map((track) => this._chain(track));
    this.playing = true;
    this._look();
    this.timer = setInterval(() => this._look(), EVERY);
  }

  _chain(track) {
    const ctx = this.ctx;
    const gain = ctx.createGain();
    gain.gain.value = LEVEL * (this.state.gains[track.key] ?? 0);
    gain.connect(this.out);
    let input = gain;
    if (!this._sampled) {
      input = ctx.createBiquadFilter();
      input.type = 'lowpass';
      input.frequency.value = CUTOFF;
      input.Q.value = 0.6;
      input.connect(gain);
    }
    const chain = { key: track.key, notes: track.notes, preset: this._sampled ? [BANK, track.program] : null, input, gain, voices: new Set() };
    this.state.begun[track.key] = 0;
    chain.next = firstAtOrAfter(chain.notes, this.from);
    for (let i = 0; i < chain.next; i++) { // a note that is sounding where the playing begins
      if (chain.notes[i][1] > this.from + 0.05) this._voice(chain, chain.notes[i]);
    }
    return chain;
  }

  // A note begins to sound: with the synthesizer or with the SoundFont's samples. A voice is
  // {begin, gains, sources}: when it begins (seconds of the context), what is let down when the
  // playing stops, and what is stopped.
  _voice(chain, note) {
    const voice = chain.preset === null ? this._synthVoice(chain, note) : this._sampleVoice(chain, note);
    if (!voice.sources.length) return;
    chain.voices.add(voice);
    this.state.begun[chain.key] += 1;
    voice.sources[voice.sources.length - 1].onended = () => { // a note that is over lets go of everything it held
      for (const gain of voice.gains) gain.disconnect();
      chain.voices.delete(voice);
    };
  }

  _at(seconds) {
    return this.startedAt + (seconds - this.from);
  }

  _synthVoice(chain, [start, end, pitch, velocity]) {
    return synthVoice(this.ctx, chain.input, pitch, velocity, this._at(Math.max(start, this.from)), this._at(end));
  }

  // The SoundFont's samples for a note, each under its own envelope as the SoundFont says it
  // (soundfont.envelopeOf: let go when the note ends, wherever the envelope is), its gain 0 from the
  // moment it is made, as a synthesizer's note. How hard the note begins (its velocity) chooses the
  // sample layer, and by the SoundFont's modulators how loud it is (voice.attenuation) and how fast it
  // comes in.
  _sampleVoice(chain, [start, end, pitch, velocity]) {
    const ctx = this.ctx;
    const begin = this._at(Math.max(start, this.from)), finish = this._at(end);
    const hardness = Math.max(1, Math.min(127, Math.round(velocity)));
    const gains = [], sources = [];
    for (const voice of voicesFor(this.font, ...chain.preset, pitch, hardness)) {
      const buffer = this.buffers.get(voice.sample);
      if (!buffer) continue;
      const sample = this.font.samples[voice.sample];
      const source = ctx.createBufferSource();
      source.buffer = buffer;
      source.playbackRate.value = 2 ** (voice.cents / 1200);
      if (voice.loops) {
        source.loop = true;
        source.loopStart = voice.loopStart / sample.rate;
        source.loopEnd = voice.loopEnd / sample.rate;
      }
      const gain = ctx.createGain(), pan = ctx.createStereoPanner();
      gain.gain.value = 0;
      pan.pan.value = voice.pan;
      const envelope = envelopeOf(voice, SAMPLE_LEVEL * 10 ** (-voice.attenuation / 20), begin, finish);
      for (const [how, level, at, constant] of envelope.points) {
        if (how === 'set') gain.gain.setValueAtTime(level, at);
        else if (how === 'line') gain.gain.linearRampToValueAtTime(level, at);
        else gain.gain.setTargetAtTime(level, at, constant);
      }
      source.connect(gain).connect(pan).connect(chain.input);
      source.start(begin, Math.min(voice.start / sample.rate, Math.max(buffer.duration - 0.01, 0)));
      source.stop(envelope.stop);
      gains.push(gain);
      sources.push(source);
    }
    return { begin, gains, sources };
  }

  _look() {
    if (!this.playing) return;
    const now = this.seconds();
    const until = now + (document.hidden ? AHEAD_HIDDEN : AHEAD);
    for (const chain of this.chains) {
      while (chain.next < chain.notes.length && chain.notes[chain.next][0] < until) this._voice(chain, chain.notes[chain.next++]);
    }
    if (now > this.end) {
      this._halt();
      this.from = 0;
      this.onEnd();
    }
  }

  seconds() {
    if (!this.playing) return this.from;
    return this.from + Math.max(0, this.ctx.currentTime - this.startedAt);
  }

  tick() {
    return this.tempo ? this.tempo.ticks(this.seconds()) : 0;
  }

  seek(tick) {
    if (this.playing) this.play(tick);
    else this.from = this.tempo ? this.tempo.seconds(tick) : 0;
  }

  setGains(gains) {
    this.state.gains = { ...gains };
    if (!this.playing) return;
    const now = this.ctx.currentTime;
    for (const chain of this.chains) chain.gain.gain.setTargetAtTime(LEVEL * (gains[chain.key] ?? 0), now, GLIDE);
  }

  setVolume(level) {
    this.state.volume = level;
    if (this.volume) this.volume.gain.setTargetAtTime((level / USUAL_VOLUME) ** 2, this.ctx.currentTime, GLIDE);
  }

  stop() {
    if (!this.playing) return;
    this.from = this.seconds();
    this._halt();
  }

  // The playing ends where it is: every voice let down from where it is (not from the note's full
  // level), the chains let go of a moment later.
  _halt() {
    if (!this.playing) return;
    this.playing = false;
    clearInterval(this.timer);
    const now = this.ctx.currentTime;
    for (const chain of this.chains) {
      for (const voice of chain.voices) letGo(voice, now);
      setTimeout(() => chain.gain.disconnect(), 400);
    }
    this.chains = [];
  }
}

// A note of the synthesizer into `into` (a node of `ctx`), sounding from `begin` to `finish`
// (seconds of ctx): { begin, gains, sources }. Its envelope is 0 until it begins (a gain is 1 when
// made), so that a voice let go before it begins (letGo) is never heard.
export function synthVoice(ctx, into, pitch, velocity, begin, finish) {
  const envelope = ctx.createGain();
  envelope.gain.value = 0;
  const level = 0.11 * (0.55 + (0.45 * velocity) / 127);
  envelope.gain.setValueAtTime(0, begin);
  envelope.gain.linearRampToValueAtTime(level, begin + ATTACK);
  envelope.gain.setValueAtTime(level, Math.max(finish, begin + ATTACK));
  envelope.gain.linearRampToValueAtTime(0, Math.max(finish, begin + ATTACK) + RELEASE);
  envelope.connect(into);
  const oscillators = [-6, 7].map((cents) => {
    const oscillator = ctx.createOscillator();
    oscillator.type = 'sawtooth';
    oscillator.frequency.value = 440 * 2 ** ((pitch - 69) / 12);
    oscillator.detune.value = cents;
    oscillator.connect(envelope);
    oscillator.start(begin);
    oscillator.stop(Math.max(finish, begin + ATTACK) + RELEASE + 0.02);
    return oscillator;
  });
  return { begin, gains: [envelope], sources: oscillators };
}

// A voice let go at `now` (seconds of its context): one that sounds is held where it is and let down
// from there (not from the note's full level); one that has not begun never begins.
export function letGo(voice, now) {
  for (const param of voice.gains.map((gain) => gain.gain)) {
    if (param.cancelAndHoldAtTime) param.cancelAndHoldAtTime(now);
    else { const held = param.value; param.cancelScheduledValues(now); param.setValueAtTime(held, now); }
    param.setTargetAtTime(0, now, 0.03);
  }
  for (const source of voice.sources) source.stop(voice.begin > now ? now : now + 0.2);
}

export function createPlayer() {
  return new Player();
}
