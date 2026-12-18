"""The separation engine: `separate(doc, state, engine=...)` places every note that plays on the
target tracks.

The notes are prepared (`prepare`) and placed by the engine of that name: "deal" deals each chord to
the tracks by pitch (`deal`), "rules" searches the whole piece for the placement whose lines cost
least (`decode`, by the terms of `rules`) and then, where doubling is allowed, lets a track that rests
play a phrase of another track along with it (`doubling`). What found no seat goes to the other track,
which is made at the bottom when the targets have none, and taken away again when it was made, holds
no note and no fixed note names it; `report` counts what went there and why. When the search ("rules" or
"model") leaves notes without a seat it also says with which divisi of the piece none would be
(`divisi_hint`), looked for only as far as a fixed amount of search.

The engine "model" is the search of "rules" with the trained network's two terms (`model`): for each note, how
likely each instrument is to play it and which note before it it continues, weighed by the weights fitted for that
model (its description's, `model.Model.weights` and `.centres`). The network scores the piece once a render, with
what is known of the notes (fixed by hand, of a pinned source) and the instruments the targets have, reading it
without the notes fixed by hand onto no string track (`model.scores`), and the divisi hint searches with the same
scores. When the model's description has a doubling threshold (`model.Model.doubling`),
its doubling asks of a phrase a resting track would play along both the rules' condition and the network's test by
the same scores; else the rules' condition alone. When the model cannot be used (missing, broken, of another input,
its weights not fitted, or no ONNX Runtime: `model.program_engine`), and for a piece it fails while it scores
(`model.Failed`: ONNX Runtime's error, or a number that is not finite), it is "rules", and the Separation says so;
`model_problem` says why, and the terminal is told what was found (`model.log`: once a file, and every failure).
"""

from dataclasses import dataclass, replace
from typing import Mapping

from ..midi_io import Document
from ..project import NoteId, ProjectState, TargetState, new_target_id, split_note_id
from . import doubling, model, progress
from .deal import deal
from .decode import WIDTH, OutOfBudget
from .decode import decode as _decode
from .model import ModelProblem, Scores, program_engine
from .prepare import Prepared, Sounding, chords, prepared, sounding
from .report import Overflow, overflow
from .rules import CENTRES, WEIGHTS, Weights

__all__ = ["DEFAULT_ENGINE", "ENGINES", "Overflow", "Separation", "auto_targets", "divisi_hint", "model",
           "model_problem", "program_engine", "separate"]

# The engines by name: "model" follows the lines of the music with the trained network's scores among its terms
# (the program's model, else "rules"); "rules" follows the lines of the music; "deal" deals each chord to the tracks
# by pitch. The program renders and auto-arranges with DEFAULT_ENGINE; "deal" is kept to compare with.
ENGINES = ("model", "rules", "deal")
DEFAULT_ENGINE = "rules"
MODEL_ENGINE = "model"
# How much higher than the piece's divisi the hint looks for one that seats every note.
_HINT_STEPS = 2
# The budget of branches of each search of the hint (`decode`'s budget): the search stops at the end of the chord
# in which it passes this many, so it looks at no more than this and what one chord may look at (`decode.LIMIT`
# and one). The hint is advice and is looked for only so far, so that it never makes a render many times longer.
# Set by what the searches of the sample pieces cost, at the render's own width: of 250,000, 500,000, 1,000,000 and
# 2,000,000 the smallest with which every hint they had without a budget is still found (the 48 files of samples/
# and samples/sketches/ as they open, with the five strings, the quartet and two violins: 81 hints, the largest
# search of one looked at 423,149 branches; those that found none after a long search, on the Hallelujah, over three
# and a half million, on its sketches over six million).
HINT_BRANCHES = 500_000


@dataclass(frozen=True)
class Separation:
    """The targets as they come out (with an other track made or taken away), where every note
    that plays goes (a fixed note where it was put, any other on one target, or on several when
    "rules" or "model" doubled it), what went to other and which engine did it (a name of `ENGINES`)."""

    targets: tuple[TargetState, ...]
    placement: dict[NoteId, tuple[str, ...]]
    overflow: Overflow
    engine: str


