"""Trains the network on the training works and keeps the epoch that scores best on the validation set.

    uv run --group train python train.py --name N [--epochs E] [--hidden H] [--layers L] [--cell lstm|gru]
                                         [--share P] [--seed S] [--batch B] [--lr R] [--schedule constant|cosine]
                                         [--link-weight W] [--patience K] [--no-tempo] [--no-shaking]
                                         [--no-dropping] [--known P] [--leave-out GROUP,...] [--candidates K]
                                         [--workers W] [--device auto|cpu|cuda]

The works come from `corpus.train_works` only (the split's train, and the works of a corpus added later that the
guard lets through), called once; `--share P` takes P% of them, whole works (all the files of each), chosen in an
order fixed once for all, so that a smaller share is part of a larger one and every seed trains on the same works.

An epoch is one augmented sketch of every training file (`examples.example`), each drawn from a random source seeded
by the run's seed, the epoch and the file (`example_seed`), so that a run is the same whoever makes its examples:
they are made in worker processes (`--workers`, by default two fewer than the computer's processors; 0 makes them in
this process), the next epoch's while this one trains and is scored. The examples are cut into windows
(`net.windows`), put into batches by the seed and the epoch (`net.batches`: full windows together, the short ones
together), and given to the network a batch at a time (Adam, gradients clipped at 1.0). Python's, numpy's and
torch's random sources are seeded by `--seed` before the network is made. On the graphics card a run is not promised to
be the same to the bit twice (its sums are not done in a fixed order); on the CPU it is.

After each epoch the network alone (each note on its most probable instrument, no search: the engine `net` of the
score sheet, computed as it computes it) is scored on the validation sketches the sheet keeps, of every variant
(`VARIANTS`): the accuracy and the sheet's link F1 (links of the tracks the notes were put on), and the link F1 of the
network's link head (`metrics.predecessors`: each note taken to continue its most probable candidate on its own
instrument, or none; against the true predecessor in its part). The epoch whose accuracy over all four variants
together is highest is kept; training stops when it has not risen for `--patience` epochs, or after `--epochs`.
The network is neither trained on nor chosen by anything of the test set, MusicNet, the held works or the test
pieces (the guard of `train_works` reads them only to keep their works out). The losses of the validation sketches in the curve are the
training's own (`net.judged`).

It writes into runs/train/<name>/ (a name already used is refused): config.json (every setting, the command, the
input, the works), curve.json (rewritten after each epoch: its losses, its learning rate, the validation scores by
variant, the seconds it took, and the best epoch so far) and best.pt (the best epoch's weights with their
configuration, `net.load` reads it).

The options of the experiments, each changing one thing of the run above:
- `--schedule cosine`: the learning rate falls from `--lr` in the first epoch to a tenth of it in the last one that
  `--epochs` allows, along half a cosine (`rate`), set at the start of each epoch; `constant` (the default) keeps it.
- `--no-tempo`, `--no-shaking`, `--no-dropping`: an augmentation left out (every sketch at its written tempo, every one
  unshaken, every part kept); `--known P`: the share of the notes fixed by hand is drawn up to P% (default 10; 0: none)
  (`augment_of`).
- `--leave-out GROUP,...`: the input columns of these groups (`GROUPS`) are read as 0 by the network, which keeps them
  with its settings (`net.Separator(dropped=)`); the input itself, and so its version, stays.
- `--candidates K`: K link candidates instead of the program's CANDIDATES, for the link answers, the softmax and the
  link head's score (`metrics.place_among`); the windows' context grows to K when K is larger (`context_of`), so that
  every counted note has all its candidates in its window. The program's number is part of its model's contract:
  another one is for an experiment only.
"""

import argparse
import dataclasses
import hashlib
import json
import math
import multiprocessing
import os
import random
import sys
import time
from collections import defaultdict
from concurrent.futures import Future, ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

import numpy as np

