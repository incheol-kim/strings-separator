"""Sketches: a piece whose parts are in tracks of their own, merged into one or two tracks as
somebody would play them on a keyboard, with the tracks of the original each note came from.

The program is tried on sketches: it separates one, and its result is compared with the answer.
"""

import io
import math
import random
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass, replace
from typing import Mapping, Sequence

import mido

from .instruments import STRINGS
from .meter import bar_ticks
from .midi_io import _FIFTHS, _RELATIVE_MAJOR, Document, Note, parse_midi
from .project import NoteId, note_id, split_note_id
from .tempo import TempoMap

# The sketch tracks of each layout, with the instruments whose parts each holds.
_LAYOUTS = {"one": {"Sketch": STRINGS},
            "two": {"Sketch upper": ("vn1", "vn2"), "Sketch lower": ("va", "vc", "cb")}}

# How a humanised sketch is shaken (see `_shaken`).
_START_MS = 12
_LEGATO_GAP = 10  # ticks: a note its part follows within so many ticks of its end is held over or let go early
_OVERLAP_SHARE, _OVERLAP_MS, _DETACH_MS = 0.6, 60, 30
_VELOCITY = (80, 12, 30, 120)  # mean, standard deviation, lowest, highest
# How a note is held over with the played overlaps (`merge(..., overlaps="played")`), measured on a player's keyboard
# takes of string parts (one track a part). Of the consecutive notes of a part that overlap or leave a gap of at most
# 30 ms (the most a shaken note is let go early by), 244 of 267 overlap.
_PLAYED_SHARE = 0.91
# The overlaps of consecutive notes of a part in those takes, as first measured on 215 pairs: (more than, at most)
# milliseconds, and how many fell there (counted again on all 244 that overlap, each share is within two points of
# these). The two longer than 250 ms are cut to 250 ms, in the last range.
_PLAYED_MS = ((0, 10, 4), (10, 30, 23), (30, 60, 78), (60, 100, 70), (100, 250, 40))
# In those takes no overlap is more than 0.77 of the time from the note's start to the next note's start (most are a
# tenth of it or less), and none lasts past the next note's end: a played overlap is cut to both (`_held_within`).
_PLAYED_MOST = 0.77
OVERLAPS = ("short", "played")  # how a shaken note is held over: 0-60 ms in 60 %, or as measured above

_DRUM_CHANNEL = 9  # channel 10 for people


@dataclass(frozen=True)
class Sketch:
    midi: bytes
    truth: dict[NoteId, tuple[str, ...]]  # a note of the sketch (as parse_midi names it) -> the tracks that played it


@dataclass
class _Played:
    """A note of a sketch track while it is made: where it is, and the tracks of the original that play it."""

    tick: int
    dur: int
    pitch: int
    vel: int
    parts: tuple[str, ...]


def _key_name(fifths: int, minor: bool) -> str:
    """mido's name of a key: the inverse of what midi_io reads keys with."""
    major = next(name for name, place in _FIFTHS.items() if place == fifths)
    return next(tonic for tonic, of in _RELATIVE_MAJOR.items() if of == major) + "m" if minor else major


def _window(changes, start: int, end: int | None):
    """Changes as (tick, ...): the one in effect at `start` moved to tick 0, those after it up to `end`
    moved back by `start`."""
    before = [change for change in changes if change[0] <= start]
    after = [change for change in changes if start < change[0] and (end is None or change[0] < end)]
    return [(0, *change[1:]) for change in before[-1:]] + [(change[0] - start, *change[1:]) for change in after]


def _merged(notes: list[_Played], order: Mapping[str, int]) -> list[_Played]:
    """One keyboard's notes: of one pitch begun at one tick one note (the longer end, the louder velocity, the
    parts of both); a key struck again ends the note it was sounding at that moment."""
    at: dict[tuple[int, int], _Played] = {}
    for note in sorted(notes, key=lambda n: (n.tick, n.pitch, order[n.parts[0]])):
        same = at.get((note.tick, note.pitch))
        if same is None:
            at[(note.tick, note.pitch)] = _Played(note.tick, note.dur, note.pitch, note.vel, note.parts)
        else:
            same.dur, same.vel = max(same.dur, note.dur), max(same.vel, note.vel)
            same.parts = tuple(sorted(set(same.parts) | set(note.parts), key=order.__getitem__))
    merged = sorted(at.values(), key=lambda n: (n.tick, n.pitch))
    last: dict[int, _Played] = {}
    for note in merged:
        before = last.get(note.pitch)
        if before is not None and before.tick + before.dur > note.tick:
            before.dur = note.tick - before.tick
        last[note.pitch] = note
    return merged


