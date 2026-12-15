"""The engines of the score sheet, on small examples."""

import dataclasses
import itertools
from pathlib import Path
from unittest.mock import patch

import mido
import numpy as np
import pytest

from lab.baselines import (ENGINES, RUNS_THE_PROGRAM, ModelFailed, by_zones, chosen, default_bounds, fit_zones,
                           program_state)
from strings_separator.midi_io import parse_midi
from strings_separator.separate import model as program_model
from strings_separator.separate import separate
from strings_separator.separate.model import ModelProblem
from strings_separator.separate.rules import CENTRES, WEIGHTS
from strings_separator.separate.features import CANDIDATES, FEATURES, features
from strings_separator.separate.prepare import prepared
from strings_separator.sketch import merge

F4 = ("vn1", "vn2", "va", "vc")


def f(*names):
    return frozenset(names)


def score(examples, formation, bounds):
    return sum(1 for pitch, true in examples if by_zones(pitch, formation, bounds) in true)


def test_zones_put_the_boundary_where_most_notes_are_right():
    examples = [(76, f("vn1")), (74, f("vn1")), (73, f("vn1")), (60, f("vc")), (58, f("vc")), (55, f("vc"))]
    (bound,) = fit_zones(examples, ("vn1", "vc"))
    assert 61 <= bound <= 73
    assert bound == 61  # among equals the lowest


def test_zones_of_four_instruments():
    examples = [(80, f("vn1")), (76, f("vn2")), (67, f("va")), (50, f("vc"))]
    bounds = fit_zones(examples, F4)
    assert len(bounds) == 3
    assert list(bounds) == sorted(bounds, reverse=True)
    assert score(examples, F4, bounds) == 4
    assert bounds == (77, 68, 51)


def test_a_note_of_two_instruments_counts_for_either():
    examples = [(70, f("vn1", "vn2")), (70, f("vn2")), (50, f("vc"))]
    bounds = fit_zones(examples, ("vn1", "vn2", "vc"))
    assert score(examples, ("vn1", "vn2", "vc"), bounds) == 3


def test_zones_are_the_exact_optimum():
    # A small table where a greedy cut would fail: every cut from the top alone loses against the best pair.
    examples = [(p, f(i)) for p, i in [(10, "vn2"), (11, "vn2"), (12, "va"), (13, "vn1"), (14, "vn1"), (15, "va"),
                                      (16, "va"), (17, "vc"), (5, "vc"), (6, "vn2"), (7, "vn2"), (8, "va")]]
    formation = ("vn1", "vn2", "va", "vc")
    best = max(score(examples, formation, b)
               for b in itertools.combinations_with_replacement(range(20, -1, -1), 3))
    found = fit_zones(examples, formation)
    assert score(examples, formation, found) == best
    # and of all the bounds that reach it, it is the lowest tuple
    lowest = min(b for b in itertools.combinations_with_replacement(range(20, -1, -1), 3)
                 if score(examples, formation, b) == best)
    assert found == lowest


def test_an_instrument_may_get_an_empty_zone():
    examples = [(80, f("vn1")), (79, f("vn1")), (50, f("vc")), (51, f("vc"))]
    bounds = fit_zones(examples, ("vn1", "vn2", "vc"))
    assert score(examples, ("vn1", "vn2", "vc"), bounds) == 4


def test_no_examples_and_one_instrument():
    assert fit_zones([], ("vn1", "vc")) == (0,)
    assert fit_zones([(60, f("vn1"))], ("vn1",)) == ()


def test_fit_takes_any_iterable():
    assert fit_zones(iter([(72, f("vn1")), (60, f("vc"))]), ("vn1", "vc")) == (61,)


def test_by_zones_names_the_instrument():
    bounds = (77, 68, 51)
    assert by_zones(77, F4, bounds) == "vn1"
    assert by_zones(100, F4, bounds) == "vn1"
    assert by_zones(76, F4, bounds) == "vn2"
    assert by_zones(68, F4, bounds) == "vn2"
    assert by_zones(67, F4, bounds) == "va"
    assert by_zones(51, F4, bounds) == "va"
    assert by_zones(50, F4, bounds) == "vc"
    assert by_zones(0, F4, bounds) == "vc"


