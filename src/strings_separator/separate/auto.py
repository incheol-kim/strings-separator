"""The automatic choice of the ensemble, and what may be done after it.

The choice: the fewest instruments that hold the notes. A candidate is a subset of the five strings that
holds the instruments that must be there (those of the targets a fixed note keeps and of the sources
pinned to one), and that holds the first violin wherever it holds the second, unless the second must be
there (no score has a second violin without a first: a lone violin is the first): the kept targets and
a track for every other instrument of it. Every candidate is tried
with divisi 1 on every track and the targets' own settings left out: a larger divisi, the piece's or a
track's own, never draws the notes onto fewer instruments. The allowance is what the full ensemble (all
five) leaves without a seat and 2% of the notes that play, and of the smallest candidates within it one
is chosen, by the engine's own trials:

- "deal": every candidate is dealt; of one size the one that leaves the fewest notes without a seat
  wins, then the first in the fill order.
- "rules": the trials are the search's own, quick ones (`WIDTH` paths), and fewer of them. A candidate
  that a count shows must leave more notes without a seat than the allowance is not run
  (`_least_lost`). The sizes are run from the smallest; at the first size where one stays within the
  allowance every candidate of it is run, and of those within it the cheapest wins (the search's cost,
  which holds the notes without a seat and how well the notes sit), then the first in the fill order.
- "model": the choice is the rules' (their trials, their weights, no score of the network): the
  network's probabilities hang on the instruments it is told, so one candidate's cost under it does not
  compare with another's, while the rules' does. What follows the choice is the model's: the renders of
  the extends and of safe, and the refused targets' hint. (When the program cannot use its model, it is
  "rules" throughout; and for a piece the model fails while it scores, `model.Failed`, those are the rules', and
  NoSafeEnsemble names the engine of the render it rests on.)

After the choice, when asked (alike for every engine), the targets are rendered with the piece's real
settings, and while the engine sends notes to other the two extends try steps that may seat them, each
kept only when the render leaves fewer notes there: a track's divisi one higher (up to `divisi_to`),
else a new track (while there are fewer than `tracks_to`). Every step tried is a render of its own, so
the steps stop after MOST_STEPS of them. `safe` is the check after it all: a note still left, and
NoSafeEnsemble, which says how many of the notes left no instrument may take, and whether larger
numbers would let the extends try more or the steps stopped at MOST_STEPS. Notes handled by hand
(fixed on any track, the other one too, or deleted) never count: only what the engine itself sends to
other, which is what `Overflow` holds.
"""

from bisect import insort
from dataclasses import replace
from itertools import combinations
from typing import Sequence

from ..instruments import STRINGS
from ..midi_io import Document
from ..project import ProjectState, TargetState, divisi_of, in_score_order, new_target_id, playing, split_note_id
from . import DEFAULT_ENGINE, divisi_hint, engine_of, model, progress, separate, terms_of
from .decode import FAST, decode
from .prepare import Prepared, prepared
from .report import Overflow

MOST_DIVISI = 6  # the largest divisi `divisi_to` may name, the largest one may set on the page; `tracks_to` has no limit
# The most steps the extends try, each a render of the piece on more seats than the one before: counted, never
# timed, so that the same input gives the same targets on any computer. Set by the sample sketches: of 8, 12, 16 and
# 24 the smallest that changes the result of none of them (auto-arrange from each .one and .human sketch track alone,
# with divisi extend to and track extend to at 2 and 0, 0 and 6, 2 and 6, 3 and 8, and the Mozart serenade's second
# movement as it opens with 2 and 5 and with 6 and 16, safe on: five steps at the most).
MOST_STEPS = 8
WIDTH = FAST  # the paths the search keeps in the trials of the choice
_OVERFLOW_SHARE = 0.02
_FILL_ORDER = ("vn1", "vc", "va", "vn2", "cb")  # the order the instruments are taken in on a tie


