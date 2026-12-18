"""The engine's trained model: read once with ONNX Runtime on the CPU, a piece scored with it window by window, the
same to the bit every time; and when it cannot be read (missing, broken, of another input, no ONNX Runtime) the
problem is said and the rules render. The tests use a tiny untrained model made by the research side's export
(tests/fixtures/), never the trained one, but for a few tests of the trained one itself: that it is there and scores
a sample and 60,000 notes in time, and that notes deleted by hand leave the others where they are in the file without
them. A note fixed by hand onto no string track is not read: the others are scored as in the file without it. Where
ONNX Runtime cannot be imported the tests that run a network are skipped (helpers.needs_runtime), and what the program
does without it is tested still."""

import hashlib
import json
import logging
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from helpers import (NO_RUNTIME, RULES_FILE, ROOT, TINY, Failing, changed_description, copy_of_tiny, in_time,
                     make_midi, needs_runtime, runtime_gauge, without_notes)
from strings_separator.midi_io import parse_midi
from strings_separator.project import TargetState, default_state
from strings_separator.separate import auto_targets, model, model_problem, program_engine, separate
from strings_separator.separate.auto import NoSafeEnsemble
from strings_separator.separate.features import CANDIDATES, FEATURES, FEATURES_VERSION, WINDOW, features, spans
from strings_separator.separate.model import FAR, ModelProblem, Scores, load, scores
from strings_separator.separate.prepare import prepared
from strings_separator.separate.rules import Weights

QUARTET = ("vn1", "vn2", "va", "vc")


@pytest.fixture(autouse=True)
def _nothing_remembered():
    """Each test reads its model afresh, and leaves nothing it read behind."""
    model.forget()
    yield
    model.forget()


def piece(notes_per_track=12, tracks=2):
    """A file of `tracks` tracks, each playing quarter notes on pitches of its own register."""
    return parse_midi(make_midi([{"name": f"Track {k}", "notes": [(beat * 0.5, 0.5, 76 - 9 * k + (beat * 5) % 7, 80)
                                                                for beat in range(notes_per_track)]}
                                 for k in range(tracks)]))


def state_of(doc, instruments=QUARTET):
    return replace(default_state(doc), targets=tuple(TargetState(f"t{k}", instrument)
                                                     for k, instrument in enumerate(instruments, 1)))


def scored(doc, found=None, instruments=QUARTET):
    state = state_of(doc, instruments)
    return scores(found if found is not None else load(TINY), prepared(doc, state), state)


def arrays(found: Scores) -> list[np.ndarray]:
    return [found.instrument, found.query, found.key, found.start, found.candidates]


def digest(found: Scores) -> str:
    sha = hashlib.sha256()
    for array in arrays(found):
        sha.update(str(array.dtype).encode() + str(array.shape).encode())
        sha.update(np.ascontiguousarray(array).tobytes())
    return sha.hexdigest()


def on_the_grid(values: np.ndarray) -> bool:
    return bool(np.all(np.abs(values * 10_000 - np.round(values * 10_000)) < 1e-6))


@needs_runtime
def test_the_tiny_model_loads_with_its_description():
    found = load(TINY)
    assert isinstance(found, model.Model)
    assert found.description["features_version"] == FEATURES_VERSION
    assert (found.description["candidates"], found.description["window"]) == (CANDIDATES, WINDOW)
    assert load(TINY) is found  # read once a process
    assert TINY.stat().st_size < 64 * 1024 and TINY.with_suffix(".json").is_file()


@needs_runtime
def test_scores_are_minus_log_probabilities_on_a_grid_never_below_zero():
    doc = piece(notes_per_track=40)  # 80 notes: some with all their candidates in the piece
    state = state_of(doc)
    prep = prepared(doc, state)
    found = scores(load(TINY), prep, state)
    n = len(prep.notes)
    assert found.instrument.shape == (n, 5) and found.start.shape == (n,) and found.candidates.shape == (n, CANDIDATES)
    assert found.query.shape == found.key.shape and found.query.shape[0] == n
    # The instruments: -log sigmoid of the calibrated logit the graph gives, in the order of STRINGS.
    session = load(TINY).session
    logit, query, key, start = session.run(None, {"features": features(prep, state)[None]})
    assert np.array_equal(found.instrument, np.round(np.logaddexp(0.0, -logit[0].astype(np.float64)), 4))
    assert np.array_equal(found.query, query[0]) and np.array_equal(found.key, key[0])
    # The links: a softmax over the candidates before the note and the start; p sums to 1 (to the grid's rounding).
    for x in range(n):
        there = [a for a in range(x) if x - 1 - a < CANDIDATES]
        p = np.exp(-np.array([found.link(a, x) for a in there] + [found.start[x]]))
        assert p.sum() == pytest.approx(1.0, abs=1e-4 * (len(there) + 1))
        dots = [float(np.dot(query[0, x].astype(np.float64), key[0, a].astype(np.float64))) for a in there]
        logits = np.array([*dots, float(start[0, x])])
        expected = np.logaddexp.reduce(logits) - logits
        assert np.allclose([*(found.link(a, x) for a in there), found.start[x]], expected, rtol=0, atol=1.5e-4)
    # The first note has no candidate: it starts its part, surely; a note never links to itself or a later one.
    assert found.start[0] == 0.0 and found.link(0, 0) == FAR and found.link(5, 3) == FAR
    assert found.link(0, CANDIDATES + 1) == FAR  # too far before
    assert found.link(1, CANDIDATES + 1) == found.candidates[CANDIDATES + 1, CANDIDATES - 1]
    # -log p is never below 0 (by construction), on a grid of 1e-4, and never above FAR.
    for values in (found.instrument, found.start, found.candidates):
        assert values.dtype == np.float64 and on_the_grid(values)
        assert values.min() >= 0 and values.max() <= FAR
    assert np.all(found.candidates[0] == FAR) and np.all(found.candidates[3, 3:] == FAR)


