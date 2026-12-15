"""Fits the weights of the program's engine that follows the lines of the music (`separate/rules.json`) on the
validation works, and the centres of the instruments on the training works; or, with `--engine model`, the weights
of the engine of the trained model (the search with the network's two terms) into the model's description.

    uv run python fit_rules.py [--workers N] [--rounds 4] [--check]
    uv run python fit_rules.py --engine model [--model ../models/separator.onnx] [--workers N] [--rounds 4] [--check]
    uv run python fit_rules.py --engine model --passes [--model ...] [--workers N]

1. The centres: for each string instrument the mean pitch of its notes in the parts files of the training works
   (`splits.json`: train), to one decimal. An instrument training holds no note of keeps the centre the file has.
2. The score of a set of weights: the engine (`decode`, called with these weights and centres, at its own width)
   on the three sketches of every validation work (one, two, human), each with a target for each instrument of its
   answer and divisi 1, as the score sheet runs it (`evaluate.score`); the notes placed right, added up, and of two
   scores with as many the one whose links (`evaluate.count`, added up) have the higher F1 (`Tally`). The sketches
   are scored in parallel, one a job; the counts are added in the order of the jobs, so that the score does not
   depend on the number of workers.
3. The search: from the file's weights, one weight at a time in the order of `ORDER`, each tried at 0.5, 0.7, 1.4
   and 2 times its value (a weight of 0 at 0.25 and 1), rounded to four significant digits; it moves to the best of
   them when that scores higher than the present value (never on a tie). A round is one pass over the weights; the
   search ends after a round that moved nothing, or after `--rounds` rounds. Then pull, which only acts next to a
   note fixed by hand, the same way on the score with 2% of each sketch's notes fixed on their true tracks
   (`evaluate.hints_for`), until a pass moves nothing or after four passes. Then share and split, which only act
   on a track that may take more than one note at once, the same way on the score with every target at divisi 2
   (as the sheet's `--divisi 2`), share before split in each pass over the two, until a pass moves neither or
   after eight passes: at divisi 1, as the sketches of step 2 are, they never act. A value of share at which two
   shares would cost as much as a spill is not tried, and a line says so: a note held under a line saves two
   shares when it is taken off its track (its own and that of the one note it joins as it begins), so below
   that such a note never goes to other on share's account. The guard covers that case, not every note: one
   that alone joins more notes saves more, such as a note of a chord between two short mates that do not
   overlap each other, which saves three.
4. Leaving a term out: for each term of `LEFT_OUT` the score with its weight at 0 and the others as fitted, beside
   the score of the whole. A term whose absence scores higher than the whole is set to 0 and the search of 3 runs
   once more from there; the table is then made again.
5. It writes rules.json: the weights, the centres, and under "fitted" what they were fitted on and how they score
   (with hints and at divisi 2 too; no clock and no path); and prints the moves, the table and the scores. `--check`
   scores the file's weights again and says whether that is what its record says (exit status 1 when it is not);
   it writes nothing.

The engine of the trained model (`--engine model`, the model `--model`, the program's by default): the same search
on the same scores, each sketch scored by the search with the network's scores (`model.scores`, made once for each
sketch and each set of fixed notes, which the network is told of: the sketches with hints are scored apart), from
rules.json's weights with the network's two terms, model and link, at 1, and with rules.json's centres (they are
not fitted again). Model and link come first in the order of the search and are left out one at a time like the
rules' terms; spill is not searched. Two passes follow the search. First the crossing: cross and cross_step are set to
the rules engine's (rules.json's), by the owner's decision (`CROSSING`, `take_crossing`): the search lowers them on
the validation works, made from printed scores, where parts cross, but played by hand the notes of a chord keep the
order of their pitches; every other weight stays as the search found it. Then the last pass: a note goes to other only
where it fits nowhere, and the score has no scale (searched, spill fell below what the network's term costs a note on a
track; held, the other weights grew around it), so it sets spill by how many notes go to other: with the other weights
fixed, rules.json's spill times each of SPILL_TIMES is scored at divisi 1 and at divisi 2, and the smallest times is
taken whose notes on other at divisi 2 are no more than the rules engine's (scored the same way) or than 1.1 times the
fewest the sweep reaches; unless it costs more than 0.2 points of accuracy at divisi 1 or 2 against times 1, when
nothing is written and a sentence says why (`raise_spill`). `--passes` runs the two passes alone, the same way, on the
weights the search found, which the description holds (its record keeps what the search found for the crossing
weights): the search is deterministic, so that is what the whole command writes, as long as the search began where it
would begin today (rules.json's weights and centres, which the record says; else nothing is written). The
weights, the centres and the record ("fitted", with "crossing" and "spill_pass" for the two passes) go into the model's
description (the .json beside it), whose other fields stay as they are, but for its doubling threshold
(`fit_doubling.py`): chosen on the placements of the weights and centres there, it is taken out, and a line says so,
when they change; `--check --engine model` checks that record.

Nothing here looks at the test sets, MusicNet or the program's test pieces.
"""

import argparse
import dataclasses
import json
import os
import sys
from fractions import Fraction
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

import numpy as np

import strings_separator.separate
from evaluate import count, hints_for, only_the_sketch, times_of
from lab.baselines import answers, program_state
from lab.corpus import (DEFAULT_VARIANTS, VARIANTS, Incomplete, Work, formation_of, load as load_parts, read_index,
                        sketch_of)
