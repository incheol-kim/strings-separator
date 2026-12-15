"""The network's input: a row of numbers for every note that plays, in the order of `Prepared.notes`. Training and
the program make it with these functions alone, so that a note gives the same row in both, to the bit.

The columns (`FEATURES`, in this order; version `FEATURES_VERSION`). Times are seconds of the tempo map; "a
hundredth" is 10 ms.

- pitch: (pitch - 60) / 12, octaves from middle C.
- gap: log1p of the hundredths from the start of the chord before to the start of the note's chord (a chord begins
  with its first note in time); 0 in the first chord. Every note of a chord has its chord's.
- held: log1p of the hundredths the note is held, from its start to its held end (`Sounding.held`: the pedal's, when
  the toggle is on), whatever a later note ends by legato.
- chord: the notes of its chord, / 4.
- from_top, from_bottom: its place in its chord counted from the highest note and from the lowest (0 for that note
  itself), / 4. Of two notes of one pitch in a chord, the one `Prepared` puts first is the upper.
- above, none_above: the semitones up to the next note of its chord above it, / 12, and 0; for the highest note 0
  and 1. below, none_below: the same down to the next note below.
- sounding: the notes of the chords before its own still held at its start (a note held to the tick it begins at is
  not), / 4.
- formation_vn1 ... formation_cb: 1 for each string instrument a target track has (the targets that are not other),
  else 0; the same in every row.
- known_vn1 ... known_cb, unknown: what is known of the note's instrument (`known`), and 1 when nothing is.

A note's velocity is left out: the training data comes from scores, where a note's velocity means nothing.

A long piece is cut into windows (`spans`) by one rule for training and for the program's model, so that the model
always reads a piece as it was trained to.

The program does not give the network a note fixed by hand onto no string track (deleted by hand, or put on other
alone): it makes the input of the piece as the document without those notes is prepared (`model.scores`,
`Prepared.without`), with these same functions, and a note's candidates are then counted among the notes it gives
(`model.Scores.candidate`). Training has no such notes.
"""

import numpy as np

from ..instruments import STRINGS
from ..project import ProjectState
from .prepare import Prepared

# The version of the input. A model was trained on one version; a model of another does not fit the program.
FEATURES_VERSION = 1
FEATURES: tuple[str, ...] = ("pitch", "gap", "held", "chord", "from_top", "from_bottom", "above", "none_above",
                             "below", "none_below", "sounding", *(f"formation_{i}" for i in STRINGS),
                             *(f"known_{i}" for i in STRINGS), "unknown")

# A note's link candidates, the notes a link into it may come from: the CANDIDATES notes before it in the input (the
# order of `Prepared.notes`). Note a is at place x - 1 - a among those of note x (0 the note just before it). Training
# and the program's model both number them by `candidate_place`, the program by the places in what the network read
# (`model.Scores.candidate`).
CANDIDATES = 48

# The windows a long piece is read in, by training and by the program's model (`spans`).
WINDOW = 2048  # notes in a window, its context on both sides included
CONTEXT = 64  # notes on each side of a window's inner part that are there only for what they tell the inner ones
# (at least CANDIDATES, so that every inner note has all its candidates in its window)

_HUNDREDTH = 0.01  # seconds: the unit times are counted in before log1p
_COUNT = 4  # notes: the unit counts and places are given in
_OCTAVE = 12  # semitones: the unit pitches and distances are given in
_MIDDLE_C = 60


