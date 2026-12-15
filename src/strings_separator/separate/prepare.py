"""The notes the engine computes with: every note that plays, how long the computation takes it
to sound, and which notes begin together as one chord.

All of it is for the computation only; the notes of the file are never changed.

1. A note sounds as long as it is written. With the pedal toggle on, a note whose end falls while
   the pedal of its own track is down (CC64 at 64 or more) sounds until the pedal is lifted (to
   the end of the piece when it never is), or until the same key of the same track is struck again
   before that.
2. Legato: a later note that begins at t while an earlier note (start s, end e of rule 1) still
   sounds ends the earlier note at t when the overlap e - t is at most LEGATO_SHARE of e - s and
   either shorter than LEGATO_FREE seconds, or shorter than LEGATO_MOST seconds with the later note
   going on after e (to its own end of rule 1) for longer than the overlap. A time on one of these
   three bounds, within _EDGE, counts as neither shorter nor longer than it: an overlap of exactly
   LEGATO_MOST is never legato, a later note that goes on exactly as long as the overlap does not
   outlast it, and an overlap of exactly LEGATO_FREE is legato only by the second clause. The first
   later note, by start, that fits decides.
3. A chord: the notes that begin within CHORD_WINDOW seconds of a chord's first note.

`prepared` gives the same in the form an engine that reads the whole piece wants: the notes, the
chords as indices into them, and the seconds each note begins and is held to. It can leave some of the
notes that play out (`without`): the others are then as the document without those notes would have
them (by rules 1 to 3, a note struck again under the pedal no longer ending the one before it, the
chords begun anew), which notes play staying as the whole document decides it (`project.playing`). The
trained network reads a piece so, without the notes the hand took off the string tracks
(`model.scores`, `Prepared.without`).
"""

from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Collection, Sequence

from ..midi_io import Document, Event, Note
from ..project import NoteId, ProjectState, playing, split_note_id

CHORD_WINDOW = 0.05  # seconds
LEGATO_SHARE = 0.5  # of the earlier note's length
# Measured on the validation sketches and on three files played by hand: in real playing a note
# overlaps the next of its own part by up to 0.25 s (about a sixth of the overlaps are over 0.10 s),
# while in exactly written parts the notes of two different parts that overlap this much mostly end
# together, which the outlast condition tells apart. An overlap shorter than LEGATO_FREE (seconds)
# is a hand's legato whatever follows; only one shorter than LEGATO_MOST can be legato at all. To be
# measured again on more played sketches.
LEGATO_FREE = 0.10
LEGATO_MOST = 0.25
# Seconds within which a time counts as on a bound of legato, and so as neither shorter nor longer
# than it. A time exactly on a bound is written, not played (a hand never overlaps two notes by
# exactly 0.1 s), and two written notes that overlap are mostly two parts: so the bound itself is
# on the side of "not legato". The tempo map's seconds are floats, and a time exact in ticks lands
# a hair above its bound at some places of a piece and a hair below at others; with the tolerance
# one written figure is decided alike wherever it falls.
_EDGE = 1e-9

_SUSTAIN = 64  # the controller number of the sustain pedal
_DOWN = 64  # a pedal value from this up holds the notes


@dataclass(frozen=True)
class Sounding:
    """A note that plays, in ticks: `start` and `end` as written, `until` the end the
    computation takes it to sound to (rule 2), `held` the end of rule 1 (the pedal's, when the
    toggle is on). `source` is the id of its track; `velocity` is the note's own."""

    id: NoteId
    source: str
    pitch: int
    start: int
    end: int
    until: int
    held: int
    velocity: int


@dataclass(frozen=True)
class Prepared:
    """The notes of `sounding` in the order of `chords` flattened, `chords` as indices into
    `notes` (each from the highest note down), and for each note the seconds it begins (`starts`)
    and is held to (`ends`, of `held`). `doc` and `state` are what `prepared` made it of (None when
    it was put together otherwise), kept so that it can be made again without some of its notes
    (`without`); they are no part of what it is or of what two of them are equal by."""

    notes: tuple[Sounding, ...]
    chords: tuple[tuple[int, ...], ...]
    starts: tuple[float, ...]
    ends: tuple[float, ...]
    doc: Document | None = field(default=None, repr=False, compare=False)
    state: ProjectState | None = field(default=None, repr=False, compare=False)

    def legato(self, earlier: int, later: int) -> bool:
        """The whole rule 2 for two of the notes, by index: whether `later` begins while `earlier`
        sounds (after its start, before its held end) and is legato with it."""
        a, b = self.notes[earlier], self.notes[later]
        return _legato_pair(a.start, a.held, b.start, self.ends[earlier], self.ends[later], self.starts[later])

    def without(self, ids: Collection[NoteId]) -> "Prepared":
        """The piece prepared again from the same document and state, without the notes `ids`
        (`prepared`'s `without`): every other note as the document without those notes has it.
        ValueError when it was not made by `prepared`."""
        if self.doc is None or self.state is None:
            raise ValueError("the notes were not prepared from a document: they cannot be prepared again")
        return prepared(self.doc, self.state, without=ids)


def sounding(doc: Document, state: ProjectState, *, without: Collection[NoteId] = ()) -> list[Sounding]:
    """The notes that play, by start; of one start in the order `playing` gives them. Those of
    `without` are left out, and the others are worked out as if those were not in the document."""
    gone = frozenset(without)
    played = [(id, split_note_id(id)[0], note) for id, note in playing(doc, state) if id not in gone]
    if state.pedal:
        held = _pedalled(doc, played)
    else:
        held = [note.tick + note.dur for _, _, note in played]
    until = _legato(doc, [note.tick for _, _, note in played], held)
    notes = [Sounding(id, source, note.pitch, note.tick, note.tick + note.dur, end, held_to, note.vel)
             for (id, source, note), end, held_to in zip(played, until, held)]
    return sorted(notes, key=lambda note: note.start)  # stable: of one start, as they play


