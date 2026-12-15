"""Scores an engine on sketches made from real string scores whose answers are known, and prints the score sheet.

    uv run python evaluate.py --engine deal|rules|model|zones [--set val|test|musicnet|samples|train|all]
                              [--variant one|two|human|played|all] [--divisi N] [--drop vn2[,va...]] [--limit N]
                              [--hints P]
    uv run --group train python evaluate.py --engine net --model runs/train/<name>/best.pt [the same options]

The sets: the works of the split (`splits.json`: val, test, and train when it is asked for by name; never the held
works), MusicNet's quartets (all of them, the four recordings flagged "duplicate" too: the public numbers they are
compared with count them), and the program's test pieces (`samples/sketches/`, taken as they are). `all` is val,
test, musicnet and samples. Each file is scored on three sketches (`corpus.VARIANTS`, `all`): one track, two tracks,
and one track shaken as a person plays; and, only when it is named, on a fourth (`played`): one track shaken with the
overlaps a player holds notes over by. A sketch is made once and kept in `data/sketches/` (`corpus.sketch_of`), and
made again when its source file, its parts, its settings or the program's code that makes sketches has changed
(`corpus.stored_sketch`).

The engine sees the sketch tracks only, as the program would be given them (a test piece's solo and wind tracks,
kept beside its sketch, are taken out), with the formation of the sketch's answer: its instruments, each once, in
the standard order. The bounds an engine takes (`zones`) are fitted for each formation on the parts files of the
training works of exactly that formation, never on what is scored, anew in every run.

A row of the sheet is a set, a variant and a group of formations (quartet: vn1 vn2 va vc; five: with a double bass;
other: anything else), with how many works and files it holds (a work's movements are files of their own); its
numbers come from the counts of its files added up, never from a mean of the files' percentages. Links and jumps
take notes that begin within 30 ms of each other as together (`TOGETHER_MS`), as a hand strikes a chord. The sheet
goes to stdout and the progress to stderr; the counts of every file go to runs/eval/<engine>.json, which only the
default run writes (a run with other options writes a file named by them), with the code of the engine
(`engine_code`). No output holds the clock: the same data, code and options give the same bytes.

The engine `net` is a trained network alone (each note on its most probable instrument, no search): it is given the
weights a training run kept (`--model`, which needs PyTorch: the train group), and its sheet is named by that run
(`net-<run>.json`), so that the sheets of two networks do not overwrite each other. It runs on the graphics card when
there is one (`--device`), and its sheet says where: the CPU and the graphics card give a network's probabilities a
little apart, so a note here and there may go to another instrument. The program runs its model on the CPU, so the
sheets made on the CPU are the ones to compare with it.

With `--hints P` (an engine that runs the program only) P% of each sketch's notes, chosen by a seed of the sketch
(`hints_for`), are fixed on their true tracks before the engine runs, as a person fixes notes by hand: how much a
few fixed notes help. Accuracy then counts the other notes only; links, jumps and the other counts take every note.
"""

import argparse
import dataclasses
import functools
import hashlib
import importlib
import io
import json
import random
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Collection, Mapping, Sequence

import mido
import numpy as np

import strings_separator
from lab import baselines
from lab.baselines import ENGINES, RUNS_THE_PROGRAM, TAKE_A_MODEL, default_bounds, fit_zones
from lab.corpus import (DEFAULT_VARIANTS, MUSICNET, VARIANTS, Incomplete, Work, formation_of, instruments_to_drop,
                        load, read_index, read_sketch, sketch_name, sketch_of, stored_sketch)
from lab.metrics import accuracy, jumps, links
from lab.splits import check_fit, read_split
from strings_separator.instruments import STRINGS
from strings_separator.midi_io import Document, parse_midi
from strings_separator.project import default_state, note_id, split_note_id
from strings_separator.separate import separate
from strings_separator.sketch import merge

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
SAMPLES = HERE.parent / "samples"
SPLITS = HERE / "splits.json"
RUNS = HERE / "runs" / "eval"

