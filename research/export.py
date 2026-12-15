"""Exports a trained network to the file the program reads (ONNX), its calibration inside, and checks it against the
network on the CPU.

    uv run --group train python export.py --name N [--models]
    uv run --group train python export.py --tiny

`--name N` reads runs/train/<N>/ (best.pt, config.json, curve.json, and calibration.json from calibrate.py) and
writes runs/train/<N>/separator.onnx with its description separator.json beside it; with `--models` both are then
copied into the program's models/ folder, where the program reads its model. `--tiny` writes the program's test model
instead: an untrained tiny network (`TINY`, seeded) as tests/fixtures/tiny.onnx and tiny.json, a few kilobytes, so
that the program's tests need neither training nor a graphics card.

The graph (`Calibrated`): its input is `features` [1, notes, len(FEATURES)] (float32, any number of notes; the
program runs it on one window of `features.spans` at a time), its outputs, in this order, `instrument` (the
instruments' logits over the instrument temperature), `query` (over the square root of its length times the link
temperature), `key`, and `start` (the start's logit over the link temperature): the program's probabilities need no
number from training. It is made by PyTorch's TorchScript exporter at opset `OPSET` (the newer exporter, torch.export
with onnxscript, fixes the number of notes of an LSTM at the example's: its graph cannot take another length).

The check (`compare`): the exported file, run as the program runs it (`model.session_of`: the CPU, one thread),
against the network itself on the CPU, window by window, on the validation sketches of every variant of
`train.VARIANTS` of the first `CHECKED_WORKS` validation works by id (20 sketches; made-up inputs for the tiny
network): each output, and the link logits the program makes of them. Both run in float32, whose rounding grows along
the 2,048 notes of a window: on the trained network PyTorch's own float32 outputs differ from the same network
computed in float64 by up to about 1e-3 (more for the link logits, sums of 32 products) at a few sensitive notes. So
the reference is the network in float64, and the file must be as close to it as PyTorch's float32 is, or within
`BOUND` (`Check.passed`); otherwise the command says so and writes neither a description nor anything into models/.
A graph that computed anything else (a temperature left out, an output swapped) would be far off. A network trained on
another input, another number of candidates or other windows than the program's is refused.

The description holds what the program checks (`features_version`, `candidates`, `window`, `context`), how the file
was made (`opset`, `exporter`), the network's shape, how it was trained (the run, its command, seed, epochs, best
epoch, the corpora it was trained on with their origin, commit and licence as research/manifests/ pins them, its works
and files), the calibration, the network alone's scores on the validation set (accuracy and link F1 of each variant,
from the run's best epoch), the check, and two fields the search fills in later (`weights`, `centres`). No clock and no
path of this computer: the same run gives the same bytes.
"""

import argparse
import copy
import json
import math
import sys
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Sequence

import numpy as np
import torch
from torch import nn

import evaluate
import train
from lab import baselines, net
from lab.corpus import CORPORA, VARIANTS as SKETCHES, formation_of, read_index, sketch_of
from lab.splits import read_split
from strings_separator.separate import model as program
from strings_separator.separate.features import CANDIDATES, CONTEXT, FEATURES, FEATURES_VERSION, WINDOW, spans

HERE = Path(__file__).resolve().parent
MODELS = HERE.parent / "models"
FIXTURES = HERE.parent / "tests" / "fixtures"
MANIFESTS = HERE / "manifests"
OPSET = 17
EXPORTER = f"torch.onnx.export (TorchScript), torch {torch.__version__.split('+')[0]}"
BOUND = 1e-4  # how far from the network the exported file may always be, however exact PyTorch's float32 is (`Check`)
CHECKED_WORKS = 5  # validation works whose sketches the export is checked on, each in every variant
TINY = {"hidden": 8, "layers": 1, "link_dim": 8}  # the program's test model
TINY_SEED = 0
TINY_PIECES = (1, 2, 47, 49, 300, 2048, 2049, 4500)  # the lengths of the made-up inputs the tiny model is checked on
NAME, TINY_NAME = "separator", "tiny"