from lab.splits import check_fit, read_split
from strings_separator.instruments import STRINGS
from strings_separator.project import TargetState, new_target_id
from strings_separator.separate import model as program_model
from strings_separator.separate.decode import decode
from strings_separator.separate.model import Model, ModelProblem, Scores, scores
from strings_separator.separate.prepare import prepared
from strings_separator.separate.rules import Weights, load, read

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
SPLITS = HERE / "splits.json"
RULES = Path(strings_separator.separate.__file__).parent / "rules.json"
MODEL = program_model.MODEL_FILE  # the program's model, whose description the engine of the model reads its weights from

# The weights the search moves, in its order: the steps of a line first, then the height, the crossings, the
# legato and the spill. Pull, then share and split are fitted after them, on scores of their own.
ORDER = ("leap", "rest", "enter", "tilt", "outside", "cross", "cross_step", "legato", "spill")
# The terms left out one at a time: not enter (a track that is not entered never holds a line), spill (a note must
# be dearer on no track than on any), pull, share or split (fitted on other scores).
LEFT_OUT = ("tilt", "outside", "leap", "rest", "cross", "cross_step", "legato")
# For the engine of the trained model: the network's two terms first, then the rules' as above but spill, which the
# search leaves at the rules' (rules.json's): a note goes to other only where it fits nowhere. Searched, spill fell
# below what the network's term costs a note on a track, and notes a track could take went to other, said to be short
# of a seat (which the safe check and the extends then act on); held, the search scaled the other weights up around
# it (the score has no scale), with as many such notes. So a last pass raises spill alone, by how many notes go to
# other (`raise_spill`). MODEL_START is where the network's terms start.
MODEL_TERMS = ("model", "link")
MODEL_ORDER = (*MODEL_TERMS, *(name for name in ORDER if name != "spill"))
MODEL_LEFT_OUT = (*MODEL_TERMS, *LEFT_OUT)
MODEL_START = 1.0
# The weights of the engine of the model that are the rules engine's (rules.json's), not the search's, by the owner's
# decision: set after the search, before the last pass (`take_crossing`). The search lowers them on the validation works,
# made from printed scores, where parts cross; played by hand, the notes of a chord keep the order of their pitches.
CROSSING = ("cross", "cross_step")
CROSSING_WHY = ("the rules engine's (rules.json), by the owner's decision: played by hand, the notes of a chord keep the "
                "order of their pitches, where the printed scores of the validation works cross parts")
# The last pass of the engine of the model, spill alone (`raise_spill`): the times of the rules' spill it tries, how far
# above the fewest notes on other the sweep reaches the count chosen may be, and how many points of accuracy, at divisi
# 1 or at divisi 2, the spill chosen may cost against the rules' spill.
SPILL_TIMES = (1, 1.5, 2, 3, 4, 6, 8, 12, 16)
SPILL_ROOM = 1.1
SPILL_GUARD = 0.2
DIVIDED = ("share", "split")  # the weights fitted on the score at divisi 2, in their order
MULTIPLIERS = (0.5, 0.7, 1.4, 2.0)
FROM_ZERO = (0.25, 1.0)  # what a weight of 0 is tried at
HINTS = 2  # percent of each sketch's notes fixed on their true tracks for the score pull is fitted on
SPLIT_DIVISI = 2  # the divisi of every target for the score share and split are fitted on
PULL_PASSES = 4  # the most passes of pull's search
DIVIDED_PASSES = 8  # the most passes over share and split
FITTED_ON = DEFAULT_VARIANTS  # one, two, human: never played, which the sheet scores only when it is named


# --- the score ----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Tally:
    """The counts of a score added up. Of two tallies the greater has more notes right, and of two with as many
    the one whose links have the higher F1 (`key`). `other`: the notes put on other only."""

    notes: int
    right: int
    true_links: int
    guessed_links: int
    both_links: int
    other: int = 0

    @classmethod
    def of(cls, counts: Iterable[Mapping[str, int]]) -> "Tally":
        """The counts of sketches (as `evaluate.count` gives them) added up, in the order given."""
        names = [field.name for field in dataclasses.fields(cls)]
        sums = dict.fromkeys(names, 0)
        for counted in counts:
            for name in names:
                sums[name] += counted[name]
        return cls(**sums)

    @property
    def f1(self) -> float:
        """The F1 of the links, as a row of the sheet computes it (`evaluate.row_of`)."""
        precision = self.both_links / self.guessed_links if self.guessed_links else 0.0
        recall = self.both_links / self.true_links if self.true_links else 0.0
        return 2 * precision * recall / (precision + recall) if precision + recall else 0.0

    @property
    def key(self) -> tuple[int, float]:
        return self.right, self.f1

    @property
    def accuracy(self) -> float:
        return round(100 * self.right / self.notes, 1) if self.notes else 0.0

    @property
    def link_f1(self) -> float:
        return round(100 * self.f1, 1)

    def __gt__(self, other: "Tally") -> bool:
        return self.key > other.key

    def __lt__(self, other: "Tally") -> bool:
        return self.key < other.key

    def __str__(self) -> str:
        return f"{self.right:,} of {self.notes:,} right ({self.accuracy:.1f}%), link F1 {self.link_f1:.1f}"


@dataclass(frozen=True)
class _Sketch:
    """A sketch as a worker keeps it: the document of its sketch tracks, what the engine computes with, and its
    answer."""

    doc: Any
    formation: tuple[str, ...]
    prep: Any
    targets: tuple[TargetState, ...]  # the formation's, then the other track the program would make
    times: dict[str, float]
    truth: dict[str, frozenset[str]]
    tracks: dict[str, tuple[str, ...]]


