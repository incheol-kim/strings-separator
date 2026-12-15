"""The test pieces in samples/: each is there, unchanged, with its source written down, and with its
sketches as the tool makes them."""

import functools
import hashlib
import json
import re
from pathlib import Path

import pytest

from strings_separator.midi_io import parse_midi
from strings_separator.sketch import sketches_of, truth_to_json

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "samples"
SKETCHES = SAMPLES / "sketches"
NAMES = [
    "bach-bwv1043-double-concerto.mid",
    "beethoven-coriolan.mid",
    "borodin-quartet-2.mid",
    "dvorak-quartet-12-american.mid",
    "grieg-aases-death.mid",
    "grieg-anitras-dance.mid",
    "handel-hallelujah.mid",
    "haydn-op76-3-emperor.mid",
    "mozart-k525-1.mid",
    "mozart-k525-2.mid",
    "mozart-k581-clarinet-quintet.mid",
    "tchaikovsky-quartet-1.mid",
]
KINDS = ("one", "two", "human")


@functools.cache
def piece(name):
    """A test piece read (the four quartets take about a second each)."""
    return parse_midi((SAMPLES / name).read_bytes())


def entries():
    return json.loads((SAMPLES / "sketches.json").read_text("utf-8"))


def sourced() -> set[str]:
    """The files SOURCES.md accounts for: the names in the first column of its tables."""
    names: set[str] = set()
    for line in (SAMPLES / "SOURCES.md").read_text("utf-8").splitlines():
        if line.startswith("|"):
            first_cell = line.split("|")[1]
            names.update(re.findall(r"`([^`]+\.mid)`", first_cell))
    return names


def test_the_twelve_pieces_are_there_and_nothing_else():
    assert sorted(p.name for p in SAMPLES.glob("*.mid")) == NAMES


def test_every_piece_has_its_source_written_down():
    assert sourced() == set(NAMES)


def test_the_pieces_are_the_bytes_that_were_fetched():
    lines = (SAMPLES / "checksums.sha256").read_text("utf-8").splitlines()
    sums = dict(reversed(line.split("  ", 1)) for line in lines)
    assert set(sums) == set(NAMES)
    for name in NAMES:
        data = (SAMPLES / name).read_bytes()
        assert data[:4] == b"MThd", name
        assert hashlib.sha256(data).hexdigest() == sums[name], name


@pytest.mark.parametrize("name", NAMES)
def test_every_piece_can_be_read(name):
    doc = piece(name)
    assert doc.tracks and all(track.notes for track in doc.tracks)


def test_every_piece_has_its_sketches():
    assert sorted(entries()) == NAMES
    for name in NAMES:
        for kind in KINDS:
            for suffix in (".mid", ".truth.json"):
                assert (SKETCHES / f"{Path(name).stem}.{kind}{suffix}").is_file(), (name, kind, suffix)


@pytest.mark.parametrize("name", NAMES)
def test_the_sketches_are_what_the_tool_makes(name):
    entry = entries()[name]
    made = sketches_of(piece(name), entry)
    assert sorted(made) == sorted(KINDS)
    for kind, sketch in made.items():
        stem = f"{Path(name).stem}.{kind}"
        assert (SKETCHES / f"{stem}.mid").read_bytes() == sketch.midi, stem
        truth = json.loads((SKETCHES / f"{stem}.truth.json").read_text("utf-8"))
        assert truth == truth_to_json(sketch, entry["parts"]), stem