def _played_ms(draw: float) -> float:
    """The milliseconds a note is held over with the played overlaps, of one draw in [0, 1): the measured overlaps as
    a distribution even within each of their ranges (one draw, so that the draws after it are the short shaking's)."""
    total = sum(count for _, _, count in _PLAYED_MS)
    at = draw * total
    for low, high, count in _PLAYED_MS:
        if at < count:
            return low + (high - low) * at / count
        at -= count
    return float(_PLAYED_MS[-1][1])  # only where the sums above round up


def _shaken(notes: list[_Played], onsets: Mapping[str, list[int]], tempo: TempoMap, rng: random.Random,
            limit: int | None, overlaps: str = "short") -> None:
    """Shakes one keyboard's notes as a person plays (in place). A start moves within ±12 ms and never
    before 0; a note the same part follows within 10 ticks of its end is held over into the next (with the
    short `overlaps` 60 %, by 0-60 ms; with the played ones 91 %, by as much as a player holds a note over:
    `_PLAYED_MS`, cut at the end to what a player's overlaps reach, `_held_within`) or let go early (by
    0-30 ms); every velocity is drawn anew. Of one pitch the notes keep their order, and one that would sound
    into the next is ended a tick before the next begins. So a key struck again starts at least two ticks after
    the strike before it, even when that takes it a little past 12 ms (the originals hold a few such strikes a
    tick apart). With a `limit` (the end of a range of bars) every note still begins before it and ends by it,
    a tick long at least: where a key is struck again so near the limit that the two ticks cannot be had before
    it, the two-tick spacing gives way (see below)."""
    seconds, ticks = tempo.seconds, tempo.ticks
    last_start: dict[int, int] = {}
    # With the played overlaps: each note its part follows, with the notes of its parts that begin where it is
    # followed (by the parts and ticks as written), for `_held_within`.
    following: list[tuple[_Played, list[_Played]]] = []
    beginning: dict[tuple[str, int], list[_Played]] = defaultdict(list)
    if overlaps == "played":
        for note in notes:
            for part in note.parts:
                beginning[part, note.tick].append(note)
    for note in notes:  # in the order of their starts, then pitches: the order of the draws
        now = seconds(note.tick)
        lowest = max(0, math.ceil(ticks(max(0.0, now - _START_MS / 1000))), last_start.get(note.pitch, -2) + 2)
        highest = math.floor(ticks(now + _START_MS / 1000))
        if limit is not None:
            highest = min(highest, limit - 1)
        drawn = round(ticks(now + rng.uniform(-_START_MS, _START_MS) / 1000))
        start = max(lowest, min(highest, drawn))  # lowest wins: a key struck again waits for the strike before
        end = note.tick + note.dur
        mean, deviation, low, high = _VELOCITY
        note.vel = min(high, max(low, round(rng.gauss(mean, deviation))))
        nexts = [(part, _next_onset(onsets[part], note.tick)) for part in note.parts]
        followed = [(part, onset) for part, onset in nexts if abs(onset - end) <= _LEGATO_GAP]
        end += start - note.tick
        if followed:  # the same draws with either overlaps: only how far a note is held over differs
            if overlaps == "short":
                held = rng.random() < _OVERLAP_SHARE
                change = rng.uniform(0, _OVERLAP_MS) if held else -rng.uniform(0, _DETACH_MS)
            else:
                held = rng.random() < _PLAYED_SHARE
                change = _played_ms(rng.random()) if held else -rng.uniform(0, _DETACH_MS)
                following.append((note, [later for at in followed for later in beginning[at]]))
            end = max(start + 1, round(ticks(seconds(end) + change / 1000)))
        if limit is not None:
            end = max(start, min(end, limit))
        note.tick, note.dur = start, end - start
        last_start[note.pitch] = start
    by_pitch = defaultdict(list)
    for note in notes:
        by_pitch[note.pitch].append(note)
    for same in by_pitch.values():
        same.sort(key=lambda n: n.tick)
        if limit is not None:
            # Waiting two ticks for the strike before can push a key struck again just before the limit to it
            # or past it. Then it begins on the last tick before the limit, and the strikes before it move back
            # just enough that each begins a tick before the next: there the two-tick spacing gives way, and
            # (below) a note ends where the next of its pitch begins. Elsewhere nothing moves here.
            latest = limit - 1
            for note in reversed(same):
                if note.tick > latest:
                    end = min(note.tick + note.dur, limit)
                    note.tick, note.dur = latest, end - latest
                latest = note.tick - 1
        for before, after in zip(same, same[1:]):
            if before.tick + before.dur >= after.tick:
                before.dur = max(1, after.tick - 1 - before.tick)
    _held_within(following, seconds, ticks)
    notes.sort(key=lambda n: (n.tick, n.pitch))