_LOADED: dict[tuple[str, str, str], _Sketch] = {}  # what a worker has loaded, by data folder, work and variant


def _sketch(data_dir: Path, work: Work, variant: str) -> _Sketch:
    key = (str(data_dir), work.id, variant)
    found = _LOADED.get(key)
    if found is None:
        doc, truth, tracks = sketch_of(data_dir, work, **VARIANTS[variant])
        doc = only_the_sketch(doc, tracks)
        formation = formation_of(instrument for played in truth.values() for instrument in played)
        state = program_state(doc, formation, 1)
        other = TargetState(new_target_id(state.targets), "other", auto=True)
        # What plays and how it sounds depend neither on the notes fixed by hand nor on the divisi: one preparation
        # serves every score.
        found = _LOADED[key] = _Sketch(doc, formation, prepared(doc, state), (*state.targets, other), times_of(doc),
                                       truth, tracks)
    return found


def _counted(job: tuple) -> dict[str, int]:
    """The counts of one sketch under a set of weights and centres, with `percent` of its notes fixed on their true
    tracks and every target at `divisi`: the search of the program's rules engine (with the network's scores of the
    sketch with those notes fixed, `given`, the engine of the trained model), its placement as `separate` makes it
    (a note that found no seat on the other track), counted as the sheet counts it."""
    data_dir, work, variant, weights, centres, percent, divisi, given = job
    sketch = _sketch(data_dir, work, variant)
    hints = hints_for(work.id, variant, percent, sketch.truth, sketch.formation)
    state = program_state(sketch.doc, sketch.formation, divisi, hints)
    decoded = decode(sketch.prep, state, weights=weights, centres=centres, scores=given)
    other = sketch.targets[-1].id
    placement = {note.id: (other,) if note.id in decoded.reasons else decoded.placement[note.id]
                 for note in sketch.prep.notes}
    guess, where = answers(sketch.targets, placement)
    return count(sketch.times, sketch.truth, sketch.tracks, guess, where, fixed=hints)


def scored(model: Model, sketch: _Sketch, hints: Mapping[str, str]) -> Scores:
    """The network's scores of a sketch with the notes of `hints` fixed on their true tracks, as the program's engine
    of the model makes them for the state it is run with (the network is told of the fixed notes; the divisi is no
    input). Without the query and the key, which the search does not read: they would only be carried to the
    workers."""
    found = scores(model, sketch.prep, program_state(sketch.doc, sketch.formation, 1, hints))
    nothing = np.zeros((len(sketch.prep.notes), 0), dtype=np.float32)
    return dataclasses.replace(found, query=nothing, key=nothing.copy())


class Measure:
    """The score of sets of weights on the validation works (with the centres given, a share of the notes fixed on
    their true tracks and another divisi when asked), each scored once; with a `model`, the score of the engine of
    the trained model. Used as a context: with more than one worker the sketches are scored by a pool of processes,
    the largest first, each worker keeping the sketches it has loaded. The network's scores are made here, in this
    process, once for each sketch and each set of notes fixed on it (`scored`, by the fixed notes themselves), and
    given to the workers with each job."""

    def __init__(self, data_dir: Path, splits: Mapping[str, str], *, workers: int,
                 say: Callable[[str], None] = lambda line: None, model: Model | None = None):
        works = read_index(data_dir / "parts")
        check_fit(works, splits)
        chosen = sorted((work for work in works if splits.get(work.id) == "val"), key=lambda work: work.id)
        self.jobs = [(work, variant) for variant in FITTED_ON for work in chosen]
        # Every sketch is made here, or found kept, before any worker reads it: the workers never write.
        sizes = []
        for place, (work, variant) in enumerate(self.jobs, 1):
            _, truth, _ = sketch_of(data_dir, work, **VARIANTS[variant])
            sizes.append(len(truth))
            say(f"[{place}/{len(self.jobs)}] the {variant} sketch of {work.id}: {len(truth):,} notes")
        self.order = sorted(range(len(self.jobs)), key=lambda job: -sizes[job])  # stable: of one size by job
        self.data_dir, self.workers, self.say, self.model = data_dir, workers, say, model
        self.known: dict[tuple, Tally] = {}
        self.scores: dict[tuple, Scores] = {}  # by work, variant and the notes fixed (id, instrument), sorted
        self.pool: ProcessPoolExecutor | None = None

    def scores_of(self, job: int, percent: float) -> Scores | None:
        """The network's scores of a job's sketch with `percent` of its notes fixed (None without a model), made once
        for those fixed notes."""
        if self.model is None:
            return None
        work, variant = self.jobs[job]
        sketch = _sketch(self.data_dir, work, variant)
        hints = hints_for(work.id, variant, percent, sketch.truth, sketch.formation)
        key = (work.id, variant, tuple(sorted(hints.items())))
        if key not in self.scores:
            self.scores[key] = scored(self.model, sketch, hints)
        return self.scores[key]

    def __enter__(self) -> "Measure":
        if self.workers > 1:
            self.pool = ProcessPoolExecutor(self.workers)
        return self

    def __exit__(self, *raised) -> bool:
        if self.pool is not None:
            self.pool.shutdown(cancel_futures=True)
        _LOADED.clear()  # what this process loaded itself (one worker)
        return False

    def __call__(self, weights: Weights, centres: Mapping[str, float], percent: float = 0, divisi: int = 1) -> Tally:
        memo = (weights, tuple(sorted(centres.items())), percent, divisi)
        if memo not in self.known:
            jobs = [(self.data_dir, *self.jobs[job], weights, dict(centres), percent, divisi,
                     self.scores_of(job, percent)) for job in self.order]
            results = self.pool.map(_counted, jobs) if self.pool is not None else map(_counted, jobs)
            by_job = dict(zip(self.order, results))
            self.known[memo] = Tally.of(by_job[job] for job in range(len(self.jobs)))
            self.say(f"score {len(self.known)}: {self.known[memo]}" + (f" with {percent:g}% fixed" if percent else "")
                     + (f" at divisi {divisi}" if divisi != 1 else ""))
        return self.known[memo]


