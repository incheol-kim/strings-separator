"""Fitting the weights of the engine that follows the lines: the centres on training, the search on made-up
score functions of the weights, and the whole fit on the small made-up corpus of the score sheet's tests."""

import dataclasses
import json
import math
import shutil
from pathlib import Path

import numpy as np
import pytest

import fit_rules
import strings_separator.separate
from evaluate import COUNTS, Options, score
from fit_rules import (CROSSING, LEFT_OUT, MODEL_LEFT_OUT, MODEL_ORDER, ORDER, SPILL_GUARD, SPILL_TIMES, Measure, Tally,
                       Unusable, centres_of, check, fit, fit_model, fit_weights, main, passes_only, raise_spill, search)
from lab.baselines import ENGINES
from lab.corpus import read_index
from strings_separator.separate import model as program
from strings_separator.separate.rules import Weights, load
from test_evaluate import PITCH, QUARTET, WORKS, made_up, midi_of, put_splits, strings

START = Weights(tilt=0.15, outside=1.0, leap=1.0, rest=2.0, enter=8.0, cross=3.0, cross_step=0.5, legato=0.0, share=6.0,
                split=6.0, spill=60.0, pull=1.0)
SHIPPED = Path(strings_separator.separate.__file__).parent / "rules.json"
TINY = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "tiny.onnx"  # the program's test model, untrained


def test_a_centre_is_the_mean_pitch_of_the_instruments_notes_in_training_only(tmp_path):
    shipped = {"vn1": 74.0, "vn2": 67.0, "va": 60.0, "vc": 50.0, "cb": 42.0}
    data, _, splits = made_up(tmp_path)
    # Training is sq1 (a quartet) and or1 (five parts): each instrument plays its four pitches once in each.
    found = centres_of(data / "parts", read_index(data / "parts"), splits, shipped)
    assert found == {"vn1": PITCH["vn1"] + 1.5, "vn2": PITCH["vn2"] + 1.5, "va": PITCH["va"] + 1.5,
                     "vc": PITCH["vc"] + 1.5, "cb": PITCH["cb"] + 1.5}
    # What is not training moves nothing: every other work an octave lower.
    for id, (corpus, where, counts) in WORKS.items():
        if where != "train":
            (data / "parts" / corpus / f"{id}.mid").write_bytes(midi_of(
                [(name, channel, program, [(t, n, p - 12) for t, n, p in notes])
                 for name, channel, program, notes in strings(counts)]))
    assert centres_of(data / "parts", read_index(data / "parts"), splits, shipped) == found
    # Without the orchestra's training work no training note is a double bass's: its centre stays the shipped one.
    # The viola of the quartet plays C4 C4 C#4: 60.33..., to one decimal.
    data, _, splits = made_up(tmp_path / "no-bass", {id: work for id, work in WORKS.items() if id != "or1"})
    (data / "parts" / "quartets" / "sq1.mid").write_bytes(midi_of(
        [(name, channel, program, [(0, 480, 60), (480, 480, 60), (960, 480, 61)] if name == "va" else notes)
         for name, channel, program, notes in strings(QUARTET)]))
    found = centres_of(data / "parts", read_index(data / "parts"), splits, shipped)
    assert found["va"] == 60.3 and found["cb"] == 42.0 and found["vn1"] == PITCH["vn1"] + 1.5


def log_distance(weights, target, names):
    return -sum(math.log2(getattr(weights, name) / getattr(target, name)) ** 2 for name in names)


def test_the_search_moves_one_weight_at_a_time_and_keeps_a_move_only_when_the_score_rises():
    # The best weights: leap twice, rest half, tilt 1.4 times, cross a quarter (two moves), legato 1 (from 0);
    # pull is not searched here.
    target = dataclasses.replace(START, leap=2.0, rest=1.0, tilt=0.21, cross=0.75, legato=1.0)
    others = [name for name in ORDER if name != "legato"]

    def key(weights):
        return log_distance(weights, target, others) - abs(weights.legato - 1.0)

    found, moves, rounds = search(key, START, ORDER, rounds=4)
    assert found == target
    assert rounds == 3  # two rounds that moved, and one that moved nothing
    assert [(move.round, move.weight) for move in moves] == [
        (1, "leap"), (1, "rest"), (1, "tilt"), (1, "cross"), (1, "legato"), (2, "cross")]
    weights, now = START, key(START)
    for move in moves:  # each move changes one weight and raises the score
        assert getattr(weights, move.weight) == move.before
        after = dataclasses.replace(weights, **{move.weight: move.after})
        assert [name for name in ORDER if getattr(after, name) != getattr(weights, name)] == [move.weight]
        assert key(after) == move.score > now
        weights, now = after, move.score
    # A score that never rises moves nothing, and the search ends after one round.
    assert search(lambda weights: 0, START, ORDER, rounds=4) == (START, [], 1)
    # At most the rounds asked for.
    far = dataclasses.replace(START, leap=16.0)
    assert search(lambda weights: log_distance(weights, far, ["leap"]), START, ORDER, rounds=2)[0].leap == 4.0


