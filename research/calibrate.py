"""Calibrates a trained network's probabilities on the validation set, and measures how well it sees doubling and links.

    uv run --group train python calibrate.py --name N [--device auto|cpu|cuda]

The network's instrument outputs are logits z (probability sigmoid(z)) and its link outputs are logits over the
candidates and the start (probability softmax). It is sure of itself more often than it is right, so each family of
logits is divided by one temperature: `instrument` for the five instruments, `link` for the 48 candidates and the start
together. Each is fitted on the validation sketches (every variant of `train.VARIANTS`, pooled) by minimising the
negative log-likelihood of the answers: the instruments' binary likelihood over each note's formation instruments, the
link softmax's over the notes whose link answer counts (as the training's losses count them; a note that starts its
part has the start for its answer). The search is one-dimensional, a golden section over the logarithm of the
temperature between 0.25 and 4, so it is deterministic. The negative log-likelihood is convex in 1/temperature, so the
search has one minimum.

It writes runs/train/<name>/calibration.json: {"instrument": T1, "link": T2, "fitted_on": "val", "variants": [...]}
and, under "measured", what was measured on the same sketches:
- the negative log-likelihood and the expected calibration error (ECE: 15 equal-width bins of the predicted
  probability, the bins' gaps between mean prediction and mean outcome weighted by their size) before and after, by
  variant and pooled: for the instruments over every (note, instrument of the formation) pair; for the links over each
  counted note's top option (its confidence is the option's probability, its outcome whether it is the answer);
- doubling: a note is doubled in the answers when two or more of its formation's instruments are true, and predicted
  doubled when two or more of them have a probability of 0.5 or more; precision, recall and F1 of that, and the share
  of the notes that are doubled in the answers;
- the links: the share of counted notes whose top option is the answer, and, of those whose answer is the start, the
  share whose top option is the start;
- how many notes' chosen instruments (`baselines.chosen`) the temperatures change. None: sigmoid(z / T) >= 0.5 is
  z >= 0, and dividing by a positive number keeps the order of the logits, so the most probable instrument, the others
  at 0.5 and the link head's top option stay the same. (Doubling and the link shares are therefore the same before
  and after; they are written once, after.)

This file is where the temperatures are made. The program's probabilities are the calibrated ones: the export of the
network divides its instrument logits by "instrument" and its link logits by "link" inside the exported graph.
Everything here is fitted and measured on the validation sketches only.
"""

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Callable, Sequence

import numpy as np

import train
from lab import baselines
from strings_separator.instruments import STRINGS
from strings_separator.separate.features import CANDIDATES

LOW, HIGH = 0.25, 4.0  # the temperatures the search may find
BINS = 15
FITTED_ON = "val"
_GOLDEN = (math.sqrt(5) - 1) / 2


# --- the numbers --------------------------------------------------------------------------------------------------


def fit(loss: Callable[[float], float], low: float = LOW, high: float = HIGH, tolerance: float = 1e-9) -> float:
    """The temperature in [low, high] at which `loss(T)` is least, by a golden-section search over log T (one minimum
    is assumed). Always the same temperature for the same loss."""
    a, b = math.log(low), math.log(high)
    c, d = b - _GOLDEN * (b - a), a + _GOLDEN * (b - a)
    fc, fd = loss(math.exp(c)), loss(math.exp(d))
    while b - a > tolerance:
        if fc < fd:
            b, d, fd = d, c, fc
            c = b - _GOLDEN * (b - a)
            fc = loss(math.exp(c))
        else:
            a, c, fc = c, d, fd
            d = a + _GOLDEN * (b - a)
            fd = loss(math.exp(d))
    return math.exp((a + b) / 2)


def instrument_nll(z: np.ndarray, y: np.ndarray, t: float) -> float:
    """The mean negative log-likelihood of the answers y (0 or 1) given logits z divided by t."""
    u = np.asarray(z, dtype=np.float64) / t
    return float(np.mean(np.logaddexp(0.0, u) - np.asarray(y) * u)) if len(u) else 0.0


def link_nll(z: np.ndarray, target: np.ndarray, t: float) -> float:
    """The mean negative log-likelihood of the answers (an option each) given the rows of logits z divided by t."""
    u = np.asarray(z, dtype=np.float64) / t
    if not len(u):
        return 0.0
    top = u.max(axis=1)
    log_sum = top + np.log(np.exp(u - top[:, None]).sum(axis=1))
    return float(np.mean(log_sum - u[np.arange(len(u)), target]))


