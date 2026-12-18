"""The engine's trained model: a network that says, for every note of a piece, how likely each string instrument is
to play it and which of the notes before it the note continues in its part. It is a local file
(`models/separator.onnx`, with its description `separator.json` beside it) run with ONNX Runtime on the CPU; nothing
leaves the computer.

`load` reads the file once a process and says what is wrong when it cannot be used (`ModelProblem`): there is no
file or no description (MISSING); the description is not JSON or lacks a field the program reads, or ONNX Runtime
cannot read the file, or the graph does not take the program's input (float32, [1, notes, len(FEATURES)]) or give
its outputs (five instruments, a query and a key of one length, the start), or the weights of the search the
description holds are not every weight and every centre, each a finite number of zero or more, or the doubling
threshold it holds is not a finite number of zero or more (BROKEN); the model was made for another input, another
number of link candidates or other windows than the program's (VERSION); ONNX Runtime cannot be imported, as on a
computer it has no build for (RUNTIME). A model that was read and fails while it scores a piece (`Failed`: ONNX
Runtime's own error, a lack of memory, or an output that is not a finite number, as from weights damaged in a file
that still loads) leaves that piece to the rules too, which is said as RUNTIME (`separate.model_problem`). For tests
only, the environment variable STRINGS_SEPARATOR_MODEL (`MODEL_ENV`) names another file as the program's model, so
that a process of its own is seen without its model, or with another.

Why is said on the terminal, once a file: the problem and what was found (the file or the field, the value the
description holds and the program's, ONNX Runtime's own words), as a warning of the logger `log` ("strings_separator"),
whose words begin "strings-separator: " (with no handler set up, as when a person runs the program, Python prints them
alone on stderr: the server's window, the command line's stderr); and a failure while a piece is scored, every time it
happens (`said_failed`).

The description also holds the weights and the centres of the search for the engine of the model (`weights`,
`centres`, as rules.json holds the rules engine's: the search weighs the network's scores with them), fitted on the
validation set for this model by the research side's fit of the weights. A model exported before they are fitted
has none (null): it is read, but the program cannot render with it, which `usable` says as BROKEN. Where the program
cannot use its model it renders with the rules (`program_engine`). And it may hold the threshold of the network's
test that the engine of the model adds to the rules' condition for the phrases a resting track doubles (`"doubling":
{"threshold": ...}`, `Model.doubling`; `doubling.doubled`), there when the two together measured better on the
validation set than the rules' condition alone; without it the engine of the model doubles by the rules' condition.

`scores` runs the model on a piece. Its input is `features.features`, read in the windows training cut a piece into
(`features.spans`: 2,048 notes with 64 on each side for context), and every note's numbers come from the window where
it is inner. The graph gives the instruments' logits, the query, the key and the start's logit, the calibration of
training already inside it (each divided by its temperature, the query by the square root of its length too), so
that the probabilities need nothing from the training side: an instrument's is sigmoid(logit); a note's link options
are its CANDIDATES notes before it (`features.candidate_place`) and the start ("it continues none of them", the first
note of a part), with a softmax over query[x] . key[a] for each candidate a and the start's logit. A candidate before
the piece has no probability. `Scores` holds -log p of each, rounded.

The network does not read a note fixed by hand onto no string track (deleted by hand, or put on other alone: a
person deletes a stray note so that it does not exist). It reads the piece as the document without those notes is
prepared, and every other note gets the scores it gets in that document, to the bit; a note's candidates are then
the notes before it among those read (`Scores.order`, `Scores.candidate`), which the search asks too. Training has no
such notes, so its input is made by the same functions as ever. With none, every note is read, in the order of
`Prepared.notes`.

The same piece gives the same scores to the bit, in this process or another: one thread for every operation of the
session, run in order; the link dot products and the softmax's sums are added in float64 in a stated order (the
link's numbers one after the other, the options from the nearest candidate to the start); and every -log p is rounded
to a grid of 1e-4 (`DECIMALS`), never below 0 (it is a -log of a probability, so this holds by construction) and never
above FAR.
"""

import json
import logging
import os
from dataclasses import dataclass, field
from enum import Enum
from functools import cache
from pathlib import Path
from typing import Mapping

import numpy as np

from ..instruments import STRINGS
from ..project import ProjectState
from . import progress, rules
from .features import CANDIDATES, CONTEXT, FEATURES, FEATURES_VERSION, WINDOW, candidate_place, features, spans
from .prepare import Prepared

