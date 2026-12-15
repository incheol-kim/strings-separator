"""The measure of doubling on the validation works (the rules' condition against the trained network's), the fit of the
network's threshold and what it writes into the model's description, on a small made-up corpus and the program's test
model (untrained)."""

import dataclasses
import json
from fractions import Fraction
from pathlib import Path

import numpy as np

import fit_doubling
import fit_rules
from fit_doubling import THRESHOLDS, VARIANTS_MEASURED, choose, doubling_counts, fit, main, placements
from lab.baselines import program_state
from lab.corpus import read_index
from strings_separator.instruments import STRINGS
from strings_separator.separate import model as program
from strings_separator.separate import separate
from strings_separator.separate.rules import load
from test_evaluate import made_up, midi_of, put_splits
from test_fit_rules import a_copy_of_tiny

PROGRAM = {"vn1": 40, "vn2": 40, "va": 41, "vc": 42, "cb": 43}


def line(start, pitches):
    return [(start + 480 * step, 480, pitch) for step, pitch in enumerate(pitches)]


def doubling_corpus(tmp_path):
    """The made-up corpus, its validation quartet rewritten so that its answer holds doubled notes: three phrases of
    eight quarters, a second apart. In the first the second violin plays the first violin's line with it (one note of
    every sketch, both parts': the two violins are on one keyboard in each), the viola and the cello lines of their
    own; in the second each part a line of its own; in the third the first violin plays alone, doubled by none."""
    data, samples, splits = made_up(tmp_path)
    parts = {"vn1": line(0, range(76, 84)) + line(4800, range(84, 76, -1)) + line(9600, range(76, 84)),
             "vn2": line(0, range(76, 84)) + line(4800, range(77, 69, -1)),
             "va": line(0, range(60, 68)) + line(4800, range(60, 68)),
             "vc": line(0, range(48, 56)) + line(4800, range(56, 48, -1))}
    (data / "parts" / "quartets" / "sq2.mid").write_bytes(midi_of(
        [(name, place, PROGRAM[name], notes) for place, (name, notes) in enumerate(parts.items())]))
    return data, samples, splits


def fitted_copy(folder: Path, threshold=None) -> Path:
    """The test model in a folder of its own with weights for its search (the rules' with the network's terms in) and,
    unless None, a doubling threshold."""
    model_file = a_copy_of_tiny(folder)
    weights, centres = load()
    described = json.loads(model_file.with_suffix(".json").read_text("utf-8"))
    described.update(weights={**dataclasses.asdict(weights), "model": 1.3, "link": 0.8}, centres=centres)
    if threshold is not None:
        described["doubling"] = {"threshold": threshold}
    model_file.with_suffix(".json").write_bytes((json.dumps(described, ensure_ascii=False, indent=1) + "\n").encode())
    return model_file


def knowing(model, sketch, hints):
    """Scores of a network that knows the answer: -log p 0.1 of each of a note's true instruments, 3 of the others."""
    true = np.array([[0.1 if name in sketch.truth.get(note.id, ()) else 3.0 for name in STRINGS]
                     for note in sketch.prep.notes]).reshape(len(sketch.prep.notes), len(STRINGS))
    found = fit_rules.scored(model, sketch, hints)
    return dataclasses.replace(found, instrument=true)


def test_a_note_is_doubled_in_the_answer_with_two_instruments_and_guessed_doubled_on_two_string_tracks():
    truth = {"1:0": frozenset({"vn1"}), "1:1": frozenset({"vn2", "va"}), "1:2": frozenset({"vc", "va"}),
             "1:3": frozenset({"vn1"}), "1:4": frozenset({"vn2", "vc"})}
    placement = {"1:0": ("t1", "t2"),   # guessed, not true
                 "1:1": ("t2", "t3"),   # both
                 "1:2": ("t4",),        # true, not guessed
                 "1:3": ("t1",),        # neither
                 "1:4": ("t5",),        # on other only: true, not guessed
                 "1:9": ("t1", "t2")}   # not the answer's: counted nowhere
    assert doubling_counts(truth, placement, "t5") == (3, 2, 1)
    # A note on a string track and on other (as a hand may fix it) is on one string track only.
    assert doubling_counts({"1:0": frozenset({"vn1", "vn2"})}, {"1:0": ("t1", "t5")}, "t5") == (1, 0, 0)


