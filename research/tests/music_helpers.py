"""MIDI files with notes made up here, or another version of a file's notes, for the guard's tests."""

import random
from pathlib import Path

import mido


def write_midi(path: Path, parts, *, ppq=480, tempo=500_000) -> Path:
    """A format 1 file with a track for each part, each part a list of (tick, length, pitch), at one tempo
    (microseconds a quarter note: 120 beats a minute unless said)."""
    file = mido.MidiFile(type=1, ticks_per_beat=ppq)
    file.tracks.append(mido.MidiTrack([mido.MetaMessage("set_tempo", tempo=tempo)]))
    for number, notes in enumerate(parts):
        events = []
        for tick, length, pitch in notes:
            events.append((tick, 1, mido.Message("note_on", channel=number % 9, note=pitch, velocity=80)))
            events.append((tick + length, 0, mido.Message("note_off", channel=number % 9, note=pitch, velocity=0)))
        track, now = mido.MidiTrack([mido.MetaMessage("track_name", name=f"Part {number + 1}")]), 0
        for at, _, message in sorted(events, key=lambda event: (event[0], event[1], event[2].note)):
            track.append(message.copy(time=at - now))
            now = at
        file.tracks.append(track)
    path.parent.mkdir(parents=True, exist_ok=True)
    file.save(path)
    return path


def made_up(seed: int, parts=3, notes=240):
    """A work no one wrote: parts of wandering steps and rhythms, the same for one seed."""
    rng = random.Random(seed)
    made = []
    for part in range(parts):
        tick, pitch, line = 0, 60 + 7 * part, []
        for _ in range(notes):
            length = rng.choice((120, 240, 240, 360, 480, 960))
            line.append((tick, length, pitch))
            tick += length
            pitch = max(36, min(96, pitch + rng.choice((-7, -5, -4, -3, -2, -1, 1, 2, 3, 4, 5, 7, 12, -12))))
        made.append(line)
    return made


def parts_of(doc):
    return [[(note.tick, note.dur, note.pitch) for note in track.notes] for track in doc.tracks if track.notes]


def arranged(parts, *, shift, drop=None, double=None, stretch=1):
    """Another version of the same notes: transposed, its ticks stretched, a part left out or doubled an octave up."""
    moved = [[(tick * stretch, length * stretch, min(127, max(0, pitch + shift))) for tick, length, pitch in part]
             for part in parts]
    if double is not None:
        moved.append([(tick, length, min(127, pitch + 12)) for tick, length, pitch in moved[double]])
    if drop is not None:
        moved.pop(drop)
    return moved


def played(parts, *, ppq, tempo, noise, overlap, seed):
    """The parts as a hand plays them: each onset moved by a normal amount of `noise` milliseconds (its standard
    deviation), and each note that the next one follows (within 50 ms of its end) held over into it by up to
    `overlap` milliseconds."""
    rng = random.Random(seed)
    per_ms = ppq * 1000 / tempo  # ticks a millisecond

    def ticks(ms):
        return round(ms * per_ms)

    moved = []
    for part in parts:
        notes = sorted(part)
        line = []
        for place, (tick, length, pitch) in enumerate(notes):
            start = max(0, tick + ticks(rng.gauss(0, noise)))
            end = start + length
            if place + 1 < len(notes) and 0 <= notes[place + 1][0] - (tick + length) < ticks(50):
                end = notes[place + 1][0] + ticks(rng.uniform(0, overlap))
            line.append((start, max(1, end - start), pitch))
        moved.append(sorted(line))
    return moved


def lumped(parts, *, ppq, tempo, jitter, seed):
    """All the parts in one track, as one hand plays them all: each onset moved by up to `jitter` milliseconds."""
    rng = random.Random(seed)
    per_ms = ppq * 1000 / tempo
    return [sorted((max(0, tick + round(rng.uniform(-jitter, jitter) * per_ms)), length, pitch)
                   for part in parts for tick, length, pitch in part)]
