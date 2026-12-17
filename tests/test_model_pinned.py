"""What the engine of the trained model (the program's model, models/separator.onnx, weighed by its description) does
with every sample sketch is pinned: a change of the code, of the model or of its weights that moves a note shows here.
`uv run python tools/dev/pin_separation.py --engine model` makes the file again (and prints its `right` and `other`
beside the other engines'), and beside it the file that says where it was made (model.made-on.json): on a computer
like that one (the same system, machine, processor and version of ONNX Runtime) every note is where the pin has it; on
another the network's arithmetic may round otherwise and move a few notes, so there each sketch's `right` and `other`
are within 1% of its notes of the pin's (at least 2). The sketches are test pieces: measured, never fitted to."""

import json
import re
import sys
from pathlib import Path

import pytest

from helpers import NO_RUNTIME, a_model_that, needs_runtime

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "dev"))

import pin_separation  # noqa: E402
from strings_separator.separate import model  # noqa: E402

PINNED = ROOT / "tests" / "pinned"
MADE_ON = PINNED / "model.made-on.json"


@pytest.fixture(autouse=True)
def _model_read_afresh():
    model.forget()
    yield
    model.forget()


def model_pin() -> dict[str, dict]:
    return json.loads((PINNED / "model.json").read_text(encoding="utf-8"))


def where_pinned() -> dict[str, str]:
    return json.loads(MADE_ON.read_text(encoding="utf-8"))