@needs_runtime
def test_scores_are_the_same_twice_and_in_two_processes(tmp_path):
    doc = piece(notes_per_track=1500, tracks=3)  # 4,500 notes: three windows
    first = digest(scored(doc))
    model.forget()
    assert digest(scored(doc)) == first
    source = tmp_path / "piece.mid"
    source.write_bytes(make_midi([{"name": f"Track {k}", "notes": [(beat * 0.5, 0.5, 76 - 9 * k + (beat * 5) % 7, 80)
                                                                 for beat in range(1500)]} for k in range(3)]))
    code = ("import sys; sys.path.insert(0, sys.argv[1]); from pathlib import Path; "
            "import test_model as t; from strings_separator.midi_io import parse_midi; "
            "print(t.digest(t.scored(parse_midi(Path(sys.argv[2]).read_bytes()))))")
    done = subprocess.run([sys.executable, "-c", code, str(Path(__file__).parent), str(source)], capture_output=True,
                          text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == first


@needs_runtime
def test_a_long_piece_is_scored_window_by_window_as_training_cuts_it():
    doc = piece(notes_per_track=1700, tracks=3)  # 5,100 notes
    state = state_of(doc)
    prep = prepared(doc, state)
    x = features(prep, state)
    loaded = load(TINY)
    given = []

    class Watching:
        """The session, keeping the windows it is given."""

        def run(self, names, feeds):
            given.append(feeds["features"])
            return loaded.session.run(names, feeds)

    found = scores(replace(loaded, session=Watching()), prep, state)
    cut = spans(len(x))
    assert len(cut) == 3 and [window.shape for window in given] == [(1, end - begin, len(FEATURES))
                                                                    for begin, end, _, _ in cut]
    assert all(np.array_equal(window[0], x[begin:end]) for window, (begin, end, _, _) in zip(given, cut))
    # Each note's numbers are those of the window where it is inner, its candidates' keys from the same window.
    # (A window run alone as a piece of its own: its inner notes have all their candidates in it.)
    for begin, end, inner_begin, inner_end in cut:
        alone = model.scores_of(loaded, x[begin:end])
        inner = slice(inner_begin - begin, inner_end - begin)
        assert np.array_equal(found.instrument[inner_begin:inner_end], alone.instrument[inner])
        assert np.array_equal(found.start[inner_begin:inner_end], alone.start[inner])
        assert np.array_equal(found.candidates[inner_begin:inner_end], alone.candidates[inner])
        assert np.array_equal(found.key[inner_begin:inner_end], alone.key[inner])


MOZART = ROOT / "samples" / "sketches" / "mozart-k525-2.one.mid"
FIVE = ("vn1", "vn2", "va", "vc", "other")


def a_piece_taken_from(path, instruments=FIVE):
    """A sample sketch, the state it opens with given a target for each instrument (t1, t2, ...), and the ids of its
    notes in the order of `Prepared.notes`."""
    doc = parse_midi(path.read_bytes())
    state = state_of(doc, instruments)
    return doc, state, [note.id for note in prepared(doc, state).notes]


def assert_read_as_without(trained, doc, state, gone):
    """The notes `gone` are fixed in `state` onto no string track: the network reads none of them, and gives every
    other note the scores it gives it in the document without them (its instruments, its start, its query and key,
    and its link from every other note), the candidates counted among the notes it read. Returns the scores, the notes
    that stay (indices into `Prepared.notes`) and their places among the notes read, and the document without the
    notes `gone` (with the new ids of the others) and its state."""
    prep = prepared(doc, state)
    found = scores(trained, prep, state)
    alone, names = without_notes(doc, gone)
    left = replace(state_of(alone, [target.instrument for target in state.targets]),
                   manual={names[id]: on for id, on in state.manual.items() if id not in gone})
    prep_alone = prepared(alone, left)
    plain = scores(trained, prep_alone, left)
    index = {note.id: i for i, note in enumerate(prep_alone.notes)}
    kept = [x for x, note in enumerate(prep.notes) if note.id not in gone]
    out = [x for x, note in enumerate(prep.notes) if note.id in gone]
    there = [index[names[prep.notes[x].id]] for x in kept]
    assert len(out) == len(gone) and len(there) == len(prep_alone.notes)
    assert found.order[kept].tolist() == there and found.order[out].tolist() == [-1] * len(out)
    assert np.array_equal(plain.order, np.arange(len(prep_alone.notes)))
    for name in ("instrument", "start", "candidates", "query", "key"):
        assert np.array_equal(getattr(found, name)[kept], getattr(plain, name)[there]), name
    # What a note the network did not read gets: the least likely of everything, and no query or key.
    assert np.all(found.instrument[out] == FAR) and np.all(found.start[out] == FAR)
    assert np.all(found.candidates[out] == FAR) and not found.query[out].any() and not found.key[out].any()
    by_place = {place: x for x, place in zip(kept, there)}
    for x, place in zip(kept, there):
        for near in range(max(0, place - CANDIDATES - 3), min(len(there), place + 3)):
            a = by_place[near]
            assert found.link(a, x) == plain.link(near, place), (a, x)
            assert found.candidate(a, x) == plain.candidate(near, place)
        for a in out[:20]:
            assert found.link(a, x) == FAR and found.link(x, a) == FAR and found.candidate(a, x) is None
    return found, kept, there, names, alone, left


@needs_runtime
def test_a_note_deleted_by_hand_or_put_on_other_only_is_not_read_and_the_others_score_as_in_the_file_without_it(
        tmp_path, monkeypatch):
    # A person deletes a stray note so that it does not exist: the network reads the piece without it, and without a
    # note put on other alone, and the notes round them are scored and placed as in the file without them. With the
    # tiny model weighed in heavily, so that its scores decide.
    tiny = load(TINY)
    doc, state, ids = a_piece_taken_from(MOZART)
    other = state.targets[-1].id
    for manual in ({id: () for id in ids[11::80]}, {id: (other,) for id in ids[5::60]},
                   {**{id: () for id in ids[3::90]}, **{id: (other,) for id in ids[40::90]}}):
        assert_read_as_without(tiny, doc, replace(state, manual=manual), set(manual))
    # So many notes in a row left out that notes more than CANDIDATES notes apart in the piece become one another's
    # candidates in what the network reads: the place is counted among the notes read.
    run = {id: () for id in ids[600:660]}
    found, *_ = assert_read_as_without(tiny, doc, replace(state, manual=run), set(run))
    crossing = [(a, x) for x in range(660, 720) for a in range(x - 120, x)
                if x - 1 - a >= CANDIDATES and found.candidate(a, x) is not None]
    assert len(crossing) > 1000 and all(found.link(a, x) < FAR for a, x in crossing)
    # And the placement: every other note where the engine of the model puts it in the file without those notes.
    weighed = replace(load(copy_of_tiny(tmp_path / "weighed")), weights=replace(Weights(**RULES_FILE["weights"]),
                                                                                  model=4.0, link=4.0))
    monkeypatch.setattr(model, "usable", lambda: weighed)
    for manual in ({id: () for id in ids[11::80]}, {id: (other,) for id in ids[5::60]}, run):
        fixed = replace(state, manual=manual)
        _, kept, _, names, alone, left = assert_read_as_without(weighed, doc, fixed, set(manual))
        found, plain = separate(doc, fixed, engine="model"), separate(alone, left, engine="model")
        assert found.engine == plain.engine == "model"
        assert {names[id]: where for id, where in found.placement.items() if id not in manual} == plain.placement
        assert all(found.placement[id] == manual[id] for id in manual)  # deleted: nowhere; on other: on other


@needs_runtime
def test_a_note_fixed_on_a_string_track_is_read_also_when_it_is_on_other_too():
    tiny = load(TINY)
    doc, state, ids = a_piece_taken_from(MOZART)
    prep = prepared(doc, state)
    other = state.targets[-1].id
    fixed = {id: ("t1", other) if k % 2 else ("t3",) for k, id in enumerate(ids[9::70])}
    both = scores(tiny, prep, replace(state, manual=fixed))
    strings_only = {id: tuple(t for t in on if t != other) for id, on in fixed.items()}
    alone = scores(tiny, prep, replace(state, manual=strings_only))
    assert np.array_equal(both.order, np.arange(len(ids)))
    for name in ("instrument", "start", "candidates", "query", "key", "order"):
        assert np.array_equal(getattr(both, name), getattr(alone, name)), name


@needs_runtime
def test_without_such_notes_the_scores_are_those_of_every_note_to_the_bit():
    # With no note fixed by hand onto no string track the network reads every note of the piece: the scores are those
    # of the input of the whole piece (`scores_of`), each note's place its own.
    tiny = load(TINY)
    doc, state, ids = a_piece_taken_from(MOZART)
    prep = prepared(doc, state)
    for manual in ({}, {id: ("t2",) for id in ids[4::50]}):
        fixed = replace(state, manual=manual)
        found, whole = scores(tiny, prep, fixed), model.scores_of(tiny, features(prep, fixed))
        assert np.array_equal(found.order, np.arange(len(ids))) and np.array_equal(whole.order, found.order)
        for name in ("instrument", "start", "candidates", "query", "key"):
            assert np.array_equal(getattr(found, name), getattr(whole, name)), name
        assert all(found.candidate(a, x) == (x - 1 - a if 0 <= x - 1 - a < CANDIDATES else None)
                   for x in range(0, len(ids), 7) for a in range(max(0, x - 60), min(len(ids), x + 3)))


@needs_runtime
def test_notes_deleted_by_hand_leave_the_others_where_they_are_in_the_file_without_them():
    # Twenty notes of a sample sketch deleted by hand: every other note is placed as in the file without them, by the
    # rules and by the program's own model.
    doc, state, ids = a_piece_taken_from(MOZART, QUARTET)
    deleted = {id: () for id in ids[41::82][:20]}
    assert len(deleted) == 20
    alone, names = without_notes(doc, set(deleted))
    left = state_of(alone)
    for engine in ("rules", "model"):
        found = separate(doc, replace(state, manual=deleted), engine=engine)
        plain = separate(alone, left, engine=engine)
        assert found.engine == plain.engine == engine
        assert {names[id]: where for id, where in found.placement.items() if id not in deleted} == plain.placement
        assert all(found.placement[id] == () for id in deleted)


def sixty_thousand():
    """A piece of 60,000 notes (four tracks of quarter notes), the state it is scored with, and its notes prepared."""
    doc = piece(notes_per_track=15_000, tracks=4)
    state = state_of(doc)
    prep = prepared(doc, state)
    assert len(prep.notes) == 60_000
    return state, prep


def assert_scores_of_sixty_thousand(found):
    assert found.instrument.shape == (60_000, 5) and found.candidates.shape == (60_000, CANDIDATES)
    assert found.start.shape == (60_000,) and np.array_equal(found.order, np.arange(60_000))
    for values in (found.instrument, found.start, found.candidates):
        assert on_the_grid(values) and values.min() >= 0 and values.max() <= FAR


@needs_runtime
def test_scoring_goes_through_the_windows_with_no_note_one_note_and_sixty_thousand():
    # (How long the program's own model takes for 60,000 notes is the next test's: the tiny model is no measure of it.)
    nothing = scored(parse_midi(make_midi([{"name": "Empty", "notes": []}])))
    assert [array.shape[0] for array in arrays(nothing)] == [0] * 5
    assert nothing.instrument.shape == (0, 5) and nothing.candidates.shape == (0, CANDIDATES)
    one = scored(parse_midi(make_midi([{"name": "One", "notes": [(0, 1, 60, 80)]}])))
    assert one.instrument.shape == (1, 5) and one.start.tolist() == [0.0] and one.link(0, 0) == FAR
    state, prep = sixty_thousand()
    assert_scores_of_sixty_thousand(scores(load(TINY), prep, state))


# Its limit (helpers.in_time), measured on 2026-12-17 in the balanced power mode (its file alone three times, all the
# tests three times): the scoring 6.77 to 7.24 s. R_max = 7.236 / 0.1094 = 66.2 (its slowest over the runtime gauge's
# fastest; that gauge read 0.109 to 0.117 s). H 4 (the old 60 s over the slowest seen before, about 6 s, is 10; at most
# 4). 4 × 66.2 = 264.6: 270. Tenfold: 270 / (6.896 / 0.1171) = 4.6.
SIXTY_THOUSAND_TIMES = 270


@needs_runtime
def test_the_programs_own_model_scores_sixty_thousand_notes_in_time():
    # The program's own model (hidden 256, two layers, one thread) scoring these 60,000 notes, against ONNX Runtime
    # running the tiny model: it still says when scoring grows out of proportion to the notes (a cost that grows faster
    # than they do).
    trained = load()
    assert isinstance(trained, model.Model), trained
    state, prep = sixty_thousand()
    found = in_time(lambda: scores(trained, prep, state), gauge=runtime_gauge, times=SIXTY_THOUSAND_TIMES)
    assert_scores_of_sixty_thousand(found)


def test_a_missing_broken_or_other_version_model_is_said_and_rules_render(tmp_path, monkeypatch):
    doc = piece()
    state = state_of(doc)
    rules = separate(doc, state, engine="rules")
    cases = {}
    cases["no model"] = (tmp_path / "none" / "separator.onnx", ModelProblem.MISSING)
    path = copy_of_tiny(tmp_path / "no description")
    path.with_suffix(".json").unlink()
    cases["no description"] = (path, ModelProblem.MISSING)
    path = copy_of_tiny(tmp_path / "not onnx")
    path.write_bytes(b"not a model at all")
    cases["not onnx"] = (path, ModelProblem.BROKEN)
    path = copy_of_tiny(tmp_path / "cut short")
    path.write_bytes(TINY.read_bytes()[:2000])
    cases["cut short"] = (path, ModelProblem.BROKEN)
    path = copy_of_tiny(tmp_path / "not json")
    path.with_suffix(".json").write_text("{features_version: 1", encoding="utf-8")
    cases["not json"] = (path, ModelProblem.BROKEN)
    path = copy_of_tiny(tmp_path / "not utf-8")
    path.with_suffix(".json").write_bytes(NOT_UTF8)
    cases["not utf-8"] = (path, ModelProblem.BROKEN)
    path = copy_of_tiny(tmp_path / "a field less")
    description = json.loads(path.with_suffix(".json").read_text("utf-8"))
    del description["candidates"]
    path.with_suffix(".json").write_text(json.dumps(description), encoding="utf-8")
    cases["a field less"] = (path, ModelProblem.BROKEN)
    path = copy_of_tiny(tmp_path / "a list")
    path.with_suffix(".json").write_text("[1]", encoding="utf-8")
    cases["a list"] = (path, ModelProblem.BROKEN)
    for name, fields in {"another input": {"features_version": FEATURES_VERSION + 1},
                         "other candidates": {"candidates": 24}, "other windows": {"window": 1024},
                         "other context": {"context": 96}}.items():
        path = copy_of_tiny(tmp_path / name)
        changed_description(path, **fields)
        cases[name] = (path, ModelProblem.VERSION)
    # The weights of its search: wrong ones, or only half of them, make the description broken.
    weights = RULES_FILE["weights"]
    for name, fields in {"a weight less": {"weights": {k: v for k, v in weights.items() if k != "link"}},
                         "a weight below 0": {"weights": {**weights, "model": -1.0}},
                         "no centres": {"centres": None}, "weights not an object": {"weights": [1, 2]}}.items():
        path = copy_of_tiny(tmp_path / name)
        changed_description(path, **fields)
        cases[name] = (path, ModelProblem.BROKEN)
    # The threshold of the network's condition of doubling, when there is one, is a finite number of zero or more.
    for name, given in BROKEN_DOUBLING.items():
        for fitted in (True, False):
            path = copy_of_tiny(tmp_path / f"doubling {name} {fitted}", fitted=fitted)
            changed_description(path, doubling=given)
            cases[f"doubling {name}, {'fitted' if fitted else 'not fitted'}"] = (path, ModelProblem.BROKEN)

    def said_and_rules_render(name):
        path, problem = cases[name]
        model.forget()
        assert load(path) is problem, name
        monkeypatch.setattr(model, "MODEL_FILE", path)
        assert load() is problem and model.usable() is problem, name
        assert program_engine() == ("rules", problem), name
        result = separate(doc, state, engine="model")
        assert result.engine == "rules" and result == rules, name

    # What is found before ONNX Runtime is asked (no file, a description that cannot be read, another version) is found
    # on any computer; the rest only where ONNX Runtime reads the model (without it every such model is said RUNTIME).
    first = ("no model", "no description", "not json", "not utf-8", "a field less", "a list", "another input",
             "other candidates", "other windows", "other context")
    for name in first:
        said_and_rules_render(name)
    pytest.importorskip("onnxruntime", reason=NO_RUNTIME)
    for name in cases:
        if name not in first:
            said_and_rules_render(name)
    # A model whose search has no weights yet (as the export leaves it, before they are fitted) is read, but the
    # program cannot render with it: broken for the program, which renders with the rules.
    model.forget()
    monkeypatch.setattr(model, "MODEL_FILE", copy_of_tiny(tmp_path / "not fitted", fitted=False))
    assert isinstance(load(), model.Model) and load().weights is None and load().centres is None
    assert model.usable() is ModelProblem.BROKEN and program_engine() == ("rules", ModelProblem.BROKEN)
    assert separate(doc, state, engine="model") == rules
    # A model that is there, fits and has its weights: the engine is the model's. (Weighed as the rules with the
    # network's terms at 0, it places what the rules place.)
    model.forget()
    monkeypatch.setattr(model, "MODEL_FILE", copy_of_tiny(tmp_path / "good"))
    found = load()
    assert isinstance(found, model.Model) and model.usable() is found and program_engine() == ("model", None)
    assert found.weights == Weights(**weights) and found.centres == RULES_FILE["centres"]
    assert found.doubling is None  # no threshold: the engine doubles by the rules' condition
    result = separate(doc, state, engine="model")
    assert result.engine == "model" and replace(result, engine="rules") == rules
    # With a doubling threshold of zero or more, it is read (a whole number as a float), fitted or not.
    for threshold in (0, 0.5, 3):
        for fitted in (True, False):
            model.forget()
            path = copy_of_tiny(tmp_path / f"threshold {threshold} {fitted}", fitted=fitted)
            changed_description(path, doubling={"threshold": threshold})
            found = load(path)
            assert isinstance(found, model.Model) and found.doubling == threshold
            assert isinstance(found.doubling, float) and (found.weights is not None) == fitted


# A description that is no UTF-8 (as JSON must be): its fields would read, but for a name's two bytes.
NOT_UTF8 = b'{"features_version": 1, "name": "\xff\xfe"}'

# Doubling thresholds a description may not hold: below zero, not finite, not a number, or not one at all.
BROKEN_DOUBLING = {"below 0": {"threshold": -0.1}, "not a number": {"threshold": float("nan")},
                   "infinite": {"threshold": float("inf")}, "text": {"threshold": "0.7"}, "true": {"threshold": True},
                   "no threshold": {}, "null": None, "a bare number": 0.7, "a list": [0.7]}


def test_without_onnxruntime_the_program_renders_with_the_rules(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "onnxruntime", None)  # as where ONNX Runtime has no wheel to install
    assert load(TINY) is ModelProblem.RUNTIME
    monkeypatch.setattr(model, "MODEL_FILE", TINY)
    assert program_engine() == ("rules", ModelProblem.RUNTIME)
    doc = piece()
    state = state_of(doc)
    assert separate(doc, state, engine="model") == separate(doc, state, engine="rules")
    # The whole program starts and renders without it, and without PyTorch: the command line in a process of its own.
    source = tmp_path / "piece.mid"
    source.write_bytes(make_midi([{"name": "Piano", "notes": [(beat, 1, 60 + beat, 80) for beat in range(8)]}]))
    code = ("import sys; sys.modules['onnxruntime'] = None; sys.modules['torch'] = None; "
            "from strings_separator.cli import main; from strings_separator.separate import model; "
            "assert model.load() is model.ModelProblem.RUNTIME; sys.exit(main())")
    done = subprocess.run([sys.executable, "-c", code, "render", str(source), "--out-dir", str(tmp_path / "out")],
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    assert (tmp_path / "out" / "piece_sep.mid").is_file()


def test_a_test_may_name_another_file_as_the_program_s_model(tmp_path, monkeypatch):
    """STRINGS_SEPARATOR_MODEL (for tests only) names the file the program takes for its model instead of MODEL_FILE: a
    process of its own (a server the page's smoke test starts, say) is seen without its model, or with another."""
    monkeypatch.setattr(model, "MODEL_FILE", TINY)
    monkeypatch.setenv(model.MODEL_ENV, str(tmp_path / "none" / "separator.onnx"))
    assert load() is ModelProblem.MISSING and program_engine() == ("rules", ModelProblem.MISSING)
    assert model_problem("model") is ModelProblem.MISSING and model_problem("rules") is None
    pytest.importorskip("onnxruntime", reason=NO_RUNTIME)  # (what follows reads a model that works)
    good = copy_of_tiny(tmp_path / "good")
    monkeypatch.setenv(model.MODEL_ENV, str(good))
    assert load().path == good.resolve() and program_engine() == ("model", None) and model_problem("model") is None
    for unset in ("", None):  # an empty one names nothing
        if unset is None:
            monkeypatch.delenv(model.MODEL_ENV)
        else:
            monkeypatch.setenv(model.MODEL_ENV, unset)
        assert load().path == TINY.resolve()


@needs_runtime
def test_a_model_that_fails_while_scoring_a_piece_renders_it_with_the_rules_and_says_why(tmp_path, monkeypatch):
    good = load(copy_of_tiny(tmp_path / "good"))
    failing = replace(good, session=Failing())
    monkeypatch.setattr(model, "usable", lambda: failing)
    doc = piece()
    state = state_of(doc)
    with pytest.raises(model.Failed):
        scores(failing, prepared(doc, state), state)
    rules = separate(doc, state, engine="rules")
    found = separate(doc, state, engine="model")
    assert found.engine == "rules" and found == rules
    # Why the engine that ran is not the one asked: the model could be used, and failed while it ran.
    assert model_problem("model") is None and model_problem("model", found.engine) is ModelProblem.RUNTIME
    assert model_problem("model", "model") is None and model_problem("rules", "rules") is None
    # Auto-arrange too: its renders, and the divisi hint of a refusal of safe, are the rules'.
    lines = parse_midi(make_midi([{"notes": [(beat, 1, pitch, 80) for beat in range(40) for pitch in (79, 64, 48)]
                                   + [(10, 1, 71, 80), (30, 1, 71, 80)]}]))
    opened = default_state(lines)
    assert auto_targets(lines, opened, engine="model", tracks_to=4) == auto_targets(lines, opened, tracks_to=4)
    refusals, ran = [], []
    for engine in ("model", "rules"):
        with pytest.raises(NoSafeEnsemble) as refused:
            auto_targets(lines, opened, engine=engine, safe=True)
        refusals.append((refused.value.overflow, refused.value.hopeless, refused.value.more))
        ran.append(refused.value.engine)
    assert refusals[0] == refusals[1] and refusals[0][0].divisi_hint == 2
    # The refusal names the engine its last render ran with: the rules, the model having failed; the model, when it ran.
    assert ran == ["rules", "rules"]
    monkeypatch.setattr(model, "usable", lambda: good)
    with pytest.raises(NoSafeEnsemble) as refused:
        auto_targets(lines, opened, engine="model", safe=True)
    assert refused.value.engine == "model"


def a_field_less(folder):
    """A copy of the tiny model whose description lacks `candidates`."""
    path = copy_of_tiny(folder)
    description = json.loads(path.with_suffix(".json").read_text("utf-8"))
    del description["candidates"]
    path.with_suffix(".json").write_text(json.dumps(description), encoding="utf-8")
    return path


def test_why_a_model_cannot_be_used_is_said_once_with_what_was_found(tmp_path, caplog, monkeypatch):
    path = a_field_less(tmp_path / "a field less")
    model.forget()
    with caplog.at_level(logging.WARNING, logger="strings_separator"):
        assert load(path) is ModelProblem.BROKEN and load(path) is ModelProblem.BROKEN
    said = [record.getMessage() for record in caplog.records]
    assert len(said) == 1 and said[0].startswith("strings-separator: the trained model ")
    assert str(path.resolve()) in said[0] and "candidates" in said[0]
    # another version names the field and both values; a missing file names it, and so does a missing description;
    # a description that is no JSON object says what it is, or what reading it as JSON (UTF-8) met
    other = copy_of_tiny(tmp_path / "another input")
    changed_description(other, features_version=FEATURES_VERSION + 1)
    missing = (tmp_path / "none" / "separator.onnx").resolve()
    undescribed = copy_of_tiny(tmp_path / "no description").resolve()
    undescribed.with_suffix(".json").unlink()
    listed = copy_of_tiny(tmp_path / "a list").resolve()
    listed.with_suffix(".json").write_text("[1]", encoding="utf-8")
    undecodable = copy_of_tiny(tmp_path / "not utf-8").resolve()
    undecodable.with_suffix(".json").write_bytes(NOT_UTF8)
    with pytest.raises(UnicodeDecodeError) as undecoded:
        NOT_UTF8.decode("utf-8")
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="strings_separator"):
        for each in (other, missing, undescribed, listed, undecodable, other, missing, undecodable):
            load(each)
    assert [record.getMessage() for record in caplog.records] == [
        f"strings-separator: the trained model {other.resolve()} is not used (version): features_version is "
        f"{FEATURES_VERSION + 1}, the program's is {FEATURES_VERSION}",
        f"strings-separator: the trained model {missing} is not used (missing): {missing} is not there",
        f"strings-separator: the trained model {undescribed} is not used (missing): its description "
        f"{undescribed.with_suffix('.json')} is not there",
        f"strings-separator: the trained model {listed} is not used (broken): its description is no JSON object (a list)",
        f"strings-separator: the trained model {undecodable} is not used (broken): its description is no JSON object "
        f"(UnicodeDecodeError: {undecoded.value})"]
    assert all(record.levelno == logging.WARNING and record.name == "strings_separator" for record in caplog.records)
    # read again after `forget`: said again
    model.forget()
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="strings_separator"):
        load(path)
    assert len(caplog.records) == 1
    # no ONNX Runtime: its own words
    model.forget()
    caplog.clear()
    with monkeypatch.context() as patched, caplog.at_level(logging.WARNING, logger="strings_separator"):
        patched.setitem(sys.modules, "onnxruntime", None)
        assert load(TINY) is ModelProblem.RUNTIME
    [said] = [record.getMessage() for record in caplog.records]
    assert said.startswith(f"strings-separator: the trained model {TINY.resolve()} is not used (runtime): ONNX Runtime "
                           f"cannot be imported (ModuleNotFoundError: ") and "onnxruntime" in said  # (an ImportError)
    pytest.importorskip("onnxruntime", reason=NO_RUNTIME)  # (what follows is found by ONNX Runtime)
    # what ONNX Runtime says of a file that is no model; a weight that is missing
    model.forget()
    caplog.clear()
    no_model = copy_of_tiny(tmp_path / "not onnx")
    no_model.write_bytes(b"not a model at all")
    weightless = copy_of_tiny(tmp_path / "a weight less")
    changed_description(weightless, weights={k: v for k, v in RULES_FILE["weights"].items() if k != "link"})
    with caplog.at_level(logging.WARNING, logger="strings_separator"):
        assert load(no_model) is ModelProblem.BROKEN and load(weightless) is ModelProblem.BROKEN
    said = [record.getMessage() for record in caplog.records]
    assert len(said) == 2 and "(broken): ONNX Runtime cannot read it as a model (" in said[0]
    assert said[1].endswith("(broken): its weights: weight link is missing")
    # a description whose weights are not fitted yet: read, and said once a file when the program would render with it
    model.forget()
    caplog.clear()
    unfitted = copy_of_tiny(tmp_path / "not fitted", fitted=False)
    monkeypatch.setenv(model.MODEL_ENV, str(unfitted))
    with caplog.at_level(logging.WARNING, logger="strings_separator"):
        assert isinstance(load(), model.Model)
        assert model.usable() is ModelProblem.BROKEN and model.usable() is ModelProblem.BROKEN
    assert [record.getMessage() for record in caplog.records] == [
        f"strings-separator: the trained model {unfitted.resolve()} is not used (broken): its description has no fitted "
        f"weights yet"]