# --- the centres --------------------------------------------------------------------------------------------------


def centres_of(parts_dir: Path, works: Sequence[Work], splits: Mapping[str, str],
               shipped: Mapping[str, float]) -> dict[str, float]:
    """For each string instrument the mean pitch of its notes in the parts files of the training works, to one
    decimal; the shipped centre for an instrument training holds no note of."""
    sums, counts = dict.fromkeys(STRINGS, 0), dict.fromkeys(STRINGS, 0)
    for work in sorted((work for work in works if splits.get(work.id) == "train"), key=lambda work: work.id):
        doc, parts = load_parts(parts_dir, work)
        for track in doc.tracks:
            instrument = parts.get(track.id)
            if instrument in sums:
                sums[instrument] += sum(note.pitch for note in track.notes)
                counts[instrument] += len(track.notes)
    return {instrument: round(sums[instrument] / counts[instrument], 1) if counts[instrument]
            else float(shipped[instrument]) for instrument in STRINGS}


# --- the search ---------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Move:
    """A weight moved by the search, in its round (a pass, for pull), and the score it moved to."""

    round: int
    weight: str
    before: float
    after: float
    score: Any


def _four_digits(value: float) -> float:
    return float(f"{value:.4g}")


def _tries(value: float) -> list[float]:
    return list(FROM_ZERO) if value == 0 else [_four_digits(value * times) for times in MULTIPLIERS]


def search(key: Callable[[Weights], Any], start: Weights, names: Sequence[str], *, rounds: int,
           tell: Callable[[str], None] = lambda line: None, called: str = "round",
           refuse: Callable[[Weights], str | None] = lambda weights: None) -> tuple[Weights, list[Move], int]:
    """The weights the search reaches from `start` (step 3 of the module's account), moving the weights of `names`
    by the score `key` gives (greater is better); with its moves and the rounds it ran. A value `refuse` gives a
    reason against is not tried, and `tell` hears why."""
    weights, now, moves, ran = start, key(start), [], 0
    for round in range(1, rounds + 1):
        ran, moved = round, False
        for name in names:
            value = getattr(weights, name)
            best, best_score = None, now
            for tried in _tries(value):
                if tried == value:
                    continue
                candidate = dataclasses.replace(weights, **{name: tried})
                why = refuse(candidate)
                if why is not None:
                    tell(f"{called} {round}: {name} {tried:g} not tried: {why}")
                    continue
                score = key(candidate)
                if score > best_score:
                    best, best_score = tried, score
            if best is not None:
                moves.append(Move(round, name, value, best, best_score))
                tell(f"{called} {round}: {name} {value:g} -> {best:g}: {best_score}")
                weights, now, moved = dataclasses.replace(weights, **{name: best}), best_score, True
        if not moved:
            break
    return weights, moves, ran


def _dearer_than_a_spill(weights: Weights) -> str | None:
    """Why a set of weights is not tried at divisi 2: two shares that cost a spill or more would send a note that
    has a seat to other on share's account."""
    if 2 * weights.share >= weights.spill:
        return f"two shares ({2 * weights.share:g}) would cost a spill ({weights.spill:g}) or more"
    return None


def leave_out(key: Callable[[Weights], Any], weights: Weights,
              names: Sequence[str] = LEFT_OUT) -> list[tuple[str, Any]]:
    """The score with each term's weight at 0 and the others as they are, a row a term."""
    return [(name, key(dataclasses.replace(weights, **{name: 0.0}))) for name in names]


@dataclass(frozen=True)
class Fitted:
    weights: Weights
    moves: tuple[Move, ...]  # in the order they were made, pull's, share's and split's among them
    rounds: int  # the rounds the search of ORDER ran, both runs added up when it ran twice
    whole: Any  # the score of the weights
    table: tuple[tuple[str, Any], ...]  # the score with each term of LEFT_OUT left out
    dropped: tuple[str, ...]  # the terms set to 0 because their absence scored higher


def fit_weights(key: Callable[[Weights], Any], key_with_hints: Callable[[Weights], Any],
                key_at_divisi_2: Callable[[Weights], Any], start: Weights, *, rounds: int,
                tell: Callable[[str], None] = lambda line: None, order: Sequence[str] = ORDER,
                left_out: Sequence[str] = LEFT_OUT) -> Fitted:
    """Steps 3 and 4 of the module's account on any scores: `key` for the weights of `order` and the terms
    `left_out`, `key_with_hints` for pull, `key_at_divisi_2` for share and split."""
    def searched(begin: Weights) -> tuple[Weights, list[Move], int]:
        weights, moves, ran = search(key, begin, order, rounds=rounds, tell=tell)
        weights, pulled, _ = search(key_with_hints, weights, ("pull",), rounds=PULL_PASSES, tell=tell,
                                    called="pass with hints")
        weights, divided, _ = search(key_at_divisi_2, weights, DIVIDED, rounds=DIVIDED_PASSES, tell=tell,
                                     called=f"pass at divisi {SPLIT_DIVISI}", refuse=_dearer_than_a_spill)
        return weights, moves + pulled + divided, ran

    weights, moves, ran = searched(start)
    whole, table = key(weights), leave_out(key, weights, left_out)
    dropped = tuple(name for name, score in table if score > whole)
    if dropped:
        tell(f"left out, since the whole scores higher without them: {', '.join(dropped)}; the search again from 0")
        weights, more, again = searched(dataclasses.replace(weights, **dict.fromkeys(dropped, 0.0)))
        moves, ran = moves + more, ran + again
        whole, table = key(weights), leave_out(key, weights, left_out)
    return Fitted(weights, tuple(moves), ran, whole, tuple(table), dropped)