def prepared(doc: Document, state: ProjectState, *, without: Collection[NoteId] = ()) -> Prepared:
    """The notes that play, their chords and their times in seconds, for an engine that reads the
    whole piece; without the notes `without`, the others as the document without them has them
    (see the head of the module)."""
    groups = chords(doc, sounding(doc, state, without=without))
    notes = tuple(note for group in groups for note in group)
    chosen, at = [], 0
    for group in groups:
        chosen.append(tuple(range(at, at + len(group))))
        at += len(group)
    return Prepared(notes, tuple(chosen), tuple(doc.tempo.seconds([note.start for note in notes]).tolist()),
                    tuple(doc.tempo.seconds([note.held for note in notes]).tolist()), doc, state)


def legato_pair(end: float, later_start: float, later_end: float) -> bool:
    """The part of rule 2 that is measured in seconds, for one pair: whether the overlap of a note
    held to `end` with a later note that begins at `later_start` and goes on to `later_end` is
    legato by the three bounds. Only that part: the later note must also begin while the earlier
    one sounds, within LEGATO_SHARE of its length; `Prepared.legato` asks the whole rule."""
    overlap, outlast = end - later_start, later_end - end
    return overlap < LEGATO_FREE - _EDGE or (overlap < LEGATO_MOST - _EDGE and outlast > overlap + _EDGE)


def _legato_pair(start: int, held: int, later_start: int, end: float, later_end: float, later_at: float) -> bool:
    """The whole of rule 2 for one pair: ticks for the order and the share of the earlier note's own
    length (a change of tempo inside a note must not move it), seconds (`end`, `later_end` of the
    held ends, `later_at` the later start) for `legato_pair`."""
    return (start < later_start < held and later_start >= held - LEGATO_SHARE * (held - start)
            and legato_pair(end, later_at, later_end))


def chords(doc: Document, notes: Sequence[Sounding]) -> list[list[Sounding]]:
    """The notes as chords, in time; inside a chord from the highest down (of one pitch in the
    order given)."""
    ordered = sorted(notes, key=lambda note: note.start)
    groups: list[list[Sounding]] = []
    first = 0.0
    for note, at in zip(ordered, doc.tempo.seconds([note.start for note in ordered]).tolist()):
        if groups and at - first <= CHORD_WINDOW:
            groups[-1].append(note)
        else:
            groups.append([note])
            first = at
    return [sorted(group, key=lambda note: -note.pitch) for group in groups]


def _down(events: Sequence[Event], length: int) -> tuple[list[int], list[int]]:
    """The stretches in which a pedal is down, [down, up) each, as two lists in order. The value
    an event sets holds until the next event; one never lifted holds to `length`."""
    downs, ups = [], []
    for tick, value in events:
        if value >= _DOWN and len(downs) == len(ups):
            downs.append(tick)
        elif value < _DOWN and len(downs) > len(ups):
            ups.append(tick)
    if len(downs) > len(ups):
        ups.append(length)
    return downs, ups


def _pedalled(doc: Document, played: list[tuple[NoteId, str, Note]]) -> list[int]:
    """Rule 1 with the pedal toggle on: where each note stops sounding."""
    pedals = {track.id: _down(track.cc.get(_SUSTAIN, ()), doc.length) for track in doc.tracks}
    struck = defaultdict(list)  # (source, pitch) -> the starts of its notes, in order
    for _, source, note in played:
        struck[source, note.pitch].append(note.tick)
    for starts in struck.values():
        starts.sort()
    out = []
    for _, source, note in played:
        end = note.tick + note.dur
        downs, ups = pedals[source]
        at = bisect_right(downs, end) - 1  # the last stretch that begins by the end
        if at < 0 or end >= ups[at]:
            out.append(end)
            continue
        starts = struck[source, note.pitch]
        again = bisect_left(starts, end)  # the same key struck again from the end on
        out.append(min(ups[at], starts[again]) if again < len(starts) else ups[at])
    return out


def _legato(doc: Document, starts_of: list[int], until: list[int]) -> list[int]:
    """Rule 2: each note's end shortened to the first later note it is legato with. Notes are
    given by their starts and their ends of rule 1."""
    order = sorted(range(len(starts_of)), key=lambda k: starts_of[k])  # stable, as `sounding` sorts
    starts = [starts_of[k] for k in order]
    seconds = doc.tempo.seconds(starts).tolist()
    ends_at = doc.tempo.seconds([until[k] for k in order]).tolist()  # a later note outlasts by these
    out = []
    for start, end, end_at in zip(starts_of, until, doc.tempo.seconds(until).tolist()):
        after = bisect_right(starts, start)  # the later notes that begin while it sounds
        before = bisect_left(starts, end)
        # The overlap shrinks as a later note begins later. The walk begins at the first one within
        # the share (exact, in ticks) and within LEGATO_MOST and _EDGE more, so that it leaves out
        # none the comparisons below would take; they decide, in order (the outlast condition is
        # not monotone).
        within_share = bisect_left(starts, end - LEGATO_SHARE * (end - start), after, before)
        within_most = bisect_left(seconds, end_at - LEGATO_MOST - _EDGE, after, before)
        until_at = end
        for j in range(max(within_share, within_most), before):
            if _legato_pair(start, end, starts[j], end_at, ends_at[j], seconds[j]):
                until_at = starts[j]
                break
        out.append(until_at)
    return out