class NoSafeEnsemble(Exception):
    """Auto-arrange with safe: the targets chosen, extended as far as asked, still leave notes that the
    engine sends to other. `overflow` is the count of the last render, with the search's divisi hint
    for those targets when notes lack a seat (`divisi_hint`). Of the notes it left, `hopeless`
    no string instrument may take at all (no range holds the pitch, or the source is pinned to an
    instrument whose range does not hold it), so no setting seats them; `more` says whether larger
    numbers would let the extends try a further step (`_more`); `stopped` is how many steps the extends
    tried before they stopped at MOST_STEPS with a step still to try, and 0 when they did not stop so
    (when they did, larger numbers would let them try nothing more, and `more` is false). `engine` is the
    engine the last render ran with, the one the refusal rests on (a name of ENGINES: "rules" when the model
    was asked for and failed while it scored the piece), so that its caller can say why not the model."""

    def __init__(self, overflow: Overflow, *, hopeless: int, more: bool, stopped: int, engine: str):
        super().__init__(f"{_lost(overflow)} notes still go to other")
        self.overflow = overflow
        self.hopeless = hopeless
        self.more = more
        self.stopped = stopped
        self.engine = engine


def _subsets(required: set[str]):
    """The candidates' instruments, by size: every subset of the strings that holds `required`, and the first violin
    wherever it holds the second unless the second is required."""
    for size in range(len(STRINGS) + 1):
        for chosen in combinations(STRINGS, size):
            if required <= set(chosen) and ("vn1" in chosen or "vn2" not in chosen or "vn2" in required):
                yield chosen


def auto_targets(doc: Document, state: ProjectState, *, engine: str = DEFAULT_ENGINE, safe: bool = False,
                 divisi_to: int = 0, tracks_to: int = 0) -> tuple[TargetState, ...]:
    """The targets chosen by the engine of that name, in score order (`project.in_score_order`): every
    target a fixed note names, kept as it is (an other track the engine made stays one it may take away
    again, a track keeps its own settings), and a track for every other instrument chosen: one of that
    instrument that was there, with its own settings, else a new one that follows the piece's.

    The extends: `divisi_to` (a whole number 0 to MOST_DIVISI) may raise the divisi of a track below it,
    written as the track's own; `tracks_to` (a whole number 0 or more) may add tracks while there are
    fewer than that; 0, and a number no more than what is there, does nothing. With `safe`,
    NoSafeEnsemble when the engine still sends a note to other. With none of the three the targets are
    not even rendered. "model" is the engine of the trained model when the program can use it, else
    "rules" (`separate.engine_of`).

    Watched (`progress.watching`), it tells its parts: "choice" while it tries the candidates (the trial
    that runs, of as many as there are candidates: each is run once at the most; a trial of the search
    tells its chords as the phase "search"), then "extend" while it renders the extends (the usual
    choice's render as step 0, then each step tried, of MOST_STEPS); the renders inside tell their phases
    under it. It leaves by `progress.Stopped` when a stop was asked."""
    engine, trained = engine_of(engine)
    if not _whole(divisi_to) or not 0 <= divisi_to <= MOST_DIVISI:
        raise ValueError(f"divisi_to is a whole number from 0 to {MOST_DIVISI}, not {divisi_to!r}")
    if not _whole(tracks_to) or tracks_to < 0:
        raise ValueError(f"tracks_to is a whole number from 0 up, not {tracks_to!r}")
    targets = _chosen(doc, state, engine)
    if not (safe or divisi_to or tracks_to):
        return targets
    return _extended(doc, state, targets, engine, safe, divisi_to, tracks_to, trained)


def _chosen(doc: Document, state: ProjectState, engine: str) -> tuple[TargetState, ...]:
    """The usual choice of the engine, in score order: the dealing engine's by dealing, the others' by the rules'
    trials."""
    named = {id for ids in state.manual.values() for id in ids}
    kept = tuple(t for t in state.targets if t.id in named)
    notes = playing(doc, state)
    if not notes:
        return in_score_order(kept)

    used = {split_note_id(id)[0] for id, _ in notes}
    required = {state.sources[track].instrument for track in used} | {t.instrument for t in kept}
    required.discard("other")
    trial = replace(state, divisi=1, doubling=False)

    def candidate(instruments):
        have = {t.instrument for t in kept}
        targets = [replace(t, divisi=None, doubling_main=None, doubling_sub=None) for t in kept]
        for instrument in instruments:
            if instrument not in have:
                targets.append(TargetState(new_target_id([*state.targets, *targets]), instrument))
        return tuple(targets)

    candidates = [(instruments, targets) for instruments in _subsets(required)
                  for targets in [candidate(instruments)] if targets]
    choose = _by_dealing if engine == "deal" else _by_search
    instruments = choose(doc, trial, candidates, _OVERFLOW_SHARE * len(notes))
    return in_score_order(_with_ids(kept, instruments, state))