def _held_within(following: Sequence[tuple[_Played, Sequence[_Played]]], seconds, ticks) -> None:
    """Cuts the played overlaps to as far as a player's go (in place, where the notes now are): a note its part follows
    ends no later than `_PLAYED_MOST` of the time from its start to the next note's start past that start, and not
    after the next note ends (of several notes of its parts that begin there, every one). It is never cut short of
    the next note's start, and a next note that begins no later than the note sets no bound. The latest notes go
    first, so that a note is held against the next one as that one finally ends."""
    for note, later in reversed(following):
        begin, end = seconds(note.tick), note.tick + note.dur
        for after in later:
            if after.tick <= note.tick:
                continue
            at = seconds(after.tick)
            most = max(after.tick, math.floor(ticks(at + _PLAYED_MOST * (at - begin))))
            end = min(end, most, after.tick + after.dur)
        note.dur = end - note.tick


def _next_onset(onsets: list[int], tick: int) -> float:
    """The first onset after `tick` of a part (its onsets sorted), or infinity."""
    place = bisect_right(onsets, tick)
    return onsets[place] if place < len(onsets) else math.inf


def _chunk(name: str, notes, channel: int | None = None, program: int | None = None) -> mido.MidiTrack:
    """A track of the notes, all on `channel`, or each on its own (a kept track: the program reads the drum
    channel) when it is None; `program` at its start on every channel it uses."""
    # At one tick: the ends of notes first, then the beginnings, then the end of a note with no length.
    events, used = [], set()
    for note in notes:
        on_channel = note.channel if channel is None else channel
        used.add(on_channel)
        on = mido.Message("note_on", channel=on_channel, note=note.pitch, velocity=note.vel)
        off = mido.Message("note_off", channel=on_channel, note=note.pitch, velocity=0)
        events += [(note.tick, 1, note.pitch, on), (note.tick + note.dur, 0 if note.dur > 0 else 2, note.pitch, off)]
    track = mido.MidiTrack()
    if name:  # in UTF-8, which parse_midi reads first (mido writes text as Latin-1)
        track.append(mido.MetaMessage("track_name", name=name.encode("utf-8").decode("latin-1")))
    if program is not None:
        track += [mido.Message("program_change", channel=on_channel, program=program) for on_channel in sorted(used)]
    now = 0
    for tick, _, _, message in sorted(events, key=lambda e: e[:3]):
        track.append(message.copy(time=tick - now))
        now = tick
    track.append(mido.MetaMessage("end_of_track", time=0))
    return track


def _conductor(tempos, signatures, keys, length: int) -> mido.MidiTrack:
    events = [(tick, mido.MetaMessage("set_tempo", tempo=tempo)) for tick, tempo in tempos]
    events += [(tick, mido.MetaMessage("time_signature", numerator=numerator, denominator=denominator))
               for tick, numerator, denominator in signatures]
    events += [(tick, mido.MetaMessage("key_signature", key=_key_name(fifths, minor))) for tick, fifths, minor in keys]
    track, now = mido.MidiTrack(), 0
    for tick, message in sorted(events, key=lambda e: e[0]):  # stable: at one tick tempo, metre, key
        track.append(message.copy(time=tick - now))
        now = tick
    track.append(mido.MetaMessage("end_of_track", time=max(0, length - now)))
    return track


