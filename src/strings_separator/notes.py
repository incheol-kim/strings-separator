"""Which notes of a track are music at all, whatever instrument plays it.

A MIDI file made in a DAW holds notes that are not to be heard as music: key switches (notes far
outside the instrument's range that tell a sample library which articulation to play), and a
note put at the very beginning of a track to hold its place in time. They stay in the file and
are saved as they came; the program leaves them out of everything it computes, draws as music
and plays.

The strings' range (`low`..`high`, MIDI note numbers the caller gives) is a condition: a track
usually holds several parts lumped together, so a sparse low line inside the range is music, and
only what lies wholly outside the range may be set aside. The rules:

1. A note without length is no music.
2. When no note is left inside the range, none of the rest is music (a track of key switches only).
3. The pitches a track uses are divided where more than an octave lies empty between them. The
   music is the group that has a note inside the range and sounds longest. Another group is no
   music only when all its notes are outside the range and it sounds for less than a small part
   of the music's time.
4. A note (or notes) at the very beginning that stands alone, lies an octave or more below
   everything that follows and is followed by a rest, holds the place: no music, when all of
   them are outside the range.
"""

from typing import Sequence

APART = 12  # semitones: more than this, empty, between the pitches a track uses divides them into groups
SMALL = 0.15  # a group apart from the music is no music when it sounds for less than this part of the music's time
AT_START = 1 / 8  # of a quarter note: a note that begins within this of the beginning is "at the beginning"
REST_AFTER = 1.0  # quarter notes of silence after it


def aside(notes: Sequence, ppq: int, low: int, high: int) -> frozenset[int]:
    """The places (in `notes`) of the notes that are no music. `notes` have tick, dur and pitch."""
    out = {place for place, note in enumerate(notes) if note.dur <= 0}
    live = [place for place in range(len(notes)) if place not in out]

    def inside(place: int) -> bool:
        return low <= notes[place].pitch <= high

    if not any(inside(place) for place in live):
        return frozenset(out | set(live))

    # Pitches apart from the music.
    pitches = sorted({notes[place].pitch for place in live})
    group_of, groups = {pitches[0]: 0}, 1
    for below, pitch in zip(pitches, pitches[1:]):
        groups += pitch - below > APART
        group_of[pitch] = groups - 1
    sounds = [0] * groups
    reaches = [False] * groups
    for place in live:
        group = group_of[notes[place].pitch]
        sounds[group] += notes[place].dur
        reaches[group] |= inside(place)
    music = max((group for group in range(groups) if reaches[group]), key=lambda group: sounds[group])
    out |= {place for place in live
            if not reaches[group_of[notes[place].pitch]] and sounds[group_of[notes[place].pitch]] < SMALL * sounds[music]}

    # A note at the very beginning that holds the place.
    rest = [place for place in live if place not in out]
    first = [place for place in rest if notes[place].tick < ppq * AT_START]
    later = [place for place in rest if notes[place].tick >= ppq * AT_START]
    if first and later and not any(inside(place) for place in first):
        below = max(notes[place].pitch for place in first) <= min(notes[place].pitch for place in later) - 12
        silence = min(notes[place].tick for place in later) - max(notes[place].tick + notes[place].dur for place in first)
        if below and silence >= ppq * REST_AFTER:
            out |= set(first)
    return frozenset(out)