def test_a_tie_in_right_notes_is_broken_by_the_links():
    few_links = Tally(notes=10, right=7, true_links=10, guessed_links=10, both_links=5)
    more_links = Tally(notes=10, right=7, true_links=10, guessed_links=10, both_links=6)
    more_right = Tally(notes=10, right=8, true_links=10, guessed_links=10, both_links=1)
    assert few_links.key < more_links.key < more_right.key
    # The links of a sum are those of its counts added up, not a mean of the sketches' scores.
    counts = [{"notes": 4, "right": 3, "true_links": 2, "guessed_links": 4, "both_links": 2, "other": 1},
              {"notes": 6, "right": 4, "true_links": 8, "guessed_links": 2, "both_links": 1, "other": 0}]
    summed = Tally.of(counts)
    assert (summed.notes, summed.right, summed.true_links, summed.guessed_links, summed.both_links) == (10, 7, 10, 6, 3)
    assert summed.other == 1
    assert summed.f1 == pytest.approx(2 * (3 / 6) * (3 / 10) / (3 / 6 + 3 / 10))
    assert (summed.accuracy, summed.link_f1) == (70.0, 37.5)
    # Two values of leap (0.5 and 2) place as many notes right; the one with more right links is taken.
    def key(weights):
        right = 7 if weights.leap in (0.5, 2.0) else 6
        return Tally(notes=10, right=right, true_links=10, guessed_links=10,
                     both_links=9 if weights.leap == 2.0 else 5).key

    found, moves, _ = search(key, START, ("leap",), rounds=1)
    assert found.leap == 2.0 and len(moves) == 1
    # A tie with the present value is no move.
    assert search(lambda weights: Tally(10, 7, 10, 10, 5).key, START, ("leap",), rounds=4)[1] == []


def test_leaving_a_term_out_is_scored_beside_the_whole():
    # Every term is best where it starts, but cross only does harm: the search halves it each round and never
    # reaches 0; leaving it out scores higher, so it is set to 0 and searched again from there. Pull, share and
    # split are fitted on scores of their own (with hints, at divisi 2), which here want them where they start.
    def key(weights):
        return -weights.cross - sum(abs(getattr(weights, name) - getattr(START, name))
                                    for name in ORDER if name != "cross")

    def with_hints(weights):
        return -abs(weights.pull - 2.0) - weights.cross

    def at_divisi_2(weights):
        return -abs(weights.share - START.share) - abs(weights.split - START.split)

    told = []
    fitted = fit_weights(key, with_hints, at_divisi_2, START, rounds=4, tell=told.append)
    assert set(LEFT_OUT) == set(ORDER) - {"enter", "spill"} and not {"pull", "share", "split"} & set(ORDER)
    assert [name for name, _ in fitted.table] == list(LEFT_OUT)
    assert dict(fitted.table) == {name: key(dataclasses.replace(fitted.weights, **{name: 0.0})) for name in LEFT_OUT}
    assert fitted.whole == key(fitted.weights) == 0
    assert fitted.dropped == ("cross",)
    assert fitted.weights == dataclasses.replace(START, cross=0.0, pull=2.0)
    assert fitted.rounds == 4 + 1  # four rounds that each halved cross; one from 0 that moved nothing
    assert [(move.weight, move.after) for move in fitted.moves] == [
        ("cross", 1.5), ("cross", 0.75), ("cross", 0.375), ("cross", 0.1875), ("pull", 2.0)]
    assert any("cross" in line for line in told)
    # A term whose absence scores no higher stays.
    fitted = fit_weights(lambda weights: -abs(weights.cross - 3.0), lambda weights: 0, lambda weights: 0, START,
                         rounds=4)
    assert fitted.dropped == () and fitted.weights == START and fitted.rounds == 1


def test_share_and_split_are_fitted_after_pull_by_the_score_at_divisi_2_alone():
    # Share and split act on tracks that may take two notes: the main score (divisi 1) would have them at 1.5 and
    # 0.75, the score at divisi 2 at 12 and 3. The main search never moves them, no row leaves them out, and
    # their own score decides, share before split in each pass.
    assert not {"share", "split"} & {*ORDER, *LEFT_OUT}

    def key(weights):
        return -abs(weights.share - 1.5) - abs(weights.split - 0.75) - abs(weights.leap - 2.0)

    def with_hints(weights):
        return -abs(weights.share - 0.75) - abs(weights.split - 0.75) - abs(weights.pull - 1.4)

    def at_divisi_2(weights):
        return (-abs(weights.share - 12.0) - abs(weights.split - 3.0) - abs(weights.leap - 0.5)
                - abs(weights.pull - 2.0))

    told = []
    fitted = fit_weights(key, with_hints, at_divisi_2, START, rounds=4, tell=told.append)
    assert fitted.weights == dataclasses.replace(START, leap=2.0, pull=1.4, share=12.0, split=3.0)
    assert [(move.weight, move.before, move.after) for move in fitted.moves] == [
        ("leap", 1.0, 2.0), ("pull", 1.0, 1.4), ("share", 6.0, 12.0), ("split", 6.0, 3.0)]
    assert [name for name, _ in fitted.table] == list(LEFT_OUT)
    assert any("divisi 2" in line and "share" in line for line in told)
    assert any("divisi 2" in line and "split" in line for line in told)
    # From the values they start at, by the same multipliers as pull, passes over the two until one moves
    # neither, eight at most.
    far = fit_weights(lambda weights: 0, lambda weights: 0, lambda weights: -abs(weights.split - 6.0 * 2 ** 9),
                      START, rounds=4)
    assert far.weights.split == 6.0 * 2 ** 8 and far.weights.share == START.share and len(far.moves) == 8
    both = fit_weights(lambda weights: 0, lambda weights: 0,
                       lambda weights: -abs(weights.share - 24.0) - abs(weights.split - 1.5), START, rounds=4)
    assert [(move.round, move.weight) for move in both.moves] == [(1, "share"), (1, "split"), (2, "share"),
                                                                  (2, "split")]