def features(prep: Prepared, state: ProjectState) -> np.ndarray:
    """The input of every note of `prep`: [len(prep.notes), len(FEATURES)], float32, in the order of `prep.notes`.
    It reads of `state` only the targets and what `known` reads."""
    n = len(prep.notes)
    rows = np.zeros((n, len(FEATURES)), dtype=np.float64)
    if n:
        pitch = np.array([note.pitch for note in prep.notes], dtype=np.float64)
        starts = np.array(prep.starts, dtype=np.float64)
        ends = np.array(prep.ends, dtype=np.float64)
        sizes = np.array([len(chord) for chord in prep.chords], dtype=np.int64)
        firsts = np.cumsum(sizes) - sizes  # where each chord begins in `prep.notes`
        chord_of = np.repeat(np.arange(len(sizes)), sizes)
        first, size = firsts[chord_of], sizes[chord_of]
        place = np.arange(n) - first
        begins = np.minimum.reduceat(starts, firsts)  # each chord's start
        gaps = np.concatenate([[0.0], np.diff(begins)])
        top, bottom = place == 0, place == size - 1
        above = np.where(top, 0.0, np.roll(pitch, 1) - pitch)  # the note before it in its chord is the next above
        below = np.where(bottom, 0.0, pitch - np.roll(pitch, -1))
        columns = {"pitch": (pitch - _MIDDLE_C) / _OCTAVE,
                   "gap": np.log1p(gaps / _HUNDREDTH)[chord_of],
                   "held": np.log1p(np.maximum(ends - starts, 0.0) / _HUNDREDTH),
                   "chord": size / _COUNT, "from_top": place / _COUNT, "from_bottom": (size - 1 - place) / _COUNT,
                   "above": above / _OCTAVE, "none_above": top, "below": below / _OCTAVE, "none_below": bottom,
                   "sounding": _sounding(prep, firsts) / _COUNT}
        for name, values in columns.items():
            rows[:, FEATURES.index(name)] = values
        have = {target.instrument for target in state.targets}
        for instrument in STRINGS:
            rows[:, FEATURES.index(f"formation_{instrument}")] = instrument in have
        given = known(prep, state)
        rows[:, FEATURES.index(f"known_{STRINGS[0]}"):FEATURES.index("unknown")] = given
        rows[:, FEATURES.index("unknown")] = ~given.any(axis=1)
    return rows.astype(np.float32)


def candidate_place(x: int, a: int) -> int | None:
    """The place of note `a` among the link candidates of note `x` (both indices into the input, the notes of the
    `Prepared` it was made of), or None when it is none of them: not before x, or more than CANDIDATES notes before
    it."""
    place = x - 1 - a
    return place if a >= 0 and 0 <= place < CANDIDATES else None


def spans(n: int, size: int = WINDOW, context: int = CONTEXT) -> list[tuple[int, int, int, int]]:
    """The windows a piece of n notes is cut into, as (begin, end, inner begin, inner end): a piece of `size` notes
    or fewer is one window, all of it inner; a longer one is cut into windows of exactly `size` notes whose inner
    parts follow one another from its first note to its last, each with `context` notes after it (but the last) and
    at least `context` before it (but the first): the first window begins at the first note, each next one `context`
    notes before the end of the inner part before it, and the last ends at the last note (so it may have more
    context before). Training counts the inner notes of each window only; the program takes each note's numbers from
    the window where it is inner."""
    if n <= size:
        return [(0, n, 0, n)] if n else []
    found, begin, inner = [], 0, 0
    while begin + size < n:
        found.append((begin, begin + size, inner, begin + size - context))
        inner = begin + size - context
        begin = inner - context
    return [*found, (n - size, n, inner, n)]


def known(prep: Prepared, state: ProjectState) -> np.ndarray:
    """What is known of each note's instrument: [len(prep.notes), 5] of 0 and 1, float32, the columns in the order of
    `STRINGS`. A note fixed by hand gives the instruments of the targets it was put on (none for a note deleted by
    hand, or put on other; the program's model reads no such note, `model.scores`); any other note, the instrument
    its source is set to when that is not other (a pinned source); else nothing."""
    out = np.zeros((len(prep.notes), len(STRINGS)), dtype=np.float32)
    instrument_of = {target.id: target.instrument for target in state.targets}
    for row, note in enumerate(prep.notes):
        if note.id in state.manual:
            given = {instrument_of.get(target) for target in state.manual[note.id]}
        else:
            given = {state.sources[note.source].instrument}
        for column, instrument in enumerate(STRINGS):
            if instrument in given:
                out[row, column] = 1
    return out


def _sounding(prep: Prepared, firsts: np.ndarray) -> np.ndarray:
    """For each note, how many notes of the chords before its own are held past its start, in ticks: those before
    its chord's first note, less those of them held to its start or before. A note of a later chord begins after
    every note of this chord (`prepare.chords`) and so is never held to one's start; of this chord's notes those held
    to the start are counted apart."""
    notes = prep.notes
    start = np.array([note.start for note in notes], dtype=np.int64)
    held = np.array([note.held for note in notes], dtype=np.int64)
    ended = np.searchsorted(np.sort(held), start, side="right")  # notes of any chord held to the start or before
    own = np.array([sum(notes[y].held <= notes[x].start for y in chord) for chord in prep.chords for x in chord],
                   dtype=np.int64)
    first = np.repeat(firsts, [len(chord) for chord in prep.chords])
    return (first - (ended - own)).astype(np.float64)