def assert_as_pinned(found: dict[str, dict], pinned: dict[str, dict], made_on: dict[str, str]) -> None:
    """The pins `found` here are those `pinned` on the computer `made_on` names: to the note (the placement's
    fingerprint too) when this computer is like that one (`pin_separation.made_on`), else each sketch's notes the same
    and its `right` and `other` within max(2, 1% of its notes) of the pin's. A failure says which comparison ran."""
    assert sorted(found) == sorted(pinned)
    here = pin_separation.made_on()
    if here == made_on:
        otherwise = [name for name in sorted(pinned) if found[name] != pinned[name]]
        assert not otherwise, (f"compared to the note, the pin made on a computer like this one: {', '.join(otherwise)} "
                               f"placed otherwise")
        return
    counted = "compared by its counts, the pin made on another computer ({})".format(
        "; ".join(f"{key} {made_on.get(key)!r} there, {value!r} here" for key, value in here.items()
                  if made_on.get(key) != value))
    for name, pin in pinned.items():
        slack = max(2, pin["notes"] // 100)
        assert found[name]["notes"] == pin["notes"], (
            f"{name}: {found[name]['notes']} notes here, {pin['notes']} where the pin was made; {counted}")
        for count in ("right", "other"):
            assert abs(found[name][count] - pin[count]) <= slack, (
                f"{name}: {count} {found[name][count]} here, {pin[count]} where the pin was made ({slack} apart at most); "
                f"{counted}")


def test_the_model_places_every_sample_as_it_was_pinned():
    # Where ONNX Runtime has no wheel to install (pyproject.toml asks for it only where it has one) the program renders
    # with the rules instead of its model: there is nothing of the model to compare there.
    pytest.importorskip("onnxruntime", reason=NO_RUNTIME)
    pinned = model_pin()
    assert len(pinned) == 24
    assert_as_pinned(pin_separation.pins("model"), pinned, where_pinned())


def test_on_another_computer_the_model_pin_is_compared_by_its_counts(monkeypatch):
    pinned, made_on = model_pin(), where_pinned()
    monkeypatch.setattr(pin_separation, "made_on", lambda: {**made_on, "processor": "another processor"})
    # The largest sketch, its slack 1% of its notes; and a small one, whose slack is 2.
    large = max(pinned, key=lambda name: pinned[name]["notes"])
    slack = pinned[large]["notes"] // 100
    assert slack > 2
    small = {"small.mid": {"notes": 120, "other": 5, "right": 100, "placement": "0" * 64}}
    for pins, name, apart in ((pinned, large, slack), (small, "small.mid", 2)):
        pin = pins[name]
        moved = {**pins, name: {**pin, "placement": "f" * 64, "right": pin["right"] - apart, "other": pin["other"] + apart}}
        assert_as_pinned(moved, pins, made_on)
        # (the failure says which comparison ran, and why: what of this computer differs from where the pin was made)
        counted = r"compared by its counts, the pin made on another computer \(processor "
        for count in ("right", "other"):
            for beyond in (apart + 1, -apart - 1):
                with pytest.raises(AssertionError, match=f"{re.escape(name)}: {count} .*{counted}"):
                    assert_as_pinned({**pins, name: {**pin, count: pin[count] + beyond}}, pins, made_on)
        with pytest.raises(AssertionError, match=f"{re.escape(name)}: .*notes.*{counted}"):
            assert_as_pinned({**pins, name: {**pin, "notes": pin["notes"] + 1}}, pins, made_on)


def test_on_this_computer_the_model_pin_is_compared_to_the_note(monkeypatch):
    pinned, made_on = model_pin(), where_pinned()
    monkeypatch.setattr(pin_separation, "made_on", lambda: dict(made_on))
    assert_as_pinned({name: dict(pin) for name, pin in pinned.items()}, pinned, made_on)
    # one sketch's placement otherwise, every count the same: a note moved
    name = sorted(pinned)[0]
    with pytest.raises(AssertionError, match=f"compared to the note, the pin made on a computer like this one: "
                                             f"{re.escape(name)} placed otherwise"):
        assert_as_pinned({**pinned, name: {**pinned[name], "placement": "f" * 64}}, pinned, made_on)


@needs_runtime
def test_the_pin_was_made_with_the_onnx_runtime_that_is_installed():
    # uv.lock gives every computer the same ONNX Runtime: a pin that notes another version was not written again when
    # ONNX Runtime was, and would be compared by its counts here, a few moved notes passing unseen.
    import onnxruntime

    noted = where_pinned()["onnxruntime"]
    assert noted == onnxruntime.__version__, (
        f"tests/pinned/model.made-on.json notes ONNX Runtime {noted}, and {onnxruntime.__version__} is installed: write "
        f"the pin again with `uv run python tools/dev/pin_separation.py --engine model`")


def test_the_pin_says_where_it_was_made(tmp_path, monkeypatch):
    written = where_pinned()
    assert list(written) == ["system", "machine", "processor", "onnxruntime"]
    assert all(isinstance(value, str) for value in written.values())
    # the tool writes it beside the model's pin as `made_on` gives it, and beside no other engine's
    reading = pin_separation.made_on
    here = {"system": "Windows", "machine": "AMD64", "processor": "a processor", "onnxruntime": "1.0.0"}
    monkeypatch.setattr(pin_separation, "made_on", lambda: here)
    pins = {"a.mid": {"notes": 3, "other": 0, "right": 3, "placement": "0" * 64}}
    for engine in pin_separation.ENGINES:
        pin_separation.write(tmp_path / f"{engine}.json", pins, engine)
    assert sorted(path.name for path in tmp_path.iterdir()) == ["deal.json", "model.json", "model.made-on.json",
                                                                "rules.json"]
    assert json.loads((tmp_path / "model.made-on.json").read_text(encoding="utf-8")) == here
    assert json.loads((tmp_path / "model.json").read_text(encoding="utf-8")) == pins
    # and what it reads of this computer has the file's shape (it asks ONNX Runtime its version)
    pytest.importorskip("onnxruntime", reason=NO_RUNTIME)
    found = reading()
    assert list(found) == list(written) and all(isinstance(value, str) for value in found.values())


def test_nothing_is_written_while_where_the_pin_is_made_is_not_known(tmp_path, monkeypatch):
    # A new pin of the model beside the old file of where a pin was made would be read as made there: where it is made
    # is asked first, and when that cannot be said nothing is written.
    def unknown():
        raise ImportError("no ONNX Runtime here (made up by the test)")
    monkeypatch.setattr(pin_separation, "made_on", unknown)
    pins = {"a.mid": {"notes": 3, "other": 0, "right": 3, "placement": "0" * 64}}
    with pytest.raises(ImportError):
        pin_separation.write(tmp_path / "model.json", pins, "model")
    assert list(tmp_path.iterdir()) == []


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