SETS = ("train", "val", "test", MUSICNET, "samples")  # in the order of the sheet
ALL = ("val", "test", MUSICNET, "samples")  # what --set all scores
GROUPS = ("quartet", "five", "other")
QUARTET = ("vn1", "vn2", "va", "vc")
# The engines that take bounds fitted on training: how the bounds are fitted on (pitch, instruments) examples,
# and what a formation that training does not hold takes instead.
FITTED = {"zones": (fit_zones, default_bounds)}
# Notes of a track that begin at most this many milliseconds after a group's first note are one group for links
# and jumps. A shaken start moves within ±12 ms, so two notes that begin together in the score begin at most about
# 24 ms apart in the `human` sketch; notes a part plays one after the other are hardly ever that close (fewer than
# 1 in 5,000 steps between a part's starts in the corpora, in fast runs of a dozen works).
TOGETHER_MS = 30
# What is counted of every sketch (see `count`); a row adds them up over its works.
COUNTS = ("notes", "right", "true_links", "guessed_links", "both_links", "other", "unplaced", "jumps")
UNITS = ("accuracy (right / notes), precision (both_links / guessed_links), recall (both_links / true_links), f1 and "
         "other_share (other / notes) are percentages, jumps_per_1000 is jumps per 1,000 notes: each to one decimal "
         f"place, from the counts of the row's files added up; links and jumps take the notes of a track that begin "
         f"within {TOGETHER_MS} ms of a group's first note as one group; works counts the works and files the files "
         "scored (a work's movements are files of their own, a test piece is one work)")
MOST_HINTS = 50  # percent: a sheet with more fixed than free notes would say little of the engine


def units(hints: float) -> str:
    """What the numbers of a sheet are; with hints, what they leave out."""
    if not hints:
        return UNITS
    return (f"{UNITS}; with hints, {hints:g}% of the notes of each sketch (fixed: their number) were fixed on their "
            "true tracks before the engine ran: notes and right, and so accuracy, count only the notes not fixed; "
            "links, jumps, other and unplaced take every note")


@dataclass(frozen=True)
class Options:
    set: str = "all"
    variant: str = "all"
    divisi: int = 1
    drop: tuple[str, ...] = ()  # kept in the standard order, so that one choice has one name
    limit: int | None = None  # the first files of each set, by id
    hints: float = 0  # the percentage of each sketch's notes fixed on their true tracks (`hints_for`)

    def __post_init__(self):
        if self.set not in (*SETS, "all"):
            raise ValueError(f"no set {self.set!r}")
        if self.variant not in (*VARIANTS, "all"):
            raise ValueError(f"no variant {self.variant!r}")
        if self.divisi < 1 or (self.limit is not None and self.limit < 1):
            raise ValueError("divisi and limit are 1 or more")
        if not 0 <= self.hints <= MOST_HINTS:
            raise ValueError(f"hints are a percentage from 0 to {MOST_HINTS}, not {self.hints:g}")
        object.__setattr__(self, "drop", instruments_to_drop(self.drop))
        # One share, one value: 2 and 2.0 are written alike.
        object.__setattr__(self, "hints", int(self.hints) if float(self.hints).is_integer() else float(self.hints))

    @property
    def sets(self) -> tuple[str, ...]:
        return ALL if self.set == "all" else (self.set,)

    @property
    def variants(self) -> tuple[str, ...]:
        return DEFAULT_VARIANTS if self.variant == "all" else (self.variant,)

    def as_json(self) -> dict:
        """The options as a sheet names them; hints only when there are any, so that a sheet without them is
        what it was before they could be asked for."""
        return {"set": self.set, "variant": self.variant, "divisi": self.divisi, "drop": list(self.drop),
                "limit": self.limit, **({"hints": self.hints} if self.hints else {})}


def group_of(formation: Sequence[str]) -> str:
    if tuple(formation) == QUARTET:
        return "quartet"
    return "five" if "cb" in formation else "other"