@needs_runtime
def test_a_model_that_fails_while_it_scores_says_the_runtimes_words(tmp_path, monkeypatch, caplog):
    failing = replace(load(copy_of_tiny(tmp_path / "good")), session=Failing())
    monkeypatch.setattr(model, "usable", lambda: failing)
    doc = piece()
    state = state_of(doc)
    with caplog.at_level(logging.WARNING, logger="strings_separator"):
        assert separate(doc, state, engine="model").engine == "rules"
    [said] = [record.getMessage() for record in caplog.records]
    assert said == ("strings-separator: the trained model failed while it scored the piece, so the rules engine placed "
                    "its notes: RuntimeError: the session failed while it ran")
    # every time it does: auto-arrange's renders and the divisi hint of a refusal of safe each say it
    caplog.clear()
    lines = parse_midi(make_midi([{"notes": [(beat, 1, pitch, 80) for beat in range(40) for pitch in (79, 64, 48)]
                                   + [(10, 1, 71, 80), (30, 1, 71, 80)]}]))
    with caplog.at_level(logging.WARNING, logger="strings_separator"), pytest.raises(NoSafeEnsemble):
        auto_targets(lines, default_state(lines), engine="model", safe=True)
    said = [record.getMessage() for record in caplog.records]
    # (no extend asked: the one render of the choice, then the hint of the targets refused; the choice's trials are the
    # rules' own and ask nothing of the network)
    assert len(said) == 2 and all("failed while it scored the piece" in one for one in said)