def test_the_threshold_of_the_best_mean_f1_is_chosen_the_smaller_on_a_tie_and_wins_only_when_higher():
    def f1s(*values):
        return dict(zip(VARIANTS_MEASURED, (Fraction(value) for value in values)))

    sweep = [f1s(0, 0, 0, 0), f1s("1/2", "1/2", "1/2", "1/2"), f1s(1, 0, 1, 0), f1s("1/4", "1/4", "1/4", "1/4")]
    # The second and third have the same mean, 1/2: the second (the smaller threshold) is chosen.
    assert choose(f1s("1/4", "1/4", "1/4", "1/4"), sweep) == (1, Fraction(1, 2), Fraction(1, 4), True)
    # As high as the rules: the rules stay.
    assert choose(f1s("1/2", "1/2", "1/2", "1/2"), sweep) == (1, Fraction(1, 2), Fraction(1, 2), False)
    assert THRESHOLDS == tuple(round(0.05 * k, 2) for k in range(1, 101)) and THRESHOLDS[-1] == 5.0
    assert VARIANTS_MEASURED == ("one", "two", "human", "played")


def test_the_measure_renders_as_the_program_does(tmp_path, monkeypatch):
    # For every validation sketch: the engine of the model's placement, with doubling by the rules' condition and by
    # the rules' condition and the network's test at a threshold, is what the program renders (`separate`, the piece's
    # doubling on) with a model whose description has no threshold, and has that threshold. The placements for
    # information (no fifth condition, the network's test alone) are doubling with every note given one velocity, so
    # that every phrase is as loud as the median: on the sketches whose velocities are all one already (one and two)
    # they are those of the rules and of the rules and the network.
    data, _, splits = doubling_corpus(tmp_path)
    works = [work for work in read_index(data / "parts") if splits.get(work.id) == "val"]
    plain = fitted_copy(tmp_path / "plain")
    weights, centres = program.load(plain).weights, program.load(plain).centres
    compared = 0
    for work in works:
        for variant in VARIANTS_MEASURED:
            sketch = fit_rules._sketch(data, work, variant)
            given = fit_rules.scored(program.load(plain), sketch, {})
            found = placements(sketch, weights, centres, given, (0.6, 0.75))
            assert len(found["rules_and_network"]) == len(found["network"]) == 2
            if variant in ("one", "two"):
                assert found["none"] == found["rules"] and found["network"] == found["rules_and_network"]
            state = dataclasses.replace(program_state(sketch.doc, sketch.formation, 1), doubling=True)
            for threshold, expected in ((None, found["rules"]), (0.6, found["rules_and_network"][0]),
                                        (0.75, found["rules_and_network"][1])):
                program.forget()
                monkeypatch.setattr(program, "MODEL_FILE", fitted_copy(tmp_path / f"{threshold}", threshold))
                rendered = separate(sketch.doc, state, engine="model", hint=False)
                assert rendered.engine == "model" and rendered.placement == expected, (work.id, variant, threshold)
                compared += 1
            off = separate(sketch.doc, dataclasses.replace(state, doubling=False), engine="model", hint=False)
            assert off.placement == found["alone"]
    assert compared == 3 * len(VARIANTS_MEASURED) * len(works) and len(works) == 2
    program.forget()
    fit_rules._LOADED.clear()