def count(times: Mapping[str, float], truth: Mapping[str, frozenset[str]], tracks: Mapping[str, Sequence[str]],
          guess: Mapping[str, frozenset[str]], where: Mapping[str, str], *, fixed: Collection[str] = ()
          ) -> dict[str, int]:
    """What is counted of one sketch, from when its notes begin (`times`, in milliseconds), its answer (`truth` the
    instruments and `tracks` the original tracks that play each note) and the engine's (`guess`, and `where` the
    track each note was put on): the notes of the answer; those put on one of their instruments
    (`metrics.accuracy`); the links (`metrics.links`) of the true tracks (the original tracks, a note that two play
    in both), of the engine's tracks and of both; the notes put on other only; the notes not placed; and the jumps
    (`metrics.jumps`). Links and jumps take the notes that begin within `TOGETHER_MS` as one group, on the true
    tracks and the engine's alike. A note that is not the answer's counts nowhere. The notes of `fixed` (given to
    the engine on their true tracks) are left out of the notes and the right ones only."""
    true_tracks: dict[str, list[tuple[float, str]]] = defaultdict(list)
    for id, played in tracks.items():
        for track in played:
            true_tracks[track].append((times[id], id))
    guessed_tracks: dict[str, list[tuple[float, str]]] = defaultdict(list)
    for id, track in where.items():
        if id in truth:
            guessed_tracks[track].append((times[id], id))
    true, guessed = links(true_tracks, within=TOGETHER_MS), links(guessed_tracks, within=TOGETHER_MS)
    fixed = set(fixed)
    right, notes = accuracy({id: played for id, played in truth.items() if id not in fixed} if fixed else truth, guess)
    return {"notes": notes, "right": right, "true_links": len(true), "guessed_links": len(guessed),
            "both_links": len(true & guessed),
            "other": sum(1 for id in truth if guess.get(id) == frozenset({"other"})),
            "unplaced": sum(1 for id in truth if id not in guess),
            "jumps": jumps(true_tracks, where, within=TOGETHER_MS)}


def hints_for(id: str, variant: str, percent: float, truth: Mapping[str, frozenset[str]],
              formation: Sequence[str]) -> dict[str, str]:
    """The notes of a sketch fixed on their true tracks, as {note id: instrument}: `round(percent / 100 * notes)`
    of the notes of its answer, chosen from them in sorted order of id by a random source seeded with the
    SHA-256 of the sketch's id, its variant and the share (never Python's `hash`, which changes from run to
    run), each on the first of its true instruments in the order of the formation."""
    if not percent:
        return {}
    seed = hashlib.sha256(f"{id}\0{variant}\0{percent:g}".encode("utf-8")).digest()
    chosen = random.Random(int.from_bytes(seed, "big")).sample(sorted(truth), round(percent / 100 * len(truth)))
    return {note: next(instrument for instrument in formation if instrument in truth[note]) for note in sorted(chosen)}


def only_the_sketch(doc: Document, tracks: Mapping[str, Sequence[str]]) -> Document:
    """The document with the tracks the answer names only: what is separated, without what a test piece keeps
    beside its sketch."""
    named = {split_note_id(id)[0] for id in tracks}
    return dataclasses.replace(doc, tracks=tuple(track for track in doc.tracks if track.id in named))


def times_of(doc: Document) -> dict[str, float]:
    """When each note begins, in milliseconds, through the document's tempo map."""
    ids = [note_id(track.id, index) for track in doc.tracks for index in range(len(track.notes))]
    ticks = np.array([note.tick for track in doc.tracks for note in track.notes], dtype=float)
    return dict(zip(ids, (1000 * doc.tempo.seconds(ticks)).tolist()))


# --- the works of each set, and their sketches --------------------------------------------------------------------


def _entries(samples_dir: Path) -> dict[str, dict]:
    """The test pieces by name (without .mid), with their entries of sketches.json."""
    entries = json.loads((samples_dir / "sketches.json").read_text(encoding="utf-8"))
    return {Path(name).stem: entry for name, entry in entries.items()}


def _ids(of_set: str, works: Sequence[Work], splits: Mapping[str, str], pieces: Sequence[str]) -> list[str]:
    if of_set == "samples":
        return sorted(pieces)
    if of_set == MUSICNET:
        return sorted(work.id for work in works if work.corpus == MUSICNET)
    return sorted(id for id, where in splits.items() if where == of_set)