def _by_dealing(doc, trial, candidates, share):
    """The instruments chosen by dealing every candidate (instruments, targets) with the trial's
    settings: of the smallest within the allowance (the full ensemble's notes without a seat and
    `share` more) the one with the fewest without a seat, then the first in the fill order."""
    tried = []
    for step, (instruments, targets) in enumerate(candidates, 1):
        progress.part("choice", step, len(candidates))
        found = separate(doc, replace(trial, targets=targets), engine="deal").overflow
        tried.append((len(targets), _lost(found), _places(instruments), instruments))
    full = next(lost for _, lost, _, instruments in tried if len(instruments) == len(STRINGS))
    return min((t for t in tried if t[1] <= full + share), key=lambda t: t[:3])[3]


def _by_search(doc, trial, candidates, share):
    """The instruments chosen by the rules' quick trials of the candidates (instruments, targets):
    by size from the smallest, leaving out those that `_least_lost` shows to leave more notes without
    a seat than the allowance; of the first size where one stays within it, the cheapest (the search's
    cost, then the fill order)."""
    progress.part("choice", 0, len(candidates))
    prep = prepared(doc, trial)  # what plays and when does not hang on the targets
    runs = 0

    def run(targets):
        nonlocal runs
        runs += 1  # each candidate is run once at the most
        progress.part("choice", runs, len(candidates))
        progress.phase("search", len(prep.chords))
        found = decode(prep, replace(trial, targets=targets), width=WIDTH)
        return len(found.reasons), found.cost

    full = next(targets for instruments, targets in candidates if len(instruments) == len(STRINGS))
    full_run = run(full)
    allowance = full_run[0] + share
    by_size: dict[int, list] = {}
    for instruments, targets in candidates:
        by_size.setdefault(len(targets), []).append((instruments, targets))
    # The full ensemble is the only candidate of the largest size and always within the allowance.
    for size in sorted(by_size):
        within = []
        for instruments, targets in by_size[size]:
            if targets is full:
                lost, cost = full_run
            elif _least_lost(prep, replace(trial, targets=targets)) > allowance:
                continue
            else:
                lost, cost = run(targets)
            if lost <= allowance:
                within.append((cost, _places(instruments), instruments))
        if within:
            return min(within, key=lambda found: found[:2])[2]
    raise AssertionError("the full ensemble is always within the allowance")


def _least_lost(prep: Prepared, state: ProjectState) -> int:
    """At least how many notes the search leaves without a seat on the targets of `state`: never more
    than it leaves, so that a candidate this shows to leave too many need not be run. A note fixed by
    hand never counts. Of the others every note that no track may take (by its range and its source's
    pinned instrument) is left, and of the rest as many as must go so that no more of them sound at one
    time than the tracks' divisi add up to (`_must_go`).

    Why that is never more than the search leaves. Here a note sounds from its start to `until`: the
    start of the first later note, of any track, that it is legato with, else its held end. On its own
    track a note sounds at least that long, since there only a later note of that track that it is legato
    with ends it before its held end. The search lets no more notes sound on a track at the start of any
    note of it than the track's divisi, and the most notes sound at once at the start of one; so of the
    notes it seats no more than the divisi add up to sound at one time here. They are spans that may all
    stay, and so at least as many of the others are left as `_must_go` counts, which is the fewest that
    must go. A note of no length sounds at no time here and is left out of that count."""
    left, spans, room = _room(prep, state)
    return left + _must_go(spans, room)