# --- the file -----------------------------------------------------------------------------------------------------


def _scores(plain: Tally, hinted: Tally, percent: float, divided: Tally) -> dict:
    """What a record says of how the weights score: as they are fitted, with hints, and at divisi 2."""
    return {"notes": plain.notes, "right": plain.right, "accuracy": plain.accuracy, "link_f1": plain.link_f1,
            "with_hints": {"percent": percent, "notes": hinted.notes, "right": hinted.right,
                           "accuracy": hinted.accuracy},
            f"at_divisi_{SPLIT_DIVISI}": {"notes": divided.notes, "right": divided.right,
                                          "accuracy": divided.accuracy}}


def _text(data: Mapping) -> str:
    """The file as a person reads it: a line for the weights, one for the centres, and one for each entry of the
    record of the fit."""
    def flat(value) -> str:
        return json.dumps(value, ensure_ascii=False)

    entries = [f' "weights": {flat(data["weights"])}', f' "centres": {flat(data["centres"])}']
    fitted = data["fitted"]
    if isinstance(fitted, dict):
        entries.append(' "fitted": {\n' + ",\n".join(f"  {flat(key)}: {flat(value)}" for key, value in fitted.items())
                       + "\n }")
    else:
        entries.append(f' "fitted": {flat(fitted)}')
    return "{\n" + ",\n".join(entries) + "\n}\n"


def _write(path: Path, data: dict) -> None:
    """Under a passing name and then renamed, so that an interrupted fit leaves the file as it was."""
    passing = path.with_name(path.name + ".partial")
    passing.write_bytes(_text(data).encode("utf-8"))
    passing.replace(path)


def _line(name: str, tally: Tally) -> str:
    return f"{name:<12} {tally.right:>10,} {tally.accuracy:>8.1f} {tally.link_f1:>8.1f}"


def _fitted(measure: Measure, centres: Mapping[str, float], began: Weights, *, rounds: int,
            tell: Callable[[str], None], order: Sequence[str], left_out: Sequence[str]) -> tuple[Fitted, dict]:
    """Steps 3 and 4 on the scores of `measure` from the weights `began`, said as they go and summed up; with how the
    weights found score (`_scores`)."""
    fitted = fit_weights(lambda weights: measure(weights, centres), lambda weights: measure(weights, centres, HINTS),
                         lambda weights: measure(weights, centres, 0, SPLIT_DIVISI), began, rounds=rounds, tell=tell,
                         order=order, left_out=left_out)
    final, hinted = measure(fitted.weights, centres), measure(fitted.weights, centres, HINTS)
    divided = measure(fitted.weights, centres, 0, SPLIT_DIVISI)
    tell(f"(scored {len(measure.known)} times)")
    tell("")
    tell("each term left out (its weight at 0, the others as fitted):")
    tell(f"{'term':<12} {'right':>10} {'accuracy':>8} {'link F1':>8}")
    tell(_line("(all)", fitted.whole))
    for name, score in fitted.table:
        tell(_line(name, score))
    tell("")
    tell("weights: " + ", ".join(f"{name} {value:g}" for name, value in dataclasses.asdict(fitted.weights).items()))
    tell(f"score: {final}; with {HINTS}% of the notes fixed: {hinted.right:,} of {hinted.notes:,} of the others "
         f"right ({hinted.accuracy:.1f}%); at divisi {SPLIT_DIVISI}: {divided}")
    return fitted, _scores(final, hinted, HINTS, divided)


def fit(data_dir: Path, splits: Mapping[str, str], rules_file: Path, *, workers: int, rounds: int = 4,
        tell: Callable[[str], None] = print, say: Callable[[str], None] = lambda line: None) -> dict:
    """Fits the centres and the weights (the module's account) and writes them into `rules_file`, which they
    start from; returns what was written. `tell` is given what the fit finds, `say` its progress."""
    start, shipped_centres = load(rules_file)
    began = Weights(**{name: _four_digits(value) for name, value in dataclasses.asdict(start).items()})
    works = read_index(data_dir / "parts")
    check_fit(works, splits)
    centres = centres_of(data_dir / "parts", works, splits, shipped_centres)
    tell("centres, the mean pitch of the training works' notes: "
         + ", ".join(f"{instrument} {centre:g}" for instrument, centre in centres.items()))
    with Measure(data_dir, splits, workers=workers, say=say) as measure:
        tell(f"the file's weights and centres: {measure(start, shipped_centres)}")
        tell(f"the file's weights, the centres of training: {measure(began, centres)}")
        fitted, scored_as = _fitted(measure, centres, began, rounds=rounds, tell=tell, order=ORDER, left_out=LEFT_OUT)
    record = {"centres_on": "train", "weights_on": "val", "variants": list(FITTED_ON), **scored_as,
              "rounds": fitted.rounds, "started_from": dataclasses.asdict(start)}
    written = {"weights": dataclasses.asdict(fitted.weights), "centres": centres, "fitted": record}
    _write(rules_file, written)
    return written


