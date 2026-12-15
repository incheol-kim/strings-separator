"""The engines of the score sheet. "deal", "rules" and "model" are the program's own engines, asked for by
name: "deal" deals each chord to the tracks by pitch and is what every later engine is compared with, "rules"
follows the lines of the music, "model" does so with the program's trained network's scores among its terms
(weighed as the model's description says; the program's "rules" when it cannot use its model, and ModelFailed, which
stops the measure, for a piece its model fails to score). "zones" puts a note on an instrument by its pitch alone, with the zone
bounds fitted to the training data, so it shows how far pitch alone goes. "net" is the trained network
alone: each note on the target of its most probable instrument, with no search, so it shows what the
network knows before the search uses its scores. Pure: no file, clock or random source (the network is
given to "net" loaded, as `model=`)."""

import dataclasses
from typing import Callable, Iterable, Mapping, Protocol, Sequence

import numpy as np

from strings_separator.instruments import DEFAULT_RANGES, STRINGS
from strings_separator.midi_io import Document
from strings_separator.project import ProjectState, TargetState, default_state, note_id
from strings_separator.separate import model as program_model
from strings_separator.separate import separate
from strings_separator.separate.features import features
from strings_separator.separate.prepare import Prepared, prepared

SURE = 0.5  # a note goes to every other instrument of the formation whose probability is at least this


class ModelFailed(RuntimeError):
    """The program's model, which it can use, failed while it scored a piece: the program rendered the piece with the
    rules, and those are not the model's numbers. A measure of the model stops here."""


def by_zones(pitch: int, formation: Sequence[str], bounds: Sequence[int]) -> str:
    """The first instrument whose bound the pitch reaches, else the last one."""
    for instrument, bound in zip(formation, bounds):
        if pitch >= bound:
            return instrument
    return formation[-1]