# The model of the program, in the repository: the network and its description.
MODEL_FILE = Path(__file__).resolve().parents[3] / "models" / "separator.onnx"
DESCRIPTION = MODEL_FILE.with_suffix(".json")
# For tests only: the environment variable that names another file as the program's model (its description beside
# it), so that a process of its own (a server the page's smoke test starts) is seen without its model, or with another.
MODEL_ENV = "STRINGS_SEPARATOR_MODEL"
# The graph's input ([1, notes, len(FEATURES)], float32) and outputs, by name.
INPUT = "features"
OUTPUTS = ("instrument", "query", "key", "start")
# What the program reads of a description, and what it must say for the model to fit the program.
FITS = {"features_version": FEATURES_VERSION, "candidates": CANDIDATES, "window": WINDOW, "context": CONTEXT}
DECIMALS = 4  # -log p is rounded to 1e-4
# The most -log p is: what the model gives no chance at all (a link from a note that is no candidate of a note, one
# before the piece), and the score of anything less likely than e^-100. Bounded, so that the search adds no infinity.
FAR = 100.0
# Where why the model is not used is said (see the head of the module).
log = logging.getLogger("strings_separator")


class ModelProblem(Enum):
    """Why the program cannot use its model (see the head of the module)."""

    MISSING = "missing"
    BROKEN = "broken"
    VERSION = "version"
    RUNTIME = "runtime"


class Failed(Exception):
    """The model was read, but ONNX Runtime failed while it scored a piece with it (out of memory, say), or the model
    gave a number that is not finite (its weights damaged): the program renders that piece with the rules, and says
    why as RUNTIME."""


@dataclass(frozen=True, eq=False)
class Model:
    """The model as `load` read it: its file, its description, the ONNX Runtime session that runs it, the weights
    and centres of the search for the engine of the model that its description holds (None before they are fitted),
    and the threshold of the network's test that doubling adds to the rules' condition (`doubling.doubled`; None: the
    rules' condition alone)."""

    path: Path
    description: dict = field(repr=False)
    session: object = field(repr=False)  # onnxruntime.InferenceSession
    weights: rules.Weights | None = None
    centres: Mapping[str, float] | None = None
    doubling: float | None = None


@dataclass(frozen=True, eq=False)
class Scores:
    """What the model says of every note of a piece (in the order of `Prepared.notes`), as -log p: `instrument`
    [n, 5] of each instrument in the order of STRINGS; `start` [n] that the note continues none of its candidates;
    `candidates` [n, CANDIDATES] that it continues its candidate at each place (`candidate`; FAR at a place before
    the piece). `query` and `key` are the graph's own (float32), of the window each note is inner in. Every -log p is
    float64 on a grid of 1e-4, from 0 to FAR.

    `order` [n] (int64) is each note's place among the notes the network read, in the order it read them: its own
    index when it read every note, -1 for a note it did not read (one fixed by hand onto no string track, `scores`).
    A note's candidates are the CANDIDATES notes before it in that order. A note it did not read has FAR for every
    instrument, the start and every candidate, and no query or key (zeros): it is no candidate of any note and has
    none, and nothing reads its scores, since such a note is never on a string track (the search keeps it where the
    hand put it, doubling leaves out the notes fixed by hand)."""

    instrument: np.ndarray
    query: np.ndarray
    key: np.ndarray
    start: np.ndarray
    candidates: np.ndarray
    order: np.ndarray

    def candidate(self, a: int, x: int) -> int | None:
        """The place of note a among the candidates of note x (both indices into `Prepared.notes`), counted in the
        order the network read the notes (`features.candidate_place` of their places there); None when a is none of
        them: either was not read, a is not before x there, or more than CANDIDATES notes before it."""
        before, after = int(self.order[a]), int(self.order[x])
        return None if before < 0 or after < 0 else candidate_place(after, before)

    def link(self, a: int, x: int) -> float:
        """-log p that note x continues note a in its part (both indices into `Prepared.notes`); FAR when a is no
        candidate of x (`candidate`). The search does not ask it of a front note that is none of x's candidates: there
        it prices the link as a beginning (`start`)."""
        place = self.candidate(a, x)
        return FAR if place is None else float(self.candidates[x, place])