def fit_on(tmp_path, workers, says=knowing, thresholds=THRESHOLDS, monkeypatch=None):
    data, _, splits = doubling_corpus(tmp_path)
    model_file = fitted_copy(tmp_path / "models")
    monkeypatch.setattr(fit_doubling, "scored", says)
    before = model_file.with_suffix(".json").read_bytes()
    measured = fit(data, splits, model_file, workers=workers, thresholds=thresholds, runs_dir=tmp_path / "runs",
                   tell=lambda line: None)
    return data, splits, model_file, before, measured


def without_doubling(data: bytes) -> bytes:
    found = {key: value for key, value in json.loads(data).items() if key != "doubling"}
    return (json.dumps(found, ensure_ascii=False, indent=1) + "\n").encode()


def test_where_the_network_adds_to_the_rules_its_threshold_goes_into_the_description_and_nothing_else_changes(
        tmp_path, monkeypatch):
    # A network that knows the answer finds an instrument likely for the phrases it plays with another and unlikely
    # for the others; the rules' condition alone doubles every phrase long enough where the velocities are all one.
    # The rules' condition with the network's test does better, and its threshold is written into the model's
    # description, beside the rest as it was to the byte; the same whatever the number of workers.
    _, _, model_file, before, measured = fit_on(tmp_path / "one", 1, monkeypatch=monkeypatch)
    assert measured["verdict"] == "rules_and_network"
    written = model_file.with_suffix(".json").read_bytes()
    described = json.loads(written)
    assert list(described)[-1] == "doubling" and without_doubling(written) == before
    entry = described["doubling"]
    assert entry["threshold"] == measured["chosen"] and entry["threshold"] in THRESHOLDS
    assert (entry["fitted_on"], entry["variants"]) == ("val", list(VARIANTS_MEASURED))
    assert entry["f1"] > entry["rule_f1"]
    # The program reads it.
    program.forget()
    assert program.load(model_file).doubling == entry["threshold"]
    # What was measured: every threshold's counts and F1, each variant's and their mean, for the rules too.
    runs = tmp_path / "one" / "runs" / "doubling" / "val.json"
    sheet = json.loads(runs.read_text("utf-8"))
    assert [row["threshold"] for row in sheet["rules_and_network"]] == list(THRESHOLDS)
    assert set(sheet["rules"]["variants"]) == set(VARIANTS_MEASURED)
    assert (sheet["works"], sheet["files"]) == (2, 2)
    # For information: no fifth condition (every phrase long enough, as the rules' condition does where every phrase
    # is loud: the sketches one and two, whose velocities are all one), and the network's test alone at its own best
    # threshold of the same sweep, the smaller of two as good.
    assert sheet["none"]["variants"]["one"] == sheet["rules"]["variants"]["one"]
    alone = sheet["network"]
    assert [row["threshold"] for row in alone["sweep"]] == list(THRESHOLDS)
    chosen = next(row for row in alone["sweep"] if row["threshold"] == alone["chosen"])
    assert chosen["mean_f1"] == alone["mean_f1"] == max(row["mean_f1"] for row in alone["sweep"])
    for counted in (sheet["rules"], sheet["none"], alone, *sheet["rules_and_network"]):
        for variant in VARIANTS_MEASURED:
            row = counted["variants"][variant]
            assert {"notes", "doubled", "guessed", "both", "precision", "recall", "f1", "accuracy"} <= set(row)
            assert row["doubled"] > 0 and row["notes"] > row["doubled"]
    assert "not the measure" in sheet["units"]
    # Two workers write the same.
    _, _, other_file, _, _ = fit_on(tmp_path / "two", 2, monkeypatch=monkeypatch)
    assert other_file.with_suffix(".json").read_bytes() == written
    assert (tmp_path / "two" / "runs" / "doubling" / "val.json").read_bytes() == runs.read_bytes()
    program.forget()


