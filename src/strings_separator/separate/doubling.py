"""Doubling: where it is allowed, a track that rests plays a phrase of another track along with it.

The search puts every note that finds a seat on one track (`decode`). Afterwards a track that has nothing of its
own to play while another track plays a phrase may take that phrase too: the same notes at the same pitch and
times, so that a line is played by two instruments where there are instruments to spare. No note is moved: a
doubled note is on its own track first and then on the tracks it was doubled onto, in the order of the targets.

A phrase of a track: the notes on it (those the search put there and those fixed there by hand) in order of
start, a note going on with the phrase before it when the silence from the latest held end so far
(`Prepared.ends`) to its start is shorter than PHRASE_REST seconds, and beginning a new one otherwise. Its span
runs from its first start to its latest held end. Seconds are compared within `prepare._EDGE`, so that a
rest or a span exact in ticks is judged alike wherever it falls: exactly PHRASE_REST is not shorter.

A track B may double a phrase p of a track A (its main) when
1. `project.doubling_allowed(state, A, B)` (never from or onto the other track, nor onto A itself);
2. no note of B's own, placed by the search or fixed by hand, sounds or begins within p's span (by its start and
   its held end);
3. every note of p that is not fixed by hand lies in the range of B's instrument and comes from a source pinned
   to no instrument or to B's;
4. p holds at least MIN_NOTES notes or its span lasts at least MIN_SECONDS;
5. p is loud (the mean velocity of its notes is at least the median velocity of all the notes that play) or lies
   in a weak register of A's instrument (at least WEAK_SHARE of its notes within WEAK of that instrument); and,
   where `doubled` is given the trained network's scores and a threshold (the engine of a model whose description has
   one, `model.Model.doubling`), the network finds B's instrument likely to play p too: the mean of its -log p of B's
   instrument (`model.Scores.instrument`) over the notes of p that are not fixed by hand, added up exactly
   (`math.fsum`), is below the threshold. The network does not hear velocity, so the rules' test of velocity and
   register stays beside what it learned;
6. with the notes of p that are not fixed on it, B keeps its own hard constraints: no more notes sound at once
   than its divisi (on B a note sounds to its held end, or to the start of the first later note of B that the
   two-note legato rule takes), and no two notes of one pitch overlap as written.
A phrase all of whose notes are fixed by hand has nothing to double.

A phrase is doubled whole or not at all: every note of it that is not fixed goes onto B too. A note fixed by hand
stays exactly where the hand put it, also inside a doubled phrase. Only the search's placement makes phrases:
what a track doubles makes no phrase for others to double.

Choosing, so that the tracks that rest spread evenly over the lines that play, the near ones first: the tracks
take their turn as B in the score's order (`project.in_score_order`: by instrument from the first violins down, of
two targets of one instrument the one listed first above the other), whatever the order in which the targets are
listed. B sorts the phrases it may double by how many tracks already double each (fewest first, counting the
tracks that took their turn before it), how far A is from B among the tracks in that order (nearest first), A's
place in it (upper first) and the phrase's start, and takes them in that order, leaving out one whose span overlaps
a phrase it already doubles.

Why 6 looks at the notes of p alone: by 2 no note of B's own sounds within p's span, and no phrase B already
doubles overlaps it. A note of B before the span is held no later than the span begins and one after it begins no
earlier than the span ends, so none of them sounds with a note of p, overlaps one of its pitch as written, or ends
one by legato or is ended by one.
"""

import math
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from typing import TYPE_CHECKING, Mapping, Sequence

from ..instruments import STRINGS
from ..project import NoteId, ProjectState, TargetState, divisi_of, doubling_allowed, in_score_order
from . import progress
from .prepare import _EDGE, Prepared

if TYPE_CHECKING:
    from .model import Scores

# Seconds of silence on a track after which its next note begins a new phrase: a breath or a rest between two
# lines, longer than the gaps inside one (a dotted figure, a short rest at a quick tempo).
PHRASE_REST = 0.8
# A phrase of fewer notes than MIN_NOTES whose span is also shorter than MIN_SECONDS (seconds) is a passing figure,
# not a line worth a second instrument.
MIN_NOTES = 4
MIN_SECONDS = 2.0
# The compass of each instrument's two middle strings (MIDI pitches, both ends included), where it carries least, so
# that a phrase that lies there is doubled even when it is soft: a first table, to be set by ear. The contrabass has
# none.
WEAK = {"vn1": (62, 75), "vn2": (62, 75), "va": (55, 68), "vc": (43, 56)}
# The share of a phrase's notes that must lie in its instrument's weak compass for the phrase to lie there.
WEAK_SHARE = 0.5


@dataclass(frozen=True)
class _Phrase:
    """A phrase of one track: the track's place among the tracks in the score's order (`main`), its notes by start
    and those of them not fixed by hand (indices into `Prepared.notes`), its span in ticks (`begin`, `stop`), whether
    it is long enough (condition 4, `long_enough`) and whether it is loud or in a weak register (condition 5 without
    the network's test, `marked`)."""

    main: int
    notes: tuple[int, ...]
    free: tuple[int, ...]
    begin: int
    stop: int
    long_enough: bool
    marked: bool