class Unusable(Exception):
    """The model asked for cannot be read by the program (`model.load`'s problem). The message is the sentence the
    command ends with."""


def usable(model_file: Path) -> Model:
    """The model at `model_file` as the program reads it, its description beside it; Unusable when it cannot."""
    found = program_model.load(model_file)
    if isinstance(found, ModelProblem):
        raise Unusable(f"The model {model_file} cannot be used: {found.value}.")
    return found


class NoSpill(Exception):
    """The last pass would choose a spill that costs more accuracy than SPILL_GUARD: nothing is written. The message
    is the sentence the command ends with."""


@dataclass(frozen=True)
class SpillPass:
    """What the last pass found: the weights with the spill chosen and its times (None when refused), why it refused
    (None when it did not), and its record (the sweep, the rules' count, the times chosen)."""

    weights: Weights | None
    times: float | None
    refused: str | None
    record: dict


def _exactly(tally: Tally) -> Fraction:
    return Fraction(100 * tally.right, tally.notes) if tally.notes else Fraction(0)


def raise_spill(key_1: Callable[[Weights], Tally], key_2: Callable[[Weights], Tally], weights: Weights, *,
                rules_other: int, tell: Callable[[str], None] = lambda line: None) -> SpillPass:
    """The last pass of the fit of the engine of the model: with the other weights fixed, spill times each of
    SPILL_TIMES (the first 1: the spill of `weights`, the rules'), scored at divisi 1 (`key_1`) and at divisi 2
    (`key_2`, which counts the notes put on other). The times chosen is the smallest whose count at divisi 2 is no more
    than the rules' (`rules_other`, the rules engine's at divisi 2) or than SPILL_ROOM times the fewest the sweep
    reaches, whichever is more; refused when that spill costs more than SPILL_GUARD points of accuracy (exact, pooled)
    at divisi 1 or at divisi 2 against the first."""
    rows = []
    for times in SPILL_TIMES:
        tried = dataclasses.replace(weights, spill=_four_digits(weights.spill * times))
        rows.append((times, tried, key_1(tried), key_2(tried)))
    fewest = min(divided.other for _, _, _, divided in rows)
    times, chosen, plain, divided = next(row for row in rows if row[3].other <= max(rules_other, SPILL_ROOM * fewest))
    tell(f"the last pass, spill alone (the rules leave {rules_other:,} notes on other at divisi {SPLIT_DIVISI}):")
    tell(f"{'times':>6} {'spill':>7} {'other':>7} {'accuracy':>9} {'link F1':>8} {'at divisi 2':>12} {'link F1':>8}")
    for each, tried, one, two in rows:
        tell(f"{each:>6g} {tried.spill:>7g} {two.other:>7,} {one.accuracy:>9.1f} {one.link_f1:>8.1f} "
             f"{two.accuracy:>12.1f} {two.link_f1:>8.1f}" + ("  <- chosen" if each == times else ""))
    record = {"times": list(SPILL_TIMES), "room": SPILL_ROOM, "guard": SPILL_GUARD,
              f"rules_other_at_divisi_{SPLIT_DIVISI}": rules_other, "chosen": times,
              "sweep": [{"times": each, "spill": tried.spill, f"other_at_divisi_{SPLIT_DIVISI}": two.other,
                         "right": one.right, "accuracy": one.accuracy, "link_f1": one.link_f1,
                         f"at_divisi_{SPLIT_DIVISI}": {"right": two.right, "accuracy": two.accuracy,
                                                       "link_f1": two.link_f1}}
                        for each, tried, one, two in rows]}
    first = rows[0]
    for divisi, before, after in ((1, first[2], plain), (SPLIT_DIVISI, first[3], divided)):
        cost = _exactly(before) - _exactly(after)
        if cost > Fraction(str(SPILL_GUARD)):
            return SpillPass(None, None, f"spill times {times:g} ({chosen.spill:g}) would cost {float(cost):.2f} points "
                             f"of accuracy at divisi {divisi}, more than {SPILL_GUARD:g}: nothing is written", record)
    return SpillPass(chosen, times, None, record)


def _the_last_pass(measure: Measure, centres: Mapping[str, float], weights: Weights, rules_file: Path,
                   tell: Callable[[str], None]) -> tuple[Weights, dict, dict]:
    """The end of the fit of the engine of the model, from weights the search fitted: spill set to the rules' and
    raised by the last pass (`raise_spill`, the rules' own count of notes on other at divisi 2 scored the same way),
    and how the weights it chose score. NoSpill when the pass refuses."""
    rules_weights, rules_centres = load(rules_file)
    rules_other = measure(rules_weights, rules_centres, 0, SPLIT_DIVISI).other  # the network's terms at 0: the rules
    passed = raise_spill(lambda tried: measure(tried, centres), lambda tried: measure(tried, centres, 0, SPLIT_DIVISI),
                         dataclasses.replace(weights, spill=rules_weights.spill), rules_other=rules_other, tell=tell)
    if passed.refused is not None:
        raise NoSpill(passed.refused)
    final = passed.weights
    scored_as = _scores(measure(final, centres), measure(final, centres, HINTS), HINTS,
                        measure(final, centres, 0, SPLIT_DIVISI))
    tell(f"spill {final.spill:g} (times {passed.times:g}): {measure(final, centres)}; at divisi {SPLIT_DIVISI}: "
         f"{measure(final, centres, 0, SPLIT_DIVISI)}, {measure(final, centres, 0, SPLIT_DIVISI).other:,} notes on other")
    return final, scored_as, passed.record