def test_a_share_at_which_two_shares_cost_a_spill_is_not_tried():
    # Taking one note off a track saves two shares at most: while two shares cost less than a spill (60 here), no
    # note with a seat goes to other on share's account. The score at divisi 2 would have share at 48; it stops at
    # 24, the last value whose double is below the spill, and says which it passed over.
    told = []
    fitted = fit_weights(lambda weights: 0, lambda weights: 0, lambda weights: -abs(weights.share - 48.0), START,
                         rounds=4, tell=told.append)
    assert fitted.weights.share == 24.0 and 2 * fitted.weights.share < START.spill
    assert [(move.weight, move.after) for move in fitted.moves] == [("share", 12.0), ("share", 24.0)]
    skipped = [line for line in told if "share 33.6" in line or "share 48" in line]
    assert len(skipped) == 2 and all("spill" in line for line in skipped)


def test_the_score_of_a_set_of_weights_is_what_the_sheet_counts_for_the_rules_engine(tmp_path):
    data, samples, splits = made_up(tmp_path)
    # The second violin above the first in the validation quartet, so that not every note is right.
    (data / "parts" / "quartets" / "sq2.mid").write_bytes(midi_of(
        [(name, channel, program, [(t, n, p + 12 * (name == "vn2")) for t, n, p in notes])
         for name, channel, program, notes in strings(QUARTET)]))
    weights, centres = load()
    for percent, divisi in ((0, 1), (25, 1), (0, 2)):
        sheet, _ = score(data, samples, splits, Options(set="val", divisi=divisi, hints=percent), ENGINES["rules"])
        with Measure(data, splits, workers=1) as measure:
            tally = measure(weights, centres, percent, divisi)
        sums = {key: sum(work[key] for work in sheet["works"]) for key in COUNTS}
        assert (tally.notes, tally.right, tally.true_links, tally.guessed_links, tally.both_links) == (
            sums["notes"], sums["right"], sums["true_links"], sums["guessed_links"], sums["both_links"])
        assert sums["right"] < sums["notes"] or percent  # (a quarter of the notes fixed leaves none wrong)


def fitted_on(tmp_path, workers, rounds=1):
    data, _, splits = made_up(tmp_path)
    (data / "parts" / "quartets" / "sq2.mid").write_bytes(midi_of(
        [(name, channel, program, [(t, n, p + 12 * (name == "vn2")) for t, n, p in notes])
         for name, channel, program, notes in strings(QUARTET)]))
    rules_file = tmp_path / "rules.json"
    rules_file.write_bytes(SHIPPED.read_bytes())
    fit(data, splits, rules_file, workers=workers, rounds=rounds, tell=lambda line: None)
    return data, splits, rules_file


def test_the_same_data_give_the_same_file_whatever_the_number_of_workers(tmp_path):
    written = {workers: fitted_on(tmp_path / f"workers-{workers}", workers)[2].read_bytes() for workers in (1, 3)}
    assert written[1] == written[3]
    data = json.loads(written[1])
    assert list(data) == ["weights", "centres", "fitted"]
    assert list(data["fitted"]) == ["centres_on", "weights_on", "variants", "notes", "right", "accuracy", "link_f1",
                                    "with_hints", "at_divisi_2", "rounds", "started_from"]
    assert list(data["fitted"]["at_divisi_2"]) == ["notes", "right", "accuracy"]
    assert data["fitted"]["started_from"] == json.loads(SHIPPED.read_bytes())["weights"]
    assert (data["fitted"]["centres_on"], data["fitted"]["weights_on"], data["fitted"]["variants"]) == (
        "train", "val", ["one", "two", "human"])
    assert list(data["fitted"]["with_hints"]) == ["percent", "notes", "right", "accuracy"]
    assert data["fitted"]["with_hints"]["percent"] == 2
    assert written[1].endswith(b"}\n") and b"\r" not in written[1] and str(tmp_path).encode() not in written[1]
    # The program reads it, and every weight has at most four significant digits.
    weights, centres = load(tmp_path / "workers-1" / "rules.json")
    assert all(float(f"{value:.4g}") == value for value in dataclasses.astuple(weights))
    assert centres == data["centres"]


def test_check_says_whether_the_record_holds(tmp_path, capsys):
    data, splits, rules_file = fitted_on(tmp_path, 1)
    folders = dict(data_dir=data, splits_file=put_splits(tmp_path, splits), rules_file=rules_file)
    written = rules_file.read_bytes()
    assert main(["--check", "--workers", "1"], **folders) == 0
    assert rules_file.read_bytes() == written  # it writes nothing
    changed = json.loads(written)
    changed["fitted"]["right"] += 1
    rules_file.write_text(json.dumps(changed), encoding="utf-8")
    capsys.readouterr()
    assert main(["--check", "--workers", "1"], **folders) == 1
    assert "not" in capsys.readouterr().out
    changed["fitted"] = None
    rules_file.write_text(json.dumps(changed), encoding="utf-8")
    assert main(["--check", "--workers", "1"], **folders) == 1