def test_default_bounds_are_the_mean_of_the_centres_rounded_up():
    # centres: vn1 79, vn2 79, va 70.5, vc 63, cb 45.5 -> 79, 74.75, 66.75, 54.25
    assert default_bounds(("vn1", "vn2", "va", "vc", "cb")) == (79, 75, 67, 55)
    assert default_bounds(("vn1", "va")) == (75,)
    assert default_bounds(("vc",)) == ()


def four_part_sketch():
    """A sketch of four parts, each a note of its own pitch, struck together twice."""
    pitches = {"vn1": 84, "vn2": 72, "va": 62, "vc": 48}
    file = mido.MidiFile(type=1, ticks_per_beat=480)
    tempo = mido.MidiTrack([mido.MetaMessage("set_tempo", tempo=500000)])
    file.tracks.append(tempo)
    for n, pitch in enumerate(pitches.values()):
        track = mido.MidiTrack([mido.MetaMessage("track_name", name=f"part {n}")])
        for start in (0, 960):
            track.append(mido.Message("note_on", note=pitch, velocity=80, time=start - (0 if start == 0 else 480)))
            track.append(mido.Message("note_off", note=pitch, velocity=0, time=480))
        file.tracks.append(track)
    import io
    buffer = io.BytesIO()
    file.save(file=buffer)
    doc = parse_midi(buffer.getvalue())
    parts = {track.id: instrument for track, instrument in zip(doc.tracks, pitches)}
    sketch = merge(doc, parts)
    return parse_midi(sketch.midi), sketch.truth, parts


def test_deal_places_through_the_program():
    sketch_doc, truth, _ = four_part_sketch()
    guess, where = ENGINES["deal"](sketch_doc, F4, 1, None)
    assert set(guess) == set(truth) == set(where)
    by_pitch = {}
    for track in sketch_doc.tracks:
        for index, note in enumerate(track.notes):
            by_pitch[note.pitch] = guess[f"{track.id}:{index}"]
    assert by_pitch == {84: f("vn1"), 72: f("vn2"), 62: f("va"), 48: f("vc")}
    assert set(where.values()) == {"t1", "t2", "t3", "t4"}


def test_rules_places_through_the_program():
    sketch_doc, truth, _ = four_part_sketch()
    guess, where = ENGINES["rules"](sketch_doc, F4, 1, None)
    assert set(guess) == set(truth) == set(where)
    by_pitch = {note.pitch: guess[f"{track.id}:{index}"]
                for track in sketch_doc.tracks for index, note in enumerate(track.notes)}
    assert by_pitch == {84: f("vn1"), 72: f("vn2"), 62: f("va"), 48: f("vc")}
    assert set(where.values()) == {"t1", "t2", "t3", "t4"}


def test_the_engines_that_run_the_program_ask_it_for_their_engine_by_name():
    # by name, so that the default of the program can change without changing what is measured
    assert RUNS_THE_PROGRAM == {"deal", "rules", "model"}
    assert set(ENGINES) == {"deal", "rules", "model", "zones", "net"}
    doc = midi_of([("Sketch", 0, [(0, 480, 79), (480, 480, 60)])])
    for engine in sorted(RUNS_THE_PROGRAM):
        asked = []

        def spy(*args, **kwargs):
            asked.append(kwargs.get("engine"))
            return separate(*args, **kwargs)

        with patch("lab.baselines.separate", spy):
            ENGINES[engine](doc, ("vn1", "vc"), 1, None)
        assert asked == [engine]


def test_the_engines_that_run_the_program_ask_it_for_no_divisi_hint():
    # The sheet reads the placement only; the hint of the rules engine would cost a search or two more a piece.
    doc = midi_of([("Sketch", 0, [(0, 480, 79), (0, 480, 72), (0, 480, 64), (480, 480, 60)])])
    for engine in sorted(RUNS_THE_PROGRAM):
        asked = []

        def spy(*args, **kwargs):
            asked.append(kwargs.get("hint", True))
            return separate(*args, **kwargs)

        with patch("lab.baselines.separate", spy):
            ENGINES[engine](doc, ("vn1", "vc"), 1, None)
        assert asked == [False], engine


