"""The engine that follows the lines of the music. It goes through the chords of the notes that play,
in time, and keeps a few ways of placing all the notes so far (paths). For every path it puts the notes
of the next chord on the target tracks together, in the cheapest ways there are, adds up what each way
costs by the terms of `rules`, and keeps the cheapest paths; at the end it takes the cheapest path.

The tracks are the targets that are not other, in the score's order (`project.in_score_order`: by
instrument from the first violins down, and of two targets of one instrument the one listed first above
the other). Above and below, upper and lower, and the order of the tracks wherever it orders the ways
tried or breaks a tie, are that order and never the order in which the targets are listed, so that a
piece is placed alike, instrument by instrument, whatever the order of the rows. The placement names the
tracks by their targets' ids.

What may never be done is no cost but a place a note cannot take: the same as for the dealing engine,
under a stricter count of what sounds.

1. A note fixed by hand is where it was put (nowhere when deleted), whatever its range, divisi or
   overlap, and it holds its place on its tracks also before it begins. On a target of the search it
   costs like any note, which is how it draws the notes round it; on any other it takes no part.
2. Any other note may go to a target that is not other, of its source's instrument when the source is
   pinned to one, and whose range holds its pitch. There no note of its pitch may overlap it as written
   (start..end), and at its start and at the start of every note of the track that begins while it
   sounds, no more notes may sound than the track's divisi (`project.divisi_of`): itself counted, the
   fixed notes counted, the notes it or another note already there ends by legato not.
3. On its track a note sounds from its start to its held end (`Sounding.held`), or to the start of a
   later note of the same track that the two-note legato rule takes (`Prepared.legato`). Legato is never
   taken between notes of two tracks.
4. A note may always go to no track; why it found none is asked of `report.why` afterwards.

What a note x costs on a track t (times in seconds):

- height: `rules.height` of its pitch on t's instrument.
- model: with the trained network's scores (`scores`, the engine of the trained model), `weights.model`
  times the network's -log p that t's instrument plays x (`Scores.instrument`): two tracks of one
  instrument alike.
- step: `weights.enter` when nothing was ever put on t. Else the cheapest `rules.step` from a note of
  t's front as it was before x's chord, by the interval and the silence from where that note stops on t
  to x's start; times `weights.pull` when either of the two was fixed by hand. The front is the notes
  put on t at the last chord that gave it any, and every note of t that still sounds.
  With the network's scores, its link term too: entering t costs `weights.enter` and `weights.link`
  times the network's -log p that x begins a part (`Scores.start`). Else the cheapest of: for each note
  a of the front, the step from it as above and `weights.link` times the -log p that x continues a
  (`Scores.link`; when a is none of x's candidates, counted among the notes the network read
  (`Scores.candidate`: farther back, or not before x there), the -log p that x begins a part, so that a
  part that rests while the others play many notes can come back on its own line); and taking the line
  up anew, the least `weights.enter` times pull where a step from a note of the front is (as
  `rules.step` caps a step) and `weights.link` times the -log p that x begins a part. With link at 0
  that is the step without the network's scores, to the bit.
- legato: for every note of t that x ends by legato, `weights.legato` a second of what it was held on.
- crossing, once the whole chord is placed: for every other track u that sounds at x's start (its
  notes that sound then, the chord's own included, those ended by legato not), when u is above t (in
  the score's order) and its lowest such note is lower than x, or u is below and its highest is higher,
  `rules.crossing` of the semitones beyond. Two notes of the chord that each find the other so are
  counted once.
- share and split, once the whole chord is placed. On t, x is together with an older note of t that
  sounds at x's start (not ended by the chord's legato), and with a note of the chord whose sounding
  overlaps x's, whichever begins first (the later begins before the earlier is held to its end; neither
  ended by legato). A note is joined on t when another begins there while it sounds: x joins every older
  note it is together with, and x and each note of the chord it is together with join each other. A
  note pays `weights.share` the first time it is joined on a track, and never again there: a note held
  under a line pays once, not once a note of the line. `weights.split` is paid by x once on t, in its
  own chord, when x is together with any note on t and a track x may go to (rule 2's instrument and
  range) has no note sounding at x's start: no older note sounds there then and the chord put none of
  its notes there. Two notes of a chord of which the first has ended before the second begins are not
  together.
- spill: `weights.spill` for a note on no track.

A path's cost adds these up note by note in the order of `Prepared.notes`, each note's terms in the
order above (a fixed note's on each of its tracks in turn), and a chord's crossings, then its shares,
then its splits after its notes. Every term is 0 or more (the network's scores are -log p, never
below 0), so the sum so far never falls: the search cuts with it. Height, model and step are one
value of a note on a track (`_Search.height` holds the first two) known before the chord is searched,
so every bound below holds them as it holds the rules' terms alone.

The search. A path holds for every track its front and the notes on it that still sound or are still
held as written, each with the note that ended it by legato and whether it has paid share there; of
paths in the same state only the cheapest is kept, and after every chord the `width` cheapest. The ways
of placing a chord are searched depth first, path by path: the chord's fixed notes first, then its other
notes from the highest down, each on every track it may take and on no track, the cheapest first. A
branch is cut when what it costs so far, with the least each note still to place can cost, is above the
`width`-th cheapest way found for the chord over all paths; so the `width` cheapest ways are found
without leaving one out. What a branch costs so far is its notes' heights and steps, every share that
is already certain and every crossing it surely has. The shares: of an older note that has not paid,
sounds at the start of a note put beside it and can be ended by no note of the chord, and of two notes of
the chord together on one track that no note of the chord can end (without these a chord of many notes
on tracks of divisi 2 would look as cheap shared as not, and the search would try nearly every way of
placing it). The crossings: each note placed against the line of every track above its own, as the
notes that surely stay there draw it: the lowest of the chord's notes placed there that no note of the
chord can end, and of the older notes there that sound at its start and that no note of the chord can
end (`_Track.floor`). (Without these, with seats to spare, a way that puts a lower note on an upper
track would look as cheap as the others until it was finished, and the search would again try nearly
every way of placing the chord.) As notes are added a track's line only falls, and `rules.crossing`
never falls as the semitones beyond grow: a note placed meets lines that only move against it, and the
notes still to place only add crossings. The way's own line on a track is never above this one, and of
two notes of the chord that each find the other so, which are counted once, this counts the one on the
lower track and never the other: so what it counts is never more than what the way's crossings cost.
It is kept as the search goes down (`crossings`): a note placed adds its own crossings against the
tracks above, and, when it draws its track's line lower, what that adds to the notes already placed on
the tracks below.

The least the notes still to place can cost is each one's cheapest place, and more when they cannot all
have a seat (without this a chord of a dozen notes on five tracks of divisi 1 would look as cheap with
every note on a track as with seven on none, and the search would try nearly every way of placing it).
At one moment of the chord, the start of one of its free notes, a free note that surely sounds then (it
has begun, and neither its held end nor the start of a note of the chord that could end it by legato
comes by then; before the next chord nothing else can end it) needs a seat of its own on any track it
goes to: rule 2 is asked of the note placed last on a track at the latest start of those notes there,
and all of them sound then. A track has its divisi of seats, less one for each note on it that surely
sounds then: an older note that no fixed note of the track and no note of the chord could end by then,
a fixed note of the chord, a note of the chord already placed. When the notes still to place that need
a seat outnumber the seats left by n, at least n of them go to no track: the least that costs beyond
their cheapest places, the n smallest differences between `spill` and a cheapest place, is added to the
least. Room is counted on the safe side wherever it is unsure (a note that may not sound takes no seat,
a track no such note may take has none to give), so the bound is never above what a way costs. Where no
track may take more than one note at once, the moment is the one where the notes that need a seat
outnumber the seats most dearly when the path's search of the chord begins (elsewhere see below). Such a
note is not tried on a track whose seats are all taken, where it could not fit, and the try is not
counted as a branch looked at.

Where a track may take more than one note at once, the shares the notes still to place must pay are
added as well (without them a chord of more notes than tracks would look as cheap with its first notes
spread one a track as it is once they must share, and the search would try nearly every way of spreading
them). At the same moment, count the notes still to place that need a seat and that no note of the chord
can end by legato: on whatever track one goes to it sounds then, as held, and it is new there, never
having paid share. On a track two of them sound together and neither is ended by legato, so both pay
share. One of them that sits where a note of the chord sounds then that no note of the chord can end (a
fixed note or one already placed) is together with it: both pay. And it joins every older note there
that has not paid share, that no note of the chord can end and that sounds then: each of those pays. So
on a track where a of them sit, beyond the shares the sums already hold: nothing when a is 0; else the
notes there that pay as soon as one of them joins them (such notes of the chord and such older notes
whose share the sums do not hold: `_Crowd.codes`) and a more, less one when a is 1 and no such note of
the chord is there. No more of them sit on a track than its seats. Whatever number j of the counted notes go
to no track, the other notes that need a seat and do not fit the seats left go there too: the least the
notes still to place then cost beyond their cheapest places is the j smallest differences between
`spill` and a cheapest place among the counted notes, the smallest such differences among the others for
those that must go to no track, and `share` times the fewest shares the rest of the counted notes can pay
on the tracks (`fewest`, the tracks by their seats, by whether such a note of the chord is on them and by
how many are owed there); the bound is the smallest of this over j (`beyond`). A note is counted once in
it, on no track by its spill or on a track by the shares; a share once, by the note that pays it, and only
one the way pays and the sums do not hold. Any way puts its notes as the bound lets them be put (it lets
any of them sit on any track with a seat), so the bound is never above what a way costs; and it is never
below what the seats alone add, which it holds. `split` is left out: whether a track a note could go to
stays silent depends on where the notes still to place go. The moment is the one where the seats and the
shares together cost the most when the path's search of the chord begins, then where the notes that need
a seat outnumber the seats by the most, then the first. As notes are placed, the state of a track is kept
as the search goes down: a counted note placed there is owed (unless its share is already certain), a
share made certain is no longer owed, and a seat taken is gone. The state of a track is packed into one
number that counts up to so many notes at one time (`_HELD`); where a divisi, or the notes fixed by hand on
a track at one time, could be more (a divisi of a thousand or more), the search does without the shares in
this bound and keeps the seats alone, which hold for any divisi.

Each of these but the skip of a full track leaves out only ways that cost more than the `width`-th
cheapest way found; the skip leaves out only ways the divisi forbids, which `fits` would refuse as well. So
the ways kept are the same as without them. When more than `LIMIT` branches of one chord have been looked at, the
branch the search stands on is finished by putting each of its remaining notes on its cheapest free
place, and the chord ends with the ways found: a safety net that keeps a chord of very many notes in
time. Of ways that cost the same the one of the path made first is taken, then the one that puts the
chord's notes, in the order they are tried, on upper tracks (a track before no track).

A caller may give the whole search a `budget` of branches, counted over all its chords and checked after
each chord: when more have been looked at, the search stops with `OutOfBudget` and gives no placement. It
is for searches that are advice only (the divisi hint), counted in branches so that the same input gives
the same answer; the render itself has none.
"""

