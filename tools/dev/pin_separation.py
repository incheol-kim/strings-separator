"""Pins what an engine of the program does on the sketches of the test pieces, so that a change of
the code cannot move a note unnoticed.

    uv run python tools/dev/pin_separation.py --engine rules|deal|model [--out tests/pinned/<engine>.json]

Each of samples/sketches/*.one.mid and *.human.mid that has its <...>.truth.json beside it is
separated with one target for every instrument its answer names (in the standard order), divisi 1,
and the rest of the state as `default_state` gives it. Only the tracks the answer names are
separated (a sketch file may keep a solo or wind part beside the sketch). "model" is the engine of
the program's trained model (models/separator.onnx, weighed by its description): a sketch it did
not separate (the program cannot use its model, or the model failed on it, so the rules did) is
no pin of it, and the tool stops. Per file the pin holds
`notes` (the notes of the answer), `other` (those that went to other only), `right` (those put on
one of their true instruments) and `placement`, the SHA-256 of the placement: the JSON of
[note id, the instruments of the tracks it is on] for every note, in the order of the ids. The
file is written as it is made: the same code gives the same bytes. Beside the model's pin the tool
writes where it was made (`<pin>.made-on.json`, `made_on`): the network's arithmetic may round
otherwise on another system, machine, processor or version of ONNX Runtime, and move a note. Then
the tool prints `right` and `other` of every file beside those of the other engines' pins, with the
sums.

tests/test_rules_pinned.py, tests/test_deal_pinned.py and tests/test_model_pinned.py make the pins
again and compare them with the committed files (the model's to the note only on a computer like
the one it was made on); after a change that is meant to move notes, run this, look at the
difference and the table before committing it, and say in the commit message how `right` moved. The
sketches are test pieces: what the table shows is measured, never fitted to.
"""

import argparse
import dataclasses
import hashlib
import json
import platform
from pathlib import Path

from strings_separator.instruments import STRINGS
from strings_separator.midi_io import Document, parse_midi
from strings_separator.project import NoteId, TargetState, default_state, split_note_id
from strings_separator.separate import Separation, model_problem, separate
from strings_separator.sketch import truth_from_json

ROOT = Path(__file__).resolve().parents[2]
SKETCHES = ROOT / "samples" / "sketches"
PINNED = ROOT / "tests" / "pinned"
VARIANTS = ("one", "human")
ENGINES = ("rules", "deal", "model")  # the engines whose pins are kept, the program's first; `pin` itself runs any engine of the program


class NotTheEngine(Exception):
    """The engine asked for did not separate the sketch (the engine of the model, when the program cannot use its
    model or the model failed on the sketch: then the rules did); the message says which did."""


def sketch_files(folder: Path = SKETCHES) -> list[Path]:
    """The sketches to pin: `<piece>.one.mid` and `<piece>.human.mid` with an answer beside them,
    by name. Any other file of the folder is left alone."""
    return sorted(path for variant in VARIANTS for path in folder.glob(f"*.{variant}.mid")
                  if path.with_suffix(".truth.json").exists())


@dataclasses.dataclass(frozen=True)
class Separated:
    """A sketch separated as its pin is made: the document of the tracks its answer names, the answer (every
    note's true instruments), the separation, and the instrument of each target of it."""

    doc: Document
    truth: dict[NoteId, set[str]]
    result: Separation
    instrument_of: dict[str, str]


def separated(path: Path, engine: str) -> Separated:
    """One sketch separated by the program's engine of that name, as its pin is made; NotTheEngine when another
    engine separated it."""
    doc = parse_midi(path.read_bytes())
    answer, parts = truth_from_json(json.loads(path.with_suffix(".truth.json").read_text(encoding="utf-8")))
    truth = {id: {parts[track] for track in played} for id, played in answer.items()}
    named = {split_note_id(id)[0] for id in answer}
    doc = dataclasses.replace(doc, tracks=tuple(track for track in doc.tracks if track.id in named))
    wanted = [instrument for instrument in STRINGS if instrument in set().union(*truth.values())]
    targets = tuple(TargetState(f"t{n}", instrument) for n, instrument in enumerate(wanted, 1))
    state = dataclasses.replace(default_state(doc), targets=targets, divisi=1)
    result = separate(doc, state, engine=engine, hint=False)  # the pin holds no divisi hint: no search for one
    if result.engine != engine:
        problem = model_problem(engine, result.engine)
        raise NotTheEngine(f"{path.name}: the {result.engine} engine separated it, not the {engine} engine (the "
                           f"model's problem: {problem.value if problem is not None else 'none said'})")
    return Separated(doc, truth, result, {target.id: target.instrument for target in result.targets})