def least_short(prep: Prepared, state: ProjectState) -> int:
    """At least how many notes the search leaves short of a seat on the targets of `state`: the notes of
    `_least_lost` that some track may take, as many as must go so that no more of them sound at one time
    than the divisi add up to (the notes no track may take are left for their range or their source, never
    short of a seat). The divisi hint asks it before it runs a search that could not seat every note."""
    _, spans, room = _room(prep, state)
    return _must_go(spans, room)


def _room(prep: Prepared, state: ProjectState) -> tuple[int, list[tuple[int, int]], int]:
    """For the counts above: how many notes not fixed by hand no track may take (by its range and its
    source's pinned instrument), the spans (start, until) of the others that sound for a time, and the
    seats the tracks' divisi add up to."""
    tracks = [t for t in state.targets if t.instrument != "other"]
    reach = [(t.instrument, *state.ranges[t.instrument]) for t in tracks]
    left, spans = 0, []
    for note in prep.notes:
        if note.id in state.manual:
            continue
        pinned = state.sources[note.source].instrument
        if any(pinned in ("other", instrument) and low <= note.pitch <= high for instrument, low, high in reach):
            if note.until > note.start:
                spans.append((note.start, note.until))
        else:
            left += 1
    return left, spans, sum(divisi_of(state, t) for t in tracks)


def _must_go(spans: Sequence[tuple[int, int]], room: int) -> int:
    """The fewest of the spans (start, stop) that must go so that no more than `room` of the others
    sound at one time (a span sounds from its start until before its stop). Walking them by start,
    whenever more than `room` sound the one that stops last goes. That is the fewest: there one of them
    must go whatever is kept, and of the choices the one that stops last leaves the spans kept so far
    the least in the way of every span still to come."""
    gone = 0
    sounding: list[int] = []  # the stops of the spans kept that sound where the walk is, in order
    for start, stop in sorted(spans):
        while sounding and sounding[0] <= start:
            sounding.pop(0)
        insort(sounding, stop)
        if len(sounding) > room:
            sounding.pop()
            gone += 1
    return gone


def _extended(doc, state, targets, engine, safe, divisi_to, tracks_to, trained=None):
    """The usual choice `targets` rendered with the piece's real settings and, while the engine sends
    notes to other, the steps of the extends (`_steps`), each rendered: a step that leaves fewer notes
    there is kept and the steps start again; one that does not is taken back and the next is tried, until
    none is left, or until MOST_STEPS steps have been tried, where the targets of the last step kept
    stand. Then the check of safe. (`engine` is the one that runs, `trained` its model for "model".)"""
    played = {id: (note.pitch, split_note_id(id)[0]) for id, note in playing(doc, state)}

    def render(targets):
        """What the engine sends to other with these targets: the count, and the pitch and source of
        each such note (a note fixed there by hand is not one); and the engine that ran. Without the
        divisi hint: only the last render's count is ever shown, and the hint costs searches of its own."""
        result = separate(doc, replace(state, targets=targets), engine=engine, hint=False)
        other = next((t.id for t in result.targets if t.instrument == "other"), None)
        sent = [id for id, where in result.placement.items() if where == (other,) and id not in state.manual]
        return result.overflow, [played[id] for id in sent], result.engine

    progress.part("extend", 0, MOST_STEPS)
    overflow, left, ran = render(targets)
    tried, stopped = 0, False
    while left and not stopped:
        for step in _steps(targets, left, state, divisi_to, tracks_to):
            if tried == MOST_STEPS:  # a step still to try, and no render left for it
                stopped = True
                break
            tried += 1
            progress.part("extend", tried, MOST_STEPS)
            found, still, its = render(step)
            if len(still) < len(left):
                targets, overflow, left, ran = step, found, still, its
                break
        else:  # no step seats another note
            break
    if safe and left:
        if engine != "deal" and overflow.short:  # the hint of the targets refused, worked out once
            final = replace(state, targets=targets)
            prep = prepared(doc, final)
            try:
                terms = terms_of(trained, prep, final)
            except model.Failed as failed:  # (the model failed while it scored: its renders above were the rules')
                model.said_failed(failed)
                terms = {}
            overflow = replace(overflow, divisi_hint=divisi_hint(prep, final, **terms))
        hopeless = sum(1 for pitch, source in left if not any(_may_take(i, pitch, source, state) for i in STRINGS))
        more = not stopped and _more(targets, left, state, divisi_to, tracks_to)
        raise NoSafeEnsemble(overflow, hopeless=hopeless, more=more, stopped=tried if stopped else 0, engine=ran)
    return targets