def merge(doc: Document, parts: Mapping[str, str], *, layout: str = "one", keep: Sequence[str] = (),
          bars: tuple[int, int] | None = None, human: int | None = None, overlaps: str = "short") -> Sketch:
    """A sketch of the document: the tracks of `parts` (track id -> vn1 ... cb) merged into one track
    "Sketch" (layout "one") or into "Sketch upper" (the violins) and "Sketch lower" (layout "two"), as
    one keyboard each plays them (see `_merged`); the tracks of `keep` after them, unmerged, with their
    name, program and notes only, each note on its channel of the original (the program chooses its
    source tracks by their channels, in a sketch as in the original); every other track left out. The
    sketch tracks take, in their order, the lowest channels no kept track uses, never the drums' 9, so
    that a player sounds them with no kept track's program. `bars` (first, last; from 1, the last
    included) takes the notes that begin in them, the first bar's start becoming tick 0 and what sounds
    past the last bar's end cut off, also after shaking. `human` is the seed with which the sketch is
    shaken as a person plays (see `_shaken`); the same seed gives the same bytes. `overlaps` says how far a
    shaken note is held over into the next of its part: "short" (0-60 ms, what every sketch was shaken with
    before the played overlaps were measured) or "played" (as a player holds notes over); without a seed it
    changes nothing. The file is format 1: tempo, time and key signatures in its first chunk, then the sketch
    tracks, then the kept tracks."""
    if layout not in _LAYOUTS:
        raise ValueError(f"layout must be one of {', '.join(_LAYOUTS)}, not {layout!r}")
    if overlaps not in OVERLAPS:
        raise ValueError(f"overlaps must be one of {', '.join(OVERLAPS)}, not {overlaps!r}")
    tracks = {track.id: track for track in doc.tracks}
    for id in [*parts, *keep]:
        if id not in tracks:
            raise ValueError(f"the document has no track {id!r}")
    if set(parts) & set(keep):
        raise ValueError("a track cannot be both merged and kept")
    if not set(parts.values()) <= set(STRINGS):
        raise ValueError(f"the instruments of the parts must be among {', '.join(STRINGS)}")

    start, end = 0, None
    if bars is not None:
        lines = bar_ticks(doc)
        first, last = bars
        if not 1 <= first <= last < len(lines):
            raise ValueError(f"bars must lie in 1..{len(lines) - 1}, the first not after the last")
        start, end = lines[first - 1], lines[last]
    length = doc.length if end is None else end - start

    def within(notes: Sequence[Note]) -> list[Note]:
        return [replace(n, tick=n.tick - start, dur=n.dur if end is None else min(n.dur, end - n.tick))
                for n in notes if start <= n.tick and (end is None or n.tick < end)]

    taken = {channel for track in doc.tracks if track.id in keep for channel in track.channels}
    free = [channel for channel in range(16) if channel != _DRUM_CHANNEL and channel not in taken]
    if len(free) < len(_LAYOUTS[layout]):
        raise ValueError("the kept tracks leave no channel free for the sketch tracks")

    tempos = _window(doc.tempo.changes, start, end)
    order = {track.id: place for place, track in enumerate(doc.tracks)}
    rng = random.Random(human) if human is not None else None
    tempo = TempoMap.of(doc.ppq, tempos)
    chunks, sketch_tracks = [], {}
    for place, (name, instruments) in enumerate(_LAYOUTS[layout].items()):
        notes, onsets = [], {}
        for id in sorted((id for id, instrument in parts.items() if instrument in instruments), key=order.__getitem__):
            own = [_Played(n.tick, n.dur, n.pitch, n.vel, (id,)) for n in within(tracks[id].notes)]
            notes += own
            onsets[id] = sorted({n.tick for n in own})
        played = _merged(notes, order)
        if rng is not None:
            _shaken(played, onsets, tempo, rng, None if end is None else length, overlaps)
        sketch_tracks[str(1 + place)] = {(n.tick, n.pitch): n.parts for n in played}
        chunks.append(_chunk(name, played, channel=free[place]))
    for track in doc.tracks:
        if track.id in keep:  # each note on its own channel, as in the original
            chunks.append(_chunk(track.name, within(track.notes), program=track.program))

    signatures, keys = _window(doc.time_sigs, start, end), _window(doc.key_sigs, start, end)
    file = mido.MidiFile(type=1, ticks_per_beat=doc.ppq)
    file.tracks += [_conductor(tempos, signatures, keys, length), *chunks]
    out = io.BytesIO()
    file.save(file=out)
    midi = out.getvalue()

    truth = {}
    for track in parse_midi(midi).tracks:  # the names the notes are read back with
        answers = sketch_tracks.get(track.id)
        if answers is not None:
            for index, note in enumerate(track.notes):
                truth[note_id(track.id, index)] = answers[(note.tick, note.pitch)]
    return Sketch(midi, truth)


def truth_to_json(sketch: Sketch, parts: Mapping[str, str]) -> dict:
    """{"parts": {original track id: instrument}, "tracks": {sketch track id: ["2", "2+3", ...]}}: for each
    note of a sketch track, in the order of its notes, the tracks that played it, joined by "+"."""
    tracks: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for id, played in sketch.truth.items():
        track_id, index = split_note_id(id)
        tracks[track_id].append((index, "+".join(played)))
    return {"parts": dict(parts),
            "tracks": {id: [answer for _, answer in sorted(tracks[id])] for id in sorted(tracks, key=int)}}


def truth_from_json(data: Mapping) -> tuple[dict[NoteId, tuple[str, ...]], dict[str, str]]:
    truth = {note_id(track_id, index): tuple(answer.split("+"))
             for track_id, answers in data["tracks"].items() for index, answer in enumerate(answers)}
    return truth, dict(data["parts"])


def sketches_of(doc: Document, entry: Mapping) -> dict[str, Sketch]:
    """The three sketches a test piece is tried on, from its entry of samples/sketches.json
    ({"parts": {...}, "keep": [...], "bars": [first, last] or null}): "one" (one track), "two" (upper and
    lower) and "human" (one track, shaken with the seed 1). The tool that writes them and the test that
    checks them both make them here."""
    settings = {"keep": entry.get("keep", ()), "bars": tuple(entry["bars"]) if entry.get("bars") else None}
    parts = entry["parts"]
    return {"one": merge(doc, parts, **settings),
            "two": merge(doc, parts, layout="two", **settings),
            "human": merge(doc, parts, human=1, **settings)}