import evaluate
from lab import baselines, metrics
from lab.corpus import VARIANTS as SKETCHES, Work, formation_of, read_index, sketch_of, train_works
from lab.examples import AUGMENT, Augment, Example, example, link_answers
from lab.splits import read_split
from strings_separator.instruments import STRINGS
from strings_separator.separate.features import CANDIDATES, FEATURES, FEATURES_VERSION

# PyTorch (and lab.net, which needs it) is imported where training begins, not here: the worker processes that make
# the examples import this module too, and need none of it.

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
SPLITS = HERE / "splits.json"
RUNS = HERE / "runs" / "train"
VARIANTS = ("one", "two", "human", "played")  # the validation sketches scored after each epoch
SHARE_ORDER = 0  # the seed of the order the training works are taken in by --share: one order for every run
SCHEDULES = ("constant", "cosine")
FLOOR = 0.1  # the share of --lr the cosine schedule ends at
# The input columns, in groups that an experiment may leave out (each column in one group).
GROUPS: dict[str, tuple[str, ...]] = {
    "pitch": ("pitch",),
    "timing": ("gap", "held"),
    "chord": ("chord", "from_top", "from_bottom"),
    "neighbours": ("above", "none_above", "below", "none_below"),
    "sounding": ("sounding",),
    "formation": tuple(f"formation_{instrument}" for instrument in STRINGS),
    "known": (*(f"known_{instrument}" for instrument in STRINGS), "unknown"),
}


@dataclass(frozen=True)
class Settings:
    name: str
    epochs: int = 60  # the most epochs
    hidden: int = 128
    layers: int = 2
    cell: str = "lstm"
    link_dim: int = 32
    share: float = 100  # the percentage of the training works taken
    seed: int = 1
    batch: int = 8  # windows a step
    lr: float = 1e-3
    link_weight: float = 1.0
    clip: float = 1.0  # the most the gradients' norm may be
    patience: int = 5  # epochs without a better validation accuracy before training stops
    workers: int = max(1, (os.cpu_count() or 3) - 2)
    device: str = "auto"
    schedule: str = "constant"  # the learning rate's (`rate`)
    tempo: bool = True  # the augmentations (`augment_of`)
    shaking: bool = True
    dropping: bool = True
    known: float = 10  # the most of the notes fixed by hand, in percent
    leave_out: tuple[str, ...] = ()  # groups of input columns the network reads as 0 (`GROUPS`)
    candidates: int = CANDIDATES  # link candidates


def rate(settings: Settings, epoch: int) -> float:
    """The learning rate of an epoch (counted from 1): `lr`, or by the cosine schedule from `lr` in the first epoch
    to FLOOR times it in the last that `epochs` allows."""
    if settings.schedule == "constant" or settings.epochs == 1:
        return settings.lr
    floor = FLOOR * settings.lr
    return floor + (settings.lr - floor) * (1 + math.cos(math.pi * (epoch - 1) / (settings.epochs - 1))) / 2


def augment_of(settings: Settings) -> Augment:
    """The augmentation of a run: the training's (`AUGMENT`), without those left out, the notes known up to
    `known`%."""
    return dataclasses.replace(AUGMENT, **({} if settings.tempo else {"speed": (1.0, 1.0)}),
                               **({} if settings.shaking else {"unshaken": 1.0}),
                               **({} if settings.dropping else {"drop": 0.0}), known=settings.known / 100)


def columns_of(groups: Sequence[str]) -> tuple[str, ...]:
    """The input columns of these groups, in the order of FEATURES."""
    named = {column for group in groups for column in GROUPS[group]}
    return tuple(column for column in FEATURES if column in named)


def context_of(settings: Settings) -> int:
    """The notes on each side of a window's inner part: `net.CONTEXT`, or the candidates when they are more."""
    from lab import net

    return max(net.CONTEXT, settings.candidates)


# --- what is trained on, and when it stops ------------------------------------------------------------------------