def _may_take(instrument: str, pitch: int, source: str, state: ProjectState) -> bool:
    """Whether a track of the instrument may take a note of that pitch and source: its range holds the
    pitch, and the source is not pinned to another instrument."""
    low, high = state.ranges[instrument]
    return low <= pitch <= high and state.sources[source].instrument in ("other", instrument)


def _more(targets, left, state, divisi_to, tracks_to) -> bool:
    """Whether larger numbers would let the extends try a further step for the notes `left` (pitch and
    source) by the targets where the steps ended: a track (not other) that may take one of them has a
    divisi at or above `divisi_to` and below MOST_DIVISI; or an instrument may take one while the
    targets that are not other already number `tracks_to` or more."""
    takers = {i for i in STRINGS if any(_may_take(i, pitch, source, state) for pitch, source in left)}
    tracks = [t for t in targets if t.instrument != "other"]
    if any(t.instrument in takers and divisi_to <= divisi_of(state, t) < MOST_DIVISI for t in tracks):
        return True
    return bool(takers) and len(tracks) >= tracks_to


def _steps(targets, left, state, divisi_to, tracks_to):
    """The steps the extends may try next, each as the targets it gives, the likely one first.

    (a) A track (not other) whose divisi is below `divisi_to` and that may take a note left, its divisi
    one higher, written as its own: the track that may take the most first, then by the fill order of
    its instrument, then by its place. (b) Only after those, while fewer than `tracks_to` targets are not
    other: a new track (following the piece's settings) of an instrument that may take a note left: the
    one that may take the most first, then one that has no track yet, then by the fill order. A track
    or an instrument may take a note when its range holds the pitch and the note's source is not pinned
    to another instrument."""
    may_take = {instrument: sum(1 for pitch, source in left if _may_take(instrument, pitch, source, state))
                for instrument in STRINGS}
    tracks = [(place, t) for place, t in enumerate(targets) if t.instrument != "other"]
    raisable = sorted((-may_take[t.instrument], _FILL_ORDER.index(t.instrument), place) for place, t in tracks
                      if divisi_of(state, t) < divisi_to and may_take[t.instrument])
    for _, _, place in raisable:
        raised = replace(targets[place], divisi=divisi_of(state, targets[place]) + 1)
        yield (*targets[:place], raised, *targets[place + 1:])
    if len(tracks) < tracks_to:
        have = {t.instrument for _, t in tracks}
        for _, _, _, instrument in sorted((-may_take[i], i in have, _FILL_ORDER.index(i), i)
                                          for i in STRINGS if may_take[i]):
            new = TargetState(new_target_id([*state.targets, *targets]), instrument)
            yield in_score_order((*targets, new))


def _lost(overflow: Overflow) -> int:
    """The notes the engine itself sent to other."""
    return overflow.short + overflow.out_of_range + overflow.pinned


def _places(instruments) -> tuple[int, ...]:
    """The places of the instruments in the fill order, for a tie."""
    return tuple(sorted(_FILL_ORDER.index(i) for i in instruments))


def _whole(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _with_ids(kept, instruments, state):
    """The kept targets and a track for every other chosen instrument: an existing target of that
    instrument that is not used yet, with its id and its own settings (not made by the engine), else
    a new one."""
    result = list(kept)
    taken = {t.id for t in kept}
    have = {t.instrument for t in kept}
    for instrument in STRINGS:
        if instrument not in instruments or instrument in have:
            continue
        old = next((t for t in state.targets if t.instrument == instrument and t.id not in taken), None)
        new = replace(old, auto=False) if old else TargetState(new_target_id([*state.targets, *result]), instrument)
        result.append(new)
        taken.add(new.id)
    return tuple(result)