def test_where_the_network_adds_nothing_better_the_description_has_no_threshold(tmp_path, monkeypatch):
    # At a threshold of 0 the network's test passes nothing, so the rules' condition with it doubles nothing: no better
    # than the rules alone. A threshold written before is taken out, and the description is what it was without it, to
    # the byte.
    data, splits, model_file, before, measured = fit_on(tmp_path, 1, thresholds=(0.0,), monkeypatch=monkeypatch)
    assert measured["verdict"] == "rules" and model_file.with_suffix(".json").read_bytes() == before
    described = json.loads(before)
    model_file.with_suffix(".json").write_bytes(
        (json.dumps({**described, "doubling": {"threshold": 0.5}}, ensure_ascii=False, indent=1) + "\n").encode())
    fit(data, splits, model_file, workers=1, thresholds=(0.0,), runs_dir=tmp_path / "runs", tell=lambda line: None)
    assert model_file.with_suffix(".json").read_bytes() == before
    program.forget()
    assert program.load(model_file).doubling is None
    program.forget()


def test_check_says_whether_the_descriptions_doubling_is_what_the_measure_gives(tmp_path, monkeypatch, capsys):
    data, splits, model_file, _, _ = fit_on(tmp_path, 1, monkeypatch=monkeypatch)
    folders = dict(data_dir=data, splits_file=put_splits(tmp_path, splits), runs_dir=tmp_path / "runs")
    written = model_file.with_suffix(".json").read_bytes()
    capsys.readouterr()
    assert main(["--model", str(model_file), "--check", "--workers", "1"], **folders) == 0
    assert "holds" in capsys.readouterr().out and model_file.with_suffix(".json").read_bytes() == written
    described = json.loads(written)
    described["doubling"]["threshold"] = described["doubling"]["threshold"] + 0.05
    # (written as the fits write a description, so that only its doubling differs)
    changed = (json.dumps(described, ensure_ascii=False, indent=1) + "\n").encode("utf-8")
    model_file.with_suffix(".json").write_bytes(changed)
    program.forget()
    assert main(["--model", str(model_file), "--check", "--workers", "1"], **folders) == 1
    assert "does not hold" in capsys.readouterr().out and model_file.with_suffix(".json").read_bytes() == changed
    # The check writes nothing, so it reads a description written any other way too.
    model_file.with_suffix(".json").write_text(json.dumps(described), encoding="utf-8")
    program.forget()
    assert main(["--model", str(model_file), "--check", "--workers", "1"], **folders) == 1
    assert "does not hold" in capsys.readouterr().out
    program.forget()


def test_a_model_the_program_cannot_use_or_without_weights_is_said_and_nothing_is_written(tmp_path, capsys):
    data, _, splits = doubling_corpus(tmp_path)
    folders = dict(data_dir=data, splits_file=put_splits(tmp_path, splits), runs_dir=tmp_path / "runs")
    assert main(["--model", str(tmp_path / "none.onnx"), "--workers", "1"], **folders) == 1
    assert "cannot be used" in capsys.readouterr().out
    unfitted = a_copy_of_tiny(tmp_path / "unfitted")
    before = unfitted.with_suffix(".json").read_bytes()
    assert main(["--model", str(unfitted), "--workers", "1"], **folders) == 1
    assert "weights" in capsys.readouterr().out and unfitted.with_suffix(".json").read_bytes() == before
    # A description not written as the export and the fits write it is not rewritten (its other bytes would move).
    loose = fitted_copy(tmp_path / "loose")
    loose.with_suffix(".json").write_text(json.dumps(json.loads(loose.with_suffix(".json").read_text("utf-8"))),
                                          encoding="utf-8")
    before = loose.with_suffix(".json").read_bytes()
    assert main(["--model", str(loose), "--workers", "1"], **folders) == 1
    assert "nothing is written" in capsys.readouterr().out and loose.with_suffix(".json").read_bytes() == before
    assert not (tmp_path / "runs").exists()  # refused before anything was measured
    program.forget()