def _sample_sketch(data_dir: Path, samples_dir: Path, piece: str, entry: Mapping, variant: str, drop: Sequence[str]):
    """A test piece's sketch as the program keeps it in samples/sketches/; without an instrument, or of a variant
    that folder does not keep (played), it is made from the piece as its entry says (as `sketch.sketches_of` makes
    them, the parts of `drop` left out) and kept in data/sketches/samples/."""
    if not drop and variant in DEFAULT_VARIANTS:
        found = read_sketch(samples_dir / "sketches" / f"{piece}.{variant}")
        if found is None:
            raise Incomplete(f"The sketch {piece}.{variant} of the test pieces cannot be read with its answer: "
                             "`uv run python tools/dev/make_sketches.py` makes them (at the top of the repository).")
        return found

    parts = {track: instrument for track, instrument in entry["parts"].items() if instrument not in drop}
    keep, bars = list(entry.get("keep", ())), tuple(entry["bars"]) if entry.get("bars") else None
    settings = {**VARIANTS[variant], "drop": list(drop), "keep": keep, "bars": bars}
    return stored_sketch(data_dir / "sketches" / "samples" / sketch_name(piece, variant, drop),
                         samples_dir / f"{piece}.mid", parts, settings,
                         lambda doc: merge(doc, parts, keep=keep, bars=bars, **VARIANTS[variant]))


# --- fitting on training ----------------------------------------------------------------------------------------


def fit_on_training(parts_dir: Path, train: Sequence[Work], formation: tuple[str, ...], drop: Sequence[str],
                    fitting: tuple[Callable, Callable]) -> dict:
    """The bounds of a formation, fitted on the notes of the parts files of the training works that have exactly
    that formation once `drop` is left out (each note with its part's instrument; no sketch is made), or the
    default bounds when there is none; with what they come from."""
    fit, default = fitting
    chosen = [work for work in train
              if formation_of(instrument for instrument in work.parts.values() if instrument not in drop) == formation]
    if not chosen:
        return {"formation": list(formation), "bounds": list(default(formation)), "from": "default", "works": 0,
                "notes": 0}
    counted = 0

    def examples():
        nonlocal counted
        alone = {instrument: frozenset((instrument,)) for instrument in formation}
        for work in chosen:
            doc, parts = load(parts_dir, work)
            for track in doc.tracks:
                if parts.get(track.id) in alone:
                    counted += len(track.notes)
                    yield from ((note.pitch, alone[parts[track.id]]) for note in track.notes)

    bounds = fit(examples(), formation)
    return {"formation": list(formation), "bounds": list(bounds), "from": "train", "works": len(chosen),
            "notes": counted}


# --- the sheet ----------------------------------------------------------------------------------------------------


def score(data_dir: Path, samples_dir: Path, splits: Mapping[str, str], options: Options, engine: Callable, *,
          fitting: tuple[Callable, Callable] | None = None, say: Callable[[str], None] = lambda line: None
          ) -> tuple[dict, list[dict] | None]:
    """The sheet of an engine (`engine(doc, formation, divisi, fitted) -> (guess, where)`, given `hints=` too when
    `options` has hints) on the sets and variants of `options`: {"options", "units", "rows", "totals", "works"};
    and, for an engine that takes bounds (`fitting`: how to fit them, and the default), the bounds of every
    formation met, in the standard order of formations. `data_dir` holds parts/ and sketches/, `samples_dir` the
    test pieces, `splits` is {work id: set}."""
    works = read_index(data_dir / "parts")
    check_fit(works, splits)
    by_id = {work.id: work for work in works}
    entries = _entries(samples_dir) if "samples" in options.sets else {}
    chosen = [(of_set, id) for of_set in options.sets
              for id in _ids(of_set, works, splits, list(entries))[:options.limit]]
    train = [work for work in works if splits.get(work.id) == "train"]
    fits: dict[tuple[str, ...], dict] = {}
    counted: list[dict] = []
    total = len(chosen) * len(options.variants)
    for of_set, id in chosen:
        for variant in options.variants:
            if of_set == "samples":
                doc, truth, tracks = _sample_sketch(data_dir, samples_dir, id, entries[id], variant, options.drop)
            else:
                doc, truth, tracks = sketch_of(data_dir, by_id[id], **VARIANTS[variant], drop=options.drop)
            formation = formation_of(instrument for played in truth.values() for instrument in played)
            fitted = None
            if fitting is not None:
                if formation not in fits:
                    say(f"fitting on training for {' '.join(formation)}")
                    fits[formation] = fit_on_training(data_dir / "parts", train, formation, options.drop, fitting)
                fitted = tuple(fits[formation]["bounds"])
            doc = only_the_sketch(doc, tracks)
            if options.hints:
                hints = hints_for(id, variant, options.hints, truth, formation)
                guess, where = engine(doc, formation, options.divisi, fitted, hints=hints)
            else:
                hints = {}
                guess, where = engine(doc, formation, options.divisi, fitted)
            counts = count(times_of(doc), truth, tracks, guess, where, fixed=hints)
            counted.append({"id": id, "work": id if of_set == "samples" else by_id[id].work, "set": of_set,
                            "variant": variant, "formation": list(formation), "group": group_of(formation), **counts,
                            **({"fixed": len(hints)} if options.hints else {})})
            say(f"[{len(counted)}/{total}] {of_set} {variant} {id}: {counts['notes']} notes, "
                f"{_percent(counts['right'], counts['notes']):.1f}% right")
    counted.sort(key=lambda work: (SETS.index(work["set"]), list(VARIANTS).index(work["variant"]), work["id"]))
    sheet = {"options": options.as_json(), "units": units(options.hints), "rows": _rows(counted, by_group=True),
             "totals": _rows(counted, by_group=False), "works": counted}
    order = sorted(fits, key=lambda formation: [STRINGS.index(instrument) for instrument in formation])
    return sheet, None if fitting is None else [fits[formation] for formation in order]