def share_of(works: Sequence[Work], percent: float) -> tuple[Work, ...]:
    """`percent`% of the works (rounded up, at least one), each with all its files, in the order of `works`: the
    works, by their names sorted, are shuffled once by `SHARE_ORDER` and taken from the first, so that a smaller share
    is part of a larger one."""
    names = sorted({work.work for work in works})
    random.Random(SHARE_ORDER).shuffle(names)
    taken = set(names[:max(1, math.ceil(percent / 100 * len(names)))])
    return tuple(work for work in works if work.work in taken)


def _seed_of(*parts) -> int:
    """A seed made of these parts: their SHA-256 (never Python's `hash`, which changes from run to run)."""
    return int.from_bytes(hashlib.sha256("\0".join(map(str, parts)).encode("utf-8")).digest(), "big")


def example_seed(seed: int, epoch: int, work: Work) -> int:
    """The seed of the random source a training file's example of an epoch is drawn from: of the run's seed, the
    epoch, the file's corpus and id."""
    return _seed_of(seed, epoch, work.corpus, work.id)


def window_seed(seed: int, epoch: int) -> int:
    """The seed the windows of an epoch are put into batches by (`net.batches`)."""
    return _seed_of(seed, epoch, "windows")


def best_epoch(accuracies: Sequence[float]) -> int:
    """The epoch (counted from 1) of the highest accuracy, the first of them."""
    return accuracies.index(max(accuracies)) + 1


def stopping(accuracies: Sequence[float], patience: int) -> bool:
    """Whether the accuracy has not risen above the best for `patience` epochs."""
    return len(accuracies) - best_epoch(accuracies) >= patience


# --- the examples, made in worker processes -----------------------------------------------------------------------

_GIVEN: dict = {}  # what a worker was given once: the works let through, the parts folder, the split, the
# augmentation and the number of link candidates


def _given(let_through: tuple[Work, ...], parts_dir: Path, splits: Path, augment: Augment, candidates: int) -> None:
    _GIVEN.update(let_through=let_through, parts_dir=parts_dir, splits=splits, augment=augment, candidates=candidates)


def _example(work: Work, seed: int) -> Example:
    return example(work, rng=random.Random(seed), **_GIVEN)


class Examples:
    """The examples of each epoch, one of each work, in the order of the works, with this augmentation and link
    answers among this many candidates: made by a pool of `workers` processes (none: here), each epoch's asked for
    ahead (`ahead`) and taken when its training begins (`take`)."""

    def __init__(self, works: Sequence[Work], seed: int, workers: int, *, let_through: Sequence[Work],
                 parts_dir: Path, splits: Path, augment: Augment = AUGMENT, candidates: int = CANDIDATES):
        self.works, self.seed = tuple(works), seed
        given = (tuple(let_through), parts_dir, splits, augment, candidates)
        # The workers are given the works train_works gave in this process, as let_through: a work of a corpus added
        # later is admitted by `examples.example` only so. When a corpus is added nothing changes here; never give
        # them works found any other way.
        self.pool = ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("spawn"), initializer=_given,
                                        initargs=given) if workers else None
        if self.pool is None:
            _given(*given)
        self.asked: dict[int, list[Future]] = {}

    def ahead(self, epoch: int) -> None:
        if self.pool is not None and epoch not in self.asked:
            self.asked[epoch] = [self.pool.submit(_example, work, example_seed(self.seed, epoch, work))
                                 for work in self.works]

    def take(self, epoch: int) -> list[Example]:
        if self.pool is None:
            return [_example(work, example_seed(self.seed, epoch, work)) for work in self.works]
        self.ahead(epoch)
        return [future.result() for future in self.asked.pop(epoch)]

    def close(self) -> None:
        if self.pool is not None:
            self.pool.shutdown(cancel_futures=True)


# --- the validation sketches and their scores ---------------------------------------------------------------------