def engine_of(engine: str) -> tuple[str, "model.Model | None"]:
    """The engine of that name as it runs (a name of ENGINES: "model" is "rules" when the program cannot use its
    model, `model.usable`) and, for "model", the model; ValueError for a name that is none."""
    if engine not in ENGINES:
        raise ValueError(f"no engine {engine!r}: {', '.join(ENGINES)}")
    if engine != MODEL_ENGINE:
        return engine, None
    found = model.usable()
    return ("rules", None) if isinstance(found, ModelProblem) else (MODEL_ENGINE, found)


def model_problem(asked: str, ran: str | None = None) -> ModelProblem | None:
    """Why the engine asked (a name of ENGINES) does not run, or did not: for "model", why the program cannot use its
    model (`model.usable`) and, when `ran` (the engine a render ran with, `Separation.engine`) is another though the
    program could use it, RUNTIME: it failed while scoring the piece. None when the engine asked runs."""
    if asked != MODEL_ENGINE:
        return None
    found = model.usable()
    if isinstance(found, ModelProblem):
        return found
    return ModelProblem.RUNTIME if ran is not None and ran != MODEL_ENGINE else None


def terms_of(trained: "model.Model | None", prep: Prepared, state: ProjectState) -> dict:
    """What the search is given besides the notes and the state: for the engine of the model (`trained`) its weights,
    its centres and the network's scores of the notes with what `state` knows of them (`model.scores`); for the rules,
    nothing (their own weights)."""
    if trained is None:
        return {}
    return {"weights": trained.weights, "centres": trained.centres, "scores": model.scores(trained, prep, state)}


def doubling_terms(trained: "model.Model | None", terms: Mapping) -> dict:
    """What doubling is given besides the placement: for the engine of a model whose description has a doubling
    threshold, the network's scores of the search (`terms_of`) and that threshold, so that it adds the network's test
    to the rules' condition; else nothing (the rules' condition alone)."""
    if trained is None or trained.doubling is None:
        return {}
    return {"scores": terms["scores"], "threshold": trained.doubling}


def separate(doc: Document, state: ProjectState, *, engine: str = DEFAULT_ENGINE,
             width: int | None = None, hint: bool = True) -> Separation:
    """Places every note that plays, by the engine of that name (one of ENGINES). `width` is the number
    of paths the search of "rules" and "model" keeps (its own `decode.WIDTH` when None); "deal" does not
    read it. With `hint` the search fills in `Overflow.divisi_hint` when notes lack a seat, which costs up
    to two searches more of the same width (and, for "model", the same scores), each stopped soon after
    HINT_BRANCHES branches (`divisi_hint`); without it, and with "deal", that stays None.

    The placement holds the notes in the order `sounding` gives them (by start; of one start by the
    order of their tracks, then their own), whatever the engine: so the answers of two renders of a
    piece come in the same order (the page's undo history holds a step as its difference from the
    next, which an answer in another order would make whole).

    "model" is the engine of the trained model when the program can use it, else "rules"
    (`model.program_engine`), and "rules" too for a piece the model fails while it scores (`model.Failed`); the
    Separation names the one that ran (`model_problem` says why another).

    Watched (`progress.watching`), the render tells the network's windows and the search's chords (phases "scores",
    "search" and the hint's "hint") under the part the watcher set, and leaves by `progress.Stopped` when a stop
    was asked: between its steps, and inside the network's reading, the search and doubling."""
    engine, trained = engine_of(engine)
    if engine != "deal":
        prep = prepared(doc, state)
        progress.check()
        try:
            terms = terms_of(trained, prep, state)
        except model.Failed as failed:  # (a stop asked as the network reads is no failure: `progress.Stopped` leaves)
            model.said_failed(failed)
            engine, trained, terms = "rules", None, {}
        progress.phase("search", len(prep.chords))
        decoded = _decode(prep, state, **terms) if width is None else _decode(prep, state, width=width, **terms)
        notes, placed, reasons = _as_sounding(doc, prep.notes), decoded.placement, decoded.reasons
        if doubling.allowed(state):
            placed = doubling.doubled(prep, state, placed, **doubling_terms(trained, terms))
    else:
        notes = sounding(doc, state)
        progress.check()
        placed, reasons = deal(chords(doc, notes), state)
    progress.check()
    targets = state.targets
    other = next((target for target in targets if target.instrument == "other"), None)
    if reasons and other is None:
        other = TargetState(new_target_id(targets), "other", auto=True)
        targets = (*targets, other)
    placement = {note.id: (other.id,) if note.id in reasons else placed[note.id] for note in notes}
    # A fixed note names a track also while its own track is out of use: the state must still hold it.
    holding = (*placement.values(), *state.manual.values())
    if other is not None and other.auto and not any(other.id in where for where in holding):
        targets = tuple(target for target in targets if target is not other)
    found = overflow(notes, reasons)
    if engine != "deal" and hint and found.short:
        found = replace(found, divisi_hint=divisi_hint(prep, state, width=WIDTH if width is None else width, **terms))
    return Separation(targets, placement, found, engine)


