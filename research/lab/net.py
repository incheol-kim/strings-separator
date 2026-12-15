"""The network: for every note of a piece, how likely each string instrument is to play it, and which of the notes
before it the note continues in its part. Research only (PyTorch); the program reads the same network exported to a
file of its own.

The shape (`Separator`): each note's input (`features.FEATURES`) through a linear layer to `hidden` numbers, a
bidirectional LSTM (or GRU) of `layers` layers with `hidden` numbers a direction over the notes in the order of
`Prepared.notes`, and three heads on its output: a logit for each instrument (in the order of STRINGS; independent,
so that a doubled note can have two), a query and a key of `link_dim` numbers, and the logit of the start ("this
note continues none of its candidates"). The link logit of a candidate a of note x is query[x] . key[a] / sqrt(
link_dim); with the start's logit they make one softmax over CANDIDATES + 1 options (`link_logits`: the places of
`features.candidate_place`, 0 the note just before, then the start), a candidate before the piece getting none.

Two settings are there for the experiments of training only, and the program's network has neither: `candidates`,
another number of link candidates than the program's CANDIDATES (the softmax is then over that many and the start,
numbered as `metrics.place_among` numbers them), and `dropped`, input columns the network zeroes as it reads them (the
input keeps every column of FEATURES, so that its version stays; the columns are not part of the weights).

Training (`losses`): the instruments by binary cross-entropy with logits over the instruments of the formation (the
others are not counted), summed over them and averaged over the notes counted; the link by cross-entropy over the
options where the example's mask says its answer counts, averaged over those notes; the loss is their sum, the link
weighted (`link_weight`). A piece is cut into windows of `WINDOW` notes (`spans`, the program's rule: its model reads
a piece in the same windows): each counts the notes of its inner part, and the `CONTEXT` notes (or more) on each side
are there for what they tell the inner ones only, so that every counted note has all its candidates in its window.
Windows of one length need no padding in a batch; windows of different lengths (whole pieces shorter than a window)
go into one batch padded (`batch_of`); the recurrent layer is given their lengths, so that a window gives the same
outputs in a batch as alone.
"""

import functools
import json
import math
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import numpy as np
import torch
from torch import nn
from torch.nn import functional

from strings_separator.instruments import STRINGS
# The windows (`spans`, WINDOW notes with CONTEXT on each side) are the program's: its model reads a piece in the
# windows training cut it into.
from strings_separator.separate.features import CANDIDATES, CONTEXT, FEATURES, FEATURES_VERSION, WINDOW, spans

from .examples import Example
from .metrics import candidate_distances

START = CANDIDATES  # the place of the start among a note's link options, after the candidates
CELLS = ("lstm", "gru")
_FORMATION = [FEATURES.index(f"formation_{instrument}") for instrument in STRINGS]
_NOT_THERE = -1e9  # the link logit of a candidate before the piece: its probability is 0


@functools.cache
def _distance(candidates: int) -> torch.Tensor:
    """Place -> how many notes before a note its candidate is."""
    return torch.as_tensor(candidate_distances(candidates))