def test_the_engines_that_run_the_program_put_a_hinted_note_on_its_instruments_target():
    sketch_doc, _, _ = four_part_sketch()
    high = ids_by_pitch(sketch_doc)[84]  # the first violin's by its pitch
    for engine in sorted(RUNS_THE_PROGRAM):
        asked = []

        def spy(doc, state, **kwargs):
            asked.append(dict(state.manual))
            return separate(doc, state, **kwargs)

        with patch("lab.baselines.separate", spy):
            guess, where = ENGINES[engine](sketch_doc, F4, 1, None, hints={high: "vc"})
        assert asked == [{high: ("t4",)}]  # the cello's target, as a note fixed by hand
        assert guess[high] == f("vc") and where[high] == "t4", engine
        assert ENGINES[engine](sketch_doc, F4, 1, None, hints=None) == ENGINES[engine](sketch_doc, F4, 1, None)


TINY = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "tiny.onnx"  # the program's test model, untrained


class Failing:
    """An ONNX Runtime session that fails only while it runs (as one may: out of memory, say); all else is the real
    session's."""

    def __init__(self, real):
        self.real = real

    def run(self, names, feeds):
        raise RuntimeError("the session failed while it ran")

    def __getattr__(self, name):
        return getattr(self.real, name)


def failing_model():
    """The program's test model, its search weighed as the rules (as the fit of the weights gives a model the program
    renders with), with a session that fails only while it runs."""
    loaded = program_model.load(TINY)
    return dataclasses.replace(loaded, session=Failing(loaded.session), weights=WEIGHTS, centres=CENTRES)


def test_a_model_that_fails_while_scoring_a_piece_stops_the_sheet_instead_of_giving_it_the_rules_numbers(monkeypatch):
    # The program renders such a piece with the rules; a measure of the model must not count that as the model's.
    sketch_doc, _, _ = four_part_sketch()
    failing = failing_model()
    monkeypatch.setattr(program_model, "usable", lambda: failing)
    with pytest.raises(ModelFailed, match="failed while it scored"):
        ENGINES["model"](sketch_doc, F4, 1, None)
    assert ENGINES["rules"](sketch_doc, F4, 1, None)  # the other engines are measured as ever
    # Where the program cannot use its model at all, "model" is the rules, as the sheet's stamp says
    # (evaluate.program_engine): no failure of a piece.
    monkeypatch.setattr(program_model, "usable", lambda: ModelProblem.MISSING)
    assert ENGINES["model"](sketch_doc, F4, 1, None) == ENGINES["rules"](sketch_doc, F4, 1, None)


def test_deal_with_two_instruments_answers_the_same_notes_in_both_answers():
    sketch_doc, _, _ = four_part_sketch()
    guess, where = ENGINES["deal"](sketch_doc, ("vn1", "vc"), 1, None)
    assert set(guess) == set(where)


def test_zones_ignore_how_many_sound_together():
    sketch_doc, truth, _ = four_part_sketch()
    guess, where = ENGINES["zones"](sketch_doc, F4, 1, (77, 68, 51))
    assert set(guess) == set(truth) == set(where)
    # four notes struck together all stay as they are: two of them could go to one instrument and do
    both = ENGINES["zones"](sketch_doc, F4, 1, (0, 0, 0))[0]
    assert set(map(frozenset, both.values())) == {f("vn1")}


def test_zones_take_default_bounds_without_a_fit():
    sketch_doc, _, _ = four_part_sketch()
    guess, where = ENGINES["zones"](sketch_doc, F4, 1, None)
    bounds = default_bounds(F4)
    for track in sketch_doc.tracks:
        for index, note in enumerate(track.notes):
            id = f"{track.id}:{index}"
            assert where[id] == by_zones(note.pitch, F4, bounds)
            assert guess[id] == f(where[id])


# --- the deal engine on chords that do not fit, and on notes that do not play ---------------------------------


