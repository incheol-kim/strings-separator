"""What the dealing engine does with every sample sketch is pinned: a change of the code that moves
a note shows here. `uv run python tools/dev/pin_separation.py --engine deal` makes the file again."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "dev"))

import pin_separation  # noqa: E402
from strings_separator.separate import separate  # noqa: E402

PINNED = ROOT / "tests" / "pinned"


def test_deal_places_every_sample_as_it_was_pinned():
    pinned = json.loads((PINNED / "deal.json").read_text(encoding="utf-8"))
    assert len(pinned) == 24
    assert pin_separation.pins("deal") == pinned


def test_a_pin_asks_the_engine_for_no_divisi_hint(monkeypatch):
    # A pin holds the placement and its counts; the rules engine's hint would only cost searches.
    asked = []

    def watched(doc, state, **settings):
        asked.append(settings.get("hint", True))
        return separate(doc, state, **settings)

    monkeypatch.setattr(pin_separation, "separate", watched)
    path = pin_separation.sketch_files()[0]
    for engine in ("deal", "rules"):
        pin_separation.pin(path, engine)
    assert asked == [False, False]