@needs_runtime
@pytest.mark.parametrize("output", (0, 1, 2, 3), ids=("instrument", "query", "key", "start"))
@pytest.mark.parametrize("bad", (float("nan"), float("inf")), ids=("nan", "inf"))
def test_a_model_whose_numbers_are_not_finite_fails_and_the_rules_render_and_say_why(tmp_path, monkeypatch, output,
                                                                                        bad):
    # A model file whose weights are damaged but which still loads: the session runs and gives numbers that are not
    # finite. Scoring fails as when the session itself fails, so the piece is rendered with the rules and that is said.
    loaded = load(copy_of_tiny(tmp_path / "good"))

    class Damaged:
        """The session, one number of one of its outputs not finite."""

        def run(self, names, feeds):
            ran = loaded.session.run(names, feeds)
            ran[output].flat[0] = bad
            return ran

    damaged = replace(loaded, session=Damaged())
    monkeypatch.setattr(model, "usable", lambda: damaged)
    doc = piece()
    state = state_of(doc)
    with pytest.raises(model.Failed, match="not finite"):
        scores(damaged, prepared(doc, state), state)
    found = separate(doc, state, engine="model")
    assert found.engine == "rules" and found == separate(doc, state, engine="rules")
    assert model_problem("model", found.engine) is ModelProblem.RUNTIME