# --- the engine of the trained model --------------------------------------------------------------------------------


def a_copy_of_tiny(folder: Path) -> Path:
    """The program's test model and its description in a folder of their own, as a model the fit may write into."""
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(TINY, folder / "separator.onnx")
    shutil.copyfile(TINY.with_suffix(".json"), folder / "separator.json")
    return folder / "separator.onnx"


def test_fit_rules_caches_scores_by_the_fixed_notes_too(tmp_path, monkeypatch):
    # The engine of the trained model is scored with the network's scores of each sketch, which the notes fixed on it
    # change (the network is told of them). They are made once for each sketch and each set of fixed notes, in this
    # process, and given to the search: other weights or another divisi make none again; another share of fixed
    # notes does, and those scores are other.
    data, _, splits = made_up(tmp_path)
    tiny = program.load(TINY)
    made, given = [], []
    real_scores, real_decode = fit_rules.scores, fit_rules.decode

    def counted(model, prep, state):
        made.append(dict(state.manual))
        return real_scores(model, prep, state)

    def watched(prep, state, **settings):
        given.append((len(prep.notes), dict(state.manual), settings["scores"]))
        return real_decode(prep, state, **settings)

    monkeypatch.setattr(fit_rules, "scores", counted)
    monkeypatch.setattr(fit_rules, "decode", watched)
    weights, centres = load()
    with Measure(data, splits, workers=1, model=tiny) as measure:
        jobs = len(measure.jobs)
        measure(dataclasses.replace(weights, model=1.0, link=1.0), centres)
        assert len(made) == jobs and made == [{}] * jobs
        measure(dataclasses.replace(weights, model=2.0, link=0.5), centres)
        measure(dataclasses.replace(weights, model=1.0, link=1.0), centres, 0, 2)
        assert len(made) == jobs
        measure(dataclasses.replace(weights, model=1.0, link=1.0), centres, 25)
        assert len(made) == 2 * jobs and all(made[jobs:])
        measure(dataclasses.replace(weights, model=1.0, link=1.0), centres, 25, 2)
        assert len(made) == 2 * jobs
    # Each search was given the scores of its own sketch and fixed notes, which differ from those without them.
    plain = {(n, key) for n, manual, found in given if not manual for key in [found.instrument.tobytes()]}
    for n, manual, found in given:
        assert found.instrument.shape == (n, 5) and found.query.shape == (n, 0)
        if manual:
            assert (n, found.instrument.tobytes()) not in plain
    # Without a model the search is given none: the rules engine.
    given.clear()
    with Measure(data, splits, workers=1) as measure:
        measure(weights, centres)
    assert given and all(found is None for _, _, found in given) and len(made) == 2 * jobs


def test_the_model_engines_fit_starts_from_the_rules_with_the_networks_terms_and_writes_into_the_description(
        tmp_path, capsys):
    data, _, splits = made_up(tmp_path)
    (data / "parts" / "quartets" / "sq2.mid").write_bytes(midi_of(
        [(name, channel, program_, [(t, n, p + 12 * (name == "vn2")) for t, n, p in notes])
         for name, channel, program_, notes in strings(QUARTET)]))
    model_file = a_copy_of_tiny(tmp_path / "models")
    shipped_bytes = SHIPPED.read_bytes()
    before = json.loads(model_file.with_suffix(".json").read_text("utf-8"))
    assert before["weights"] is None and "fitted" not in before
    told = []
    written = fit_model(data, splits, model_file, SHIPPED, workers=1, rounds=1, tell=told.append)
    assert MODEL_ORDER[:2] == ("model", "link") and MODEL_LEFT_OUT[:2] == ("model", "link")
    assert set(MODEL_ORDER) == {"model", "link", *ORDER} - {"spill"}
    assert any(line.startswith("model ") for line in told) and any(line.startswith("link ") for line in told)
    described = json.loads(model_file.with_suffix(".json").read_text("utf-8"))
    assert described == written
    assert list(described) == [*before, "fitted"]  # the other fields as they were, the record last
    assert {key: described[key] for key in before if key not in ("weights", "centres")} == \
           {key: before[key] for key in before if key not in ("weights", "centres")}
    shipped = json.loads(SHIPPED.read_text("utf-8"))
    assert described["centres"] == shipped["centres"]
    started = {**{name: float(f"{value:.4g}") for name, value in shipped["weights"].items()}, "model": 1.0,
               "link": 1.0}
    assert described["fitted"]["started_from"] == started
    # the rules' spill, not searched, raised by the last pass alone (the record says how)
    passed = described["fitted"]["spill_pass"]
    assert passed["times"] == list(SPILL_TIMES) and passed["chosen"] in SPILL_TIMES
    assert described["weights"]["spill"] == float(f"{shipped['weights']['spill'] * passed['chosen']:.4g}")
    assert [row["times"] for row in passed["sweep"]] == list(SPILL_TIMES)
    assert {"other_at_divisi_2", "right", "accuracy", "link_f1", "at_divisi_2"} <= set(passed["sweep"][0])
    assert (described["fitted"]["weights_on"], described["fitted"]["variants"]) == ("val", ["one", "two", "human"])
    # The program reads the weights, and the record holds (with the command too; it writes nothing).
    program.forget()
    assert check(data, splits, SHIPPED, workers=1, tell=lambda line: None, model_file=model_file)
    folders = dict(data_dir=data, splits_file=put_splits(tmp_path, splits), rules_file=SHIPPED)
    text = model_file.with_suffix(".json").read_bytes()
    capsys.readouterr()
    assert main(["--engine", "model", "--model", str(model_file), "--check", "--workers", "1"], **folders) == 0
    assert "holds" in capsys.readouterr().out and model_file.with_suffix(".json").read_bytes() == text
    changed = {**described, "fitted": {**described["fitted"], "right": described["fitted"]["right"] + 1}}
    model_file.with_suffix(".json").write_text(json.dumps(changed), encoding="utf-8")
    assert main(["--engine", "model", "--model", str(model_file), "--check", "--workers", "1"], **folders) == 1
    # rules.json, which the fit starts from, is left as it was.
    assert SHIPPED.read_bytes() == shipped_bytes
    # The passes alone, from the weights the search found (which the description holds), take the code path of the
    # whole fit's end: on the same weights they write the same description.
    model_file.with_suffix(".json").write_bytes(text)
    program.forget()
    assert main(["--engine", "model", "--model", str(model_file), "--passes", "--workers", "1"], **folders) == 0
    assert model_file.with_suffix(".json").read_bytes() == text
    with pytest.raises(SystemExit):
        main(["--passes", "--workers", "1"], **folders)  # the engine of the model's only
    with pytest.raises(SystemExit):
        main(["--engine", "model", "--passes", "--check", "--workers", "1"], **folders)


