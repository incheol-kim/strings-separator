"""The costs of the engine that follows the lines of the music. Its search puts the notes on the
target tracks in every way it can and takes the way whose costs add up to least; this module holds
the small pure functions of those costs and the weights they are scaled by, read from rules.json.

- height: a note far from the centre of its instrument's register costs by the distance (tilt), and
  a note outside the range the instrument is at ease in costs more for every semitone outside
  (outside); the range only prices a note, it never forbids one.
- step: a track that has no note yet costs enter; otherwise the jump from the note before (leap a
  semitone) and the silence since (rest a second) are charged, never more than enter, so that taking
  a line up anew is the most a step can cost and a visit to a track for one note is dear. The search
  multiplies a step to or from a note fixed by hand by pull, which is only a weight here.
- crossing: a note beyond the line of a neighbouring track that sounds costs cross, and cross_step
  more for every semitone beyond; the same pitch is no crossing.
- legato: two notes of one track that overlap, taken as a hand's legato, cost legato a second.
- share: a note that sounds on a track when another note begins there is joined (divisi), and pays
  share the first time it is joined there, whatever the other tracks do.
- split: a note that begins beside another of its track (one that sounds there as it begins, or a
  note of its own chord that it overlaps) pays split once there, with or without a share, while
  another track that could take it is silent.
- spill: a note that finds no track.
- model and link: the trained network's two terms, which only the engine of the trained model weighs in (its own
  weights are in the model's description, beside the model): model times the network's -log p that the track's
  instrument plays the note, link times its -log p that the note continues the note before it on the track (or,
  entering a track or taking a line up anew, that it begins a part). The rules engine has neither: 0 in rules.json.

The search multiplies legato, share, split, spill, pull, model and link itself; they are plain numbers here.
"""

import importlib.resources
import json
import math
from dataclasses import dataclass, fields
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

from ..instruments import COMFORTABLE_RANGES, STRINGS


@dataclass(frozen=True)
class Weights:
    tilt: float
    outside: float
    leap: float
    rest: float
    enter: float
    cross: float
    cross_step: float
    legato: float
    share: float
    split: float
    spill: float
    pull: float
    model: float = 0.0  # the network's terms: none unless asked for
    link: float = 0.0


def _number(value, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{what} is not a number")
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"{what} is not a finite number of zero or more")
    return float(value)


def load(path: Path | None = None) -> tuple[Weights, dict[str, float]]:
    """The weights and the centres of the instruments from a file, or from the one the package holds.
    What is under "fitted" is a record of how the values were found and is not read."""
    if path is None:
        text = importlib.resources.files(__package__).joinpath("rules.json").read_text(encoding="utf-8")
    else:
        text = Path(path).read_text(encoding="utf-8")
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("the file holds no object of weights and centres")
    return read(data)


def read(data: Mapping) -> tuple[Weights, dict[str, float]]:
    """The weights and the centres of an object as a file holds them ("weights": every weight by name, "centres":
    every string instrument's); ValueError when one is missing, unknown or not a finite number of zero or more."""
    given, centres = data.get("weights"), data.get("centres")
    if not isinstance(given, dict):
        raise ValueError("weights are missing")
    if not isinstance(centres, dict):
        raise ValueError("centres are missing")
    names = [f.name for f in fields(Weights)]
    for name in names:
        if name not in given:
            raise ValueError(f"weight {name} is missing")
    for name in given:
        if name not in names:
            raise ValueError(f"weight {name} is unknown")
    for name in STRINGS:
        if name not in centres:
            raise ValueError(f"centre {name} is missing")
    for name in centres:
        if name not in STRINGS:
            raise ValueError(f"centre {name} is of an unknown instrument")
    weights = Weights(**{name: _number(given[name], f"weight {name}") for name in names})
    return weights, {name: _number(centres[name], f"centre {name}") for name in STRINGS}


def _shipped() -> tuple[Weights, Mapping[str, float]]:
    """The shipped file's values; the centres read-only, since every search given none of its own reads them."""
    weights, centres = load()
    return weights, MappingProxyType(centres)


WEIGHTS, CENTRES = _shipped()


def height(pitch: int, instrument: str, weights: Weights, centres: Mapping[str, float]) -> float:
    """What a note costs for its pitch on a track of this instrument."""
    low, high = COMFORTABLE_RANGES[instrument]
    outside = max(low - pitch, pitch - high, 0)
    return weights.tilt * abs(pitch - centres[instrument]) + weights.outside * outside


def step(interval: int, rest: float, weights: Weights) -> float:
    """What the next note of a track costs after a note `interval` semitones away and `rest` seconds
    of silence before it; never more than entering the track."""
    return min(weights.leap * interval + weights.rest * rest, weights.enter)


def crossing(beyond: int, weights: Weights) -> float:
    """What a note costs that lies `beyond` semitones past the line of a neighbouring track."""
    return weights.cross + weights.cross_step * beyond if beyond > 0 else 0.0