def _percent(part: int | float, whole: int | float, scale: int = 100) -> float:
    return round(scale * part / whole, 1) if whole else 0.0


def _rows(works: Sequence[dict], *, by_group: bool) -> list[dict]:
    """A row for each set, variant and group of formations that has files (`by_group`), or for each set and
    variant (the totals, group "all"): how many works (a work's movements are files of their own; a test piece is
    a work) and files it holds, the files' counts added up, and the numbers made of the sums."""
    rows = []
    for of_set in SETS:
        for variant in VARIANTS:
            of = [work for work in works if work["set"] == of_set and work["variant"] == variant]
            for group in (GROUPS if by_group else ("all",)):
                members = [work for work in of if not by_group or work["group"] == group]
                if members:
                    rows.append(row_of(of_set, variant, group, members))
    return rows


def row_of(of_set: str, variant: str, group: str, works: Sequence[dict]) -> dict:
    """The row of a set, a variant and a group made of the counts of its files (each with its "work" and the
    `COUNTS`) added up."""
    sums = {key: sum(work[key] for work in works) for key in COUNTS}
    precision = sums["both_links"] / sums["guessed_links"] if sums["guessed_links"] else 0.0
    recall = sums["both_links"] / sums["true_links"] if sums["true_links"] else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"set": of_set, "variant": variant, "group": group, "works": len({work["work"] for work in works}),
            "files": len(works), **sums,
            "accuracy": _percent(sums["right"], sums["notes"]), "precision": round(100 * precision, 1),
            "recall": round(100 * recall, 1), "f1": round(100 * f1, 1),
            "other_share": _percent(sums["other"], sums["notes"]),
            "jumps_per_1000": _percent(sums["jumps"], sums["notes"], 1000)}


_COLUMNS = ("set", "variant", "group", "works", "files", "notes", "accuracy", "precision", "recall", "F1", "other",
            "jumps")
_LINE = "{:<9} {:<7} {:<7} {:>5} {:>5} {:>10} {:>8} {:>9} {:>6} {:>5} {:>5} {:>5}"
HEADER = _LINE.format(*_COLUMNS)