def pin(path: Path, engine: str) -> dict:
    """The pin of one sketch by the program's engine of that name: {"notes", "other", "right", "placement"}."""
    found = separated(path, engine)
    truth, result, instrument_of = found.truth, found.result, found.instrument_of
    guess = {id: {instrument_of[t] for t in ids} for id, ids in result.placement.items()}
    listed = [[id, [instrument_of[t] for t in result.placement[id]]] for id in sorted(result.placement)]
    return {"notes": len(truth),
            "other": sum(1 for id in truth if guess.get(id) == {"other"}),
            "right": sum(1 for id, true in truth.items() if guess.get(id, set()) & true),
            "placement": hashlib.sha256(json.dumps(listed).encode("utf-8")).hexdigest()}


def pins(engine: str, folder: Path = SKETCHES) -> dict[str, dict]:
    """The pin of every sketch, by file name."""
    if engine not in ENGINES:
        raise ValueError(f"no engine {engine!r} to pin: {', '.join(ENGINES)}")
    return {path.name: pin(path, engine) for path in sketch_files(folder)}


def made_on() -> dict[str, str]:
    """Where a pin of the engine of the model is made, in what may make the network round otherwise: this computer's
    system, machine and processor (as `platform` names them) and the version of ONNX Runtime."""
    import onnxruntime

    return {"system": platform.system(), "machine": platform.machine(), "processor": platform.processor(),
            "onnxruntime": onnxruntime.__version__}


def made_on_file(out: Path) -> Path:
    """The file beside a pin that says where it was made: <pin>.made-on.json."""
    return out.with_name(f"{out.stem}.made-on.json")


def write(out: Path, made: dict[str, dict], engine: str) -> None:
    """The pins of an engine written into `out`, and for the engine of the model where they were made beside them.
    Where they were made is asked before either file is written: when it cannot be said (no ONNX Runtime to ask),
    nothing is written, and the pin on the disk stays beside the file of where it was made."""
    where = made_on() if engine == "model" else None
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(made, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    if where is not None:
        made_on_file(out).write_text(json.dumps(where, indent=1) + "\n", encoding="utf-8", newline="\n")


def table(pinned: dict[str, dict[str, dict]]) -> list[str]:
    """The lines of a table of the pins of several engines (`pinned`: by engine, in the order of the columns, the
    pins by file name): every file by name with its notes, then its `right` by each engine, then its `other`, and a
    last line of the sums. The files are those of the first engine. The columns line up."""
    engines = list(pinned)
    files = sorted(pinned[engines[0]])
    rows = [["file", "notes", "right:", *engines, "other:", *engines]]
    sums = {"notes": 0, **{(measure, engine): 0 for measure in ("right", "other") for engine in engines}}
    for name in files:
        sums["notes"] += pinned[engines[0]][name]["notes"]
        row = [name, str(pinned[engines[0]][name]["notes"])]
        for measure in ("right", "other"):
            row.append("")
            for engine in engines:
                count = pinned[engine][name][measure]
                sums[measure, engine] += count
                row.append(str(count))
        rows.append(row)
    rows.append(["all", str(sums["notes"]), "", *(str(sums["right", e]) for e in engines),
                 "", *(str(sums["other", e]) for e in engines)])
    widths = [max(len(row[column]) for row in rows) for column in range(len(rows[0]))]
    return ["  ".join(cell.ljust(width) if column == 0 else cell.rjust(width)
                      for column, (cell, width) in enumerate(zip(row, widths))) for row in rows]


def main() -> None:
    parser = argparse.ArgumentParser(description="Pin what an engine does on the sketches of the test pieces.")
    parser.add_argument("--engine", required=True, choices=ENGINES)
    parser.add_argument("--out", type=Path, help="default: tests/pinned/<engine>.json")
    args = parser.parse_args()
    out = args.out or PINNED / f"{args.engine}.json"
    try:
        made = pins(args.engine)
    except NotTheEngine as error:
        raise SystemExit(f"nothing written: {error}") from None
    write(out, made, args.engine)
    print(f"wrote {out}" + (f" and {made_on_file(out)}" if args.engine == "model" else ""))
    # beside the pins the other engines have now (those that were written), in the order of ENGINES
    beside = {engine: made if engine == args.engine else json.loads((PINNED / f"{engine}.json").read_text(encoding="utf-8"))
              for engine in ENGINES if engine == args.engine or (PINNED / f"{engine}.json").is_file()}
    print("\n".join(table(beside)))


if __name__ == "__main__":
    main()