@needs_runtime
def test_the_program_runs_the_model_on_the_cpu_on_one_thread():
    import onnxruntime

    loaded = load(TINY)
    options = loaded.session.get_session_options()
    assert (options.intra_op_num_threads, options.inter_op_num_threads) == (1, 1)
    assert options.execution_mode == onnxruntime.ExecutionMode.ORT_SEQUENTIAL
    assert loaded.session.get_providers() == ["CPUExecutionProvider"]


def test_the_trained_models_engine_crosses_parts_by_the_rules_engines_weights():
    # The owner's decision: the model engine's cross and cross_step are not those its fit found on the validation works
    # (lower: printed scores cross parts) but the rules engine's, since played by hand the notes of a chord keep the
    # order of their pitches. The record of the fit keeps what its search found for them.
    described = json.loads((ROOT / "models" / "separator.json").read_text("utf-8"))
    crossing = ("cross", "cross_step")
    assert {name: described["weights"][name] for name in crossing} == {
        name: RULES_FILE["weights"][name] for name in crossing}, (
        "by the owner's decision the model engine's cross and cross_step are the rules engine's (rules.json), not "
        "those its fit found: research/fit_rules.py --engine model --passes sets them")
    assert set(described["fitted"]["crossing"]["searched"]) == set(crossing)