def take_crossing(weights: Weights, rules_weights: Weights) -> tuple[Weights, dict]:
    """The weights the search found (`weights`) with those of CROSSING set to the rules engine's (`rules_weights`, as
    they are), every other weight as it was; and the record of it: what the search found for them, what is used, why."""
    return (dataclasses.replace(weights, **{name: getattr(rules_weights, name) for name in CROSSING}),
            {"searched": {name: getattr(weights, name) for name in CROSSING},
             "used": {name: getattr(rules_weights, name) for name in CROSSING}, "why": CROSSING_WHY})


def _the_passes(measure: Measure, centres: Mapping[str, float], searched: Weights, rules_file: Path,
                tell: Callable[[str], None]) -> tuple[Weights, dict, dict, dict]:
    """The passes after the search of the engine of the model, from the weights it found: the crossing weights set to
    the rules engine's (`take_crossing`), then the last pass on those (`_the_last_pass`); the weights chosen, how they
    score, and the records of the two passes. NoSpill when the last pass refuses."""
    rules_weights, _ = load(rules_file)
    crossed, crossing = take_crossing(searched, rules_weights)
    tell("the crossing weights, the rules engine's by the owner's decision: "
         + ", ".join(f"{name} {crossing['searched'][name]:g} -> {crossing['used'][name]:g}" for name in CROSSING))
    final, scored_as, passed = _the_last_pass(measure, centres, crossed, rules_file, tell)
    return final, scored_as, crossing, passed


TAKEN_OUT = ("the doubling threshold of the description was chosen on the placements of the weights it had: it is "
             "taken out, and the engine of the model doubles by the rules' condition alone until fit_doubling.py runs "
             "again")