@dataclass(frozen=True)
class Scored:
    """A validation sketch as the network alone is scored on it: what the sheet counts it by (`evaluate.score`), what
    the engine `net` is given and answers with (`baselines.net_input`), and the answers of the network's heads."""

    id: str
    variant: str
    work: str
    formation: tuple[str, ...]
    truth: dict
    tracks: dict
    times: dict
    state: object
    prep: object
    x: np.ndarray  # [n, len(FEATURES)]
    instruments: np.ndarray  # [n, 5]: 1 for each true instrument
    links: np.ndarray  # [n]: the link answers (`examples.link_answers`)
    mask: np.ndarray  # [n]
    chords: np.ndarray  # [n]: each note's chord


def validation(data_dir: Path, splits_file: Path, say: Callable[[str], None], candidates: int = CANDIDATES
               ) -> list[Scored]:
    """The validation sketches of every variant, by id, as the sheet keeps them (`corpus.sketch_of`), each made ready
    once for scoring (the link answers among `candidates` candidates)."""
    splits = read_split(splits_file)
    works = sorted((work for work in read_index(data_dir / "parts") if splits.get(work.id) == "val"),
                   key=lambda work: work.id)
    found = []
    for work in works:
        for variant in VARIANTS:
            doc, truth, tracks = sketch_of(data_dir, work, **SKETCHES[variant])
            formation = formation_of(instrument for played in truth.values() for instrument in played)
            doc = evaluate.only_the_sketch(doc, tracks)
            state, prep, x = baselines.net_input(doc, formation, 1)
            instruments = np.array([[instrument in truth[note.id] for instrument in STRINGS] for note in prep.notes],
                                   dtype=np.float32).reshape(-1, len(STRINGS))
            links, mask = link_answers(prep, [tracks[note.id] for note in prep.notes], work.parts, candidates)
            chords = np.array([c for c, chord in enumerate(prep.chords) for _ in chord], dtype=np.int64)
            found.append(Scored(work.id, variant, work.work, formation, truth, tracks, evaluate.times_of(doc), state,
                                prep, x, instruments, links, mask, chords))
        say(f"validation: {work.id}")
    return found


def scores(sketches: Sequence[Scored], judge: Callable[[Example], tuple], candidates: int = CANDIDATES) -> dict:
    """The network alone on the validation sketches (`judge(example)` -> the instruments' probabilities, the link
    logits over `candidates` candidates and the start, and the losses: `net.judged`): for each variant and for all
    together, the sheet's row (`evaluate.row_of`: accuracy, link precision, recall and F1, in percent, from the counts
    added up) with the link head's counts and F1 (`metrics.head_links`); and the losses of the whole pieces, as
    training counts them, averaged over all the sketches' notes (the instruments') and over their notes whose link
    answer counts (the link's)."""
    counted: dict[str, list[dict]] = defaultdict(list)
    head: dict[str, np.ndarray] = defaultdict(lambda: np.zeros(3, dtype=np.int64))
    loss = np.zeros(4)  # instrument sum, notes, link sum, link notes
    for sketch in sketches:
        probabilities, link, lost = judge(Example(sketch.x, sketch.instruments, sketch.links, sketch.mask))
        guess, where = baselines.net_answers(sketch.state, sketch.prep, probabilities, sketch.formation)
        counts = evaluate.count(sketch.times, sketch.truth, sketch.tracks, guess, where)
        counted[sketch.variant].append({"work": sketch.work, **counts})
        picked = baselines.chosen(probabilities, sketch.formation)
        predicted = metrics.predecessors(link, [frozenset(instruments) for instruments in picked],
                                         [instruments[0] for instruments in picked], sketch.chords,
                                         candidates=candidates)
        head[sketch.variant] += metrics.head_links(predicted, sketch.links, sketch.mask)
        if lost is not None:
            linked = float(np.sum(sketch.mask == 1))
            loss += (lost.instrument * len(sketch.x), len(sketch.x), lost.link * linked, linked)
    found = {}
    for variant in (*VARIANTS, "all"):
        works = [work for name in VARIANTS for work in counted[name]] if variant == "all" else counted[variant]
        links = sum(head.values()) if variant == "all" else head[variant]
        row = evaluate.row_of("val", variant, "all", works)
        precision, recall, f1 = _f1(*map(int, links))
        found[variant] = {key: row[key] for key in ("files", "notes", "right", "accuracy", "true_links",
                                                    "guessed_links", "both_links", "precision", "recall", "f1")} | {
            "head_true": int(links[0]), "head_guessed": int(links[1]), "head_both": int(links[2]),
            "head_precision": precision, "head_recall": recall, "head_f1": f1}
    found["all"]["loss"] = {"instrument": float(loss[0] / max(loss[1], 1)), "link": float(loss[2] / max(loss[3], 1))}
    return found