import math
from bisect import bisect_right, insort
from dataclasses import dataclass, fields
from typing import Mapping, Sequence

import numpy as np

from ..instruments import STRINGS
from ..project import NoteId, ProjectState, TargetState, divisi_of, in_score_order
from . import progress, rules
from .features import CANDIDATES
from .model import Scores
from .prepare import Prepared
from .report import why
from .rules import CENTRES, WEIGHTS, Weights

WIDTH = 4  # the paths kept from chord to chord
FAST = 2  # the paths kept by a quick search, where many are run to compare (the trials of auto-arrange)
LIMIT = 20_000  # the branches of one chord looked at before the safety net takes over
# Room for the rounding of sums added in another order: a branch is cut only when it costs more than
# the best found by this much, and a way that costs the same is then told apart by the ties.
_ROOM = 1e-9
_NEVER = float("inf")
_ABOVE = 128  # above every pitch: the line of a track where no note draws one
# A track's state for the bound on shares as one number: its seats times _SEAT, whether a note of the chord the counted
# notes would be together with is on it times _HELD, and how many there would pay as soon as one joins them (fewer
# than _HELD: they all sound on the track at one time).
_SEAT, _HELD = 1 << 12, 1 << 11
_MANY = 1 << 30  # more shares than any way pays: a number of notes the tracks cannot seat


class OutOfBudget(Exception):
    """A search given a budget looked at more branches than it (`looked`, counted up to the end of the
    chord where it was passed) and stopped without a placement."""

    def __init__(self, looked: int, budget: int):
        super().__init__(f"the search looked at {looked} branches, more than its budget of {budget}")
        self.looked = looked
        self.budget = budget


@dataclass(frozen=True)
class Decoded:
    """Where the search put the notes: in `placement` every note that got a seat (on one track) and
    every fixed note (as it was put; () when deleted); in `reasons` every other note with why it found
    none ("short", "out_of_range" or "pinned"); and what the placement costs."""

    placement: dict[NoteId, tuple[str, ...]]
    reasons: dict[NoteId, str]
    cost: float


def decode(prep: Prepared, state: ProjectState, *, weights: Weights = WEIGHTS,
           centres: Mapping[str, float] = CENTRES, width: int = WIDTH, budget: int | None = None,
           scores: Scores | None = None) -> Decoded:
    """The cheapest placement the search finds with `width` paths. Every weight must be a finite number of
    zero or more: the search cuts with the sum so far, which may then never fall. With a `budget` (a whole
    number of branches, 0 or more) the search raises `OutOfBudget` once it has looked at more branches than
    that, checked after each chord; with None it runs to the end. With the trained network's `scores` of the
    notes of `prep` (`model.scores`) the costs hold its two terms, weighed by `weights.model` and
    `weights.link`; without them they hold neither."""
    if width < 1:
        raise ValueError("the width of the search is 1 or more")
    if budget is not None and budget < 0:
        raise ValueError("the budget of the search is 0 or more branches")
    for weight in fields(weights):
        value = getattr(weights, weight.name)
        if not math.isfinite(value) or value < 0:
            raise ValueError(f"weight {weight.name} is not a finite number of zero or more: {value}")
    if scores is not None:
        _check(scores, len(prep.notes))
    # The search knows its tracks by their places in the score's order; the answer names their targets.
    tracks = in_score_order(target for target in state.targets if target.instrument != "other")
    if tracks:
        where, cost = _Search(prep, state, tracks, weights, centres, scores).run(width, budget)
    else:  # no track to search: every note that is not fixed goes to no track
        where, cost = [-1] * len(prep.notes), 0.0
        for note in prep.notes:
            if note.id not in state.manual:
                cost += weights.spill
    placement: dict[NoteId, tuple[str, ...]] = {}
    reasons: dict[NoteId, str] = {}
    for note, track in zip(prep.notes, where):
        if note.id in state.manual:
            placement[note.id] = tuple(state.manual[note.id])
        elif track >= 0:
            placement[note.id] = (tracks[track].id,)
        else:
            reasons[note.id] = why(note, state)
    return Decoded(placement, reasons, cost)


def _check(scores: Scores, n: int) -> None:
    """ValueError unless `scores` are of n notes, every one a -log p: a finite number of zero or more (the search cuts
    with a sum that may never fall), and each note's place among the notes read a whole number."""
    for name, shape in (("instrument", (n, len(STRINGS))), ("start", (n,)), ("candidates", (n, CANDIDATES)),
                        ("order", (n,))):
        values = np.asarray(getattr(scores, name))
        if values.shape != shape:
            raise ValueError(f"the scores' {name} is {values.shape}, not {shape}: scores of another piece")
        if name == "order":
            if not np.issubdtype(values.dtype, np.integer):
                raise ValueError("the scores' order holds a value that is no whole number")
        elif values.size and not (np.all(np.isfinite(values)) and values.min() >= 0):
            raise ValueError(f"the scores' {name} holds a value that is no finite number of zero or more")


