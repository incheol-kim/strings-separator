"""What the engine of the trained model (the program's model, models/separator.onnx, weighed by its description) does
with every sample sketch is pinned: a change of the code, of the model or of its weights that moves a note shows here.
`uv run python tools/dev/pin_separation.py --engine model` makes the file again (and prints its `right` and `other`
beside the other engines'). The sketches are test pieces: measured, never fitted to."""

import json
import sys
from pathlib import Path

import pytest

from helpers import a_model_that

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "dev"))

import pin_separation  # noqa: E402
from strings_separator.separate import model  # noqa: E402

PINNED = ROOT / "tests" / "pinned"


@pytest.fixture(autouse=True)
def _model_read_afresh():
    model.forget()
    yield
    model.forget()


def test_the_model_places_every_sample_as_it_was_pinned():
    # Where ONNX Runtime has no wheel to install (pyproject.toml asks for it only where it has one) the program renders
    # with the rules instead of its model: there is nothing of the model to compare there.
    pytest.importorskip("onnxruntime", reason="ONNX Runtime has no wheel for this computer, so the program cannot run "
                                              "its model here and renders with the rules")
    pinned = json.loads((PINNED / "model.json").read_text(encoding="utf-8"))
    assert len(pinned) == 24
    assert pin_separation.pins("model") == pinned


def test_the_pins_of_the_three_engines_are_of_the_same_files_and_notes():
    rules, deal, trained = (json.loads((PINNED / f"{engine}.json").read_text(encoding="utf-8"))
                            for engine in pin_separation.ENGINES)
    assert pin_separation.ENGINES == ("rules", "deal", "model")
    notes = {name: pin["notes"] for name, pin in rules.items()}
    assert notes == {name: pin["notes"] for name, pin in deal.items()} == {name: pin["notes"] for name, pin in trained.items()}


def test_a_sketch_the_model_did_not_separate_is_no_pin_of_it(tmp_path, monkeypatch):
    # When the program cannot use its model the rules separate the sketch: that is no pin of the model's, and the tool
    # stops, saying why.
    a_model_that("missing", tmp_path, monkeypatch)
    path = pin_separation.sketch_files()[0]
    with pytest.raises(pin_separation.NotTheEngine, match="the rules engine separated it.*missing"):
        pin_separation.pin(path, "model")
    assert pin_separation.pin(path, "rules")["notes"] > 0