def session_of(data: bytes):
    """An ONNX Runtime session of a model's bytes, as the program runs every model: on the CPU only, one thread for
    an operation and one between them, the operations in order."""
    import onnxruntime

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    options.execution_mode = onnxruntime.ExecutionMode.ORT_SEQUENTIAL
    return onnxruntime.InferenceSession(data, options, providers=["CPUExecutionProvider"])


def load(path: Path | None = None) -> "Model | ModelProblem":
    """The model at `path` (when None the program's: MODEL_FILE, or the file MODEL_ENV names when it names one) with
    its description beside it (the same name, .json), or why it cannot be used. Read once a process: the same answer
    again until `forget`."""
    return _load(program_file() if path is None else Path(path).resolve())


def program_file() -> Path:
    """The file the program takes for its model: MODEL_FILE, or the one MODEL_ENV names when it names one."""
    return Path(os.environ.get(MODEL_ENV) or MODEL_FILE).resolve()


def forget() -> None:
    """Forgets every model `load` read, so that the next call reads its file again (and says again why it cannot be
    used, when it cannot)."""
    _load.cache_clear()
    _unfitted.cache_clear()


def _said(path: Path, problem: ModelProblem, found: str) -> ModelProblem:
    """The problem, said on the terminal with what was found (see the head of the module)."""
    log.warning("strings-separator: the trained model %s is not used (%s): %s", path, problem.value, found)
    return problem


def _error(error: BaseException) -> str:
    return f"{type(error).__name__}: {error}"


def _kind(value) -> str:
    """What a JSON value that is no object is, in words."""
    if isinstance(value, bool) or value is None:
        return json.dumps(value)  # true, false, null
    return "a list" if isinstance(value, list) else "a string" if isinstance(value, str) else "a number"