class Calibrated(nn.Module):
    """The network with its calibration: the outputs of the graph (see the head of the module)."""

    def __init__(self, model: net.Separator, instrument: float = 1.0, link: float = 1.0):
        super().__init__()
        self.model = model
        self.instrument_temperature = float(instrument)
        self.link_temperature = float(link)
        self.query_scale = math.sqrt(model.settings["link_dim"]) * float(link)

    def forward(self, features: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
        instrument, query, key, start = self.model(features)
        return (instrument / self.instrument_temperature, query / self.query_scale, key,
                start / self.link_temperature)


def export(model: net.Separator, path: Path, *, instrument: float = 1.0, link: float = 1.0) -> None:
    """The network on the CPU, divided by its temperatures, as an ONNX file at `path` (under a passing name, then
    renamed)."""
    graph = Calibrated(model.cpu().eval(), instrument, link).eval()
    example = torch.zeros(1, 4, len(FEATURES))
    notes = {1: "notes"}
    path.parent.mkdir(parents=True, exist_ok=True)
    passing = path.with_name(path.name + ".partial")
    with torch.no_grad(), warnings.catch_warnings():
        # The exporter warns that it is the older one, and that an LSTM exported with a batch of other than one row
        # may fail with another: the graph takes one row only. PyTorch's recurrent layer checks the shapes of its
        # input in Python, which the trace keeps as constants: the input's width is fixed, and the number of notes is
        # not among them (the check runs pieces of many lengths).
        warnings.simplefilter("ignore", DeprecationWarning)
        warnings.filterwarnings("ignore", message="Exporting a model to ONNX with a batch_size other than 1")
        warnings.filterwarnings("ignore", category=torch.jit.TracerWarning, module="torch.nn.modules.rnn")
        torch.onnx.export(graph, (example,), str(passing), dynamo=False, input_names=[program.INPUT],
                          output_names=list(program.OUTPUTS),
                          dynamic_axes={program.INPUT: notes, **{name: notes for name in program.OUTPUTS}},
                          opset_version=OPSET)
    passing.replace(path)


CHECKED = ("instrument", "key", "link", "query", "start")  # the graph's outputs and the link logits made of them


@dataclass(frozen=True)
class Check:
    """How the exported file computes the network (`compare`). Each is the largest absolute difference by output
    (`CHECKED`), over every note of every window: `onnx` between the file run by ONNX Runtime and the network in
    float64 (the network computed exactly enough to be the reference); `float32` between PyTorch's float32 and the
    same; `between` the file against PyTorch's float32. `top_differs` counts the notes (each in the window where it is
    inner) whose most probable instrument, or whose most probable link option, the file and PyTorch's float32 do not
    agree on."""

    onnx: dict[str, float]
    float32: dict[str, float]
    between: dict[str, float]
    top_differs: dict[str, int]

    @property
    def passed(self) -> bool:
        """The file computes the network as exactly as PyTorch's float32 does, or within BOUND of it."""
        return all(self.onnx[name] <= max(BOUND, self.float32[name]) for name in CHECKED)


def _outputs(graph: nn.Module, window: np.ndarray, dtype: torch.dtype) -> list[np.ndarray]:
    """The graph's outputs for a window, computed in `dtype`, with the link logits training makes of them
    (`net.link_logits` over the link temperature: the query of the graph already holds the square root and the
    temperature), as float64."""
    with torch.no_grad():
        model = graph.model
        raw = model(torch.from_numpy(window).to(dtype)[None])
        outputs = [output[0].double().numpy() for output in graph(torch.from_numpy(window).to(dtype)[None])]
        link = (net.link_logits(*raw[1:]) / graph.link_temperature)[0].double().numpy()
    return [*outputs, link]


def compare(model: net.Separator, instrument: float, link: float, session, pieces: Iterable[np.ndarray]) -> Check:
    """The exported file (`session`, run as the program runs it) against the network with the same calibration on the
    CPU, in float32 and in float64, over every window (`features.spans`) of the pieces (inputs [n, len(FEATURES)]):
    each output, and the link logits the program makes of the file's (`model.link_logits`) against training's
    (`net.link_logits`), where a note's candidate is in its window."""
    graph = Calibrated(model.cpu().eval(), instrument, link).eval()
    exact = Calibrated(copy.deepcopy(model).cpu().double().eval(), instrument, link).eval()
    names = (*program.OUTPUTS, "link")
    onnx, float32, between = ({name: 0.0 for name in CHECKED} for _ in range(3))
    top_differs = {"instrument": 0, "link": 0}

    def larger(kept: dict, name: str, a: np.ndarray, b: np.ndarray) -> None:
        kept[name] = max(kept[name], float(np.abs(a - b).max()))

    for x in pieces:
        for begin, end, inner_begin, inner_end in spans(len(x)):
            window = np.ascontiguousarray(x[begin:end], dtype=np.float32)
            ours, reference = _outputs(graph, window, torch.float32), _outputs(exact, window, torch.float64)
            theirs = [output[0] for output in session.run(list(program.OUTPUTS), {program.INPUT: window[None]})]
            made = program.link_logits(*theirs[1:])
            theirs = [output.astype(np.float64) for output in theirs]
            there = np.isfinite(made)
            if not np.array_equal(there, ours[-1] > -1e8):
                raise Refused("The program numbers the link candidates of the exported file otherwise than training.")
            theirs.append(np.where(there, made, 0.0))
            ours[-1], reference[-1] = np.where(there, ours[-1], 0.0), np.where(there, reference[-1], 0.0)
            for name, a, b, c in zip(names, theirs, ours, reference):
                larger(onnx, name, a, c)
                larger(float32, name, b, c)
                larger(between, name, a, b)
            inner = slice(inner_begin - begin, inner_end - begin)
            top_differs["instrument"] += int((theirs[0][inner].argmax(1) != ours[0][inner].argmax(1)).sum())
            top = [np.where(there, logits, -np.inf)[inner].argmax(1) for logits in (theirs[-1], ours[-1])]
            top_differs["link"] += int((top[0] != top[1]).sum())
    return Check(onnx, float32, between, top_differs)


def tiny() -> net.Separator:
    """The program's test model: a tiny network, untrained, its weights drawn from a fixed seed."""
    net.seeded(TINY_SEED)
    return net.Separator(len(FEATURES), cell="lstm", **TINY).eval()


def made_up_pieces() -> list[np.ndarray]:
    rng = np.random.default_rng(TINY_SEED)
    return [rng.normal(size=(n, len(FEATURES))).astype(np.float32) for n in TINY_PIECES]


def checked_sketches(data_dir: Path, splits_file: Path, say: Callable[[str], None]) -> list[tuple[str, np.ndarray]]:
    """The input of the validation sketches the export is checked on: of the first CHECKED_WORKS validation works by
    id, each variant of `train.VARIANTS`, made as the score sheet makes the network's (`baselines.net_input`)."""
    splits = read_split(splits_file)
    works = sorted((work for work in read_index(data_dir / "parts") if splits.get(work.id) == "val"),
                   key=lambda work: work.id)[:CHECKED_WORKS]
    found = []
    for work in works:
        for variant in train.VARIANTS:
            doc, truth, tracks = sketch_of(data_dir, work, **SKETCHES[variant])
            formation = formation_of(instrument for played in truth.values() for instrument in played)
            found.append((f"{work.id}.{variant}", baselines.net_input(evaluate.only_the_sketch(doc, tracks),
                                                                      formation, 1)[2]))
        say(f"checking on {work.id}")
    return found


def corpora_of(work_ids: Sequence[str], data_dir: Path, manifests_dir: Path) -> list[dict]:
    """The corpora of these works (by the index of the parts files), in the order of `CORPORA` and then by name, each
    with its origin, commit and licence as its manifest pins them."""
    of = {work.id: work.corpus for work in read_index(data_dir / "parts")}
    names = {of[id] for id in work_ids}
    found = []
    for corpus in [*(name for name in CORPORA if name in names), *sorted(names - set(CORPORA))]:
        manifest = json.loads((manifests_dir / f"{corpus}.json").read_text(encoding="utf-8"))
        found.append({"corpus": corpus, "origin": manifest["origin"], "commit": manifest["commit"],
                      "licence": manifest["licence"]})
    return found


def described(model: net.Separator, checked: dict, *, trained: dict | None = None, calibration: dict | None = None,
              scores: dict | None = None) -> dict:
    return {"features_version": FEATURES_VERSION, "candidates": CANDIDATES, "window": WINDOW, "context": CONTEXT,
            "opset": OPSET, "exporter": EXPORTER, "shape": dict(model.settings), "trained": trained,
            "calibration": calibration, "scores": scores, "checked": checked, "weights": None, "centres": None}


def _write(path: Path, data: bytes) -> None:
    passing = path.with_name(path.name + ".partial")
    passing.write_bytes(data)
    passing.replace(path)


def _json(data) -> bytes:
    return (json.dumps(data, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


def _say(line: str) -> None:
    print(line, file=sys.stderr, flush=True)


class Refused(Exception):
    """The export cannot be used. The message is the sentence the command ends with."""


def _largest(largest: dict[str, float]) -> str:
    return ", ".join(f"{name} {value:.2e}" for name, value in largest.items())


def _checked(model: net.Separator, instrument: float, link: float, path: Path, pieces: Sequence[np.ndarray],
             what: dict, say: Callable[[str], None]) -> dict:
    """The check of the exported file (see the head of the module): what the description says of it."""
    check = compare(model, instrument, link, program.session_of(path.read_bytes()), pieces)
    said = (f"largest difference from the network in float64: of the exported file {_largest(check.onnx)}; of "
            f"PyTorch's float32 {_largest(check.float32)}")
    if not check.passed:
        raise Refused(f"The exported {path.name} does not compute the network as exactly as PyTorch's float32 does "
                      f"({said}; at least {BOUND:g} is allowed): nothing is written beside it, nor into models/.")
    say(f"{said}; between the two {_largest(check.between)}; notes whose top instrument or link option differs "
        f"{check.top_differs['instrument']}, {check.top_differs['link']}; on {len(pieces)} pieces, "
        f"{sum(len(x) for x in pieces):,} notes")
    return {**what, "against": "the network in float64 on the CPU, window by window",
            "largest_difference": {"onnx_runtime": check.onnx, "pytorch_float32": check.float32,
                                   "onnx_runtime_and_pytorch_float32": check.between},
            "top_differs": check.top_differs}


def export_run(name: str, *, runs_dir: Path, data_dir: Path, splits_file: Path, manifests_dir: Path,
               say: Callable[[str], None]) -> Path:
    """`--name`: the run exported and checked into its folder, with its description; returns the file."""
    folder = runs_dir / name
    config = json.loads((folder / "config.json").read_text(encoding="utf-8"))
    for key, value in {"features_version": FEATURES_VERSION, "features": list(FEATURES), "candidates": CANDIDATES,
                       "window": WINDOW, "context": CONTEXT, "dropped": []}.items():
        if config.get(key, [] if key == "dropped" else None) != value:
            raise Refused(f"The run {name} was trained with {key} {config.get(key)!r}; the program's model needs "
                          f"{value!r}.")
    curve = json.loads((folder / "curve.json").read_text(encoding="utf-8"))
    calibration = json.loads((folder / "calibration.json").read_text(encoding="utf-8"))
    model = net.load(folder / "best.pt", "cpu").model
    path = folder / f"{NAME}.onnx"
    (folder / f"{NAME}.json").unlink(missing_ok=True)  # a description is written only beside a checked file
    export(model, path, instrument=calibration["instrument"], link=calibration["link"])
    say(f"exported runs/train/{name}/{path.name} ({path.stat().st_size:,} bytes, opset {OPSET})")
    sketches = checked_sketches(data_dir, splits_file, say)
    checked = _checked(model, calibration["instrument"], calibration["link"], path, [x for _, x in sketches],
                       {"set": "val", "pieces": len(sketches), "notes": sum(len(x) for _, x in sketches)}, say)
    best = curve["epochs"][curve["best"] - 1]["val"]
    trained = {"run": name, "command": config["command"], "seed": config["settings"]["seed"],
               "epochs": len(curve["epochs"]), "best_epoch": curve["best"],
               "data": corpora_of(config["train"], data_dir, manifests_dir), "works": config["train_works"],
               "files": len(config["train"])}
    description = described(model, checked, trained=trained,
                            calibration={key: calibration[key] for key in ("instrument", "link", "fitted_on")},
                            scores={"val": {variant: {"accuracy": best[variant]["accuracy"],
                                                      "link_f1": best[variant]["f1"]} for variant in train.VARIANTS}})
    _write(folder / f"{NAME}.json", _json(description))
    program.forget()
    if not isinstance(program.load(path), program.Model):
        raise Refused(f"The program cannot read runs/train/{name}/{path.name}: {program.load(path).name}.")
    return path


def export_tiny(fixtures_dir: Path, say: Callable[[str], None]) -> Path:
    """`--tiny`: the program's test model, checked on made-up pieces."""
    model = tiny()
    path = fixtures_dir / f"{TINY_NAME}.onnx"
    export(model, path)
    pieces = made_up_pieces()
    checked = _checked(model, 1.0, 1.0, path, pieces, {"set": "made up", "pieces": len(pieces),
                                                        "notes": sum(len(x) for x in pieces)}, say)
    _write(fixtures_dir / f"{TINY_NAME}.json", _json(described(model, checked)))
    say(f"wrote {path.name} ({path.stat().st_size:,} bytes) and {TINY_NAME}.json")
    return path


def main(argv: Sequence[str] | None = None, *, runs_dir: Path = train.RUNS, data_dir: Path = train.DATA,
         splits_file: Path = train.SPLITS, models_dir: Path = MODELS, fixtures_dir: Path = FIXTURES,
         manifests_dir: Path = MANIFESTS, say: Callable[[str], None] = _say) -> int:
    parser = argparse.ArgumentParser(description="Export a trained network to the ONNX file the program reads, its "
                                                 "calibration inside, and check it against the network on the CPU.")
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("--name", type=train._name, help="the run: runs/train/<name>/")
    which.add_argument("--tiny", action="store_true", help="the program's test model, into tests/fixtures/")
    parser.add_argument("--models", action="store_true",
                        help="copy the exported file and its description into the program's models/ folder")
    args = parser.parse_args(argv)
    if args.tiny and args.models:
        parser.error("--models: the tiny model is the tests' only, never the program's")
    if args.name is not None:
        folder = runs_dir / args.name
        if not (folder / "best.pt").exists():
            parser.error(f"--name: {folder / 'best.pt'} does not exist")
        if not (folder / "calibration.json").exists():
            parser.error(f"--name: the run has no calibration.json; run `uv run --group train python calibrate.py "
                         f"--name {args.name}` first")
    try:
        if args.tiny:
            export_tiny(fixtures_dir, say)
            return 0
        path = export_run(args.name, runs_dir=runs_dir, data_dir=data_dir, splits_file=splits_file,
                          manifests_dir=manifests_dir, say=say)
    except Refused as refused:
        print(refused)
        return 1
    if args.models:
        models_dir.mkdir(parents=True, exist_ok=True)
        for suffix in (".onnx", ".json"):
            _write(models_dir / f"{NAME}{suffix}", path.with_suffix(suffix).read_bytes())
        say(f"copied into {models_dir.name}/: {NAME}.onnx and {NAME}.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