def _f1(true: int, guessed: int, both: int) -> tuple[float, float, float]:
    precision, recall = (both / guessed if guessed else 0.0), (both / true if true else 0.0)
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return round(100 * precision, 1), round(100 * recall, 1), round(100 * f1, 1)


# --- training -----------------------------------------------------------------------------------------------------


def _write_json(path: Path, data) -> None:
    passing = path.with_name(path.name + ".partial")
    passing.write_bytes((json.dumps(data, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    passing.replace(path)


def _say(line: str) -> None:
    print(line, file=sys.stderr, flush=True)


def train(settings: Settings, command: str, *, data_dir: Path = DATA, splits_file: Path = SPLITS,
          runs_dir: Path = RUNS, works: Sequence[Work] | None = None, say: Callable[[str], None] = _say) -> dict:
    """Trains a network as the head of the module says, into `runs_dir/<name>/`, and returns its curve. `works` are
    the works train_works gives (asked of it when None)."""
    import torch

    from lab import net

    folder = runs_dir / settings.name
    started = time.perf_counter()
    device = net.device_of(settings.device)
    if works is None:
        say("the training works (train_works: about half a minute)")
        works = train_works(data_dir / "parts", splits_file, say=say)
    let_through = tuple(works)
    chosen = share_of(let_through, settings.share)
    augment, context, dropped = augment_of(settings), context_of(settings), columns_of(settings.leave_out)
    making = Examples(chosen, settings.seed, settings.workers, let_through=let_through, parts_dir=data_dir / "parts",
                      splits=splits_file, augment=augment, candidates=settings.candidates)
    try:
        making.ahead(1)
        sketches = validation(data_dir, splits_file, say, settings.candidates)
        net.seeded(settings.seed)
        model = net.Separator(len(FEATURES), settings.hidden, settings.layers, settings.cell, settings.link_dim,
                              candidates=settings.candidates, dropped=dropped)
        model.to(device)
        optimiser = torch.optim.Adam(model.parameters(), lr=settings.lr)
        config = {"name": settings.name, "command": command, "settings": dataclasses.asdict(settings),
                  "window": net.WINDOW, "context": context, "candidates": settings.candidates,
                  "dropped": list(dropped), "features_version": FEATURES_VERSION, "features": list(FEATURES),
                  "parameters": sum(parameter.numel() for parameter in model.parameters()),
                  "device": torch.cuda.get_device_name(device) if device.type == "cuda" else device.type,
                  "torch": torch.__version__, "augment": dataclasses.asdict(augment),
                  "train": [work.id for work in chosen], "train_works": len({work.work for work in chosen}),
                  "val": sorted({sketch.id for sketch in sketches}), "variants": list(VARIANTS)}
        folder.mkdir(parents=True, exist_ok=True)
        _write_json(folder / "config.json", config)
        curve = {"name": settings.name, "best": None, "stopped": None, "epochs": []}
        accuracies = []
        for epoch in range(1, settings.epochs + 1):
            began = time.perf_counter()
            examples = making.take(epoch)
            if epoch < settings.epochs:
                making.ahead(epoch + 1)
            waited = time.perf_counter() - began
            cut = [window for made in examples for window in net.windows(made, context=context)]
            lr = rate(settings, epoch)
            for group in optimiser.param_groups:
                group["lr"] = lr
            if device.type == "cuda":
                torch.cuda.reset_peak_memory_stats(device)
            sums = np.zeros(4)  # instrument loss x notes, notes, link loss x link notes, link notes
            for windows in net.batches(cut, settings.batch, random.Random(window_seed(settings.seed, epoch))):
                batch = net.batch_of(windows, device)
                lost = net.step(model, optimiser, batch, link_weight=settings.link_weight, clip=settings.clip)
                notes, linked = int(batch.counted.sum()), int(batch.link_counted.sum())
                sums += (lost.instrument * notes, notes, lost.link * linked, linked)
            trained = time.perf_counter()
            val = scores(sketches, lambda example: net.judged(model, example, device), settings.candidates)
            accuracies.append(val["all"]["right"] / max(val["all"]["notes"], 1))
            instrument, link = float(sums[0] / max(sums[1], 1)), float(sums[2] / max(sums[3], 1))
            record = {"epoch": epoch, "lr": lr,
                      "train": {"loss": instrument + settings.link_weight * link, "instrument": instrument,
                                "link": link, "windows": len(cut), "notes": int(sums[1])},
                      "val": val,
                      "seconds": {"examples": round(waited, 1), "train": round(trained - began - waited, 1),
                                  "val": round(time.perf_counter() - trained, 1),
                                  "epoch": round(time.perf_counter() - began, 1)}}
            if device.type == "cuda":
                record["gpu_mb"] = round(torch.cuda.max_memory_allocated(device) / 2 ** 20)
            curve["epochs"].append(record)
            curve["best"] = best_epoch(accuracies)
            if curve["best"] == epoch:
                net.save(folder / "best.pt", model, {"name": settings.name, "epoch": epoch, "val": val,
                                                     "settings": dataclasses.asdict(settings)})
            say(f"epoch {epoch}: loss {record['train']['loss']:.4f} (instruments {instrument:.4f}, link {link:.4f}); "
                f"val accuracy {val['all']['accuracy']:.1f} ("
                + ", ".join(f"{variant} {val[variant]['accuracy']:.1f}" for variant in VARIANTS)
                + f"), link F1 {val['all']['f1']:.1f}, head F1 {val['all']['head_f1']:.1f}; "
                f"{record['seconds']['epoch']:.0f} s" + (" (best)" if curve["best"] == epoch else ""))
            stop = stopping(accuracies, settings.patience)
            if stop or epoch == settings.epochs:
                curve["stopped"] = "patience" if stop else "epochs"
            curve["seconds"] = round(time.perf_counter() - started, 1)
            _write_json(folder / "curve.json", curve)
            if stop:
                break
    finally:
        making.close()
    say(f"best epoch {curve['best']} of {len(curve['epochs'])}: runs/train/{settings.name}/best.pt")
    return curve


def _positive(kind: type) -> Callable[[str], int | float]:
    def read(text: str):
        try:
            number = kind(text)
        except ValueError:
            number = 0
        if not number > 0:  # NaN is refused here too
            raise argparse.ArgumentTypeError(f"a number above 0, not {text!r}")
        return number
    return read


def _percent(text: str) -> float:
    number = _positive(float)(text)
    if number > 100:
        raise argparse.ArgumentTypeError(f"a percentage up to 100, not {text!r}")
    return number


def _known(text: str) -> float:
    try:
        number = float(text)
    except ValueError:
        number = -1.0
    if not 0 <= number <= 100:  # NaN is refused here too
        raise argparse.ArgumentTypeError(f"a percentage from 0 to 100, not {text!r}")
    return number


def _groups(text: str) -> tuple[str, ...]:
    named = [name.strip() for name in text.split(",") if name.strip()]
    unknown = [name for name in named if name not in GROUPS]
    if not named or unknown:
        raise argparse.ArgumentTypeError(f"groups of input columns among {', '.join(GROUPS)}, not {text!r}")
    return tuple(group for group in GROUPS if group in named)


def _name(text: str) -> str:
    if not text or not all(character.isalnum() or character in "-_" for character in text):
        raise argparse.ArgumentTypeError(f"a name of letters, digits, - and _, not {text!r}")
    return text


def main(argv: Sequence[str] | None = None, *, data_dir: Path = DATA, splits_file: Path = SPLITS,
         runs_dir: Path = RUNS, works: Sequence[Work] | None = None) -> int:
    default = Settings("")
    parser = argparse.ArgumentParser(description="Train the network on the training works and keep the epoch that "
                                                 "scores best on the validation set.")
    parser.add_argument("--name", required=True, type=_name, help="the run's folder: runs/train/<name>/")
    parser.add_argument("--epochs", type=_positive(int), default=default.epochs, help="the most epochs (default 60)")
    parser.add_argument("--hidden", type=_positive(int), default=default.hidden)
    parser.add_argument("--layers", type=_positive(int), default=default.layers)
    parser.add_argument("--cell", choices=("lstm", "gru"), default=default.cell)
    parser.add_argument("--share", type=_percent, default=default.share, metavar="P",
                        help="train on P%% of the training works (default 100)")
    parser.add_argument("--seed", type=int, default=default.seed)
    parser.add_argument("--batch", type=_positive(int), default=default.batch, help="windows a step (default 8)")
    parser.add_argument("--lr", type=_positive(float), default=default.lr)
    parser.add_argument("--schedule", choices=SCHEDULES, default=default.schedule,
                        help="the learning rate: constant, or cosine down to a tenth of --lr by the last epoch")
    parser.add_argument("--link-weight", type=_positive(float), default=default.link_weight)
    parser.add_argument("--patience", type=_positive(int), default=default.patience,
                        help="stop after this many epochs without a better validation accuracy (default 5)")
    parser.add_argument("--no-tempo", dest="tempo", action="store_false", help="every sketch at its written tempo")
    parser.add_argument("--no-shaking", dest="shaking", action="store_false", help="every sketch unshaken")
    parser.add_argument("--no-dropping", dest="dropping", action="store_false", help="every part kept")
    parser.add_argument("--known", type=_known, default=default.known, metavar="P",
                        help="fix up to P%% of each sketch's notes by hand (default 10; 0: none)")
    parser.add_argument("--leave-out", type=_groups, default=default.leave_out, metavar="GROUP,...",
                        help=f"the network reads these groups of input columns as 0: {', '.join(GROUPS)}")
    parser.add_argument("--candidates", type=_positive(int), default=default.candidates,
                        help=f"link candidates (default the program's {CANDIDATES}; another number is an experiment)")
    parser.add_argument("--workers", type=int, default=default.workers,
                        help=f"processes that make the examples (default {default.workers}; 0: this one)")
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default=default.device)
    args = parser.parse_args(argv)
    if args.workers < 0:
        parser.error("--workers: 0 or more")
    if (runs_dir / args.name / "config.json").exists():
        parser.error(f"--name: runs/train/{args.name} holds a run already; choose another name or remove it")
    settings = Settings(args.name, epochs=args.epochs, hidden=args.hidden, layers=args.layers, cell=args.cell,
                        share=args.share, seed=args.seed, batch=args.batch, lr=args.lr, link_weight=args.link_weight,
                        patience=args.patience, workers=args.workers, device=args.device, schedule=args.schedule,
                        tempo=args.tempo, shaking=args.shaking, dropping=args.dropping, known=args.known,
                        leave_out=args.leave_out, candidates=args.candidates)
    command = "uv run --group train python train.py " + " ".join(sys.argv[1:] if argv is None else argv)
    train(settings, command, data_dir=data_dir, splits_file=splits_file, runs_dir=runs_dir, works=works)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