def with_doubling(model_file: Path, threshold: float, **fields) -> bytes:
    """The model's description given a doubling threshold (and other fields), written as the fits write it."""
    described = {**json.loads(model_file.with_suffix(".json").read_text("utf-8")), **fields,
                 "doubling": {"threshold": threshold}}
    model_file.with_suffix(".json").write_bytes((json.dumps(described, ensure_ascii=False, indent=1) + "\n").encode())
    program.forget()
    return model_file.with_suffix(".json").read_bytes()


def test_a_fit_that_changes_the_model_engines_weights_takes_the_doubling_threshold_out(tmp_path, capsys):
    # The doubling threshold was chosen on the placements of the weights the description had: a fit that writes other
    # weights or centres takes it out and says so (the engine of the model then doubles by the rules' condition alone
    # until fit_doubling.py runs again); one that writes the same keeps it.
    data, _, splits = made_up(tmp_path)
    (data / "parts" / "quartets" / "sq2.mid").write_bytes(midi_of(
        [(name, channel, program_, [(t, n, p + 12 * (name == "vn2")) for t, n, p in notes])
         for name, channel, program_, notes in strings(QUARTET)]))
    model_file = a_copy_of_tiny(tmp_path / "models")
    with_doubling(model_file, 0.5)  # weights not fitted yet: the fit writes others
    told = []
    fit_model(data, splits, model_file, SHIPPED, workers=1, rounds=1, tell=told.append)
    described = json.loads(model_file.with_suffix(".json").read_text("utf-8"))
    assert "doubling" not in described and any("fit_doubling.py" in line for line in told)
    # The passes alone on the weights the fit wrote write the same weights: the threshold stays, nothing is said.
    kept = with_doubling(model_file, 0.5)
    told.clear()
    passes_only(data, splits, model_file, SHIPPED, workers=1, tell=told.append)
    assert model_file.with_suffix(".json").read_bytes() == kept
    assert not any("fit_doubling.py" in line for line in told)
    # Where the description's spill is not the one the last pass chooses (it sets spill anew, the other weights as they
    # are), it writes another weight: out.
    with_doubling(model_file, 0.5, weights={**described["weights"], "spill": 999.0})
    told.clear()
    passes_only(data, splits, model_file, SHIPPED, workers=1, tell=told.append)
    after = json.loads(model_file.with_suffix(".json").read_text("utf-8"))
    assert after["weights"] == described["weights"] and "doubling" not in after
    assert any("fit_doubling.py" in line for line in told)
    # The check writes nothing.
    kept = with_doubling(model_file, 0.5)
    folders = dict(data_dir=data, splits_file=put_splits(tmp_path, splits), rules_file=SHIPPED)
    main(["--engine", "model", "--model", str(model_file), "--check", "--workers", "1"], **folders)
    assert model_file.with_suffix(".json").read_bytes() == kept
    capsys.readouterr()
    program.forget()