def _describe(model_file: Path, weights: Weights, centres: Mapping[str, float], record: dict,
              tell: Callable[[str], None] = lambda line: None) -> dict:
    """Writes the weights, the centres and the record into the model's description, its other fields as they were;
    but a doubling threshold (`fit_doubling.py`), chosen on the placements of the weights and centres there, is taken
    out when they change, and `tell` hears why."""
    described = model_file.with_suffix(".json")
    before = json.loads(described.read_text(encoding="utf-8"))
    written = {**before, "weights": dataclasses.asdict(weights), "centres": dict(centres), "fitted": record}
    if "doubling" in written and (before.get("weights"), before.get("centres")) != (written["weights"],
                                                                                    written["centres"]):
        del written["doubling"]
        tell(TAKEN_OUT)
    passing = described.with_name(described.name + ".partial")
    passing.write_bytes((json.dumps(written, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    passing.replace(described)
    program_model.forget()  # what this process read of the model is no longer its description
    return written


def _model_start(rules_weights: Weights) -> Weights:
    """Where the search of the engine of the model begins: the rules' weights, to four significant digits, with the
    network's terms at MODEL_START."""
    return Weights(**{name: _four_digits(value) for name, value in dataclasses.asdict(rules_weights).items()
                      if name not in MODEL_TERMS}, **dict.fromkeys(MODEL_TERMS, MODEL_START))


def fit_model(data_dir: Path, splits: Mapping[str, str], model_file: Path, rules_file: Path, *, workers: int,
              rounds: int = 4, tell: Callable[[str], None] = print,
              say: Callable[[str], None] = lambda line: None) -> dict:
    """Fits the weights of the engine of the trained model at `model_file` (the module's account), sets the crossing
    weights to the rules' and raises spill in a last pass (`_the_passes`) and writes them, with `rules_file`'s centres
    and the record, into its description; returns the description written. NoSpill, and nothing written, when the last
    pass refuses."""
    found = usable(model_file)
    rules_weights, centres = load(rules_file)
    began = _model_start(rules_weights)
    with Measure(data_dir, splits, workers=workers, say=say, model=found) as measure:
        tell(f"the rules' weights, the network's terms at 0: {measure(rules_weights, centres)}")
        tell(f"the rules' weights, the network's terms at {MODEL_START:g}: {measure(began, centres)}")
        fitted, _ = _fitted(measure, centres, began, rounds=rounds, tell=tell, order=MODEL_ORDER,
                            left_out=MODEL_LEFT_OUT)
        final, scored_as, crossing, passed = _the_passes(measure, centres, fitted.weights, rules_file, tell)
    record = {"centres_on": "train", "weights_on": "val", "variants": list(FITTED_ON), **scored_as,
              "rounds": fitted.rounds, "started_from": dataclasses.asdict(began), "crossing": crossing,
              "spill_pass": passed}
    return _describe(model_file, final, centres, record, tell)


def searched_of(data: Mapping) -> Weights:
    """The weights the search found, from a model's description that a fit wrote: its weights, with the crossing weights
    the search found where its record holds them (once the crossing was taken, the weights hold the rules'). Its spill
    is the one the last pass chose: the passes set it anew."""
    weights, _ = read(data)
    crossing = data["fitted"].get("crossing")
    return weights if crossing is None else dataclasses.replace(weights, **crossing["searched"])


def passes_only(data_dir: Path, splits: Mapping[str, str], model_file: Path, rules_file: Path, *, workers: int,
                tell: Callable[[str], None] = print, say: Callable[[str], None] = lambda line: None) -> dict:
    """The passes alone (`--passes`), from the weights the search found, which the model's description holds
    (`searched_of`): the end of the fit as `fit_model` runs it, its search's record kept, so that it writes what the
    whole fit would write. Unusable when the description holds no record of a fit, or one whose search began elsewhere
    than the whole fit would begin today (rules.json's weights with the network's terms at MODEL_START, and its
    centres); NoSpill, and nothing written, when the last pass refuses."""
    found = usable(model_file)
    name = model_file.with_suffix(".json").name
    data = json.loads(model_file.with_suffix(".json").read_text(encoding="utf-8"))
    if not isinstance(data.get("fitted"), dict):
        raise Unusable(f"{name} holds no record of a fit to end")
    rules_weights, rules_centres = load(rules_file)
    _, centres = read(data)
    if data["fitted"].get("started_from") != dataclasses.asdict(_model_start(rules_weights)) \
            or dict(centres) != dict(rules_centres):
        raise Unusable(f"the search of {name} began from other weights or centres than the whole fit would begin from "
                       f"today ({rules_file.name}'s): the passes alone would not give what the whole fit gives, so "
                       "nothing is written; run the whole fit")
    with Measure(data_dir, splits, workers=workers, say=say, model=found) as measure:
        final, scored_as, crossing, passed = _the_passes(measure, centres, searched_of(data), rules_file, tell)
    record = {key: value for key, value in data["fitted"].items() if key not in ("crossing", "spill_pass")}
    return _describe(model_file, final, centres, {**record, **scored_as, "crossing": crossing, "spill_pass": passed},
                     tell)


def check(data_dir: Path, splits: Mapping[str, str], rules_file: Path, *, workers: int,
          tell: Callable[[str], None] = print, say: Callable[[str], None] = lambda line: None,
          model_file: Path | None = None) -> bool:
    """Whether the weights and centres of `rules_file` score what its record says; with `model_file`, those of the
    model's description for the engine of that model."""
    found = None if model_file is None else usable(model_file)
    path = rules_file if model_file is None else model_file.with_suffix(".json")
    data = json.loads(path.read_text(encoding="utf-8"))
    record = data.get("fitted")
    if not isinstance(record, dict) or not isinstance(record.get("with_hints"), dict):
        tell(f"{path.name} holds no record of a fit")
        return False
    weights, centres = read(data)
    percent = record["with_hints"].get("percent", HINTS)
    with Measure(data_dir, splits, workers=workers, say=say, model=found) as measure:
        now = _scores(measure(weights, centres), measure(weights, centres, percent), percent,
                      measure(weights, centres, 0, SPLIT_DIVISI))
    said = {key: record.get(key) for key in now}
    if said == now:
        tell(f"the record holds: {json.dumps(now)}")
        return True
    tell(f"the record does not hold: it says {json.dumps(said)}, the weights score {json.dumps(now)}")
    return False


def _at_least_one(text: str) -> int:
    try:
        number = int(text)
    except ValueError:
        number = 0
    if number < 1:
        raise argparse.ArgumentTypeError(f"a whole number of 1 or more, not {text!r}")
    return number


def _say(line: str) -> None:
    print(line, file=sys.stderr, flush=True)


def main(argv: Sequence[str] | None = None, *, data_dir: Path = DATA, splits_file: Path = SPLITS,
         rules_file: Path = RULES) -> int:
    parser = argparse.ArgumentParser(description="Fit the weights of the program's rules engine on the validation "
                                                 "works and the centres of the instruments on the training works; "
                                                 "or those of the engine of the trained model.")
    parser.add_argument("--engine", choices=("rules", "model"), default="rules",
                        help="rules: into rules.json (default); model: the engine of the trained model, into the "
                             "model's description")
    parser.add_argument("--model", type=Path, default=None,
                        help="the trained model, for --engine model only (default: the program's, models/separator.onnx)")
    parser.add_argument("--workers", type=_at_least_one, default=max(1, (os.cpu_count() or 1) - 2),
                        help="processes that score the sketches (default: as many as the computer has, but two)")
    parser.add_argument("--rounds", type=_at_least_one, default=4, help="the most rounds of the search (default 4)")
    parser.add_argument("--check", action="store_true",
                        help="only score the weights of the file again and say whether its record holds")
    parser.add_argument("--passes", action="store_true",
                        help="for --engine model: only the passes after the search (the crossing weights set to the "
                             "rules', then spill alone), from the weights the search found, which the description holds")
    args = parser.parse_args(argv)
    if args.model is not None and args.engine != "model":
        parser.error("--model: only --engine model takes a model")
    if args.passes and (args.engine != "model" or args.check):
        parser.error("--passes: only for --engine model, and not with --check")
    model_file = (MODEL if args.model is None else args.model.resolve()) if args.engine == "model" else None
    try:
        splits = read_split(splits_file)
        if args.check:
            return 0 if check(data_dir, splits, rules_file, workers=args.workers, say=_say,
                              model_file=model_file) else 1
        if model_file is None:
            fit(data_dir, splits, rules_file, workers=args.workers, rounds=args.rounds, say=_say)
        elif args.passes:
            passes_only(data_dir, splits, model_file, rules_file, workers=args.workers, say=_say)
        else:
            fit_model(data_dir, splits, model_file, rules_file, workers=args.workers, rounds=args.rounds, say=_say)
    except (Incomplete, Unusable, NoSpill) as error:  # no data, no model, or no spill: a sentence, not a traceback
        print(error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