@cache
def _load(path: Path) -> "Model | ModelProblem":
    described = path.with_suffix(".json")
    if not path.is_file():
        return _said(path, ModelProblem.MISSING, f"{path} is not there")
    if not described.is_file():
        return _said(path, ModelProblem.MISSING, f"its description {described} is not there")
    try:
        written = described.read_bytes()
    except OSError as error:
        return _said(path, ModelProblem.BROKEN, f"its description {described} cannot be read ({_error(error)})")
    try:
        description = json.loads(written.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as error:  # (no UTF-8, as JSON must be; or no JSON)
        return _said(path, ModelProblem.BROKEN, f"its description is no JSON object ({_error(error)})")
    if not isinstance(description, dict):
        return _said(path, ModelProblem.BROKEN, f"its description is no JSON object ({_kind(description)})")
    lacking = [name for name in FITS if name not in description]
    if lacking:
        return _said(path, ModelProblem.BROKEN, f"its description lacks {', '.join(lacking)}")
    other = [name for name, value in FITS.items() if description[name] != value]
    if other:
        return _said(path, ModelProblem.VERSION, "; ".join(f"{name} is {json.dumps(description[name])}, the program's "
                                                           f"is {FITS[name]}" for name in other))
    try:
        import onnxruntime  # noqa: F401  (session_of runs with it)
    except (ImportError, OSError) as error:  # not installed, or its library would not load
        return _said(path, ModelProblem.RUNTIME, f"ONNX Runtime cannot be imported ({_error(error)})")
    try:
        data = path.read_bytes()
    except OSError as error:
        return _said(path, ModelProblem.BROKEN, f"it cannot be read ({_error(error)})")
    try:
        session = session_of(data)
    except Exception as error:  # ONNX Runtime's own errors: a file it cannot read as a model
        return _said(path, ModelProblem.BROKEN, f"ONNX Runtime cannot read it as a model ({_error(error)})")
    inputs, outputs = session.get_inputs(), session.get_outputs()
    if ([put.name for put in inputs] != [INPUT] or inputs[0].type != "tensor(float)" or len(inputs[0].shape) != 3
            or inputs[0].shape[2] != len(FEATURES) or [put.name for put in outputs] != list(OUTPUTS)):
        return _said(path, ModelProblem.BROKEN, "its inputs or outputs are not the program's")
    instrument, query, key, start = outputs
    if (_width(instrument) != len(STRINGS) or _width(query) is None or _width(key) != _width(query)
            or len(start.shape or ()) != 2):
        return _said(path, ModelProblem.BROKEN, "its inputs or outputs are not the program's")
    try:
        threshold = _doubling(description)
    except ValueError as error:
        return _said(path, ModelProblem.BROKEN, f"its doubling: {error}")
    if description.get("weights") is None and description.get("centres") is None:  # not fitted yet
        return Model(path, description, session, doubling=threshold)
    try:
        weights, centres = rules.read(description)
    except ValueError as error:
        return _said(path, ModelProblem.BROKEN, f"its weights: {error}")
    return Model(path, description, session, weights, centres, threshold)


def _doubling(description: Mapping) -> float | None:
    """The threshold of the network's test of doubling that a description holds (`"doubling": {"threshold":
    ...}`), None when it holds none; ValueError when it is there and is not a finite number of zero or more."""
    if "doubling" not in description:
        return None
    given = description["doubling"]
    if not isinstance(given, dict) or "threshold" not in given:
        raise ValueError("doubling holds no threshold")
    return rules._number(given["threshold"], "the doubling threshold")


def _width(output) -> int | None:
    """The length of the last axis of an output of [1, notes, length], when the graph says it; else None."""
    shape = output.shape or ()
    return shape[2] if len(shape) == 3 and isinstance(shape[2], int) else None


def usable() -> "Model | ModelProblem":
    """The program's model when the program can render with it: as `load` reads it, with the weights of its search
    fitted (BROKEN when its description has none yet, which is said once a file); else why not."""
    found = load()
    if isinstance(found, ModelProblem):
        return found
    if found.weights is None:
        return _unfitted(found.path)
    return found


@cache
def _unfitted(path: Path) -> ModelProblem:
    """BROKEN for the program, which cannot render with a model whose search has no weights yet: said once a file."""
    return _said(path, ModelProblem.BROKEN, "its description has no fitted weights yet")


def said_failed(failed: Failed) -> None:
    """Says on the terminal that the model failed while it scored a piece, and why (`Failed`), every time it does."""
    log.warning("strings-separator: the trained model failed while it scored the piece, so the rules engine placed its "
                "notes: %s", failed)


def program_engine() -> tuple[str, ModelProblem | None]:
    """The engine the program's model allows, and why not the model when it cannot be used: ("model", None) when
    the program can render with its model (`usable`), else ("rules", the problem)."""
    found = usable()
    return ("rules", found) if isinstance(found, ModelProblem) else ("model", None)


def unread(prep: Prepared, state: ProjectState) -> tuple[int, ...]:
    """The notes of `prep` the network does not read (indices into `prep.notes`): those fixed by hand onto no string
    track, deleted by hand or put on other alone. A note fixed on a string track is read, also when it is on other
    too."""
    strings = {target.id for target in state.targets if target.instrument in STRINGS}
    return tuple(x for x, note in enumerate(prep.notes)
                 if note.id in state.manual and strings.isdisjoint(state.manual[note.id]))


def scores(model: Model, prep: Prepared, state: ProjectState) -> Scores:
    """What the model says of every note of `prep` (see the head of the module); `state` gives the input its
    targets and what is known of the notes' instruments (`features.features`).

    The network does not read a note fixed by hand onto no string track (`unread`): a person deletes a stray note so
    that it does not exist. It reads the piece as the document without those notes is prepared (`Prepared.without`:
    the chords begun anew, a held end no longer cut by such a note), so that every other note gets the scores it gets
    in that document, its candidates counted among the notes read (`Scores.order`); and those notes get the scores
    `Scores` says. With no such note it reads every note of `prep`, in its order."""
    left = unread(prep, state)
    if not left:
        return scores_of(model, features(prep, state))
    heard = prep.without({prep.notes[x].id for x in left})
    index = {note.id: x for x, note in enumerate(prep.notes)}
    rows = np.array([index[note.id] for note in heard.notes], dtype=np.int64)  # each note read, by its index in prep
    found = scores_of(model, features(heard, state))
    n = len(prep.notes)
    order = np.full(n, -1, dtype=np.int64)
    order[rows] = found.order
    instrument, start = np.full((n, len(STRINGS)), FAR), np.full(n, FAR)
    candidates = np.full((n, CANDIDATES), FAR)
    query = np.zeros((n, found.query.shape[1]), dtype=np.float32)
    key = np.zeros((n, found.key.shape[1]), dtype=np.float32)
    for whole, read in ((instrument, found.instrument), (start, found.start), (candidates, found.candidates),
                        (query, found.query), (key, found.key)):
        whole[rows] = read
    return Scores(instrument, query, key, start, candidates, order)


def scores_of(model: Model, x: np.ndarray) -> Scores:
    """`scores` of an input already made ([n, len(FEATURES)], float32), every note read in its order: window by window
    (`features.spans`), each note's numbers from the window where it is inner. Failed when the session fails while it
    runs, or gives a number that is not finite (a model whose weights are damaged). The windows done are told to a
    progress that is watched (phase "scores"), which leaves by `progress.Stopped` when a stop was asked."""
    x = np.ascontiguousarray(x, dtype=np.float32)
    n = len(x)
    if not n:
        dim = model.session.get_outputs()[1].shape[2]  # the query's length
        empty = np.zeros((0, dim if isinstance(dim, int) else 0), dtype=np.float32)
        return Scores(np.zeros((0, len(STRINGS))), empty, empty.copy(), np.zeros(0), np.zeros((0, CANDIDATES)),
                      np.zeros(0, dtype=np.int64))
    instrument, start, candidates = np.zeros((n, len(STRINGS))), np.zeros(n), np.zeros((n, CANDIDATES))
    query = key = None
    windows = spans(n)
    progress.phase("scores", len(windows))
    for window, (begin, end, inner_begin, inner_end) in enumerate(windows):
        progress.done(window)  # outside the `try` below: a stop asked (`progress.Stopped`) is no failure of the model
        try:
            ran = model.session.run(list(OUTPUTS), {INPUT: x[None, begin:end]})
        except Exception as error:  # ONNX Runtime's own errors, and a lack of memory
            raise Failed(f"{type(error).__name__}: {error}") from error
        for name, output in zip(OUTPUTS, ran):
            if not np.all(np.isfinite(output)):
                raise Failed(f"the model gave a number that is not finite (its output {name})")
        logit, q, k, s = (output[0] for output in ran)
        if query is None:
            query, key = np.zeros((n, q.shape[1]), dtype=np.float32), np.zeros((n, k.shape[1]), dtype=np.float32)
        inner, there = slice(inner_begin - begin, inner_end - begin), slice(inner_begin, inner_end)
        instrument[there] = _grid(np.logaddexp(0.0, -logit[inner].astype(np.float64)))  # -log sigmoid
        options = link_logits(q, k, s)[inner]
        minus = _log_sum(options)[:, None] - options  # -log softmax; inf where a candidate is before the piece
        candidates[there] = _grid(minus[:, :CANDIDATES])
        start[there] = _grid(minus[:, CANDIDATES])
        query[there], key[there] = q[inner], k[inner]
    progress.done(len(windows))
    return Scores(instrument, query, key, start, candidates, np.arange(n, dtype=np.int64))


def link_logits(query: np.ndarray, key: np.ndarray, start: np.ndarray) -> np.ndarray:
    """The link options of every note of a window ([m, CANDIDATES + 1], float64), as training numbers them: at place
    p the logit of the note p + 1 before it, query[x] . key[x - 1 - p] (the graph's query already holds the
    calibration and the square root), -inf when that note is before the window; then the start's logit. The dot
    products are added over the query's numbers in their order."""
    m, dim = query.shape
    padded = np.concatenate([np.zeros((CANDIDATES, dim)), key.astype(np.float64)])  # padded[CANDIDATES + j] = key[j]
    before = np.arange(m)[:, None] - np.arange(CANDIDATES)[None, :] - 1 + CANDIDATES  # into padded, by place
    dots = np.zeros((m, CANDIDATES))
    q = query.astype(np.float64)
    for j in range(dim):
        dots += q[:, j, None] * padded[before, j]
    dots[before < CANDIDATES] = -np.inf
    return np.concatenate([dots, start.astype(np.float64)[:, None]], axis=1)


def _log_sum(options: np.ndarray) -> np.ndarray:
    """log sum exp of each row, from its largest value; the terms added from the first option to the last. The start
    is always an option, so every row has a finite largest value."""
    top = options.max(axis=1)
    total = np.zeros(len(options))
    for column in range(options.shape[1]):
        total += np.exp(options[:, column] - top)
    return top + np.log(total)


def _grid(values: np.ndarray) -> np.ndarray:
    """-log p on the grid of 1e-4, from 0 to FAR."""
    return np.clip(np.round(np.minimum(values, FAR), DECIMALS), 0.0, FAR)