def tracks_of(state: ProjectState) -> tuple[TargetState, ...]:
    """The targets that are tracks of the search: all but other, in the score's order."""
    return in_score_order(target for target in state.targets if target.instrument != "other")


def allowed(state: ProjectState) -> bool:
    """Whether the notes of some track may be doubled onto another track."""
    tracks = tracks_of(state)
    return any(doubling_allowed(state, main, sub) for main in tracks for sub in tracks)


def doubled(prep: Prepared, state: ProjectState, placement: Mapping[NoteId, tuple[str, ...]], *,
            scores: "Scores | None" = None, threshold: float | None = None) -> dict[NoteId, tuple[str, ...]]:
    """The placement with the phrases doubled (see the head of the module). `placement` is the search's: every
    note that found a seat on one track, every fixed note as the hand put it; the answer has the same notes in the
    same order, a doubled note with its own track first and then the tracks it was doubled onto. With no pair of
    tracks allowed the placement comes back as it came.

    With `scores` and `threshold` (the network's scores of the notes of `prep` and a threshold of zero or more, in
    nats) condition 5 adds the network's test to the rules'; without them it is the rules' alone. ValueError when only
    one is given, when the threshold is not a finite number of zero or more, or when the scores are not of these
    notes."""
    network = _network(prep, scores, threshold)
    if not allowed(state):
        return dict(placement)
    tracks = tracks_of(state)
    place = {target.id: k for k, target in enumerate(tracks)}
    notes = prep.notes
    index = {note.id: i for i, note in enumerate(notes)}
    own: list[list[int]] = [[] for _ in tracks]
    for id, where in placement.items():
        for track in where:
            if track in place:
                own[place[track]].append(index[id])
    twice_median = _twice_median([note.velocity for note in notes])
    phrases = [phrase for k, mine in enumerate(own)
               for phrase in _phrases(prep, state, k, tracks[k].instrument, mine, twice_median)]
    likely: dict[tuple[int, str], bool] = {}  # the network's test of condition 5, of a phrase on an instrument
    reaches: dict[tuple[int, str], bool] = {}  # condition 3 of a phrase on an instrument
    fits: dict[tuple[int, int], bool] = {}  # condition 6 of a phrase on a divisi
    doublers = [0] * len(phrases)
    onto: dict[int, list[int]] = {}  # the places of the tracks each note is doubled onto, in order
    for b, sub in enumerate(tracks):
        progress.check()  # a stop asked is heard between the tracks' turns (`progress.Stopped`)
        starts, latest = _held(notes, own[b])
        divisi = divisi_of(state, sub)
        may = []
        for p, phrase in enumerate(phrases):
            if not phrase.long_enough or not phrase.marked or not doubling_allowed(state, tracks[phrase.main], sub):
                continue
            if network is not None:
                if (p, sub.instrument) not in likely:
                    likely[p, sub.instrument] = _likely(phrase, *network, sub.instrument)
                if not likely[p, sub.instrument]:
                    continue
            plays = bisect_left(starts, phrase.stop)  # B's own notes that begin before the span ends
            if plays and latest[plays - 1] > phrase.begin:
                continue
            if (p, sub.instrument) not in reaches:
                reaches[p, sub.instrument] = _reaches(phrase, notes, state, sub.instrument)
            if not reaches[p, sub.instrument]:
                continue
            if (p, divisi) not in fits:
                fits[p, divisi] = _fits(prep, phrase.free, divisi)
            if fits[p, divisi]:
                may.append(p)
        may.sort(key=lambda p: (doublers[p], abs(phrases[p].main - b), phrases[p].main, phrases[p].begin))
        begins: list[int] = []  # the spans of the phrases B doubles, by start (they never overlap)
        stops: list[int] = []
        for p in may:
            phrase = phrases[p]
            at = bisect_right(begins, phrase.begin)
            if (at and stops[at - 1] > phrase.begin) or (at < len(begins) and begins[at] < phrase.stop):
                continue
            begins.insert(at, phrase.begin)
            stops.insert(at, phrase.stop)
            doublers[p] += 1
            for i in phrase.free:
                onto.setdefault(i, []).append(b)
    # The tracks a note is doubled onto are listed in the order of the targets, as the page reads them (the turns
    # were taken in the score's order).
    listed = {target.id: k for k, target in enumerate(state.targets)}
    return {id: (*where, *sorted((tracks[b].id for b in onto[index[id]]), key=listed.__getitem__))
            if index[id] in onto else where for id, where in placement.items()}


def _network(prep: Prepared, scores: "Scores | None", threshold: float | None) -> "tuple[Scores, float] | None":
    """The network's scores and threshold when condition 5 has the network's test, None when it is the rules' alone;
    ValueError when they are not given together, the threshold is not a finite number of zero or more, or the scores
    are not of the notes of `prep`."""
    if scores is None and threshold is None:
        return None
    if scores is None or threshold is None:
        raise ValueError("the network's test of doubling takes the network's scores and a threshold together")
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not math.isfinite(threshold) \
            or threshold < 0:
        raise ValueError(f"the doubling threshold is not a finite number of zero or more: {threshold!r}")
    if getattr(scores.instrument, "shape", None) != (len(prep.notes), len(STRINGS)):
        raise ValueError("the network's scores are not of the notes to double")
    return scores, float(threshold)