def test_the_model_engines_search_leaves_spill_where_the_rules_have_it():
    # "Other" is for a note that fits nowhere: the engine of the model must not buy notes right by sending notes that a
    # track could take to other, so its search never moves spill, though its score would have it lower. The network's
    # terms and the other weights move as the score asks.
    began = dataclasses.replace(START, model=1.0, link=1.0)

    def key(weights):
        return -weights.spill - abs(weights.model - 2.0) - abs(weights.leap - 2.0)

    fitted = fit_weights(key, lambda weights: 0, lambda weights: 0, began, rounds=4, order=MODEL_ORDER,
                         left_out=MODEL_LEFT_OUT)
    assert fitted.weights == dataclasses.replace(began, model=2.0, leap=2.0)
    assert not any(move.weight == "spill" for move in fitted.moves)


# --- the crossing weights of the engine of the model: the rules engine's ---------------------------------------------


def a_validation_quartet_with_a_crossing(tmp_path):
    """The made-up corpus, the second violin of its validation quartet above the first (so that not every note is
    right)."""
    data, _, splits = made_up(tmp_path)
    (data / "parts" / "quartets" / "sq2.mid").write_bytes(midi_of(
        [(name, channel, program_, [(t, n, p + 12 * (name == "vn2")) for t, n, p in notes])
         for name, channel, program_, notes in strings(QUARTET)]))
    return data, splits


SEARCHED = {"cross": 0.123, "cross_step": 7.0}  # what the made-up search finds for the crossing weights
CROSSING_OF_THE_RULES = {"cross": 5.5, "cross_step": 0.25}  # those of a rules file other than the shipped one


def searching_crossing(monkeypatch, found=None):
    """The fit's search made to find SEARCHED for the crossing weights, every other weight as it finds it; `found`
    hears "search" and the weights it found, when it has run."""
    real = fit_rules.fit_weights

    def searched(*args, **kwargs):
        fitted = real(*args, **kwargs)
        fitted = dataclasses.replace(fitted, weights=dataclasses.replace(fitted.weights, **SEARCHED))
        if found is not None:
            found.append(("search", fitted.weights))
        return fitted

    monkeypatch.setattr(fit_rules, "fit_weights", searched)


def rules_with_another_crossing(folder: Path) -> Path:
    """A rules file whose crossing weights are CROSSING_OF_THE_RULES, the rest the shipped file's."""
    folder.mkdir(parents=True, exist_ok=True)
    shipped = json.loads(SHIPPED.read_text("utf-8"))
    path = folder / "rules.json"
    path.write_text(json.dumps({**shipped, "weights": {**shipped["weights"], **CROSSING_OF_THE_RULES}}), encoding="utf-8")
    return path