class Separator(nn.Module):
    """The network (see the head of the module); `settings` are the arguments it was made with (`candidates` and
    `dropped` only when an experiment gave them: other than CANDIDATES, and some columns)."""

    def __init__(self, features: int, hidden: int = 128, layers: int = 2, cell: str = "lstm", link_dim: int = 32, *,
                 candidates: int = CANDIDATES, dropped: Sequence[str] = ()):
        super().__init__()
        if cell not in CELLS:
            raise ValueError(f"no cell {cell!r}: they are {', '.join(CELLS)}")
        unknown = sorted(set(dropped) - set(FEATURES))
        if unknown or (dropped and features != len(FEATURES)):
            raise ValueError(f"no input column {', '.join(unknown or dropped)} to leave out: they are "
                             f"{', '.join(FEATURES)}")
        if candidates < 1:
            raise ValueError(f"{candidates} link candidates: one or more")
        self.candidates = candidates
        self.dropped = tuple(name for name in FEATURES if name in dropped)
        self.settings = {"features": features, "hidden": hidden, "layers": layers, "cell": cell,
                         "link_dim": link_dim, **({"candidates": candidates} if candidates != CANDIDATES else {}),
                         **({"dropped": list(self.dropped)} if self.dropped else {})}
        # Not kept with the weights (`settings` say it): True for each column the network reads.
        self.register_buffer("read", torch.tensor([name not in self.dropped for name in FEATURES]
                                                  if self.dropped else [True] * features), persistent=False)
        self.inp = nn.Linear(features, hidden)
        recurrent = nn.LSTM if cell == "lstm" else nn.GRU
        self.rnn = recurrent(hidden, hidden, num_layers=layers, batch_first=True, bidirectional=True)
        self.instrument = nn.Linear(2 * hidden, len(STRINGS))
        self.query = nn.Linear(2 * hidden, link_dim)
        self.key = nn.Linear(2 * hidden, link_dim)
        self.start = nn.Linear(2 * hidden, 1)

    def forward(self, x: torch.Tensor, lengths: torch.Tensor | None = None
                ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
        """For x [b, n, features]: the instruments' logits [b, n, 5], the query and the key [b, n, link_dim] and the
        start's logit [b, n]. With `lengths` (on the CPU) the rows are pieces of those lengths padded to n: what is
        past a piece's end is not read, and its outputs there mean nothing. Rows that are all of length n are run as
        they are (packing them would give the same and is several times slower on the graphics card). The columns
        `dropped` are read as 0."""
        if self.dropped:
            x = x.masked_fill(~self.read, 0.0)
        h = self.inp(x)
        if lengths is None or bool((lengths == x.shape[1]).all()):
            h, _ = self.rnn(h)
        else:
            packed = nn.utils.rnn.pack_padded_sequence(h, lengths.cpu(), batch_first=True, enforce_sorted=False)
            h, _ = nn.utils.rnn.pad_packed_sequence(self.rnn(packed)[0], batch_first=True, total_length=x.shape[1])
        return self.instrument(h), self.query(h), self.key(h), self.start(h).squeeze(-1)


def link_logits(query: torch.Tensor, key: torch.Tensor, start: torch.Tensor, candidates: int = CANDIDATES
                ) -> torch.Tensor:
    """The link options of every note [b, n, candidates + 1]: at each place the logit of the note
    `features.candidate_place` puts there (`metrics.place_among`, for another number of candidates), a,
    query[x] . key[a] / sqrt(link_dim), or a logit no softmax gives anything to when that note is before the piece;
    then the start's logit."""
    n, dim = query.shape[1], query.shape[2]
    distance = _distance(candidates).to(query.device)
    padded = functional.pad(key, (0, 0, candidates, 0))  # padded[j] is key[j - candidates]
    before = padded.unfold(1, candidates, 1)[:, :n]  # [b, n, dim, candidates]: notes x - candidates ... x - 1
    scores = torch.einsum("bnd,bndc->bnc", query, before)[..., candidates - distance] / math.sqrt(dim)  # by place
    there = torch.arange(n, device=query.device)[:, None] - distance[None, :] >= 0
    return torch.cat([scores.masked_fill(~there, _NOT_THERE), start.unsqueeze(-1)], dim=-1)


# --- windows and batches ------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Window:
    """A window of an example: its notes' input and answers, and which of its notes the losses count."""

    features: np.ndarray  # [m, len(FEATURES)] float32
    instruments: np.ndarray  # [m, 5] float32
    links: np.ndarray  # [m] int64: a place among the candidates, or -1
    counted: np.ndarray  # [m] bool: the inner notes
    link_counted: np.ndarray  # [m] bool: the inner notes whose link answer counts (the example's mask)


def windows(example: Example, size: int = WINDOW, context: int = CONTEXT) -> list[Window]:
    """An example cut into its windows (`spans`). A link answer is a place counted back from its note, so it is the
    same in any window."""
    cut = []
    for begin, end, inner_begin, inner_end in spans(len(example.features), size, context):
        counted = np.zeros(end - begin, dtype=bool)
        counted[inner_begin - begin:inner_end - begin] = True
        cut.append(Window(example.features[begin:end], example.instruments[begin:end], example.links[begin:end],
                          counted, counted & (example.mask[begin:end] == 1)))
    return cut


@dataclass
class Batch:
    """Windows padded to the longest: their input, lengths (on the CPU), answers, the instruments of each note's
    formation (1 where an instrument counts), and which notes each loss counts (never a note of the padding)."""

    x: torch.Tensor  # [b, n, len(FEATURES)]
    lengths: torch.Tensor  # [b]
    instruments: torch.Tensor  # [b, n, 5]
    formation: torch.Tensor  # [b, n, 5]
    links: torch.Tensor  # [b, n]
    counted: torch.Tensor  # [b, n] bool
    link_counted: torch.Tensor  # [b, n] bool


def batches(cut: Sequence[Window], batch: int, rng: random.Random, size: int = WINDOW) -> list[list[Window]]:
    """The windows of an epoch in batches of `batch`, in an order drawn from `rng`: the windows of `size` notes
    shuffled and together, so that their batches need no padding; the shorter ones (each a whole piece shorter than
    a window) together, by their length (of two as long, in the order given), so that their batches need little; then
    the batches shuffled."""
    full = [window for window in cut if len(window.features) == size]
    rng.shuffle(full)
    short = sorted((window for window in cut if len(window.features) != size), key=lambda window: len(window.features))
    grouped = [chunk[first:first + batch] for chunk in (full, short) for first in range(0, len(chunk), batch)]
    rng.shuffle(grouped)
    return grouped


def batch_of(cut: Sequence[Window], device: str | torch.device = "cpu") -> Batch:
    longest = max(len(window.features) for window in cut)
    rows = len(cut)
    x = np.zeros((rows, longest, len(FEATURES)), dtype=np.float32)
    instruments = np.zeros((rows, longest, len(STRINGS)), dtype=np.float32)
    links = np.full((rows, longest), -1, dtype=np.int64)
    counted = np.zeros((rows, longest), dtype=bool)
    link_counted = np.zeros((rows, longest), dtype=bool)
    for row, window in enumerate(cut):
        m = len(window.features)
        x[row, :m], instruments[row, :m], links[row, :m] = window.features, window.instruments, window.links
        counted[row, :m], link_counted[row, :m] = window.counted, window.link_counted
    formation = np.ascontiguousarray(x[:, :, _FORMATION])

    def put(array: np.ndarray) -> torch.Tensor:
        return torch.from_numpy(array).to(device)

    return Batch(put(x), torch.tensor([len(window.features) for window in cut], dtype=torch.int64),
                 put(instruments), put(formation), put(links), put(counted), put(link_counted))


# --- training -----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Losses:
    """The loss and its two parts: tensors from `losses`, numbers from `step`."""

    total: torch.Tensor | float
    instrument: torch.Tensor | float
    link: torch.Tensor | float


def losses_of(instrument: torch.Tensor, link: torch.Tensor, batch: Batch, link_weight: float = 1.0) -> Losses:
    """The losses of the outputs of a batch (`instrument` the logits, `link` the link options of `link_logits`); see
    the head of the module. A note or an instrument that is not counted adds nothing, whatever its output."""
    bce = functional.binary_cross_entropy_with_logits(instrument, batch.instruments, reduction="none")
    counted = (batch.formation > 0) & batch.counted[..., None]
    instrument_loss = torch.where(counted, bce, 0.0).sum() / batch.counted.sum().clamp(min=1)
    target = torch.where(batch.link_counted & (batch.links >= 0), batch.links, link.shape[-1] - 1)  # -1: the start
    ce = functional.cross_entropy(link.reshape(-1, link.shape[-1]), target.reshape(-1), reduction="none")
    link_loss = torch.where(batch.link_counted, ce.reshape(target.shape), 0.0).sum() / batch.link_counted.sum().clamp(
        min=1)
    return Losses(instrument_loss + link_weight * link_loss, instrument_loss, link_loss)


def losses(model: Separator, batch: Batch, link_weight: float = 1.0) -> Losses:
    instrument, query, key, start = model(batch.x, batch.lengths)
    return losses_of(instrument, link_logits(query, key, start, model.candidates), batch, link_weight)


def step(model: Separator, optimiser: torch.optim.Optimizer, batch: Batch, *, link_weight: float = 1.0,
         clip: float = 1.0) -> Losses:
    """One step of training on a batch, the gradients' norm clipped at `clip`; the losses before it, as numbers."""
    model.train()
    optimiser.zero_grad(set_to_none=True)
    lost = losses(model, batch, link_weight)
    lost.total.backward()
    nn.utils.clip_grad_norm_(model.parameters(), clip)
    optimiser.step()
    return Losses(lost.total.item(), lost.instrument.item(), lost.link.item())


def seeded(seed: int) -> None:
    """Every random source training draws from in this process, seeded: Python's, numpy's and torch's."""
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


# --- a trained network --------------------------------------------------------------------------------------------


@torch.no_grad()
def _piece(model: Separator, x: np.ndarray, device: str | torch.device) -> tuple[torch.Tensor, torch.Tensor]:
    """The instruments' logits [1, n, 5] and the link options [1, n, model.candidates + 1] of a whole piece."""
    training = model.training
    model.eval()
    instrument, query, key, start = model(torch.from_numpy(np.ascontiguousarray(x, dtype=np.float32))[None].to(device))
    model.train(training)
    return instrument, link_logits(query, key, start, model.candidates)


def _numbers(instrument: torch.Tensor, link: torch.Tensor) -> tuple[np.ndarray, np.ndarray]:
    return torch.sigmoid(instrument[0]).double().cpu().numpy(), link[0].double().cpu().numpy()


def outputs(model: Separator, x: np.ndarray, device: str | torch.device = "cpu") -> tuple[np.ndarray, np.ndarray]:
    """For the input of a whole piece ([n, len(FEATURES)]): the probability of each instrument [n, 5] and the link
    options' logits [n, model.candidates + 1] (CANDIDATES + 1 but for an experiment), as float64."""
    if not len(x):
        return np.zeros((0, len(STRINGS))), np.zeros((0, model.candidates + 1))
    return _numbers(*_piece(model, x, device))


def logits(model: Separator, x: np.ndarray, device: str | torch.device = "cpu") -> tuple[np.ndarray, np.ndarray]:
    """What `outputs` is made of, before the sigmoid: the instruments' logits [n, 5] and the link options' logits
    [n, model.candidates + 1], as float64 (a probability near 1 keeps its place in a logit; calibration divides
    these by a temperature)."""
    if not len(x):
        return np.zeros((0, len(STRINGS))), np.zeros((0, model.candidates + 1))
    instrument, link = _piece(model, x, device)
    return instrument[0].double().cpu().numpy(), link[0].double().cpu().numpy()


@torch.no_grad()
def judged(model: Separator, example: Example, device: str | torch.device = "cpu"
           ) -> tuple[np.ndarray, np.ndarray, Losses | None]:
    """A whole piece with its answers: what `outputs` gives for it (from the same pass), and its losses as training
    counts them (`losses_of` on the piece as one window, every note counted, the link answers where the example's
    mask says), as numbers; None for a piece of no notes."""
    n = len(example.features)
    if not n:
        return (*outputs(model, example.features, device), None)
    instrument, link = _piece(model, example.features, device)
    whole = Window(example.features, example.instruments, example.links, np.ones(n, dtype=bool), example.mask == 1)
    lost = losses_of(instrument, link, batch_of([whole], device))
    return (*_numbers(instrument, link), Losses(lost.total.item(), lost.instrument.item(), lost.link.item()))


@dataclass
class Trained:
    """A trained network as a run kept it: the network, its configuration (its run's name, its shape, the input it
    was trained on, ...) and the device it runs on."""

    model: Separator
    config: dict
    device: torch.device

    @property
    def name(self) -> str:
        return self.config["name"]

    def outputs(self, x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        return outputs(self.model, x, self.device)


def save(path: Path, model: Separator, config: dict) -> None:
    """The network's weights (on the CPU) and its configuration: `config` (which names its run, "name"), its shape
    ("model") and the input it reads ("features_version", "features"), kept as plain JSON values (what `load` may
    read back without running any code). Under a passing name, then renamed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    plain = json.loads(json.dumps({**config, "model": dict(model.settings), "features_version": FEATURES_VERSION,
                                   "features": list(FEATURES)}))
    kept = {"weights": {name: tensor.detach().cpu() for name, tensor in model.state_dict().items()}, "config": plain}
    passing = path.with_name(path.name + ".partial")
    torch.save(kept, passing)
    passing.replace(path)


def device_of(device: str | torch.device | None) -> torch.device:
    """The device asked for; None or "auto": the graphics card when there is one, else the CPU."""
    if device is None or device == "auto":
        return torch.device("cuda" if torch.cuda.is_available() else "cpu")
    return torch.device(device)


def load(path: Path, device: str | torch.device | None = None) -> Trained:
    """A network `save` kept, on `device` (`device_of`). One trained on another input than the program's (its
    version or its columns) is refused with a ValueError."""
    kept = torch.load(path, map_location="cpu", weights_only=True)
    config = kept["config"]
    if config.get("features_version") != FEATURES_VERSION or config.get("features") != list(FEATURES):
        raise ValueError(f"{path} was trained on another input (version {config.get('features_version')}; the "
                         f"program's is {FEATURES_VERSION}, with columns {', '.join(FEATURES)})")
    model = Separator(**config["model"])
    model.load_state_dict(kept["weights"])
    chosen = device_of(device)
    model.to(chosen).eval()
    return Trained(model, config, chosen)