def table(sheet: Mapping) -> str:
    """The sheet as a table: a line for each row, then the totals of each set and variant."""
    options = sheet["options"]
    about = "; ".join([*([f"model {sheet['model']}"] if "model" in sheet else []),
                       *([f"device {sheet['device']}"] if "device" in sheet else []),
                       *([f"separate: {sheet['separate_engine']}"] if "separate_engine" in sheet else []),
                       *([f"code {sheet['engine_code'][:12]}"] if "engine_code" in sheet else [])])
    name = sheet.get("engine", "the engine") + (f" ({about})" if about else "")
    run = (f"{name}: set {options['set']}, variant {options['variant']}, divisi {options['divisi']}, "
           f"{'drop ' + ','.join(options['drop']) if options['drop'] else 'nothing dropped'}, "
           f"{'the first ' + str(options['limit']) + ' files of each set' if options['limit'] else 'every file'}"
           + (f", hints {options['hints']:g}% (accuracy of the notes not fixed)" if options.get("hints") else ""))

    return "\n".join([
        "accuracy, link precision, recall and F1, notes on other in %; jumps per 1,000 notes; "
        f"notes within {TOGETHER_MS} ms count as together; a work may be several files (movements); every row adds "
        "up its files' counts",
        run, "", HEADER, *map(row_line, sheet["rows"]), "", "totals", *map(row_line, sheet["totals"])])


def row_line(row: Mapping) -> str:
    """A row of the sheet as a line of its table (under `HEADER`)."""
    return _LINE.format(row["set"], row["variant"], row["group"], row["works"], row["files"], f"{row['notes']:,}",
                        *(f"{row[key]:.1f}" for key in ("accuracy", "precision", "recall", "f1", "other_share",
                                                        "jumps_per_1000")))


# --- what an engine is --------------------------------------------------------------------------------------------


# The program's modules outside separate/ that its engines run: what plays and how long (tempo, the notes that
# are music, the state), how a file is read, and the instruments' ranges.
PROGRAM_MODULES = ("instruments.py", "midi_io.py", "notes.py", "project.py", "tempo.py")
# The program's trained model and its description (`separate.model` reads them).
MODELS = HERE.parent / "models"


def _files_of(folder: Path, prefix: str) -> list[tuple[str, Path]]:
    """Every file of a folder and those under it, by name (compiled files and the passing files a writer leaves
    when it is cut short, `*.partial`, left out), named `prefix/` and its path in the folder."""
    if not folder.is_dir():
        return []
    found = [file for file in folder.rglob("*")
             if file.is_file() and "__pycache__" not in file.relative_to(folder).parts
             and not file.name.endswith(".partial")]
    return [(f"{prefix}/{file.relative_to(folder).as_posix()}", file)
            for file in sorted(found, key=lambda file: file.relative_to(folder).as_posix())]


def engine_code(engine: str, *, package_dir: Path = Path(strings_separator.__file__).parent,
                baselines_file: Path = Path(baselines.__file__),
                net_file: Path = Path(baselines.__file__).with_name("net.py"), model: Path | None = None,
                models_dir: Path = MODELS) -> str:
    """The code an engine runs, as the SHA-256 (hex) of its files, each as its name, its size and its bytes: when
    the engine runs the program, or reads the program's input for its network (`TAKE_A_MODEL`), every file of the
    program's separate/ folder (by name; the weights the search reads, rules.json, among them; compiled files and the
    passing files a writer leaves when it is cut short, `*.partial`, left out) and the program's modules of
    `PROGRAM_MODULES`; when it runs the program, every file of the program's models/ folder too (its trained model,
    which the program's engines may run, and its description; none when there is no such folder); then
    lab/baselines.py; and for a network, lab/net.py and its weights (`model`, named "model"), which it must be given.
    A result file carries it, because an engine's name stays while its code or its weights change (`deal` is
    whatever the program's `separate` is)."""
    if engine in TAKE_A_MODEL and model is None:
        raise ValueError(f"the code of {engine} is its weights too: give the model")
    files = []
    if engine in RUNS_THE_PROGRAM or engine in TAKE_A_MODEL:
        files += _files_of(package_dir / "separate", "separate")
        files += [(name, package_dir / name) for name in PROGRAM_MODULES]
    if engine in RUNS_THE_PROGRAM:
        files += _files_of(models_dir, "models")
    files.append(("lab/baselines.py", baselines_file))
    if engine in TAKE_A_MODEL:
        files += [("lab/net.py", net_file), ("model", model)]
    digest = hashlib.sha256()
    for name, file in files:
        data = file.read_bytes()
        digest.update(f"{name}\0{len(data)}\0".encode("utf-8"))
        digest.update(data)
    return digest.hexdigest()