def midi_of(tracks):
    """A MIDI document of tracks given as (name, channel, [(start, length, pitch), ...]), ticks of 480 a beat."""
    import io
    file = mido.MidiFile(type=1, ticks_per_beat=480)
    file.tracks.append(mido.MidiTrack([mido.MetaMessage("set_tempo", tempo=500000)]))
    for name, channel, notes in tracks:
        events = sorted([(s, 1, p) for s, _, p in notes] + [(s + n, 0, p) for s, n, p in notes])
        track = mido.MidiTrack([mido.MetaMessage("track_name", name=name)])
        last = 0
        for at, on, pitch in events:
            track.append(mido.Message("note_on", note=pitch, velocity=80 if on else 0, channel=channel, time=at - last))
            last = at
        file.tracks.append(track)
    buffer = io.BytesIO()
    file.save(file=buffer)
    return parse_midi(buffer.getvalue())


def ids_by_pitch(doc):
    return {note.pitch: f"{track.id}:{i}" for track in doc.tracks for i, note in enumerate(track.notes)}


CHORD = [(0, 480, p) for p in (79, 72, 67, 60)]  # four notes at once, in the range of both violin 1 and cello


def test_deal_with_divisi_one_leaves_the_fourth_chord_note_on_other():
    doc = midi_of([("Sketch", 0, CHORD)])
    guess, where = ENGINES["deal"](doc, ("vn1", "vc"), 1, None)
    by_pitch = {p: guess[i] for p, i in ids_by_pitch(doc).items()}
    assert sorted(len(v) for v in by_pitch.values()) == [1, 1, 1, 1]
    assert sum(v == f("other") for v in by_pitch.values()) == 2
    assert sum(v == f("vn1") for v in by_pitch.values()) == 1
    assert sum(v == f("vc") for v in by_pitch.values()) == 1
    # the notes that found no seat are on the track the engine made for them, the third
    assert {where[i] for i in guess if guess[i] == f("other")} == {"t3"}


def test_deal_with_divisi_two_seats_the_whole_chord():
    doc = midi_of([("Sketch", 0, CHORD)])
    guess, where = ENGINES["deal"](doc, ("vn1", "vc"), 2, None)
    assert sorted(map(sorted, guess.values())) == [["vc"], ["vc"], ["vn1"], ["vn1"]]
    assert set(where.values()) == {"t1", "t2"}  # no other track made, none needed


def test_deal_leaves_out_the_notes_that_do_not_play():
    # A track on the drum channel is not in use when the file is opened: its notes are set aside.
    doc = midi_of([("Sketch", 0, [(0, 480, 72), (480, 480, 60)]), ("Drums", 9, [(0, 480, 36), (480, 480, 38)])])
    guess, where = ENGINES["deal"](doc, ("vn1", "vc"), 1, None)
    ids = {n.pitch: f"{t.id}:{i}" for t in doc.tracks for i, n in enumerate(t.notes)}
    assert set(guess) == set(where) == {ids[72], ids[60]}
    assert ids[36] not in guess and ids[38] not in where
    assert guess[ids[72]] == guess[ids[60]] == f("vn1")  # one at a time, the upper track takes them


def test_default_state_places_every_note_on_one_target_only():
    # `separate` gives a note two targets only when it was fixed by hand; the engine fixes none, so the
    # union of instruments in `guess` and the first target in `where` have nothing to differ on.
    doc = midi_of([("Sketch", 0, CHORD)])
    guess, where = ENGINES["deal"](doc, ("vn1", "vc"), 2, None)
    assert all(len(v) == 1 for v in guess.values())


def test_fit_counts_a_note_of_two_instruments_for_the_one_in_the_formation():
    # Only vn1 is in the formation: the unison notes at 70 are right on it, so vn1's zone must reach 70
    # and the cello's start above the 50 that only it plays; ignoring them would put the bound at 73.
    examples = [(70, f("vn1", "vn2"))] * 3 + [(72, f("vc"))] * 2 + [(50, f("vc"))]
    assert fit_zones(examples, ("vn1", "vc")) == (51,)
    # the same note is right on whichever of its instruments the zone falls to
    assert fit_zones([(70, f("vn1", "vn2"))] * 3 + [(80, f("vn1"))] + [(40, f("vc"))], ("vn2", "vn1", "vc")) == (81, 41)