def _as_sounding(doc: Document, notes: tuple[Sounding, ...]) -> list[Sounding]:
    """The notes in the order `sounding` gives them: by start, and of one start in the order `playing` gives
    them, which is that of the tracks and then of the notes of a track. (`prepared` holds them chord by chord,
    each from its highest note down.)"""
    place = {track.id: number for number, track in enumerate(doc.tracks)}

    def order(note: Sounding) -> tuple[int, int, int]:
        track, index = split_note_id(note.id)
        return note.start, place[track], index

    return sorted(notes, key=order)


def divisi_hint(prep: Prepared, state: ProjectState, *, width: int = WIDTH, weights: Weights = WEIGHTS,
                centres: Mapping[str, float] = CENTRES, scores: Scores | None = None) -> int | None:
    """The divisi of the piece with which every note finds a seat, for the search: the first of the
    piece's divisi plus one and plus two with which the search leaves no note short of a seat; None when
    neither does. The search keeps the render's own `width` of paths (the program's `decode.WIDTH` unless
    a render was asked with another), so that a hint is what a render at that divisi gives: a narrower
    search may seat every note where the render's own leaves one short; and the render's weights, centres
    and network's scores (those of the rules engine, or of the engine of the model: the divisi is none of
    the network's input). The targets' own divisi stay as they are, and notes out of range or of a pinned
    source never count (no divisi seats them).

    A divisi for which a count of the seats (`auto.least_short`, never more than the search leaves short)
    already shows notes short is not searched: the answer is the same, and on a crowded piece a search
    with more seats takes many times as long as one with fewer. When every track has a divisi of its own,
    the piece's changes no seat: None, and nothing is searched.

    The hint is looked for only as far as a fixed amount of search: each search has a budget of HINT_BRANCHES
    branches (it stops at the end of the chord that passes it), and one that needs more counts as leaving
    notes short for its divisi. Watched, each search tells its chords as the phase "hint" (`progress`)."""
    if all(target.divisi is not None for target in state.targets if target.instrument != "other"):
        return None
    for more in range(1, _HINT_STEPS + 1):
        trial = replace(state, divisi=state.divisi + more)
        if least_short(prep, trial):
            continue
        progress.phase("hint", len(prep.chords))
        try:
            found = _decode(prep, trial, width=width, budget=HINT_BRANCHES, weights=weights, centres=centres,
                            scores=scores)
        except OutOfBudget:  # (a stop asked is no spent budget: `progress.Stopped` leaves, no next divisi is tried)
            continue
        if "short" not in found.reasons.values():
            return trial.divisi
    return None


from .auto import auto_targets, least_short  # noqa: E402  (auto uses separate)