def default_bounds(formation: Sequence[str]) -> tuple[int, ...]:
    """Bounds for a formation the training does not hold: between two neighbours the mean of the centres
    of their default ranges, rounded up to a whole pitch."""
    sums = [sum(DEFAULT_RANGES[instrument]) for instrument in formation]  # low + high, twice the centre
    return tuple(-(-(a + b) // 4) for a, b in zip(sums, sums[1:]))


def fit_zones(examples: Iterable[tuple[int, frozenset[str]]], formation: Sequence[str]) -> tuple[int, ...]:
    """The bounds under which most notes are right (a note is right when the instrument its pitch falls
    to is among its true ones): the exact optimum, not a greedy cut. `bounds[i]` is the lowest pitch that
    goes to `formation[i]`; they never rise from one instrument to the next, and an instrument may get an
    empty zone. Among equally good bounds the lowest, compared from the first on. The examples are counted
    into a table by pitch first, so a million of them cost no more than the table."""
    count = len(formation)
    top = 0
    table: dict[tuple[int, str], int] = {}
    for pitch, true in examples:
        top = max(top, pitch + 1)
        for instrument in true:
            table[pitch, instrument] = table.get((pitch, instrument), 0) + 1
    # below[i][p]: the notes under pitch p that instrument i would have right
    below = [[0] * (top + 1) for _ in range(count)]
    for i, instrument in enumerate(formation):
        for p in range(top):
            below[i][p + 1] = below[i][p] + table.get((p, instrument), 0)

    def gain(i: int, low: int, high: int) -> int:
        return below[i][high] - below[i][low]

    # best[i][b]: the most right notes the instruments i.. can get on the pitches below b
    best = [[0] * (top + 1) for _ in range(count + 1)]
    for b in range(top + 1):
        best[count - 1][b] = gain(count - 1, 0, b) if count else 0
    for i in range(count - 2, -1, -1):
        for b in range(top + 1):
            best[i][b] = max(gain(i, low, b) + best[i + 1][low] for low in range(b + 1))
    bounds: list[int] = []
    limit = top
    for i in range(count - 1):
        want = best[i][limit]
        low = next(low for low in range(limit + 1) if gain(i, low, limit) + best[i + 1][low] == want)
        bounds.append(low)
        limit = low
    return tuple(bounds)


def program_state(doc: Document, formation: Sequence[str], divisi: int,
                  hints: Mapping[str, str] | None = None) -> ProjectState:
    """The state the program's engines are run with: the document as it opens, a target for each instrument
    of the formation (t1, t2, ... in its order), the divisi, and each note of `hints` (note id -> instrument)
    fixed on its instrument's target, as a note fixed by hand."""
    targets = tuple(TargetState(f"t{n}", instrument) for n, instrument in enumerate(formation, 1))
    target_of = {target.instrument: target.id for target in targets}
    manual = {id: (target_of[instrument],) for id, instrument in (hints or {}).items()}
    return dataclasses.replace(default_state(doc), targets=targets, divisi=divisi, manual=manual)


def answers(targets: Sequence[TargetState], placement: Mapping[str, tuple[str, ...]]) -> tuple[dict, dict]:
    """What a placement answers: the instruments of each note's targets, and the first of them."""
    instrument_of = {target.id: target.instrument for target in targets}
    guess = {id: frozenset(instrument_of[t] for t in ids) for id, ids in placement.items()}
    where = {id: ids[0] for id, ids in placement.items()}
    return guess, where


def _program(doc: Document, formation: Sequence[str], divisi: int, engine: str,
             hints: Mapping[str, str] | None) -> tuple[dict, dict]:
    """The program's engine of that name with a target for each instrument of the formation. A note that
    does not play is in neither answer. Without the divisi hint, which the answers do not hold and which
    would cost the rules engine a search or two more a piece. ModelFailed when "model" is asked for, the
    program can use its model, and the model failed while it scored this piece (the program then renders
    it with the rules: those are not the model's numbers). Where the program cannot use its model at all,
    "model" is the rules for every piece, as the sheet's stamp says (`evaluate.program_engine`)."""
    result = separate(doc, program_state(doc, formation, divisi, hints), engine=engine, hint=False)
    if engine == "model" and result.engine != "model" and isinstance(program_model.usable(), program_model.Model):
        raise ModelFailed("the program's model failed while it scored this piece, and the program rendered it with "
                          "the rules: the model's numbers cannot be measured on it")
    return answers(result.targets, result.placement)


def _deal(doc: Document, formation: Sequence[str], divisi: int, fitted, *,
          hints: Mapping[str, str] | None = None) -> tuple[dict, dict]:
    """The program's dealing engine."""
    return _program(doc, formation, divisi, "deal", hints)


def _rules(doc: Document, formation: Sequence[str], divisi: int, fitted, *,
           hints: Mapping[str, str] | None = None) -> tuple[dict, dict]:
    """The program's engine that follows the lines of the music, at its own width and with its own weights."""
    return _program(doc, formation, divisi, "rules", hints)


def _model(doc: Document, formation: Sequence[str], divisi: int, fitted, *,
           hints: Mapping[str, str] | None = None) -> tuple[dict, dict]:
    """The program's engine of the trained model: the search of the rules with the program's model's scores and
    weights."""
    return _program(doc, formation, divisi, "model", hints)


def _zones(doc: Document, formation: Sequence[str], divisi: int, fitted) -> tuple[dict, dict]:
    """Every note of every track by its pitch alone."""
    bounds = tuple(fitted) if fitted is not None else default_bounds(formation)
    where = {note_id(track.id, i): by_zones(note.pitch, formation, bounds)
             for track in doc.tracks for i, note in enumerate(track.notes)}
    return {id: frozenset((instrument,)) for id, instrument in where.items()}, where


class Network(Protocol):
    """A trained network as the engine "net" asks it (`lab.net.Trained`)."""

    def outputs(self, x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """For the input of a piece ([n, len(FEATURES)]): the probability of each instrument ([n, 5], the columns
        in the order of STRINGS) and the link logits ([n, CANDIDATES + 1])."""


def chosen(probabilities: np.ndarray, formation: Sequence[str]) -> list[tuple[str, ...]]:
    """The instruments each note is put on, from the probabilities of its instruments (a row in the order of
    STRINGS): of the formation's, the most probable first (of two as probable, the first in the standard order),
    then every other one of them at `SURE` or more, in the standard order."""
    columns = [STRINGS.index(instrument) for instrument in formation]
    found = []
    for row in (np.asarray(probabilities)[:, columns] if columns else ()):
        first = int(np.argmax(row))  # the first of the highest
        found.append((formation[first], *(instrument for k, instrument in enumerate(formation)
                                           if k != first and row[k] >= SURE)))
    return found


def net_input(doc: Document, formation: Sequence[str], divisi: int) -> tuple[ProjectState, Prepared, np.ndarray]:
    """What the network is given for a sketch: the state the program's engines are run with (`program_state`), its
    notes prepared, and their input (`features`)."""
    state = program_state(doc, formation, divisi)
    prep = prepared(doc, state)
    return state, prep, features(prep, state)


def net_answers(state: ProjectState, prep: Prepared, probabilities: np.ndarray, formation: Sequence[str]
                ) -> tuple[dict, dict]:
    """What the network alone answers (`answers`): each note on the targets of its instruments (`chosen`), the most
    probable one's first."""
    target_of = {target.instrument: target.id for target in state.targets}
    placement = {note.id: tuple(target_of[instrument] for instrument in instruments)
                 for note, instruments in zip(prep.notes, chosen(probabilities, formation))}
    return answers(state.targets, placement)


def _net(doc: Document, formation: Sequence[str], divisi: int, fitted, *, model: Network) -> tuple[dict, dict]:
    """The trained network alone: each note that plays on the target of its most probable instrument of the
    formation, and on the target of every other at `SURE` or more (a doubled note); no search, no divisi, no other."""
    state, prep, x = net_input(doc, formation, divisi)
    if not prep.notes:
        return {}, {}
    probabilities, _ = model.outputs(x)
    return net_answers(state, prep, probabilities, formation)


ENGINES: dict[str, Callable] = {"deal": _deal, "rules": _rules, "model": _model, "zones": _zones, "net": _net}
# The engines whose code is the program's too, each the program's engine of its name. They alone take hints
# (`hints=`, note id -> instrument): notes fixed on their instruments' targets before the engine runs.
RUNS_THE_PROGRAM = frozenset({"deal", "rules", "model"})
# The engines given a trained network (`model=`, loaded by `lab.net.load`).
TAKE_A_MODEL = frozenset({"net"})
