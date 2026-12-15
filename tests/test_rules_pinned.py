"""What the rules engine, the program's own, does with every sample sketch is pinned: a change of the code that
moves a note shows here. `uv run python tools/dev/pin_separation.py --engine rules` makes the file again (and
prints its `right` and `other` beside the other engines')."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "dev"))

import pin_separation  # noqa: E402

PINNED = ROOT / "tests" / "pinned"


def test_the_rules_place_every_sample_as_it_was_pinned():
    pinned = json.loads((PINNED / "rules.json").read_text(encoding="utf-8"))
    assert len(pinned) == 24
    assert pin_separation.pins("rules") == pinned


def test_the_pins_of_the_two_engines_are_of_the_same_files_and_notes():
    rules, deal = (json.loads((PINNED / f"{engine}.json").read_text(encoding="utf-8")) for engine in ("rules", "deal"))
    assert {name: pin["notes"] for name, pin in rules.items()} == {name: pin["notes"] for name, pin in deal.items()}


def test_the_table_sets_each_files_right_and_other_beside_the_other_engines_with_the_sums():
    pinned = {"rules": {"b.one.mid": {"notes": 10, "other": 0, "right": 9}, "a.one.mid": {"notes": 5, "other": 1, "right": 3}},
              "deal": {"b.one.mid": {"notes": 10, "other": 2, "right": 7}, "a.one.mid": {"notes": 5, "other": 0, "right": 4}}}
    lines = pin_separation.table(pinned)
    assert [line.split() for line in lines] == [
        ["file", "notes", "right:", "rules", "deal", "other:", "rules", "deal"],
        ["a.one.mid", "5", "3", "4", "1", "0"],
        ["b.one.mid", "10", "9", "7", "0", "2"],
        ["all", "15", "12", "11", "1", "2"],
    ]
    # the columns line up
    assert len({len(line) for line in lines}) == 1