class _Track:
    """What a track of a path holds as a chord begins, worked out once for every path in that state:
    its notes (`entries`, each with the note that ended it by legato or -1 and whether it has paid share,
    and `live`, each with the tick it stops at), its front (`front`: pitch, seconds it stops at, fixed, note),
    the notes that sound as the chord begins (`sounding`: pitch, tick it stops at, note), those of them
    that no note of the chord can end by legato (`steady`: pitch, tick it stops at) and of those the ones
    that have not paid share (`joinable`: note, tick it stops at), for each note of the chord the lowest
    pitch of `steady` that sounds at its start (`floor`: by note; `_ABOVE`, above every pitch, where none
    does), for each of the notes that sound the tick
    up to which it surely sounds on the track, whatever the chord puts there (`lasts`: where it stops, or
    where a fixed note of the track or a note of the chord could end it by legato, if sooner), the height
    and step of each free note of the chord that may sit on it (`free`, None where it may not) and of each
    fixed note of the chord on it (`fixed`), and the state it passes on when the chord puts nothing on it
    (`kept`)."""

    __slots__ = ("entries", "live", "front", "sounding", "steady", "joinable", "floor", "lasts", "free", "fixed",
                 "kept")


class _Chord:
    """A chord as the search places it after each of the paths, worked out once for all of them (`_Search.prepare`):
    its number (`c`), its notes (`notes`, as `Prepared.chords` has them), those not fixed by hand in the order they are
    tried (`free`) and the fixed ones (`pinned`), the tick its first note begins at (`since`) and the next chord's
    (`since_next`, None after the last), where the fixed notes of each track after it begin (`aheads`), which of its
    notes no other note of it can end by legato (`lasting`), the tick up to which each of its notes surely sounds on
    any track (`surely`), and each track of the paths by its state (`cache`). And the search's own, over all the paths:
    how many ways it keeps (`width`), the best found so far (`top`: ((cost, path, choices), state, the path's node),
    cheapest first), what the `width`-th of them costs (`bound`, never while there are fewer) and the branches looked
    at (`looked`)."""

    __slots__ = ("c", "notes", "free", "pinned", "since", "since_next", "aheads", "lasting", "surely", "cache", "width",
                 "top", "bound", "looked")


class _Crowd:
    """What the search of a chord after one path knows of the shares the free notes still to place must pay, at the
    moment `_Search.crowd` chose (the head comment says why it holds). The counted notes (`holds`, by free note: it
    needs a seat then, as `seats` counts, and no note of the chord can end it by legato); from each free note on how
    many of them there are (`many`), what leaving 0, 1, 2, ... of them on no track costs at least beyond their cheapest
    places (`lone`) and the same of the other notes that need a seat (`rest`). The state of each track as the search
    stands, as one number (`codes`): its seats left times `_SEAT`, `_HELD` when a note of the chord that no note of the
    chord can end and that sounds then is on it, and how many notes there would pay share as soon as a counted note
    joins them and the sums do not hold their share yet; 0 for a track that had no seats then. For each track the
    older notes among those that could (`older`), for each note of the chord whether it is such a note of the chord
    once on a track (`sounds`), and the bound worked out, for each free note it is from by the codes (`memo`: a list of
    dicts, each looked up by all the codes as one number, `_Search.place`)."""

    __slots__ = ("holds", "many", "lone", "rest", "codes", "older", "sounds", "memo")


def _most_at_once(spans) -> int:
    """The most of the spans (start, stop) that are under way at one time (each from its start until before its
    stop)."""
    most = now = 0
    for _, change in sorted(change for start, stop in spans for change in ((start, 1), (stop, -1))):
        now += change
        most = max(most, now)
    return most


def _summed(values) -> list[float]:
    """0.0 and the sums of the first 1, 2, ... of `values`, added in their order."""
    sums = [0.0]
    for value in values:
        sums.append(sums[-1] + value)
    return sums