def ece(predicted: np.ndarray, outcome: np.ndarray, bins: int = BINS) -> float:
    """The expected calibration error: the predictions (0 to 1) in `bins` equal-width bins, the sum over the bins of
    their share of the predictions times |mean prediction - mean outcome|."""
    predicted, outcome = np.asarray(predicted, dtype=np.float64), np.asarray(outcome, dtype=np.float64)
    if not len(predicted):
        return 0.0
    which = np.minimum((predicted * bins).astype(np.int64), bins - 1)
    off = np.abs(np.bincount(which, weights=predicted, minlength=bins) - np.bincount(which, weights=outcome,
                                                                                    minlength=bins))
    return float(off.sum() / len(predicted))


def _softmax_top(z: np.ndarray, t: float) -> tuple[np.ndarray, np.ndarray]:
    u = np.asarray(z, dtype=np.float64) / t
    e = np.exp(u - u.max(axis=1, keepdims=True))
    return (e.max(axis=1) / e.sum(axis=1)), u.argmax(axis=1)


def link_ece(z: np.ndarray, target: np.ndarray, t: float) -> float:
    """The ECE of the link head's top option: its probability against whether it is the answer."""
    if not len(z):
        return 0.0
    confidence, top = _softmax_top(z, t)
    return ece(confidence, top == target)


def changed(before: np.ndarray, after: np.ndarray, formation: Sequence[str]) -> int:
    """How many notes are put on other instruments (`baselines.chosen`) by these probabilities than by those."""
    return sum(a != b for a, b in zip(baselines.chosen(before, formation), baselines.chosen(after, formation)))


def doubling(probabilities: np.ndarray, instruments: np.ndarray, formation: Sequence[str]) -> tuple[int, int, int, int]:
    """(notes doubled in the answers, notes predicted doubled, both, notes): doubled is two or more of the formation's
    instruments true, predicted doubled two or more with a probability of 0.5 or more."""
    columns = [STRINGS.index(instrument) for instrument in formation]
    truth = np.asarray(instruments)[:, columns].sum(axis=1) >= 2
    guess = (np.asarray(probabilities)[:, columns] >= baselines.SURE).sum(axis=1) >= 2
    return int(truth.sum()), int(guess.sum()), int((truth & guess).sum()), len(truth)


def link_shares(link: np.ndarray, answers: np.ndarray, mask: np.ndarray) -> tuple[tuple[int, int], tuple[int, int]]:
    """((counted notes whose top option is the answer, counted notes), (of those whose answer is the start, the ones
    whose top option is the start, those that start)). The answer -1 is the start (the last option)."""
    counted = np.asarray(mask) == 1
    start = link.shape[1] - 1
    target = np.where(np.asarray(answers) >= 0, answers, start)[counted]
    top = np.asarray(link)[counted].argmax(axis=1)
    starting = target == start
    return (int((top == target).sum()), int(counted.sum())), (int((top[starting] == start).sum()), int(starting.sum()))


# --- the validation sketches --------------------------------------------------------------------------------------