def program_engine(engine: str) -> str:
    """The name the program's `separate` gives the engine of that name when it runs it, asked of a document
    with no notes."""
    file = mido.MidiFile(type=1, ticks_per_beat=480)
    file.tracks.append(mido.MidiTrack())
    out = io.BytesIO()
    file.save(file=out)
    doc = parse_midi(out.getvalue())
    return separate(doc, default_state(doc), engine=engine).engine


def stamped(engine: str, *, model: Path | None = None, run_name: str | None = None, device: str | None = None
            ) -> dict:
    """What a result file says of its engine: its name, the run that trained its network (`run_name`, of the weights
    `model`) and the device it ran on (`device`: a network's probabilities differ a little between the CPU and the
    graphics card, and so may a note's instrument) when it has them, its code and, when it runs the program, the
    name the program gives the engine it runs."""
    return {"engine": engine, **({"model": run_name} if run_name is not None else {}),
            **({"device": device} if device is not None else {}), "engine_code": engine_code(engine, model=model),
            **({"separate_engine": program_engine(engine)} if engine in RUNS_THE_PROGRAM else {})}


# --- the files and the command -----------------------------------------------------------------------------------


def file_name(engine: str, options: Options, *, fitted: bool = False, model: str | None = None) -> str:
    """`<engine>.json` for the default run (`<engine>-<run>.json` for a network, the run that trained it); another
    run's file names what it changed, always in this order."""
    changed = [f"set-{options.set}" if options.set != "all" else None,
               f"variant-{options.variant}" if options.variant != "all" else None,
               f"divisi-{options.divisi}" if options.divisi != 1 else None,
               f"drop-{'-'.join(options.drop)}" if options.drop else None,
               f"limit-{options.limit}" if options.limit is not None else None,
               f"hints-{options.hints:g}" if options.hints else None]
    return ".".join([engine + (f"-{model}" if model else "") + ("-fitted" if fitted else ""),
                     *(part for part in changed if part), "json"])