def _likely(phrase: _Phrase, scores: "Scores", threshold: float, instrument: str) -> bool:
    """The network's test of condition 5: the mean of the network's -log p of the instrument over the phrase's notes
    that are not fixed by hand, added up exactly, is below the threshold."""
    column = STRINGS.index(instrument)
    return math.fsum(float(scores.instrument[i, column]) for i in phrase.free) / len(phrase.free) < threshold


def _twice_median(velocities: Sequence[int]) -> int:
    """Twice the median of the velocities (a whole number, so that the comparison with a mean is exact); 0 for
    none."""
    ordered = sorted(velocities)
    count = len(ordered)
    if not count:
        return 0
    middle = count // 2
    return 2 * ordered[middle] if count % 2 else ordered[middle - 1] + ordered[middle]


def _phrases(prep: Prepared, state: ProjectState, main: int, instrument: str, mine: Sequence[int],
             twice_median: int) -> list[_Phrase]:
    """The phrases of the track in place `main` (of that instrument) whose notes are `mine`; a phrase all of whose
    notes are fixed by hand is left out (it has nothing to double). `twice_median` is twice the median velocity of the
    notes that play (`_twice_median`), for condition 5."""
    notes = prep.notes
    groups: list[list[int]] = []
    latest = 0.0
    # Seconds are compared within `prepare._EDGE`: the tempo map's seconds are floats, and a rest or a span
    # exact in ticks lands a hair above its bound at some places of a piece and a hair below at others. A rest
    # of exactly PHRASE_REST is not shorter than it, so it ends the phrase; a span of exactly MIN_SECONDS is
    # long enough. So one written figure is decided alike wherever it falls.
    for i in sorted(mine, key=lambda i: (notes[i].start, i)):
        if not groups or prep.starts[i] - latest >= PHRASE_REST - _EDGE:
            groups.append([])
            latest = prep.ends[i]
        groups[-1].append(i)
        latest = max(latest, prep.ends[i])
    weak = WEAK.get(instrument)
    found = []
    for group in groups:
        free = tuple(i for i in group if notes[i].id not in state.manual)
        if not free:
            continue
        seconds = max(prep.ends[i] for i in group) - prep.starts[group[0]]
        loud = 2 * sum(notes[i].velocity for i in group) >= twice_median * len(group)
        weakly = 0 if weak is None else sum(1 for i in group if weak[0] <= notes[i].pitch <= weak[1])
        long_enough = len(group) >= MIN_NOTES or seconds >= MIN_SECONDS - _EDGE
        marked = loud or weakly >= WEAK_SHARE * len(group)
        found.append(_Phrase(main, tuple(group), free, notes[group[0]].start, max(notes[i].held for i in group),
                             long_enough, marked))
    return found


def _held(notes, mine: Sequence[int]) -> tuple[list[int], list[int]]:
    """A track's own notes by start, as their starts (ticks) and, for each, the latest held end of those up to it:
    a note of the track sounds or begins within a span [begin, stop) exactly when one of those that begin before
    `stop` is held past `begin`."""
    ordered = sorted(mine, key=lambda i: notes[i].start)
    starts, latest, most = [], [], None
    for i in ordered:
        most = notes[i].held if most is None else max(most, notes[i].held)
        starts.append(notes[i].start)
        latest.append(most)
    return starts, latest


def _reaches(phrase: _Phrase, notes, state: ProjectState, instrument: str) -> bool:
    """Condition 3: every note of the phrase not fixed by hand lies in the instrument's range and comes from a
    source pinned to no instrument or to that one."""
    low, high = state.ranges[instrument]
    return all(low <= notes[i].pitch <= high and state.sources[notes[i].source].instrument in ("other", instrument)
               for i in phrase.free)


def _fits(prep: Prepared, free: Sequence[int], divisi: int) -> bool:
    """Condition 6: whether the notes `free` (by start) may sound together on a track of that divisi that holds
    nothing else then: no two of one pitch overlap as written, and no more than the divisi sound at the start of
    any of them, each sounding to its held end or to the start of the first later one of them it is legato with."""
    notes = prep.notes
    ends: dict[int, int] = {}  # of each pitch, the latest written end so far
    for i in free:
        note = notes[i]
        if note.start < ends.get(note.pitch, note.start):
            return False
        ends[note.pitch] = max(ends.get(note.pitch, note.end), note.end)
    if len(free) <= divisi:
        return True
    steps = []
    for at, i in enumerate(free):
        stop = notes[i].held
        for later in range(at + 1, len(free)):
            j = free[later]
            if notes[j].start >= stop:
                break
            if prep.legato(i, j):
                stop = notes[j].start
                break
        steps += [(notes[i].start, 1), (stop, -1)]
    now = 0
    for _, step in sorted(steps):  # at one tick an end before a start
        now += step
        if now > divisi:
            return False
    return True