def _f1(true: int, guessed: int, both: int) -> dict:
    precision, recall = (both / guessed if guessed else 0.0), (both / true if true else 0.0)
    return {"precision": precision, "recall": recall,
            "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.0}


def _sigmoid(z: np.ndarray) -> np.ndarray:
    return 0.5 * (1.0 + np.tanh(0.5 * np.asarray(z, dtype=np.float64)))


class Piece:
    """A validation sketch with the network's logits on it: the pairs (logit, answer) of its formation's instruments,
    the link rows that count with their answers (the start is the last option), and what doubling needs."""

    def __init__(self, sketch: train.Scored, instrument: np.ndarray, link: np.ndarray):
        columns = [STRINGS.index(name) for name in sketch.formation]
        self.variant, self.formation = sketch.variant, sketch.formation
        self.logits = instrument
        self.instruments = sketch.instruments
        self.z = instrument[:, columns].reshape(-1)
        self.y = sketch.instruments[:, columns].reshape(-1)
        counted = sketch.mask == 1
        self.link_z = link[counted]
        self.link_target = np.where(sketch.links >= 0, sketch.links, link.shape[1] - 1)[counted]
        self.link = link
        self.answers, self.mask = sketch.links, sketch.mask


def _stack(pieces: Sequence[Piece]):
    z = np.concatenate([piece.z for piece in pieces]) if pieces else np.zeros(0)
    y = np.concatenate([piece.y for piece in pieces]) if pieces else np.zeros(0)
    link_z = np.concatenate([piece.link_z for piece in pieces]) if pieces else np.zeros((0, CANDIDATES + 1))
    target = np.concatenate([piece.link_target for piece in pieces]) if pieces else np.zeros(0, dtype=np.int64)
    return z, y, link_z, target


def measure(pieces: Sequence[Piece], t_instrument: float, t_link: float) -> dict:
    """What `train.VARIANTS` and all of them together say, with these temperatures, as the head of the module lists."""
    kinds = {variant: [piece for piece in pieces if piece.variant == variant] for variant in train.VARIANTS}
    kinds["all"] = list(pieces)
    found: dict = {"nll": {"instrument": {}, "link": {}}, "ece": {"instrument": {}, "link": {}}, "doubling": {},
                   "link": {}, "changed": {}}
    for variant, group in kinds.items():
        z, y, link_z, target = _stack(group)
        if variant == "all":
            found["nll"]["instrument"] = {"before": instrument_nll(z, y, 1.0), "after": instrument_nll(z, y, t_instrument)}
            found["nll"]["link"] = {"before": link_nll(link_z, target, 1.0), "after": link_nll(link_z, target, t_link)}
        found["ece"]["instrument"][variant] = {"before": ece(_sigmoid(z), y),
                                               "after": ece(_sigmoid(z / t_instrument), y)}
        found["ece"]["link"][variant] = {"before": link_ece(link_z, target, 1.0),
                                         "after": link_ece(link_z, target, t_link)}
        counts = np.zeros(4, dtype=np.int64)
        right = np.zeros(4, dtype=np.int64)
        moved = 0
        for piece in group:
            counts += doubling(_sigmoid(piece.logits / t_instrument), piece.instruments, piece.formation)
            (a, b), (c, d) = link_shares(piece.link / t_link, piece.answers, piece.mask)
            right += (a, b, c, d)
            moved += changed(_sigmoid(piece.logits), _sigmoid(piece.logits / t_instrument), piece.formation)
        true, guessed, both, notes = map(int, counts)
        found["doubling"][variant] = {"notes": notes, "true": true, "guessed": guessed, "both": both,
                                      "doubled_share": true / notes if notes else 0.0, **_f1(true, guessed, both)}
        found["link"][variant] = {"counted": int(right[1]), "top_right": int(right[0]),
                                  "top": right[0] / right[1] if right[1] else 0.0,
                                  "starts": int(right[3]), "start_right": int(right[2]),
                                  "start": right[2] / right[3] if right[3] else 0.0}
        found["changed"][variant] = moved
    return found


def calibrate(pieces: Sequence[Piece], name: str) -> dict:
    """The temperatures fitted on all of these pieces, with what `measure` says of them."""
    z, y, link_z, target = _stack(pieces)
    t_instrument = fit(lambda t: instrument_nll(z, y, t))
    t_link = fit(lambda t: link_nll(link_z, target, t))
    return {"model": name, "instrument": t_instrument, "link": t_link, "fitted_on": FITTED_ON,
            "variants": list(train.VARIANTS), "bounds": [LOW, HIGH], "bins": BINS, "candidates": CANDIDATES,
            "measured": measure(pieces, t_instrument, t_link)}


# --- the command --------------------------------------------------------------------------------------------------


def _say(line: str) -> None:
    print(line, file=sys.stderr, flush=True)


def main(argv: Sequence[str] | None = None, *, data_dir: Path = train.DATA, splits_file: Path = train.SPLITS,
         runs_dir: Path = train.RUNS) -> int:
    parser = argparse.ArgumentParser(description="Fit the temperatures of a trained network's probabilities on the "
                                                 "validation sketches and measure doubling and links.")
    parser.add_argument("--name", required=True, type=train._name, help="the run: runs/train/<name>/")
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="cpu",
                        help="where the network runs (default cpu, where the program runs it)")
    args = parser.parse_args(argv)
    best = runs_dir / args.name / "best.pt"
    if not best.exists():
        parser.error(f"--name: {best} does not exist")
    from lab import net

    trained = net.load(best, args.device)
    sketches = train.validation(data_dir, splits_file, _say, trained.model.candidates)
    pieces = [Piece(sketch, *net.logits(trained.model, sketch.x, trained.device)) for sketch in sketches]
    kept = calibrate(pieces, args.name)
    train._write_json(runs_dir / args.name / "calibration.json", kept)
    _say(f"instrument temperature {kept['instrument']:.4f}, link temperature {kept['link']:.4f}: "
         f"runs/train/{args.name}/calibration.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