# Its limit (helpers.in_time), measured on 2026-12-17 in the balanced power mode (its file alone three times, all the
# tests three times): the scoring 1.03 to 1.11 s. R_max = 1.110 / 0.1094 = 10.15 (its slowest over the runtime gauge's
# fastest). H 4 (the old 10 s over the slowest 1.11 s is 9.0; at most 4). 4 × 10.15 = 40.6: 41. Tenfold:
# 41 / (1.088 / 0.1171) = 4.4.
SAMPLE_TIMES = 41


@needs_runtime
def test_the_trained_model_is_there_and_scores_a_sample_in_time():
    found = load()
    assert isinstance(found, model.Model), found
    assert found.path == model.MODEL_FILE.resolve() and model.MODEL_FILE == ROOT / "models" / "separator.onnx"
    assert found.description["trained"]["data"] and found.description["calibration"]["fitted_on"] == "val"
    # with the weights of its search, fitted on the validation set too: the program can render with it
    assert found.weights is not None and found.description["fitted"]["weights_on"] == "val"
    assert model.usable() is found and program_engine() == ("model", None)
    # and, when the two together did better there than the rules' condition alone, the threshold of the network's test
    # its engine adds to the rules' condition of doubling (a refit by research/fit_doubling.py that finds them no better
    # takes it out: then the engine doubles by the rules' condition alone)
    record = found.description.get("doubling")
    if record is None:
        assert found.doubling is None
    else:
        assert found.doubling == record["threshold"] and record["fitted_on"] == "val" and record["f1"] > record["rule_f1"]
    doc = parse_midi((ROOT / "samples" / "sketches" / "beethoven-coriolan.one.mid").read_bytes())
    state = state_of(doc, ("vn1", "vn2", "va", "vc", "cb"))
    prep = prepared(doc, state)
    scored_sample = in_time(lambda: scores(found, prep, state), gauge=runtime_gauge, times=SAMPLE_TIMES)
    assert scored_sample.instrument.shape == (len(prep.notes), 5) and len(spans(len(prep.notes))) >= 3