def _write_json(path: Path, data) -> None:
    """Under a passing name and then renamed, so that an interrupted run leaves the file of the run before."""
    path.parent.mkdir(parents=True, exist_ok=True)
    passing = path.with_name(path.name + ".partial")
    passing.write_bytes((json.dumps(data, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    passing.replace(path)


def _say(line: str) -> None:
    print(line, file=sys.stderr, flush=True)


TAKE_HINTS = (f"--hints: only the engines that run the program take hints ({', '.join(sorted(RUNS_THE_PROGRAM))}), "
              "not {engine}")
NEED_A_MODEL = ("--model: {engine} is a trained network; give the weights a training run kept "
                "(runs/train/<name>/best.pt)")
TAKE_A_MODEL_ONLY = f"--model: only {', '.join(sorted(TAKE_A_MODEL))} takes a model, not {{engine}}"
NEED_PYTORCH = ("The engine {engine} runs a trained network with PyTorch, which is in the research folder's train "
                "group: run it as `uv run --group train python evaluate.py --engine {engine} --model ...`.")


class NoPytorch(RuntimeError):
    """A network was asked for where PyTorch cannot be imported. The message is the sentence the command ends with."""


def run(engine: str, options: Options, *, model: Path | None = None, device: str | None = None,
        data_dir: Path = DATA, samples_dir: Path = SAMPLES, splits_file: Path = SPLITS, runs_dir: Path = RUNS,
        engines: Mapping[str, Callable] = ENGINES, say: Callable[[str], None] = _say) -> str:
    """Scores the engine of that name, writes its sheet (and the bounds it was given) into `runs_dir`, and returns
    the table. A network (`TAKE_A_MODEL`) is given the weights `model` on `device` (`lab.net.device_of`)."""
    if options.hints and engine not in RUNS_THE_PROGRAM:
        raise ValueError(TAKE_HINTS.format(engine=engine))
    if engine in TAKE_A_MODEL and model is None:
        raise ValueError(NEED_A_MODEL.format(engine=engine))
    if engine not in TAKE_A_MODEL and model is not None:
        raise ValueError(TAKE_A_MODEL_ONLY.format(engine=engine))
    splits = read_split(splits_file)
    chosen, run_name, ran_on = engines[engine], None, None
    if engine in TAKE_A_MODEL:
        try:
            net = importlib.import_module("lab.net")  # PyTorch: only a network needs it
        except ImportError:
            raise NoPytorch(NEED_PYTORCH.format(engine=engine)) from None
        trained = net.load(model, device=device)
        chosen, run_name, ran_on = functools.partial(chosen, model=trained), trained.name, trained.device.type
        say(f"{engine}: the network of {run_name} on {ran_on}")
    sheet, fits = score(data_dir, samples_dir, splits, options, chosen, fitting=FITTED.get(engine), say=say)
    sheet = {**stamped(engine, model=model, run_name=run_name, device=ran_on), **sheet}
    _write_json(runs_dir / file_name(engine, options, model=run_name), sheet)
    if fits is not None:
        _write_json(runs_dir / file_name(engine, options, fitted=True),
                    {**stamped(engine), "options": options.as_json(), "formations": fits})
    return table(sheet)


def _at_least_one(text: str) -> int:
    try:
        number = int(text)
    except ValueError:
        number = 0
    if number < 1:
        raise argparse.ArgumentTypeError(f"a whole number of 1 or more, not {text!r}")
    return number


def _share(text: str) -> float:
    try:
        number = float(text)
    except ValueError:
        number = -1.0
    if not 0 <= number <= MOST_HINTS:  # NaN is refused here too
        raise argparse.ArgumentTypeError(f"a percentage from 0 to {MOST_HINTS}, not {text!r}")
    return number


def _instruments(text: str) -> tuple[str, ...]:
    try:
        return instruments_to_drop([name.strip() for name in text.split(",")])
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error))


def main(argv: Sequence[str] | None = None, *, data_dir: Path = DATA, samples_dir: Path = SAMPLES,
         splits_file: Path = SPLITS, runs_dir: Path = RUNS) -> int:
    parser = argparse.ArgumentParser(description="Score an engine on sketches of real string scores and print the "
                                                 "score sheet.")
    parser.add_argument("--engine", required=True, choices=sorted(ENGINES))
    parser.add_argument("--set", default="all", choices=(*SETS, "all"),
                        help="all: val, test, musicnet and samples (default)")
    parser.add_argument("--variant", default="all", choices=(*VARIANTS, "all"))
    parser.add_argument("--divisi", type=_at_least_one, default=1, help="given to the engine (default 1)")
    parser.add_argument("--drop", type=_instruments, default=(),
                        help="instruments left out of every sketch, separated by commas (vn2 or vn2,va)")
    parser.add_argument("--limit", type=_at_least_one, default=None, help="the first N files of each set, by id")
    parser.add_argument("--hints", type=_share, default=0, metavar="P",
                        help=f"fix P%% of each sketch's notes (0 to {MOST_HINTS}) on their true tracks first and score "
                             "the others (the engines that run the program only)")
    parser.add_argument("--model", type=Path, default=None,
                        help="the weights of a trained network, for net only (runs/train/<name>/best.pt)")
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default=None,
                        help="where a network runs, for net only (default auto: the graphics card when there is one)")
    args = parser.parse_args(argv)
    if args.hints and args.engine not in RUNS_THE_PROGRAM:
        parser.error(TAKE_HINTS.format(engine=args.engine))
    if args.engine in TAKE_A_MODEL and args.model is None:
        parser.error(NEED_A_MODEL.format(engine=args.engine))
    if args.engine not in TAKE_A_MODEL and args.model is not None:
        parser.error(TAKE_A_MODEL_ONLY.format(engine=args.engine))
    if args.engine not in TAKE_A_MODEL and args.device is not None:
        parser.error(f"--device: only {', '.join(sorted(TAKE_A_MODEL))} runs a network, not {args.engine}")
    try:
        print(run(args.engine, Options(args.set, args.variant, args.divisi, args.drop, args.limit, args.hints),
                  model=args.model, device=args.device, data_dir=data_dir, samples_dir=samples_dir,
                  splits_file=splits_file, runs_dir=runs_dir))
    except (Incomplete, NoPytorch) as error:  # the data or PyTorch is not there: a sentence, not a traceback
        print(error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