class _Search:
    def __init__(self, prep: Prepared, state: ProjectState, tracks: Sequence[TargetState], weights: Weights,
                 centres: Mapping[str, float], scores: Scores | None = None):
        notes = prep.notes
        self.prep, self.w = prep, weights
        self.n = n = len(notes)
        self.M = n + 1  # a note on a track is kept as one number: `code`
        self.T = T = len(tracks)
        self.pitch = [note.pitch for note in notes]
        self.start = [note.start for note in notes]
        self.end = [note.end for note in notes]
        self.held = [note.held for note in notes]
        self.at, self.held_at = prep.starts, prep.ends
        self.divisi = [divisi_of(state, target) for target in tracks]
        # whether the search bounds the shares the notes still to place must pay (`crowd`): only where a note can ever
        # pay share, where a track may sound more than one note at once, and where the codes of that bound count every
        # note a track may hold (below)
        self.shared = any(divisi > 1 for divisi in self.divisi)
        self._fewest: dict[tuple[int, ...], list[int]] = {}  # `fewest` by the states of the tracks
        # where in one number the code of each track (`_Crowd.codes`, below (divisi + 1) * _SEAT) stands
        self.place = [1 << (((max(self.divisi, default=1) + 1) * _SEAT).bit_length() * t) for t in range(T)]
        index = {target.id: k for k, target in enumerate(tracks)}
        self.fixed = [note.id in state.manual for note in notes]
        self.fixed_on = [tuple(sorted({index[id] for id in state.manual[note.id] if id in index}))
                         if note.id in state.manual else () for note in notes]
        self.allowed = []  # the tracks each note may go to by its source's instrument and its range
        for note in notes:
            pinned = state.sources[note.source].instrument
            self.allowed.append(tuple(k for k, target in enumerate(tracks)
                                      if pinned in ("other", target.instrument)
                                      and state.ranges[target.instrument][0] <= note.pitch
                                      <= state.ranges[target.instrument][1]))
        self.chord_of = [0] * n
        for c, chord in enumerate(prep.chords):
            for x in chord:
                self.chord_of[x] = c
        # The network's scores as plain numbers, when the search has them: of each note, the -log p of each
        # instrument (`likely`), of beginning a part (`begins`) and of continuing each of its candidates (`after`).
        # And each note's place among the notes the network read (`read`, `Scores.order`), by which its candidates are
        # counted.
        if scores is None:
            likely = self.begins = self.after = self.read = None
        else:
            likely, self.begins, self.after, self.read = (scores.instrument.tolist(), scores.start.tolist(),
                                                          scores.candidates.tolist(), scores.order.tolist())
        column = [STRINGS.index(target.instrument) for target in tracks]
        heights: list[dict[int, float]] = [{} for _ in range(T)]
        self.height = []  # for each note, its height and model on each track it may take or is fixed on
        for x in range(n):
            mine = {}
            for t in (*self.allowed[x], *self.fixed_on[x]):
                if self.pitch[x] not in heights[t]:
                    heights[t][self.pitch[x]] = rules.height(self.pitch[x], tracks[t].instrument, weights, centres)
                mine[t] = heights[t][self.pitch[x]]
                if likely is not None:  # of the note, not of its pitch: outside the cache
                    mine[t] += weights.model * likely[x][column[t]]
            self.height.append(mine)
        # the fixed notes of each track by start, for the look ahead
        self.fixed_track = [sorted((x for x in range(n) if t in self.fixed_on[x]), key=lambda x: self.start[x])
                            for t in range(T)]
        self.fixed_starts = [[self.start[x] for x in fixed] for fixed in self.fixed_track]
        # The shares a track's notes owe are packed below _HELD in its state (`_Crowd.codes`). They are at most the
        # notes that sound on it at one time and the counted notes still to place there: no more sound at one time
        # than its divisi, unless notes fixed by hand overfill it, and no more are counted there than its seats. Where
        # that could reach _HELD on a track (a divisi of a thousand or more, or more than two thousand notes fixed by
        # hand there at one time), the search does without the bound on shares, as where no track may sound more than
        # one note at once: the bound by the seats alone holds for any divisi, and nothing else reads the codes. It
        # cuts less, and keeps the same ways (but where the safety net takes over, `LIMIT`).
        for t in range(T):
            fixed = _most_at_once((self.start[x], self.held[x]) for x in self.fixed_track[t])
            if 2 * self.divisi[t] + fixed >= _HELD:
                self.shared = False
        self._legato: dict[int, bool] = {}
        self._cut: dict[int, float] = {}
        # what a crossing of so many semitones costs, for the crossings the search counts as it goes down
        self.crossing = [rules.crossing(beyond, weights) for beyond in range(_ABOVE)]
        self.looked = 0  # the branches looked at so far, over all chords

    def code(self, a: int, ender: int, paid: bool) -> int:
        """A note on a track as one number: the note, the note that ended it by legato (-1: none) and
        whether it has paid share there."""
        return (a * self.M + ender + 1) * 2 + paid

    def parts(self, code: int) -> tuple[int, int, bool]:
        """The note, its ender and whether it has paid, of a `code`."""
        rest, paid = divmod(code, 2)
        a, ender = divmod(rest, self.M)
        return a, ender - 1, bool(paid)

    def legato(self, a: int, b: int) -> bool:
        """Whether b, if it is on a's track, ends a by legato."""
        if not self.start[a] < self.start[b] < self.held[a]:
            return False
        key = a * self.n + b
        found = self._legato.get(key)
        if found is None:
            found = self._legato[key] = self.prep.legato(a, b)
        return found

    def fixed_cut(self, a: int, t: int) -> float:
        """The tick at which the first note fixed on track t after a's start that a is legato with
        ends a there; never when there is none."""
        starts = self.fixed_starts[t]
        if not starts:
            return _NEVER
        key = a * self.T + t
        found = self._cut.get(key)
        if found is None:
            found = _NEVER
            j = bisect_right(starts, self.start[a])
            while j < len(starts) and starts[j] < self.held[a]:
                if self.legato(a, self.fixed_track[t][j]):
                    found = starts[j]
                    break
                j += 1
            self._cut[key] = found
        return found

    def fits(self, x: int, t: int, live: Sequence[tuple[int, int]], mates: Sequence[int], ahead: int) -> bool:
        """Rule 2 for note x on track t, with the notes on t before the chord (`live`), the chord's
        notes already on t (`mates`) and the fixed notes of t from `ahead` on (the look ahead)."""
        start, end, pitch, legato = self.start, self.end, self.pitch, self.legato
        sx, ex, px = start[x], end[x], pitch[x]
        fixed, starts = self.fixed_track[t], self.fixed_starts[t]
        # one pitch never twice at once on a track, as written (what is on t began by sx)
        for a, _ in live:
            if pitch[a] == px and sx < end[a]:
                return False
        for m in mates:
            if pitch[m] == px and start[m] < ex and sx < end[m]:
                return False
        j = ahead
        while j < len(starts) and starts[j] < ex:  # these begin after sx
            if pitch[fixed[j]] == px:
                return False
            j += 1
        # how long x sounds on t
        stop = self.held[x]
        for m in mates:
            if sx < start[m] < stop and legato(x, m):
                stop = start[m]
        j = ahead
        while j < len(starts) and starts[j] < stop:
            if legato(x, fixed[j]):
                stop = starts[j]
                break
            j += 1
        # the other notes that may sound while x does, each as (start, stop)
        others = []
        for a, until in live:
            if until <= sx or legato(a, x):
                continue
            until = min(until, self.fixed_cut(a, t))
            for m in mates:
                if start[a] < start[m] < until and legato(a, m):
                    until = start[m]
            if until > sx:
                others.append((start[a], until))
        for m in mates:
            until = min(self.held[m], self.fixed_cut(m, t))
            for other in mates:
                if start[m] < start[other] < until and legato(m, other):
                    until = start[other]
            if until > sx and not legato(m, x):
                others.append((start[m], until))
        j = ahead
        while j < len(starts) and starts[j] < stop:
            others.append((starts[j], min(self.held[fixed[j]], self.fixed_cut(fixed[j], t))))
            j += 1
        divisi = self.divisi[t]
        if len(others) < divisi:
            return True
        # the most at one time is where x or another begins
        for time in [sx] + [begin for begin, _ in others if sx < begin < stop]:
            if 1 + sum(1 for begin, until in others if begin <= time < until) > divisi:
                return False
        return True

    def step(self, x: int, front: Sequence[tuple[int, float, bool, int]]) -> float:
        """What x costs as the next note of a track with this front (pitch, seconds it stops at, fixed, note): the
        step of the head comment, with the network's link term when the search has its scores."""
        w, begins = self.w, self.begins
        if not front:
            return w.enter if begins is None else w.enter + w.link * begins[x]
        best = _NEVER
        at, px, fx = self.at[x], self.pitch[x], self.fixed[x]
        if begins is None:
            for pitch, stop, fixed, _ in front:
                cost = rules.step(abs(px - pitch), max(0.0, at - stop), w)
                if fixed or fx:
                    cost *= w.pull
                if cost < best:
                    best = cost
            return best
        link, after, begin, read, rx = w.link, self.after[x], begins[x], self.read, self.read[x]
        anew = _NEVER  # taking the line up anew: enter, times pull where a step from the front is
        for pitch, stop, fixed, a in front:
            cost = rules.step(abs(px - pitch), max(0.0, at - stop), w)
            cap = w.enter
            if fixed or fx:
                cost *= w.pull
                cap = w.enter * w.pull
            # a among x's candidates, counted among the notes the network read (`Scores.candidate`); else (farther
            # back there, or not read) priced as the start of a part
            ra = read[a]
            place = rx - 1 - ra if ra >= 0 else -1
            cost += link * (after[place] if 0 <= place < CANDIDATES else begin)
            if cost < best:
                best = cost
            if cap < anew:
                anew = cap
        anew += link * begin
        return anew if anew < best else best

    def track(self, t: int, holds: tuple[tuple[int, ...], tuple[int, ...]], since: int, free: Sequence[int],
              pinned: Sequence[int], ahead: int, since_next: int | None) -> _Track:
        """Track t of a path as the chord begins at tick `since`: `holds` is its state (the notes the last
        chord that gave it any put on it, and the others it still holds, each as one number), `free` and
        `pinned` the chord's free and fixed notes, `ahead` where its fixed notes after the chord begin,
        `since_next` where the next chord begins (None: no next chord)."""
        start, held_to, at, held_at, pitch, fixed = (self.start, self.held, self.at, self.held_at, self.pitch,
                                                     self.fixed)
        group, rest = holds
        info = _Track()
        info.entries, info.live, info.front, info.sounding = [], [], [], []
        info.steady, info.joinable, info.lasts = [], [], []
        for code in (*group, *rest):
            a, ender, paid = self.parts(code)
            stop = start[ender] if ender >= 0 else held_to[a]
            info.entries.append((a, ender, paid))
            info.live.append((a, stop))
            if stop > since:
                info.sounding.append((pitch[a], stop, a))
                enders = [start[k] for k in (*free, *pinned) if self.legato(a, k)]
                if not enders:
                    info.steady.append((pitch[a], stop))
                    if not paid:
                        info.joinable.append((a, stop))
                info.lasts.append(min(stop, self.fixed_cut(a, t), *enders))
        info.floor = {x: min((tone for tone, stop in info.steady if stop > start[x]), default=_ABOVE)
                      for x in (*free, *pinned)}
        for code in group:
            a, ender, _ = self.parts(code)
            info.front.append((pitch[a], at[ender] if ender >= 0 else held_at[a], fixed[a], a))
        for code in rest:
            a, ender, _ = self.parts(code)
            if (start[ender] if ender >= 0 else held_to[a]) > since:
                info.front.append((pitch[a], at[ender] if ender >= 0 else held_at[a], fixed[a], a))
        info.free = [(self.height[x][t], self.step(x, info.front))
                     if t in self.allowed[x] and self.fits(x, t, info.live, (), ahead) else None for x in free]
        info.fixed = {f: (self.height[f][t], self.step(f, info.front)) for f in pinned if t in self.fixed_on[f]}
        if since_next is None:
            info.kept = holds
        else:
            info.kept = (group, tuple(code for code in rest if self.stays(code, since_next)))
        return info

    def together(self, a: int, b: int) -> bool:
        """Whether two notes of one chord on one track sound together: the later begins before the earlier
        is held to its end (that neither is ended by legato is the caller's to know)."""
        first, later = (a, b) if self.start[a] <= self.start[b] else (b, a)
        return self.start[later] < self.held[first]

    def certain(self, x: int, t: int, joinable: Sequence[tuple[int, int]], mates: Sequence[int],
                flagged: set[tuple[int, int]], lasting: Mapping[int, bool]) -> tuple[float, tuple]:
        """The shares that putting x on track t beside the chord's notes already there (`mates`) makes certain
        and the sums do not hold yet, and the (note, track) of each: every older note of `joinable` (unpaid,
        endable by no note of the chord) that sounds at x's start, which x joins; and x and each mate x is
        together with, when no note of the chord can end either."""
        share, sx = self.w.share, self.start[x]
        extra, newly = 0.0, []
        for a, stop in joinable:
            if stop > sx and (a, t) not in flagged and (a, t) not in newly:
                extra += share
                newly.append((a, t))
        if lasting[x]:
            for m in mates:
                if lasting[m] and self.together(x, m):
                    for y in (x, m):
                        if (y, t) not in flagged and (y, t) not in newly:
                            extra += share
                            newly.append((y, t))
        return extra, tuple(newly)

    def seats(self, free: Sequence[int], pinned: Sequence[int], surely: Mapping[int, int], infos: Sequence[_Track],
              choices: Sequence[Sequence[tuple[float, int]]]) -> tuple[list[int], list[bool], list[int], list]:
        """The seats of the chord at one moment, by which the search knows that some of the notes still to place
        must go to no track (the head comment says why). At a moment, a free note that some track may take and
        that surely sounds then (it has begun, and neither its held end nor any note of the chord that could
        end it by legato comes by then: `surely`) needs a seat of its own on whatever track it goes to. A track
        has its divisi of seats, less one for each note that surely sounds on it then: an older one
        (`_Track.lasts`) or a fixed note of the chord. The moment is the start of a free note at which such
        notes outnumber the seats the most dearly: the least their spill costs beyond their cheapest places,
        then by how many, then the first.

        Returned: the seats of each track at that moment (none on a track no such note may take), whether each
        free note is such a note, how many of them there are from each free note on, and from each free note
        on what leaving 0, 1, 2, ... of them on no track costs at least beyond their cheapest places: the
        smallest differences between `spill` and a cheapest place, added from the smallest. No moment where
        they outnumber the seats: no seats and no such notes."""
        T, start = self.T, self.start
        count = len(free)
        best = None
        for moment in sorted({start[x] for x in free}):
            found = self.seats_at(moment, free, pinned, surely, infos, choices)
            if found is None or found[2] <= 0:
                continue
            sure, seats, short, dearest = found
            if best is None or (dearest, short) > best[:2]:
                best = (dearest, short, seats, sure)
        if best is None:
            return [0] * T, [False] * count, [0] * (count + 1), [[0.0]] * (count + 1)
        seats, sure = best[2], best[3]
        needs, gains = self.gains(sure, choices)
        return seats, sure, needs, gains

    def seats_at(self, moment: int, free: Sequence[int], pinned: Sequence[int], surely: Mapping[int, int],
                 infos: Sequence[_Track], choices: Sequence[Sequence[tuple[float, int]]]) -> tuple | None:
        """The seats of the chord at one moment, as `seats` counts them: whether each free note needs a seat of its
        own then, the seats of each track for them (none on a track none of them may take), how many more of them
        there are than seats, and the least leaving that many on no track costs beyond their cheapest places (0.0 when
        they are not more). None when no note needs a seat then."""
        T, start, divisi, fixed_on, spill = self.T, self.start, self.divisi, self.fixed_on, self.w.spill
        count = len(free)
        sure = [len(choices[p]) > 1 and start[x] <= moment < surely[x] for p, x in enumerate(free)]
        need = sum(sure)
        if not need:
            return None
        taken = [sum(1 for until in infos[t].lasts if until > moment) for t in range(T)]
        for f in pinned:
            if start[f] <= moment < surely[f]:
                for t in fixed_on[f]:
                    taken[t] += 1
        usable = {t for p in range(count) if sure[p] for _, t in choices[p]}
        seats = [max(0, divisi[t] - taken[t]) if t in usable else 0 for t in range(T)]
        short = need - sum(seats)
        dearest = sum(sorted(spill - choices[p][0][0] for p in range(count) if sure[p])[:short]) if short > 0 else 0.0
        return sure, seats, short, dearest

    def gains(self, chosen: Sequence[bool], choices: Sequence[Sequence[tuple[float, int]]]) -> tuple[list[int], list]:
        """Of the free notes `chosen`: how many there are from each free note on, and from each free note on what
        leaving 0, 1, 2, ... of them on no track costs at least beyond their cheapest places (the smallest differences
        between `spill` and a cheapest place, added from the smallest)."""
        spill = self.w.spill
        count = len(chosen)
        needs = [0] * (count + 1)
        gains = [[0.0]] * (count + 1)
        for k in range(count - 1, -1, -1):
            needs[k] = needs[k + 1] + chosen[k]
            if not chosen[k]:
                gains[k] = gains[k + 1]
                continue
            gain = [0.0]
            for more in sorted(spill - choices[p][0][0] for p in range(k, count) if chosen[p]):
                gain.append(gain[-1] + more)
            gains[k] = gain
        return needs, gains

    def crowd(self, ch: _Chord, infos: Sequence[_Track], choices: Sequence[Sequence[tuple[float, int]]],
              mates: Sequence[Sequence[int]]) -> tuple:
        """`seats` with the shares the notes still to place must pay beside it (the head comment says why the two
        together are never more than what those notes cost), for a search where a track may take more than one note
        at once. The moment is the start of a free note where the two together cost the most when the path's search
        of the chord begins, then where the notes that need a seat outnumber the seats by the most, then the first;
        of the moments where they cost anything or where those notes outnumber the seats. `mates` holds the chord's
        fixed notes on each track.

        Returned: `seats`'s four, the `_Crowd` of that moment (None where there is none) and what the two cost
        together when the search begins."""
        free, pinned, surely, lasting = ch.free, ch.pinned, ch.surely, ch.lasting
        T, start, spill = self.T, self.start, self.w.spill
        count = len(free)
        gaps = [spill - options[0][0] for options in choices]
        best = None
        for moment in sorted({start[x] for x in free}):
            found = self.seats_at(moment, free, pinned, surely, infos, choices)
            if found is None:
                continue
            sure, seats, short, dearest = found
            holds = [sure[p] and lasting[x] for p, x in enumerate(free)]
            codes, older = self.occupied(moment, ch, infos, mates, seats)
            together = self.beyond(_summed(sorted(gaps[p] for p in range(count) if holds[p])),
                                   _summed(sorted(gaps[p] for p in range(count) if sure[p] and not holds[p])),
                                   sum(holds), sum(sure), sum(seats), codes)
            if short <= 0 and not together > 0.0:
                continue
            value = together if together > dearest else dearest
            if best is None or (value, short) > best[:2]:
                best = (value, short, moment, sure, seats, holds, codes, older)
        if best is None:
            return [0] * T, [False] * count, [0] * (count + 1), [[0.0]] * (count + 1), None, 0.0
        value, _, moment, sure, seats, holds, codes, older = best
        needs, gains = self.gains(sure, choices)
        crowd = _Crowd()
        crowd.holds, crowd.codes, crowd.older = holds, codes, older
        crowd.many, crowd.lone = self.gains(holds, choices)
        crowd.rest = self.gains([sure[p] and not holds[p] for p in range(count)], choices)[1]
        crowd.sounds = {x: lasting[x] and start[x] <= moment < self.held[x] for x in ch.notes}
        crowd.memo = [{} for _ in range(count + 1)]
        return seats, sure, needs, gains, crowd, value

    def occupied(self, moment: int, ch: _Chord, infos: Sequence[_Track], mates: Sequence[Sequence[int]],
                 seats: Sequence[int]) -> tuple[list[int], list[tuple[int, ...]]]:
        """The state of each track at the moment as the path's search of the chord begins, with the chord's fixed notes
        on their tracks (`mates`), as `_Crowd.codes` holds it (0 for a track without seats): its seats, whether a fixed
        note that no note of the chord can end sounds on it then, and how many notes there would pay share as soon as
        one of the counted notes joins them (those fixed notes, and its older notes that have not paid, that no note of
        the chord can end and that sound then); and for each track those older notes."""
        T, start, held_to, lasting = self.T, self.start, self.held, ch.lasting
        codes, older = [0] * T, [()] * T
        for t in range(T):
            if not seats[t]:
                continue
            olds = tuple(a for a, stop in infos[t].joinable if stop > moment)
            mine = sum(1 for f in mates[t] if lasting[f] and start[f] <= moment < held_to[f])
            codes[t] = seats[t] * _SEAT + (_HELD if mine else 0) + len(olds) + mine
            older[t] = olds
        return codes, older

    def fewest(self, key: tuple[int, ...]) -> list[int]:
        """The fewest shares 0, 1, 2, ... of the counted notes pay (up to as many as there are seats) on tracks in the
        states `key`: of each track with seats its seats, whether a note of the chord that the counted notes are
        together with is on it and how many there would pay as soon as one joins them, as one number (`_SEAT`,
        `_HELD`). On a track, a of the counted notes pay those first if a is 1 or more, and each of the a pays itself
        unless it is alone there and no such note of the chord is (the head comment says why)."""
        found = self._fewest.get(key)
        if found is None:
            found = [0]
            for code in key:
                seats, rest = divmod(code, _SEAT)
                held, owed = divmod(rest, _HELD)
                grown = found + [_MANY] * seats
                for m, before in enumerate(found):
                    for a in range(1, seats + 1):
                        pays = before + owed + a - (1 if a == 1 and not held else 0)
                        if pays < grown[m + a]:
                            grown[m + a] = pays
                found = grown
            self._fewest[key] = found
        return found

    def beyond(self, lone: Sequence[float], rest: Sequence[float], many: int, need: int, spare: int,
               codes: Sequence[int]) -> float:
        """The least the free notes still to place pay beyond their cheapest places at the moment of a `_Crowd`, seats
        and shares together: `many` counted notes and `need` notes that need a seat in all, `spare` seats, `lone` and
        `rest` what leaving 0, 1, 2, ... of the counted notes and of the others on no track costs at least beyond their
        cheapest places, `codes` the states of the tracks (`_Crowd.codes`). Whatever number j of the counted notes goes
        to no track, the others that need a seat and do not fit the seats go there too, and the counted notes on the
        tracks pay the fewest shares they can (`fewest`): the smallest of these over j."""
        share = self.w.share
        fewest = self.fewest(tuple(sorted(code for code in codes if code >= _SEAT)))
        least = _NEVER
        for j in range(max(0, many - spare), many + 1):
            i = need - spare - j
            value = lone[j] + (rest[i] if i > 0 else 0.0) + share * fewest[many - j]
            if value < least:
                least = value
        return least

    def crossings(self, x: int, t: int, mates: Sequence[Sequence[int]], infos: Sequence[_Track],
                  low: Sequence[int], lasting: Mapping[int, bool]) -> float:
        """What putting x on track t adds to the crossings the way surely has (the head comment says why they
        are never more than what the finished way's crossings cost), with the chord's notes already on the
        tracks (`mates`) and the lowest of them on each track that no note of the chord can end (`low`,
        `_ABOVE` where there is none). A track's line at a note's start is the lower of its `low` and its
        `_Track.floor` there. Added: x against the line of every track above t; and, when no note of the chord
        can end x and it is below t's line, what each note already on a track below t pays more against t's
        line drawn down to x."""
        pitch, crossing = self.pitch, self.crossing
        px = pitch[x]
        total = 0.0
        for u in range(t):
            line = min(low[u], infos[u].floor[x])
            if line < px:
                total += crossing[px - line]
        here = low[t]
        if lasting[x] and px < here:
            floor = infos[t].floor
            for u in range(t + 1, self.T):
                for y in mates[u]:
                    py = pitch[y]
                    if py > px:
                        line = min(here, floor[y])
                        if line > px:
                            total += crossing[py - px] - (crossing[py - line] if line < py else 0.0)
        return total

    def stays(self, code: int, since: int) -> bool:
        """Whether a note on a track still matters when the next chord begins: it sounds then or is held
        as written."""
        a, ender, _ = self.parts(code)
        return (self.start[ender] if ender >= 0 else self.held[a]) > since or self.end[a] > since

    def run(self, width: int, budget: int | None = None) -> tuple[list[int], float]:
        """The track of every note (-1: none) on the cheapest path, and what it costs; `OutOfBudget` once
        more branches than `budget` (when not None) have been looked at, checked after each chord. The chords done
        are told to a progress that is watched (`progress.done`, which leaves by `Stopped` when a stop was asked):
        its caller names the phase."""
        chords, start = self.prep.chords, self.start
        paths = [(0.0, tuple(((), ()) for _ in range(self.T)), None)]
        for c in range(len(chords)):
            progress.done(c)
            since_next = min(start[x] for x in chords[c + 1]) if c + 1 < len(chords) else None
            paths = self.chord(c, paths, width, since_next)
            if budget is not None and self.looked > budget:
                raise OutOfBudget(self.looked, budget)
        progress.done(len(chords))
        cost, _, node = paths[0]
        where = [-1] * self.n
        while node is not None:
            node, c, assign = node
            free = [x for x in chords[c] if not self.fixed[x]]
            for x, t in zip(free, assign):
                where[x] = t if t < self.T else -1
        return where, cost

    def chord(self, c: int, paths: list, width: int, since_next: int | None) -> list:
        """The `width` cheapest paths after chord c, cheapest first."""
        ch = self.prepare(c, width, since_next)
        for rank, (base, held, node) in enumerate(paths):
            if self.path(ch, rank, base, held, node):
                break  # the safety net took over: the chord ends with the ways found
        self.looked += ch.looked
        return [(order[0], state, (node, c, order[2])) for order, state, node in ch.top]

    def prepare(self, c: int, width: int, since_next: int | None) -> _Chord:
        """Chord c as every path searches it, with no way found yet."""
        chord = self.prep.chords[c]
        start, held, fixed, legato = self.start, self.held, self.fixed, self.legato
        ch = _Chord()
        ch.c, ch.notes, ch.width, ch.since_next = c, chord, width, since_next
        ch.free = [x for x in chord if not fixed[x]]
        ch.pinned = [x for x in chord if fixed[x]]
        ch.since = min(start[x] for x in chord)
        last = max(start[x] for x in chord)
        ch.aheads = [bisect_right(starts, last) for starts in self.fixed_starts]
        # the notes of the chord that no other note of it can end by legato: on a track each sounds as held
        ch.lasting = {x: not any(legato(x, k) for k in chord if k != x) for x in chord}
        # the tick up to which each note of the chord surely sounds on any track: its held end, or the first start
        # of a note of the chord that could end it by legato (before the next chord nothing else can)
        ch.surely = {x: min([held[x], *(start[k] for k in chord if k != x and legato(x, k))]) for x in chord}
        ch.cache = {}
        ch.top, ch.bound, ch.looked = [], _NEVER, 0
        return ch

    def tracks_of(self, ch: _Chord, held: tuple) -> list[_Track]:
        """The tracks of a path in the state `held` as chord `ch` begins, each worked out once for every path that
        holds it so."""
        cache, since, free, pinned, aheads = ch.cache, ch.since, ch.free, ch.pinned, ch.aheads
        since_next = ch.since_next
        infos = []
        for t in range(self.T):
            key = (t, held[t])
            info = cache.get(key)
            if info is None:
                info = cache[key] = self.track(t, held[t], since, free, pinned, aheads[t], since_next)
            infos.append(info)
        return infos

    def pinned_first(self, ch: _Chord, infos: Sequence[_Track],
                     base: float) -> tuple[float, list[list[int]], list[int]]:
        """The chord's fixed notes put on their tracks before its other notes, after a path that costs `base`: what
        the path costs with each one's height, step and the crossings it surely has, added in that order; the chord's
        notes on each track (`mates`); and on each track the lowest of them that no note of the chord can end (`low`,
        `_ABOVE` where there is none): with `_Track.floor` the line the crossings the search counts as it goes down
        are measured by."""
        T, pitch, fixed_on, lasting = self.T, self.pitch, self.fixed_on, ch.lasting
        mates = [[] for _ in range(T)]
        low = [_ABOVE] * T
        sofar = base
        for f in ch.pinned:
            for t in fixed_on[f]:
                h, s = infos[t].fixed[f]
                sofar += h + s
                sofar += self.crossings(f, t, mates, infos, low, lasting)
                mates[t].append(f)
                if lasting[f] and pitch[f] < low[t]:
                    low[t] = pitch[f]
        return sofar, mates, low

    def options(self, ch: _Chord, infos: Sequence[_Track]) -> list[list[tuple[float, int]]]:
        """For each free note of the chord, after a path, the places it may take, cheapest first: (its height and step
        there, the track), and (`spill`, `T`) for no track; of two that cost the same the upper track first, no track
        last."""
        allowed, spill, none = self.allowed, self.w.spill, self.T
        choices = []
        for p, x in enumerate(ch.free):
            options = [(hs[0] + hs[1], t) for t in allowed[x] for hs in [infos[t].free[p]] if hs is not None]
            options.append((spill, none))
            options.sort()
            choices.append(options)
        return choices

    def path(self, ch: _Chord, rank: int, base: float, held: tuple, node) -> bool:
        """Searches the ways of placing chord `ch` after one path (the `rank`-th of the paths, which costs `base`, its
        tracks in the state `held`, its node), depth first over the free notes, cutting by the bounds the head comment
        states, and hands each finished way to `finish`. True when the safety net took over: the chord then ends with
        the ways found."""
        pitch, T, chord_of, c = self.pitch, self.T, self.chord_of, ch.c
        none = T  # no track: tried after every track
        free, lasting, aheads = ch.free, ch.lasting, ch.aheads
        count = len(free)
        infos = self.tracks_of(ch, held)
        sofar, mates, low = self.pinned_first(ch, infos, base)
        choices = self.options(ch, infos)
        least = [0.0] * (count + 1)  # the least the notes from p on can cost, each at its cheapest place
        for p in range(count - 1, -1, -1):
            least[p] = least[p + 1] + choices[p][0][0]
        # More than that when some of them must go to no track. At one moment of the chord, `needs[p]` of the
        # notes from p on surely sound and need a seat each, and the tracks have `spare` seats left for them
        # (`seats`): when they are more, at least the difference of them go to no track, which costs at least
        # `gains[p][difference]` beyond their cheapest places. Why no more of them sit on a track than its
        # seats: of the notes on it that surely sound at the moment, the one placed last is asked rule 2 at
        # the latest start among them, where all of them sound. Seats are counted on the safe side (a note
        # that may not sound then takes none), so this is never more than what the notes cost.
        # And more again where a track may take more than one note at once: the shares the notes still to place
        # must pay, with the seats at the same moment (`crowd`; the head comment says why).
        if self.shared:
            seats, sure, needs, gains, crowd, first = self.crowd(ch, infos, choices, mates)
        else:
            seats, sure, needs, gains = self.seats(free, ch.pinned, ch.surely, infos, choices)
            crowd, short = None, needs[0] - sum(seats)
            first = gains[0][short] if short > 0 else 0.0
        spare = sum(seats)
        took = [False] * count  # whether the choice made at each level took one of the seats
        if sofar + least[0] + first > ch.bound + _ROOM:
            return False
        if crowd is not None:
            holds, many, lone, rest = crowd.holds, crowd.many, crowd.lone, crowd.rest
            codes, older, sounds, memo, place = crowd.codes, crowd.older, crowd.sounds, crowd.memo, self.place
            kept = [0] * count  # the code of the track each level put its note on, as it was before
            # the codes of all the tracks as one number, each in a place of its own: what `memo` is looked up by
            state = sum(code * place[t] for t, code in enumerate(codes))
        # depth first over the free notes; `assign` holds the choice made at each level (-1: none yet)
        assign = [-1] * count
        nxt = [0] * (count + 1)
        sums = [sofar] * (count + 1)
        flagged: set[tuple[int, int]] = set()  # (note, track) whose share the sums hold
        added: list[tuple] = [()] * count  # what each level put into `flagged`
        was = [_ABOVE] * count  # the `low` of the track each level put its note on, as it was before
        looked, limit = ch.looked, LIMIT
        k = 0
        over = False  # more than LIMIT branches of the chord looked at
        while True:
            if k == count:
                self.finish(ch, rank, base, node, infos, assign)
                if k == 0:
                    break
                k -= 1
                continue
            t = assign[k]
            if t >= 0:
                if t != none:
                    mates[t].pop()
                    flagged.difference_update(added[k])
                    low[t] = was[k]
                    if crowd is not None:
                        state += (kept[k] - codes[t]) * place[t]
                        codes[t] = kept[k]
                if took[k]:
                    seats[t] += 1
                    spare += 1
                assign[k] = -1
            options, i = choices[k], nxt[k]
            # what the notes after this one must cost beyond their cheapest places when it takes no seat, and how
            # much more when it takes one
            short = needs[k + 1] - spare
            forced = gains[k + 1][short] if short > 0 else 0.0
            dearer = gains[k + 1][short + 1] - forced if sure[k] and 0 <= short < needs[k + 1] else 0.0
            room = ch.bound + _ROOM - least[k + 1] - forced - sums[k]
            nowhere = None  # with the shares: what the notes after this one cost beyond `forced` when it takes no track
            if crowd is not None:
                ahead_of = memo[k + 1]
            moved = False
            while i < len(options):
                cost, t = options[i]
                i += 1
                if cost > room:
                    break
                if t != none and sure[k] and not seats[t]:
                    continue  # it could not fit: the notes that surely sound there already fill the track
                looked += 1
                if looked > limit:
                    over = True
                    break
                if not looked & 1023:  # every 1,024 branches: a stop asked is heard inside a chord that takes long
                    progress.check()
                if t != none and mates[t] and not self.fits(free[k], t, infos[t].live, mates[t], aheads[t]):
                    continue
                extra, newly = 0.0, ()
                taking = t != none and sure[k]  # a seat there is left for it (see above)
                if t != none:
                    x = free[k]
                    extra, newly = self.certain(x, t, infos[t].joinable, mates[t], flagged, lasting)
                    extra += self.crossings(x, t, mates, infos, low, lasting)
                    if cost + extra + (dearer if taking else 0.0) > room:
                        continue
                    if crowd is not None:
                        # t's state once x is on it, and the least the notes after x then cost beyond their cheapest
                        # places: a seat taken is gone, a counted note makes the track one where it is held, the
                        # shares x makes certain are no longer owed, and x is owed itself when it is a counted note
                        # whose share the sums do not hold
                        code = now = codes[t]
                        if code >= _SEAT:  # (a track without seats takes no counted note: its state is not asked)
                            owes = code % _HELD
                            for y, _ in newly:
                                if y != x and (sounds[y] if chord_of[y] == c else y in older[t]):
                                    owes -= 1
                            if holds[k] and (x, t) not in newly:
                                owes += 1
                            held = _HELD if holds[k] else code % _SEAT - code % _HELD
                            now = (code // _SEAT - taking) * _SEAT + held + owes
                        key = state + (now - code) * place[t]
                        ahead = ahead_of.get(key)
                        if ahead is None:
                            codes[t] = now
                            ahead = ahead_of[key] = self.beyond(lone[k + 1], rest[k + 1], many[k + 1], needs[k + 1],
                                                                spare - taking, codes)
                            codes[t] = code
                        if cost + extra + (ahead - forced) > room:
                            continue
                elif crowd is not None:
                    if nowhere is None:
                        ahead = ahead_of.get(state)
                        if ahead is None:
                            ahead = ahead_of[state] = self.beyond(lone[k + 1], rest[k + 1], many[k + 1], needs[k + 1],
                                                                  spare, codes)
                        nowhere = ahead - forced
                    if cost + nowhere > room:
                        continue
                nxt[k] = i
                assign[k] = t
                took[k] = taking  # written only when the option is taken: undoing it reads this
                if t != none:
                    x = free[k]
                    mates[t].append(x)
                    flagged.update(newly)
                    added[k] = newly
                    was[k] = low[t]
                    if lasting[x] and pitch[x] < low[t]:
                        low[t] = pitch[x]
                    if crowd is not None:
                        kept[k] = code
                        codes[t] = now
                        state += (now - code) * place[t]
                if taking:
                    seats[t] -= 1
                    spare -= 1
                sums[k + 1] = sums[k] + cost + extra
                k += 1
                nxt[k] = 0
                moved = True
                break
            if over:
                # The safety net: the rest of this branch, each note on its cheapest free place.
                for q in range(k, count):
                    for cost, t in choices[q]:
                        if t == none or not mates[t] or self.fits(free[q], t, infos[t].live, mates[t], aheads[t]):
                            break
                    assign[q] = t
                    if t != none:
                        mates[t].append(free[q])
                self.finish(ch, rank, base, node, infos, assign)
                break
            if not moved:
                nxt[k] = 0
                if k == 0:
                    break
                k -= 1
        ch.looked = looked
        return over

    def finish(self, ch: _Chord, rank: int, base: float, node, infos: Sequence[_Track], assign: Sequence[int]) -> None:
        """A finished way of placing the chord after a path (`assign`: the track of each free note, `T` for none):
        priced (`price`), and kept among the chord's `width` best ways when it is one of them; of two ways that leave
        the tracks in the same state only the better is kept. Of ways that cost the same the one of the path made
        first is the better, then the one whose choices come first."""
        cost, ended = self.price(ch, base, infos, assign)
        order = (cost, rank, tuple(assign))
        top, width = ch.top, ch.width
        if len(top) >= width and order >= top[-1][0]:
            return
        state = self.leaves(ch, infos, ended)
        for place, (found, reached, _) in enumerate(top):
            if reached == state:  # of two ways to one state only the better
                if order >= found:
                    return
                del top[place]
                break
        insort(top, (order, state, node), key=lambda item: item[0])
        del top[width:]
        if len(top) >= width:
            ch.bound = top[-1][0][0]

    def price(self, ch: _Chord, base: float, infos: Sequence[_Track], assign: Sequence[int]) -> tuple[float, list]:
        """What a finished way of placing the chord costs after a path that costs `base` (`assign`: the track of each
        free note, `T` for none), every term the head comment states added in its order; and for each track the chord
        put notes on, its notes as the way leaves them (each [note, the note that ended it by legato or -1, whether it
        has paid share]: the older ones first, then the chord's) with how many are older (None where the chord put
        none)."""
        chord, c, since = ch.notes, ch.c, ch.since
        start, held, pitch, fixed, fixed_on = self.start, self.held, self.pitch, self.fixed, self.fixed_on
        w, T, chord_of, legato = self.w, self.T, self.chord_of, self.legato
        none = T
        on = [[] for _ in range(T)]
        placed = []  # the tracks of each note of the chord, in the chord's order
        p = 0
        for x in chord:
            if fixed[x]:
                tracks = fixed_on[x]
            else:
                tracks = (assign[p],) if assign[p] != none else ()
                p += 1
            placed.append(tracks)
            for t in tracks:
                on[t].append(x)
        # legato within each track, from the earliest note of the chord on
        charged: dict[int, float] = {}
        ended: list = [None] * T
        olds: list = [None] * T  # what sounds as the chord begins and was not ended by it
        news: list = [None] * T  # the chord's notes not ended by another of them
        for t in range(T):
            info = infos[t]
            if not on[t]:
                olds[t], news[t] = info.sounding, ()
                continue
            notes = [[a, ender, paid] for a, ender, paid in info.entries]
            behind = len(notes)
            notes.extend([x, -1, False] for x in on[t])
            for x in (sorted(on[t], key=start.__getitem__) if len(on[t]) > 1 else on[t]):
                sx = start[x]
                charge = None
                for note in notes:
                    a, ender, _ = note
                    if start[a] < sx and (start[ender] if ender >= 0 else held[a]) > sx and legato(a, x):
                        cost = w.legato * (self.held_at[a] - self.at[x])
                        charge = cost if charge is None else charge + cost
                        note[1] = x
                if charge is not None:
                    charged[x * T + t] = charge
            ended[t] = (notes, behind)
            olds[t] = [(pitch[a], until, a) for a, ender, _ in notes[:behind]
                       for until in [start[ender] if ender >= 0 else held[a]]
                       if until > since and (ender < 0 or chord_of[ender] != c)]
            news[t] = [(pitch[x], x) for x, ender, _ in notes[behind:] if ender < 0]
        crossings = self.crossed(ch, placed, olds, news)
        shares, splits = self.joined(ch, placed, ended, olds, news)
        # the cost, in the stated order: each note's height, step and legato on each of its tracks
        cost = base
        p = -1
        for x, tracks in zip(chord, placed):
            if not fixed[x]:
                p += 1
                if not tracks:
                    cost += w.spill
            for t in tracks:
                h, s = infos[t].fixed[x] if fixed[x] else infos[t].free[p]
                cost += h
                cost += s
                if x * T + t in charged:
                    cost += charged[x * T + t]
        for crossing in crossings:
            cost += crossing
        for _ in range(shares):
            cost += w.share
        for _ in range(splits):
            cost += w.split
        return cost, ended

    def crossed(self, ch: _Chord, placed: Sequence[Sequence[int]], olds: Sequence, news: Sequence) -> list[float]:
        """What each crossing of a finished way costs, in the order they are added: for each note of the chord on each
        of its tracks (`placed`), against every other track by the line it draws there at the note's start (`olds`:
        what sounds there as the chord begins and was not ended by it, `news`: the chord's notes there not ended by
        another of them); a pair of the chord's notes that each find the other so once."""
        chord, c = ch.notes, ch.c
        start, pitch, T, chord_of, w = self.start, self.pitch, self.T, self.chord_of, self.w
        crossings = []
        pairs = set()
        for x, tracks in zip(chord, placed):
            sx, px = start[x], pitch[x]
            for t in tracks:
                for u in range(T):
                    if u == t:
                        continue
                    # u's line: its lowest note sounding when u is above t, its highest when below; of
                    # notes of one pitch the chord's own, so that a pair of the chord is seen as one
                    line, by = None, -1
                    for tone, a in news[u]:
                        if line is None or (tone < line if u < t else tone > line):
                            line, by = tone, a
                    for tone, until, a in olds[u]:
                        if until > sx and (line is None or (tone < line if u < t else tone > line)):
                            line, by = tone, a
                    if line is None:
                        continue
                    beyond = px - line if u < t else line - px
                    if beyond <= 0:
                        continue
                    if chord_of[by] == c:
                        pair = (min(x * T + t, by * T + u), max(x * T + t, by * T + u))
                        if pair in pairs:
                            continue
                        pairs.add(pair)
                    crossings.append(rules.crossing(beyond, w))
        return crossings

    def joined(self, ch: _Chord, placed: Sequence[Sequence[int]], ended: Sequence, olds: Sequence,
               news: Sequence) -> tuple[int, int]:
        """How many shares and how many splits a finished way pays: who is joined on each track, each note paying the
        first time (its flag in `ended` is set), and who is together with a note while a track it may go to is
        silent."""
        chord, c = ch.notes, ch.c
        start, held, T, chord_of, allowed = self.start, self.held, self.T, self.chord_of, self.allowed
        shares = splits = 0
        together: set[tuple[int, int]] = set()
        for t in range(T):
            if ended[t] is None:
                continue
            notes, behind = ended[t]
            older = [(start[ender] if ender >= 0 else held[a], note) for note in notes[:behind]
                     for a, ender, _ in [note] if ender < 0 or chord_of[ender] != c]
            fresh = [note for note in notes[behind:] if note[1] < 0]
            for x, _, _ in notes[behind:]:  # x joins every older note that sounds as it begins
                for until, note in older:
                    if until > start[x]:
                        together.add((x, t))
                        if not note[2]:
                            note[2] = True
                            shares += 1
            for i, note in enumerate(fresh):  # two notes of the chord together join each other
                for mate in fresh[i + 1:]:
                    if self.together(note[0], mate[0]):
                        together.update(((note[0], t), (mate[0], t)))
                        for one in (note, mate):
                            if not one[2]:
                                one[2] = True
                                shares += 1
        for x, tracks in zip(chord, placed):
            sx = start[x]
            for t in tracks:
                # together with a note on t, while a track x may go to is silent
                if (x, t) in together and any(v != t and not news[v]
                                              and not any(until > sx for _, until, _ in olds[v])
                                              for v in allowed[x]):
                    splits += 1
        return shares, splits

    def leaves(self, ch: _Chord, infos: Sequence[_Track], ended: Sequence) -> tuple:
        """The state a finished way leaves the tracks in for the next chord (`ended` as `price` gives it): on each
        track the chord put notes on, its notes of the chord, and the older ones that still matter then (`stays`);
        on any other what it passes on (`_Track.kept`)."""
        since_next = ch.since_next
        state = []
        for t in range(self.T):
            if ended[t] is None:
                state.append(infos[t].kept)
                continue
            notes, behind = ended[t]
            codes = [self.code(a, ender, paid) for a, ender, paid in notes]
            state.append((tuple(sorted(codes[behind:])),
                          tuple(sorted(code for code in codes[:behind]
                                       if since_next is None or self.stays(code, since_next)))))
        return tuple(state)