def as_the_fits_write(described: dict) -> bytes:
    return (json.dumps(described, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


def test_the_model_engines_crossing_weights_are_the_rules_engines_whatever_the_search_found(tmp_path, monkeypatch):
    # By the owner's decision: after the search and before the last pass, cross and cross_step are set to the rules
    # engine's, read from the rules file; every other weight stays as the search found it, and the last pass (spill
    # alone) runs on those weights. The record says what the search found for the two, beside the last pass's.
    data, splits = a_validation_quartet_with_a_crossing(tmp_path)
    model_file = a_copy_of_tiny(tmp_path / "models")
    rules_file = rules_with_another_crossing(tmp_path / "rules")
    events = []
    searching_crossing(monkeypatch, events)
    real_crossing, real_spill = fit_rules.take_crossing, fit_rules.raise_spill

    def crossing(weights, rules_weights):
        events.append(("crossing", weights))
        return real_crossing(weights, rules_weights)

    def last_pass(key_1, key_2, weights, **settings):
        events.append(("last pass", weights))
        return real_spill(key_1, key_2, weights, **settings)

    monkeypatch.setattr(fit_rules, "take_crossing", crossing)
    monkeypatch.setattr(fit_rules, "raise_spill", last_pass)
    written = fit_model(data, splits, model_file, rules_file, workers=1, rounds=1, tell=lambda line: None)
    assert CROSSING == ("cross", "cross_step")
    rules_weights, _ = load(rules_file)
    assert [event for event, _ in events] == ["search", "crossing", "last pass"]
    (_, found), (_, given), (_, passed) = events
    assert given == found  # the crossing is given what the search found
    assert passed == dataclasses.replace(found, **CROSSING_OF_THE_RULES, spill=rules_weights.spill)
    weights = Weights(**written["weights"])
    assert weights == dataclasses.replace(found, **CROSSING_OF_THE_RULES, spill=weights.spill)
    assert {name: written["weights"][name] for name in CROSSING} == CROSSING_OF_THE_RULES
    record = written["fitted"]
    assert list(record)[-3:] == ["started_from", "crossing", "spill_pass"]
    assert record["crossing"]["searched"] == SEARCHED and record["crossing"]["used"] == CROSSING_OF_THE_RULES
    assert "owner" in record["crossing"]["why"] and "rules" in record["crossing"]["why"]
    # The rules file is only read.
    assert load(rules_file)[0] == rules_weights


def test_the_passes_alone_write_what_the_whole_fit_writes_and_again_change_nothing(tmp_path, monkeypatch, capsys):
    # The search is deterministic and its result is in the description: the weights, with the crossing weights it found
    # in the record once the crossing was taken (and the spill it began from, the rules'). So the passes alone (the
    # crossing, then the last pass) bring a description up as the whole fit would write it from scratch.
    data, splits = a_validation_quartet_with_a_crossing(tmp_path)
    model_file = a_copy_of_tiny(tmp_path / "models")
    rules_file = rules_with_another_crossing(tmp_path / "rules")
    searching_crossing(monkeypatch)
    fit_model(data, splits, model_file, rules_file, workers=1, rounds=1, tell=lambda line: None)
    described = model_file.with_suffix(".json")
    whole = described.read_bytes()
    folders = dict(data_dir=data, splits_file=put_splits(tmp_path, splits), rules_file=rules_file)
    passes = ["--engine", "model", "--model", str(model_file), "--passes", "--workers", "1"]
    # As a fit wrote it before it took the crossing: the search's crossing weights among the weights, another spill,
    # no record of the crossing.
    data_whole = json.loads(whole)
    assert data_whole["weights"]["spill"] != 999.0
    described.write_bytes(as_the_fits_write({
        **data_whole, "weights": {**data_whole["weights"], **SEARCHED, "spill": 999.0},
        "fitted": {key: value for key, value in data_whole["fitted"].items() if key != "crossing"}}))
    program.forget()
    assert main(passes, **folders) == 0
    assert described.read_bytes() == whole
    # Twice: nothing changes (what the search found for the crossing is read from the record, not from the weights).
    program.forget()
    assert main(passes, **folders) == 0
    assert described.read_bytes() == whole
    # The check writes nothing, and the record holds.
    program.forget()
    capsys.readouterr()
    assert main(["--engine", "model", "--model", str(model_file), "--check", "--workers", "1"], **folders) == 0
    assert "holds" in capsys.readouterr().out and described.read_bytes() == whole
    program.forget()


def test_the_passes_alone_refuse_a_description_whose_search_began_elsewhere_than_the_whole_fit_would(tmp_path, capsys):
    # The passes alone stand for the end of the whole fit only where its search began where the whole fit would begin
    # today: from the rules file's weights (the network's terms at 1) and centres. Else a sentence, and nothing written.
    data, splits = a_validation_quartet_with_a_crossing(tmp_path)
    model_file = a_copy_of_tiny(tmp_path / "models")
    fit_model(data, splits, model_file, SHIPPED, workers=1, rounds=1, tell=lambda line: None)
    described = model_file.with_suffix(".json")
    whole = described.read_bytes()
    passes = ["--engine", "model", "--model", str(model_file), "--passes", "--workers", "1"]
    other_rules = rules_with_another_crossing(tmp_path / "rules")
    capsys.readouterr()
    assert main(passes, data_dir=data, splits_file=put_splits(tmp_path, splits), rules_file=other_rules) == 1
    assert "whole fit" in capsys.readouterr().out and described.read_bytes() == whole
    with pytest.raises(Unusable):
        passes_only(data, splits, model_file, other_rules, workers=1, tell=lambda line: None)
    # The centres too.
    moved = as_the_fits_write({**json.loads(whole), "centres": {**json.loads(whole)["centres"], "va": 59.0}})
    described.write_bytes(moved)
    program.forget()
    with pytest.raises(Unusable):
        passes_only(data, splits, model_file, SHIPPED, workers=1, tell=lambda line: None)
    assert described.read_bytes() == moved
    program.forget()


def sweep_keys(others, rights=None, notes=1000):
    """The scores at divisi 1 and at divisi 2 of a made-up Measure, by spill: the notes put on other at divisi 2
    (`others`), the notes right (`rights`, at divisi 2; 900 everywhere else)."""
    def key(divisi):
        def scored(weights):
            right = (rights or {}).get(weights.spill, 900) if divisi == 2 else 900
            return Tally(notes=notes, right=right, true_links=100, guessed_links=100, both_links=90,
                         other=others[weights.spill] if divisi == 2 else 0)
        return scored
    return key(1), key(2)


SWEPT = {60.0: 500, 90.0: 300, 120.0: 200, 180.0: 120, 240.0: 100, 360.0: 95, 480.0: 94, 720.0: 94, 960.0: 94}


def test_the_last_pass_raises_spill_to_the_smallest_times_within_the_rules_count_or_near_the_fewest():
    # Spill alone, times 1 to 16 (the other weights as fitted): the smallest times whose count of notes on other at
    # divisi 2 is no more than the rules' count, or than 1.1 times the fewest the sweep reaches, whichever is more.
    weights = dataclasses.replace(START, spill=60.0, model=4.0, link=1.0)
    asked = []
    at_1, at_2 = sweep_keys(SWEPT)

    def watched(key):
        def scored(tried):
            asked.append(tried)
            return key(tried)
        return scored

    found = raise_spill(watched(at_1), watched(at_2), weights, rules_other=70)
    assert SPILL_TIMES == (1, 1.5, 2, 3, 4, 6, 8, 12, 16)
    assert all(dataclasses.replace(tried, spill=60.0) == weights for tried in asked)  # spill alone moves
    assert found.refused is None and found.times == 4 and found.weights == dataclasses.replace(weights, spill=240.0)
    record = found.record
    assert (record["chosen"], record["rules_other_at_divisi_2"]) == (4, 70)
    assert [(row["times"], row["spill"], row["other_at_divisi_2"]) for row in record["sweep"]] == [
        (times, 60.0 * times, SWEPT[60.0 * times]) for times in SPILL_TIMES]
    assert record["sweep"][0]["at_divisi_2"] == {"right": 900, "accuracy": 90.0, "link_f1": 90.0}
    # where the rules leave more than that on other, the smallest within the rules' count
    assert raise_spill(at_1, at_2, weights, rules_other=150).times == 3
    # and where no times does better than the first, the first
    assert raise_spill(*sweep_keys(dict.fromkeys(SWEPT, 80)), weights, rules_other=0).times == 1


def test_the_last_pass_writes_nothing_when_the_spill_it_would_choose_costs_accuracy(tmp_path, monkeypatch, capsys):
    # The spill chosen may cost no more than 0.2 points of the pooled accuracy, at divisi 1 or at divisi 2, against
    # the fitted one; else nothing is chosen and the sentence says why.
    weights = dataclasses.replace(START, spill=60.0, model=4.0, link=1.0)
    assert SPILL_GUARD == 0.2
    dearer = {spill: 897 if spill >= 240 else 900 for spill in SWEPT}  # 0.3 points fewer from times 4 on
    found = raise_spill(*sweep_keys(SWEPT, dearer), weights, rules_other=70)
    assert found.times is None and found.weights is None
    assert "0.30 points" in found.refused and "divisi 2" in found.refused and "nothing" in found.refused
    assert [row["other_at_divisi_2"] for row in found.record["sweep"]] == list(SWEPT.values())  # the table, still
    within = {spill: 898 if spill >= 240 else 900 for spill in SWEPT}  # 0.2 points: within
    assert raise_spill(*sweep_keys(SWEPT, within), weights, rules_other=70).times == 4
    # The command: the sentence, exit status 1, the description as it was.
    data, _, splits = made_up(tmp_path)
    model_file = a_copy_of_tiny(tmp_path / "models")
    before = model_file.with_suffix(".json").read_bytes()
    monkeypatch.setattr(fit_rules, "SPILL_GUARD", -1.0)  # any spill costs too much
    folders = dict(data_dir=data, splits_file=put_splits(tmp_path, splits), rules_file=SHIPPED)
    assert main(["--engine", "model", "--model", str(model_file), "--rounds", "1", "--workers", "1"], **folders) == 1
    assert "nothing is written" in capsys.readouterr().out
    assert model_file.with_suffix(".json").read_bytes() == before


def test_a_model_the_program_cannot_read_is_said_and_nothing_is_written(tmp_path, capsys):
    data, _, splits = made_up(tmp_path)
    folders = dict(data_dir=data, splits_file=put_splits(tmp_path, splits), rules_file=SHIPPED)
    assert main(["--engine", "model", "--model", str(tmp_path / "none.onnx"), "--workers", "1"], **folders) == 1
    assert "cannot be used" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(["--model", str(TINY), "--workers", "1"], **folders)  # a model is for the engine of the model only


def test_the_score_of_a_set_of_weights_is_what_the_sheet_counts_for_the_model_engine(tmp_path, monkeypatch):
    # The engine of the model on the sheet is the program's (its model's description weighs its search); the fit's
    # score of the same weights, with the same model, counts what the sheet counts, with hints and at divisi 2 too.
    data, samples, splits = made_up(tmp_path)
    (data / "parts" / "quartets" / "sq2.mid").write_bytes(midi_of(
        [(name, channel, program_, [(t, n, p + 12 * (name == "vn2")) for t, n, p in notes])
         for name, channel, program_, notes in strings(QUARTET)]))
    model_file = a_copy_of_tiny(tmp_path / "models")
    rules_weights, centres = load()
    weights = dataclasses.replace(rules_weights, model=1.3, link=0.8)
    described = json.loads(model_file.with_suffix(".json").read_text("utf-8"))
    model_file.with_suffix(".json").write_text(json.dumps({**described, "weights": dataclasses.asdict(weights),
                                                           "centres": centres}), encoding="utf-8")
    monkeypatch.setattr(program, "MODEL_FILE", model_file)
    program.forget()
    assert program.program_engine() == ("model", None)
    for percent, divisi in ((0, 1), (25, 1), (0, 2)):
        sheet, _ = score(data, samples, splits, Options(set="val", divisi=divisi, hints=percent), ENGINES["model"])
        with Measure(data, splits, workers=1, model=program.load(model_file)) as measure:
            tally = measure(weights, centres, percent, divisi)
        sums = {key: sum(work[key] for work in sheet["works"]) for key in COUNTS}
        assert (tally.notes, tally.right, tally.true_links, tally.guessed_links, tally.both_links) == (
            sums["notes"], sums["right"], sums["true_links"], sums["guessed_links"], sums["both_links"]), percent
    program.forget()


def test_a_model_that_fails_while_scoring_a_sketch_stops_the_fit():
    # The fits score the sketches with the model themselves (`scored`; fit_doubling.py too): a failure of the session
    # is raised, never measured as the rules'.
    from test_baselines import failing_model, four_part_sketch

    doc, truth, _ = four_part_sketch()
    formation = ("vn1", "vn2", "va", "vc")
    state = fit_rules.program_state(doc, formation, 1)
    sketch = fit_rules._Sketch(doc, formation, fit_rules.prepared(doc, state), state.targets, {}, truth, {})
    with pytest.raises(program.Failed):
        fit_rules.scored(failing_model(), sketch, {})