# --- the network alone: each note to its most probable instrument -------------------------------------------------


def test_net_puts_a_note_on_its_most_probable_instrument_of_the_formation_and_on_each_other_half_sure():
    probabilities = np.array([  # the columns in the order of STRINGS: vn1 vn2 va vc cb
        [0.9, 0.2, 0.1, 0.0, 0.0],
        [0.3, 0.4, 0.1, 0.0, 0.99],  # the double bass is not in the formation: the highest of its instruments
        [0.6, 0.8, 0.1, 0.0, 0.0],  # doubled: the highest first, then each other at 0.5 or more
        [0.5, 0.5, 0.5, 0.5, 0.5],  # all as high: the first in the standard order first
        [0.1, 0.1, 0.7, 0.55, 0.0]])
    assert chosen(probabilities, F4) == [("vn1",), ("vn2",), ("vn2", "vn1"), ("vn1", "vn2", "va", "vc"),
                                         ("va", "vc")]
    assert chosen(probabilities, ("vn1", "vc")) == [("vn1",), ("vn1",), ("vn1",), ("vn1", "vc"), ("vc",)]
    assert chosen(np.zeros((0, 5)), F4) == []


class Sure:
    """Stands in for a trained network: the probabilities of each note by its pitch, and what it was given."""

    def __init__(self, by_pitch):
        self.by_pitch, self.given = by_pitch, []

    def outputs(self, x):
        self.given.append(x)
        pitches = np.rint(60 + 12 * x[:, FEATURES.index("pitch")]).astype(int)
        return np.array([self.by_pitch[p] for p in pitches], dtype=float).reshape(-1, 5), np.zeros(
            (len(x), CANDIDATES + 1))


def test_the_net_engine_puts_each_note_on_the_target_of_its_most_probable_instrument():
    sketch_doc, truth, _ = four_part_sketch()
    model = Sure({84: [0.9, 0.1, 0, 0, 0], 72: [0.2, 0.7, 0.6, 0, 0], 62: [0, 0, 0.3, 0.2, 0.9],
                  48: [0, 0, 0, 0.8, 0]})
    guess, where = ENGINES["net"](sketch_doc, F4, 1, None, model=model)
    assert set(guess) == set(truth) == set(where)
    by_pitch = {note.pitch: (guess[f"{track.id}:{index}"], where[f"{track.id}:{index}"])
                for track in sketch_doc.tracks for index, note in enumerate(track.notes)}
    assert by_pitch == {84: (f("vn1"), "t1"), 72: (f("vn2", "va"), "t2"), 62: (f("va"), "t3"), 48: (f("vc"), "t4")}
    # It is given the program's input for the sketch opened with a target for each instrument; divisi changes nothing.
    state = program_state(sketch_doc, F4, 1)
    assert len(model.given) == 1 and np.array_equal(model.given[0], features(prepared(sketch_doc, state), state))
    assert ENGINES["net"](sketch_doc, F4, 3, None, model=model) == (guess, where)


def test_the_net_engine_leaves_out_the_notes_that_do_not_play():
    doc = midi_of([("Sketch", 0, [(0, 480, 72), (480, 480, 60)]), ("Drums", 9, [(0, 480, 36), (480, 480, 38)])])
    guess, where = ENGINES["net"](doc, ("vn1", "vc"), 1, None, model=Sure({72: [0.9, 0, 0, 0.1, 0],
                                                                           60: [0.1, 0, 0, 0.9, 0]}))
    ids = ids_by_pitch(doc)
    assert guess == {ids[72]: f("vn1"), ids[60]: f("vc")} and where == {ids[72]: "t1", ids[60]: "t2"}
    empty = midi_of([("Sketch", 0, [])])
    assert ENGINES["net"](empty, ("vn1", "vc"), 1, None, model=Sure({})) == ({}, {})
