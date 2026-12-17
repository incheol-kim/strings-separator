import functools
import json
import random
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from helpers import copy_of_tiny, in_time, make_midi, needs_runtime, python_gauge, runtime_marked
from strings_separator.instruments import DEFAULT_RANGES, STRINGS
from strings_separator.midi_io import parse_midi
from strings_separator.project import TargetState, default_state, divisi_of, note_id, playing
import strings_separator.separate as separate_module
import strings_separator.separate.auto as auto_module
import strings_separator.separate.decode as decode_module
from strings_separator.separate import DEFAULT_ENGINE, ENGINES, Overflow, Separation, auto_targets, model, separate
from strings_separator.separate import rules
from strings_separator.separate.prepare import prepared, sounding
from strings_separator.separate.report import overflow_to_json

SAMPLES = Path(__file__).resolve().parents[1] / "samples"


def doc_of(*tracks):
    return parse_midi(make_midi(list(tracks)))


@functools.cache
def sample(name):
    return parse_midi((SAMPLES / name).read_bytes())


def targets(*instruments):
    return tuple(TargetState(f"t{i}", instrument) for i, instrument in enumerate(instruments, 1))


def render(doc, targets=(), **settings):
    return separate(doc, replace(default_state(doc), targets=targets, **settings))


def run(engine, doc, targets=(), **settings):
    return separate(doc, replace(default_state(doc), targets=targets, **settings), engine=engine)


def sizes(result, doc):
    """For every target of the result how many notes are on it."""
    return {id: len(pitches) for id, pitches in on(result, doc).items()}


def on(result, doc):
    """For every target of the result the pitches of the notes on it, sorted."""
    pitch = {note_id(track.id, i): note.pitch for track in doc.tracks for i, note in enumerate(track.notes)}
    return {t.id: sorted(pitch[id] for id, where in result.placement.items() if t.id in where) for t in result.targets}


def hint(engine, divisi):
    """The divisi hint the engine gives where notes lack a seat: the search (the rules engine and the engine of the
    model) names one, the dealing engine none."""
    return None if engine == "deal" else divisi


FOUR = [(0, 1, 76, 80), (0, 1, 72, 80), (0, 1, 67, 80), (0, 1, 64, 80)]


def test_a_chord_is_dealt_from_the_top_track_down():
    doc = doc_of({"notes": [(0, 1, 72, 80), (0, 1, 64, 80), (0, 1, 48, 80)]})
    result = run("deal", doc, targets("vn1", "va", "vc"))
    assert on(result, doc) == {"t1": [72], "t2": [64], "t3": [48]}
    assert result.overflow == Overflow() and result.engine == "deal" and result.targets == targets("vn1", "va", "vc")


@pytest.mark.parametrize("engine", ENGINES)
def test_notes_beyond_the_tracks_go_to_an_other_track_that_is_made(engine):
    doc = doc_of({"notes": FOUR})
    result = run(engine, doc, targets("vn1", "vn2"))
    assert result.targets == (*targets("vn1", "vn2"), TargetState("t3", "other", auto=True))
    assert sizes(result, doc) == {"t1": 1, "t2": 1, "t3": 2}
    if engine == "deal":  # dealt from the top down
        assert on(result, doc) == {"t1": [76], "t2": [72], "t3": [64, 67]}
    assert result.overflow == Overflow(short=2, missing=2, divisi_hint=hint(engine, 2))


def test_the_overflow_in_json():
    assert overflow_to_json(Overflow(short=3, missing=2, out_of_range=1, pinned=4, divisi_hint=3)) == \
           {"short": 3, "missing": 2, "outOfRange": 1, "pinned": 4, "divisiHint": 3}
    assert overflow_to_json(Overflow()) == {"short": 0, "missing": 0, "outOfRange": 0, "pinned": 0, "divisiHint": None}


@pytest.mark.parametrize("engine", ENGINES)
def test_divisi_lets_a_track_hold_more(engine):
    doc = doc_of({"notes": FOUR})
    result = run(engine, doc, targets("vn1", "vn2"), divisi=2)
    assert result.overflow == Overflow() and result.targets == targets("vn1", "vn2")
    assert sizes(result, doc) == {"t1": 2, "t2": 2}
    if engine == "deal":
        assert on(result, doc) == {"t1": [67, 76], "t2": [64, 72]}  # one note a track first


@pytest.mark.parametrize("engine", runtime_marked(("rules", "model"), "model"))
def test_no_divisi_and_no_crowd_of_fixed_notes_ends_a_render_in_an_error(engine, tmp_path, monkeypatch):
    # The search's bound on shares packs the state of a track into one number that counts so many notes at one time
    # (`decode._HELD`); where a divisi, or the notes fixed by hand on a track at one time, are more than it counts, the
    # search does without that bound, and places as it would with it. (The engine of the model: the tiny model.)
    monkeypatch.setattr(model, "usable", lambda: model.load(copy_of_tiny(tmp_path / "tiny")))
    doc = doc_of({"notes": SIX + [(1 + beat, 1, pitch, 80) for beat in range(4) for pitch in (79, 72, 60, 48)]})
    found = run(engine, doc, targets("vn1", "vc"), divisi=1100)
    assert found.engine == engine and found.overflow == Overflow()
    assert found == run(engine, doc, targets("vn1", "vc"), divisi=1000)  # still counted by the bound: the same
    assert sorted(len(where) for where in found.placement.values()) == [1] * len(found.placement)
    # More than 2,048 notes at once fixed by hand on one track of divisi 2 (seventeen tracks of every key at once),
    # and a line round them for the search.
    crowd = [{"notes": [(0, 1, pitch, 80) for pitch in range(128)], "channel": 0} for _ in range(17)]
    doc = doc_of(*crowd, {"notes": [(2 + beat / 2, 0.5, (72, 76, 79, 76)[beat % 4], 80) for beat in range(8)],
                          "channel": 1})
    fixed = {note_id(track.id, i): ("t1",) for track in doc.tracks[:17] for i in range(len(track.notes))}
    assert len(fixed) == 17 * 128
    state = replace(default_state(doc), targets=targets("vn1", "vc"), divisi=2, manual=fixed)
    found = separate(doc, state, engine=engine)
    assert found.engine == engine and all(found.placement[id] == ("t1",) for id in fixed)
    assert found.overflow == Overflow() and len(found.placement) == len(fixed) + 8


@pytest.mark.parametrize("engine", ENGINES)
def test_a_legato_line_stays_on_one_track(engine):
    line = [(beat, 1.1, 60 + 2 * beat, 80) for beat in range(8)]
    doc = doc_of({"notes": line})
    result = run(engine, doc, targets("vn1"))
    assert on(result, doc) == {"t1": [pitch for _, _, pitch, _ in line]}
    assert result.overflow == Overflow()


@pytest.mark.parametrize("engine", ENGINES)
def test_a_note_of_another_voice_under_a_held_one_is_not_a_hands_legato(engine):
    # The later note begins 0.2 s (a quarter of the 0.8 s note) before the held one ends, and ends with it.
    doc = doc_of({"notes": [(0, 1.6, 72, 80), (1.2, 0.4, 64, 80)]})
    result = run(engine, doc, targets("vn1"))
    assert on(result, doc) == {"t1": [72], "t2": [64]}
    assert result.overflow == Overflow(short=1, missing=1, divisi_hint=hint(engine, 2))


@pytest.mark.parametrize("engine", ENGINES)
def test_one_written_figure_is_separated_alike_wherever_it_falls(engine):
    # At 100 beats a minute (a tick is 1/800 s, not exact in floats) a held note and a note of another voice that
    # enters 0.2 s before it ends and goes on exactly 0.2 s after it: written, so two voices at every place.
    places = [960 + 2525 * k for k in range(16)]
    notes = [note for place in places
             for note in (((place - 960) / 480, 2, 76, 80), ((place - 160) / 480, 2 / 3, 67, 80))]
    doc = parse_midi(make_midi([{"notes": notes}], tempos=((0, 100),)))
    assert on(run(engine, doc, targets("vn1", "vn2")), doc) == {"t1": [76] * 16, "t2": [67] * 16}


@pytest.mark.parametrize("engine", ENGINES)
def test_a_melody_played_legato_with_long_overlaps_stays_on_one_track(engine):
    line = [(2 * k, 2.4, 60 + 2 * k, 80) for k in range(6)]  # each begins 0.2 s before the last ends and goes on
    doc = doc_of({"notes": line})
    result = run(engine, doc, targets("vn1"))
    assert on(result, doc) == {"t1": [pitch for _, _, pitch, _ in line]}
    assert result.overflow == Overflow()


@pytest.mark.parametrize("engine", ENGINES)
def test_a_true_chord_does_not_fit_one_track(engine):
    doc = doc_of({"notes": [(0, 1, 72, 80), (0, 1, 64, 80)]})
    result = run(engine, doc, targets("vn1"))
    assert on(result, doc) == {"t1": [72], "t2": [64]}
    assert result.overflow == Overflow(short=1, missing=1, divisi_hint=hint(engine, 2))


@pytest.mark.parametrize("engine", ENGINES)
def test_with_the_pedal_an_arpeggio_counts_as_a_chord(engine):
    doc = doc_of({"notes": [(0, 0.5, 60, 80), (0.5, 0.5, 64, 80), (1, 0.5, 67, 80)], "cc": {64: [(0, 127), (4, 0)]}})
    assert on(run(engine, doc, targets("vn1")), doc) == {"t1": [60, 64, 67]}
    pedalled = run(engine, doc, targets("vn1"), pedal=True)
    assert sizes(pedalled, doc) == {"t1": 1, "t2": 2}  # the three sound together: one of them on the track
    if engine == "deal":
        assert on(pedalled, doc) == {"t1": [60], "t2": [64, 67]}
    assert pedalled.overflow == Overflow(short=2, missing=2, divisi_hint=hint(engine, 3))


@pytest.mark.parametrize("engine", ENGINES)
def test_a_note_outside_every_range_goes_to_other(engine):
    doc = doc_of({"notes": [(0, 1, 30, 80), (1, 1, 72, 80)]})
    result = run(engine, doc, targets("vn1", "va"))
    assert on(result, doc) == {"t1": [72], "t2": [], "t3": [30]}
    assert result.overflow == Overflow(out_of_range=1)


@pytest.mark.parametrize("engine", ENGINES)
def test_the_ranges_of_the_state_are_the_ones_used(engine):
    doc = doc_of({"notes": [(0, 1, 72, 80)]})
    result = run(engine, doc, targets("vn1"), ranges={**DEFAULT_RANGES, "vn1": (55, 70)})
    assert on(result, doc) == {"t1": [], "t2": [72]}
    assert result.overflow == Overflow(out_of_range=1)


@pytest.mark.parametrize("engine", ENGINES)
def test_a_pinned_track_goes_only_to_its_instrument(engine):
    doc = doc_of({"name": "Viola", "notes": [(0, 1, 60, 80), (0, 1, 64, 80)]})
    result = run(engine, doc, targets("vn1", "va", "vc"))
    assert sizes(result, doc) == {"t1": 0, "t2": 1, "t3": 0, "t4": 1}
    if engine == "deal":
        assert on(result, doc) == {"t1": [], "t2": [64], "t3": [], "t4": [60]}
    assert result.overflow == Overflow(short=1, missing=1, divisi_hint=hint(engine, 2))


@pytest.mark.parametrize("engine", ENGINES)
def test_a_pinned_note_outside_its_range_goes_to_other(engine):
    doc = doc_of({"name": "Violin", "notes": [(0, 1, 40, 80), (1, 1, 72, 80)]})  # the cello could play the 40
    result = run(engine, doc, targets("vn1", "vc"))
    assert on(result, doc) == {"t1": [72], "t2": [], "t3": [40]}
    assert result.overflow == Overflow(pinned=1)


@pytest.mark.parametrize("engine", ENGINES)
def test_a_pinned_track_without_its_instrument_goes_to_other(engine):
    doc = doc_of({"name": "Viola", "notes": [(0, 1, 60, 80), (1, 1, 64, 80), (2, 1, 67, 80)]})
    result = run(engine, doc, targets("vn1"))
    assert on(result, doc) == {"t1": [], "t2": [60, 64, 67]}
    assert result.overflow == Overflow(pinned=3)


@pytest.mark.parametrize("engine", ENGINES)
def test_two_tracks_of_the_instrument_share_a_pinned_track(engine):
    doc = doc_of({"name": "Violin", "notes": [(0, 1, 76, 80), (0, 1, 72, 80)]})
    assert on(run(engine, doc, targets("vn1", "vn1")), doc) == {"t1": [76], "t2": [72]}


@pytest.mark.parametrize("engine", ENGINES)
def test_a_fixed_note_stays_where_it_was_put(engine):
    doc = doc_of({"notes": [(0, 1, 100, 80), (0, 1, 76, 80), (0, 1, 60, 80)]})  # 1:0 is 60, 1:1 76, 1:2 100
    result = run(engine, doc, targets("vn1", "va"), manual={"1:2": ("t2",)})  # 100 is beyond the viola
    assert result.placement["1:2"] == ("t2",)
    assert on(result, doc) == {"t1": [76], "t2": [100], "t3": [60]}  # the 60 would have gone to the viola
    assert result.overflow == Overflow(short=1, missing=1, divisi_hint=hint(engine, 2))


@pytest.mark.parametrize("engine", ENGINES)
def test_a_fixed_note_that_begins_later_keeps_its_place_free(engine):
    doc = doc_of({"notes": [(0, 4, 72, 80), (2, 1, 76, 80)]})
    result = run(engine, doc, targets("vn1", "vn2"), manual={"1:1": ("t1",)})
    assert on(result, doc) == {"t1": [76], "t2": [72]}
    assert result.overflow == Overflow()


@pytest.mark.parametrize("engine", ENGINES)
def test_a_deleted_note_is_nowhere_and_takes_no_place(engine):
    doc = doc_of({"notes": [(0, 1, 72, 80), (0, 1, 64, 80)]})  # 1:0 is 64, 1:1 72
    result = run(engine, doc, targets("vn1"), manual={"1:1": ()})
    assert result.placement == {"1:0": ("t1",), "1:1": ()}
    assert result.targets == targets("vn1") and result.overflow == Overflow()


@pytest.mark.parametrize("engine", ENGINES)
def test_a_fix_on_a_track_that_is_out_of_use_is_ignored(engine):
    doc = doc_of({"notes": [(0, 1, 72, 80)]}, {"notes": [(0, 1, 64, 80)]})
    state = default_state(doc)
    state = replace(state, sources={**state.sources, "1": replace(state.sources["1"], use=False)},
                    targets=targets("vn1"), manual={"1:0": ("t1",)})
    assert separate(doc, state, engine=engine).placement == {"2:0": ("t1",)}


@pytest.mark.parametrize("engine", ENGINES)
def test_the_same_note_in_two_tracks_is_kept_twice_and_apart(engine):
    doc = doc_of({"notes": [(0, 1, 72, 80)]}, {"notes": [(0, 1, 72, 80)]})
    assert run(engine, doc, targets("vn1", "vn2")).placement == {"1:0": ("t1",), "2:0": ("t2",)}
    result = run(engine, doc, targets("vn1"), divisi=2)
    assert result.placement == {"1:0": ("t1",), "2:0": ("t2",)}
    assert result.targets == (*targets("vn1"), TargetState("t2", "other", auto=True))
    assert result.overflow == Overflow(short=1, missing=1)


THREE_CHORDS = [(beat, 1, pitch, 80) for beat in range(3) for pitch in (60, 64, 67)]


@pytest.mark.parametrize("engine", ENGINES)
def test_without_targets_everything_goes_to_an_other_track(engine):
    doc = doc_of({"notes": THREE_CHORDS})
    result = run(engine, doc)
    assert result.targets == (TargetState("t1", "other", auto=True),)
    assert on(result, doc) == {"t1": sorted(pitch for _, _, pitch, _ in THREE_CHORDS)}
    assert result.overflow == Overflow(short=9, missing=3)


@pytest.mark.parametrize("engine", ENGINES)
def test_with_only_an_other_track_everything_goes_there(engine):
    doc = doc_of({"notes": THREE_CHORDS})
    result = run(engine, doc, (TargetState("t1", "other"),))
    assert result.targets == (TargetState("t1", "other"),)
    assert on(result, doc) == {"t1": sorted(pitch for _, _, pitch, _ in THREE_CHORDS)}
    assert result.overflow == Overflow(short=9, missing=3)


@pytest.mark.parametrize("engine", ENGINES)
def test_an_other_track_that_was_made_goes_when_it_is_not_needed(engine):
    doc = doc_of({"notes": [(0, 1, 72, 80), (0, 1, 64, 80)]})
    result = run(engine, doc, (*targets("vn1", "va"), TargetState("t3", "other", auto=True)))
    assert result.targets == targets("vn1", "va")
    assert on(result, doc) == {"t1": [72], "t2": [64]}


@pytest.mark.parametrize("engine", ENGINES)
def test_an_other_track_that_was_made_stays_while_a_fixed_note_names_it(engine):
    doc = doc_of({"notes": [(0, 1, 60, 80)]}, {"notes": [(0, 1, 72, 80), (0, 1, 64, 80)]})
    state = default_state(doc)
    made = (*targets("vn1", "va"), TargetState("t3", "other", auto=True))
    state = replace(state, sources={**state.sources, "1": replace(state.sources["1"], use=False)},
                    targets=made, manual={"1:0": ("t3",)})  # kept while its track is out of use
    result = separate(doc, state, engine=engine)
    assert result.targets == made
    assert result.placement == {"2:0": ("t2",), "2:1": ("t1",)}


@pytest.mark.parametrize("engine", ENGINES)
def test_an_other_track_of_ones_own_stays_empty(engine):
    doc = doc_of({"notes": [(0, 1, 72, 80), (0, 1, 64, 80)]})
    result = run(engine, doc, (*targets("vn1", "va"), TargetState("t3", "other")))
    assert result.targets == (*targets("vn1", "va"), TargetState("t3", "other"))
    assert on(result, doc) == {"t1": [72], "t2": [64], "t3": []}


def test_a_chord_played_unevenly_is_dealt_by_pitch():
    doc = doc_of({"notes": [(0, 1, 60, 80), (0.04, 1, 72, 80)]})  # the 72 a fiftieth of a second later
    assert on(run("deal", doc, targets("vn1", "va")), doc) == {"t1": [72], "t2": [60]}
    # One note a track before any gets two: when the 60 begins the 72 counts as on vn1, dealt or fixed there.
    assert on(run("deal", doc, targets("vn1", "va"), divisi=2), doc) == {"t1": [72], "t2": [60]}
    assert on(run("deal", doc, targets("vn1", "va"), divisi=2, manual={"1:1": ("t1",)}), doc) == {"t1": [72], "t2": [60]}


@pytest.mark.parametrize("engine", ENGINES)
def test_as_many_of_a_chord_are_seated_as_can_be(engine):
    doc = doc_of({"notes": [(0, 1, 56, 80), (0, 1, 50, 80)]})  # only the viola reaches down to 50
    result = run(engine, doc, targets("va", "vn1"))
    assert on(result, doc) == {"t1": [50], "t2": [56]}
    assert result.overflow == Overflow()


def test_a_track_that_refused_one_note_is_still_tried_for_another():
    # The 65 fixed on vn1 just before the chord is held as written until 990, past the chord's start (960):
    # it keeps the chord's 65 off vn1, but not the 60. 1:0 is the fixed 65, 1:1 60, 1:2 65, 1:3 85.
    doc = doc_of({"notes": [(1.75, 0.3125, 65, 80), (2, 1, 85, 80), (2, 1, 65, 80), (2, 1, 60, 80)]})
    result = run("deal", doc, targets("vc", "vn1", "vn2"), ranges={**DEFAULT_RANGES, "vc": (36, 70), "vn2": (80, 103)},
                 manual={"1:0": ("t2",)})
    assert result.placement == {"1:0": ("t2",), "1:1": ("t2",), "1:2": ("t1",), "1:3": ("t3",)}
    assert result.overflow == Overflow() and result.targets == targets("vc", "vn1", "vn2")


def test_a_free_track_in_range_takes_the_note_though_its_row_stands_below():
    # The notes above, by the rules engine: the cello takes the 65 (the fixed 65 keeps it off the first violin), the
    # first violin the 60, and the 85 has a seat only on the second violin, listed last. Above and below are the
    # score's: the second violin stands under the first violin, not under the cello as well, and the 85 is seated.
    doc = doc_of({"notes": [(1.75, 0.3125, 65, 80), (2, 1, 85, 80), (2, 1, 65, 80), (2, 1, 60, 80)]})
    result = run("rules", doc, targets("vc", "vn1", "vn2"), ranges={**DEFAULT_RANGES, "vc": (36, 70), "vn2": (80, 103)},
                 manual={"1:0": ("t2",)})
    assert result.placement == {"1:0": ("t2",), "1:1": ("t2",), "1:2": ("t1",), "1:3": ("t3",)}
    assert result.overflow == Overflow() and result.targets == targets("vc", "vn1", "vn2")


@pytest.mark.parametrize("engine", ENGINES)
def test_a_pinned_note_gets_its_seat_from_a_free_note(engine):
    doc = doc_of({"name": "Violin", "notes": [(0, 1, 60, 80)]}, {"notes": [(0, 1, 72, 80)]})
    result = run(engine, doc, targets("vn1", "vn2"))
    assert on(result, doc) == {"t1": [60], "t2": [72]}
    assert result.overflow == Overflow()


@pytest.mark.parametrize("engine", runtime_marked(ENGINES, "model"))
def test_no_notes_to_place(engine):
    doc = doc_of({"notes": [(0, 1, 72, 80)]}, {"notes": [(0, 1, 64, 80)]})
    state = default_state(doc)
    state = replace(state, sources={id: replace(source, use=False) for id, source in state.sources.items()},
                    targets=targets("vn1", "va"))
    assert separate(doc, state, engine=engine) == Separation(state.targets, {}, Overflow(), engine)


NAMES = ("", "Violin", "Viola", "Bass")


def random_case(rng):
    """A made-up piece and a state to separate it with."""
    tracks = []
    for _ in range(rng.randint(1, 3)):
        notes = [(rng.randint(0, 64) / 4, rng.randint(1, 16) / 4, rng.randint(20, 110), 80)
                 for _ in range(rng.randint(5, 40))]
        pedal = [(rng.randint(0, 64) / 4, rng.choice((0, 63, 64, 127))) for _ in range(rng.randint(0, 4))]
        track = {"notes": notes, "cc": {64: pedal}}
        name = rng.choice(NAMES)
        if name:
            track["name"] = name
        tracks.append(track)
    doc = doc_of(*tracks)

    kinds = [rng.choice(STRINGS) for _ in range(rng.randint(0, 6))]
    if kinds and rng.random() < 0.4:
        kinds[rng.randrange(len(kinds))] = "other"
    made = tuple(TargetState(f"t{i}", kind, auto=kind == "other" and rng.random() < 0.5)
                 for i, kind in enumerate(kinds, 1))
    ranges = {instrument: (low + rng.randint(0, 5), high - rng.randint(0, 5)) if rng.random() < 0.5 else (low, high)
              for instrument, (low, high) in DEFAULT_RANGES.items()}
    every = [note_id(track.id, i) for track in doc.tracks for i in range(len(track.notes))]
    manual = {id: tuple(rng.sample([t.id for t in made], min(len(made), rng.randint(0, 2))))
              for id in rng.sample(every, min(len(every), rng.randint(0, 5)))}
    state = replace(default_state(doc), targets=made, divisi=rng.randint(1, 3), pedal=rng.random() < 0.5,
                    ranges=ranges, manual=manual)
    return doc, state


def on_track(track, result, notes):
    return [notes[id] for id, where in result.placement.items() if track in where]


def most_together(id, track, result, notes):
    """The most notes of the track that sound at one time while the note sounds, itself counted."""
    there, note = on_track(track, result, notes), notes[id]
    times = [note.start] + [other.start for other in there if note.start < other.start < note.until]
    return max(sum(1 for other in there if other.start <= time < other.until) for time in times)


def same_pitch_overlap(id, track, result, notes):
    """Whether another note of the note's pitch on the track overlaps it as written."""
    note = notes[id]
    return any(other.id != id and other.pitch == note.pitch and other.start < note.end and note.start < other.end
               for other in on_track(track, result, notes))


@pytest.mark.parametrize("engine", ENGINES)
def test_whatever_the_input_the_constraints_hold(engine):
    rng = random.Random(20261211)
    for case in range(200):
        doc, state = random_case(rng)
        result = separate(doc, state, engine=engine)
        notes = {s.id: s for s in sounding(doc, state)}
        assert set(result.placement) == set(notes)                                   # every note that plays, once
        ids = {t.id: t for t in result.targets}
        other = next((t.id for t in result.targets if t.instrument == "other"), None)
        for id, where in result.placement.items():
            if id in state.manual:
                assert where == tuple(state.manual[id])                              # a fixed note is where it was put
                continue
            assert len(where) == 1 and where[0] in ids                               # exactly one track, and one that exists
            target = ids[where[0]]
            if target.instrument != "other":
                low, high = state.ranges[target.instrument]
                assert low <= notes[id].pitch <= high                                # inside the range
                pinned = state.sources[notes[id].source].instrument
                assert pinned in ("other", target.instrument)                        # a pinned note on its instrument
                assert most_together(id, where[0], result, notes) <= state.divisi    # divisi, counting by `until`
                assert not same_pitch_overlap(id, where[0], result, notes)           # as written, start..end
        sent = sum(1 for id, where in result.placement.items() if id not in state.manual and where == (other,))
        assert sent == result.overflow.short + result.overflow.out_of_range + result.overflow.pinned


def sounding_on_track(track, result, prep):
    """(start, stop) seconds of each note on the track: to its held end, or to the first later note
    on the same track that the pair rule takes."""
    index = {note.id: i for i, note in enumerate(prep.notes)}
    mine = [index[id] for id, where in result.placement.items() if track in where]
    return {prep.notes[i].id: (prep.starts[i],
                               min([prep.ends[i]] + [prep.starts[j] for j in mine if prep.legato(i, j)]))
            for i in mine}


@pytest.mark.parametrize("engine", ("rules", "model"))
def test_whatever_the_input_no_track_sounds_more_than_its_divisi_counting_legato_within_the_track(engine):
    # Stricter than counting by `until`, which a later note of any track may cut: here only a later note of the
    # same track ends a note by legato. The dealing engine counts by `until` and is held to that count only: a
    # note it takes as ended by a legato note of another track may still sound under the next note of its own. The
    # two engines that search hold to it.
    rng = random.Random(20261213)
    for case in range(200):
        doc, state = random_case(rng)
        result = separate(doc, state, engine=engine)
        prep = prepared(doc, state)
        for target in result.targets:
            if target.instrument == "other":
                continue
            sounds = sounding_on_track(target.id, result, prep)
            for id, (start, stop) in sounds.items():
                if id in state.manual:
                    continue
                times = [start] + [begin for begin, _ in sounds.values() if start < begin < stop]
                most = max(sum(1 for begin, end in sounds.values() if begin <= at < end) for at in times)
                assert most <= divisi_of(state, target)


@pytest.mark.parametrize("engine", ENGINES)
def test_the_same_input_gives_the_same_result(engine):
    for seed in range(5):
        first, again = (separate(*random_case(random.Random(seed)), engine=engine) for _ in range(2))
        assert first == again and list(first.placement.items()) == list(again.placement.items())


@pytest.mark.parametrize("engine", ENGINES)
def test_a_target_with_its_own_divisi_takes_that_many_notes_at_once(engine):
    doc = doc_of({"notes": [(0, 1, 76, 80), (0, 1, 72, 80), (0, 1, 67, 80)]})  # in the first violin's range
    own = lambda divisi: (TargetState("t1", "vn1", divisi=divisi),)
    two = run(engine, doc, own(2), divisi=1)
    assert on(two, doc) == {"t1": [72, 76], "t2": [67]} and two.overflow == Overflow(short=1, missing=1)
    one = run(engine, doc, own(1), divisi=2)
    assert on(one, doc) == {"t1": [76], "t2": [67, 72]} and one.overflow == Overflow(short=2, missing=2)
    for divisi in (1, 2, 3):  # none of its own: the piece's
        assert on(run(engine, doc, own(None), divisi=divisi), doc)["t1"] == [76, 72, 67][:divisi][::-1]
    # the other track that is made has no settings of its own
    assert two.targets == (*own(2), TargetState("t2", "other", auto=True))


@pytest.mark.parametrize("engine", ENGINES)
def test_an_own_divisi_equal_to_the_pieces_places_as_none_of_its_own(engine):
    # Every target given its own divisi equal to the piece's: the same placement as with none of its own.
    for seed in range(20):
        doc, state = random_case(random.Random(seed))
        same = tuple(replace(t, divisi=state.divisi) for t in state.targets)
        assert (separate(doc, replace(state, targets=same), engine=engine).placement
                == separate(doc, state, engine=engine).placement)


@pytest.mark.parametrize("engine", ENGINES)
def test_whatever_the_input_a_track_holds_no_more_than_its_own_divisi(engine):
    rng = random.Random(20261212)
    for case in range(100):
        doc, state = random_case(rng)
        own = tuple(replace(t, divisi=rng.choice((None, 1, 2, 3))) for t in state.targets)
        state = replace(state, targets=own)
        result = separate(doc, state, engine=engine)
        notes = {s.id: s for s in sounding(doc, state)}
        mine = {t.id: t for t in own}
        for id, where in result.placement.items():
            if id in state.manual or where[0] not in mine or mine[where[0]].instrument == "other":
                continue
            assert most_together(id, where[0], result, notes) <= divisi_of(state, mine[where[0]])


@pytest.mark.parametrize("engine", ENGINES)
def test_auto_arrange_chooses_as_before_and_keeps_the_settings_of_the_targets_it_uses_again(engine):
    doc = doc_of({"notes": [(beat, 1, pitch, 80) for beat in range(20) for pitch in (76, 67, 60, 48)]})
    plain = replace(default_state(doc), targets=(TargetState("t1", "vn1"), TargetState("t2", "vc"), TargetState("t3", "cb")))
    own = replace(plain, divisi=4, targets=(TargetState("t1", "vn1", divisi=4, doubling_main=False),
                                            TargetState("t2", "vc", divisi=3, doubling_sub=True),
                                            TargetState("t3", "cb", divisi=2, doubling_main=True)))
    before, after = auto_targets(doc, plain, engine=engine), auto_targets(doc, own, engine=engine)
    assert [t.instrument for t in after] == [t.instrument for t in before] == ["vn1", "vn2", "va", "vc"]
    assert [t.id for t in after] == [t.id for t in before] == ["t1", "t4", "t5", "t2"]
    assert after[0] == TargetState("t1", "vn1", divisi=4, doubling_main=False)
    assert after[3] == TargetState("t2", "vc", divisi=3, doubling_sub=True)
    assert all((t.divisi, t.doubling_main, t.doubling_sub) == (None, None, None) for t in after[1:3])
    # a target a fixed note keeps: as it is, and its own divisi draws no notes to it in the choice
    fixed = replace(own, targets=(TargetState("t1", "vn1", divisi=4),), manual={"1:3": ("t1",)})
    kept = auto_targets(doc, fixed, engine=engine)
    assert [t.instrument for t in kept] == ["vn1", "vn2", "va", "vc"] and kept[0] == TargetState("t1", "vn1", divisi=4)


def test_with_the_dealing_engine_doubling_changes_nothing():
    # Doubling is the rules engine's: the dealing engine places every note as before, on one track.
    for seed in range(5):
        doc, state = random_case(random.Random(seed))
        own = tuple(replace(t, doubling_main=True, doubling_sub=True) for t in state.targets if t.instrument != "other")
        for doubling in (replace(state, doubling=True), replace(state, doubling=True, targets=own)):
            assert separate(doc, doubling, engine="deal") == separate(doc, replace(doubling, doubling=False), engine="deal")


SIX = [(0, 1, pitch, 80) for pitch in (84, 79, 72, 67, 60, 48)]  # six notes at once


def test_the_hint_is_the_first_divisi_that_leaves_no_note_short():
    # Six notes at once on four tracks of divisi 1: two lack a seat, and with divisi 2 none does.
    doc = doc_of({"notes": SIX})
    result = run("rules", doc, targets("vn1", "vn2", "va", "vc"))
    assert result.overflow == Overflow(short=2, missing=2, divisi_hint=2)
    # three notes at once on one track: the second of the two divisi tried, 3
    doc = doc_of({"notes": SIX[:3]})
    assert run("rules", doc, targets("vn1")).overflow == Overflow(short=2, missing=2, divisi_hint=3)
    # counted from the piece's divisi: four at once on two tracks ask for 2, on one track already at 2 for 4
    doc = doc_of({"notes": SIX[:4]})
    assert run("rules", doc, targets("vn1", "vn2"), divisi=1).overflow.divisi_hint == 2
    assert run("rules", doc, targets("vn1"), divisi=2).overflow == Overflow(short=2, missing=2, divisi_hint=4)
    # the dealing engine gives none, nor does the rules engine asked for none
    assert run("deal", doc_of({"notes": SIX}), targets("vn1", "vn2", "va", "vc")).overflow.divisi_hint is None
    state = replace(default_state(doc), targets=targets("vn1"))
    assert separate(doc, state, engine="rules", hint=False).overflow == Overflow(short=3, missing=3)


def test_no_hint_when_two_more_would_not_do_and_none_when_nothing_is_short(monkeypatch):
    # Four notes at once on one track: divisi 2 and 3 leave notes short.
    doc = doc_of({"notes": SIX[:4]})
    assert run("rules", doc, targets("vn1")).overflow == Overflow(short=3, missing=3)
    # A track's own divisi stays as it is: the piece's raised, it holds no more.
    own = (TargetState("t1", "vn1", divisi=1), TargetState("t2", "vn2"))
    assert run("rules", doc, own).overflow == Overflow(short=2, missing=2, divisi_hint=3)
    assert run("rules", doc, (TargetState("t1", "vn1", divisi=1),)).overflow == Overflow(short=3, missing=3)
    # Nothing short (a note out of every range is no note short of a seat): none, and no more searches than the one.
    searches = []
    real = separate_module._decode
    monkeypatch.setattr(separate_module, "_decode", lambda *args, **kwargs: searches.append(1) or real(*args, **kwargs))
    above = doc_of({"notes": SIX[:4] + [(1, 1, 106, 80)]})
    assert run("rules", above, targets("vn1", "vn2", "va", "vc")).overflow == Overflow(out_of_range=1)
    assert len(searches) == 1
    # Where a count of the seats shows that a divisi leaves notes short (four at once, two or three seats), no search
    # is run for it: here none beyond the render's own.
    searches.clear()
    assert run("rules", doc, targets("vn1")).overflow == Overflow(short=3, missing=3)
    assert len(searches) == 1
    # Where the count cannot tell, the search is asked: one for divisi 2, which seats all.
    searches.clear()
    assert run("rules", doc, targets("vn1", "vn2")).overflow.divisi_hint == 2
    assert len(searches) == 2
    # Two notes of one pitch at once on one track, which no divisi seats, though the count of seats cannot tell: the
    # two divisi are searched in vain. With a divisi of the track's own the piece's changes no seat, and nothing is
    # searched for it.
    twice = doc_of({"notes": [(0, 1, 72, 80)]}, {"notes": [(0, 1, 72, 80)]})
    searches.clear()
    assert run("rules", twice, targets("vn1")).overflow == Overflow(short=1, missing=1)
    assert len(searches) == 3
    searches.clear()
    assert run("rules", twice, (TargetState("t1", "vn1", divisi=2), TargetState("t2", "other"))).overflow == \
           Overflow(short=1, missing=1)
    assert len(searches) == 1


def test_the_hint_is_looked_for_only_as_far_as_its_budget_of_branches(monkeypatch):
    # Six notes at once on four tracks: divisi 2 seats them all. With a budget of one branch each search the hint
    # runs is cut short, which counts as notes short for that divisi: none is named. The render is untouched.
    doc = doc_of({"notes": SIX})
    quartet = targets("vn1", "vn2", "va", "vc")
    full = run("rules", doc, quartet)
    assert full.overflow.divisi_hint == 2
    monkeypatch.setattr(separate_module, "HINT_BRANCHES", 1)
    cut = run("rules", doc, quartet)
    assert cut.overflow == Overflow(short=2, missing=2) and cut.placement == full.placement
    # cut short at divisi 2 but not at 3, the next divisi is still tried: four at once on two tracks (which seat with
    # 2, the search not cut) are named 3
    budgets = []
    real = separate_module._decode

    def watched(prep, state, **settings):
        budgets.append(settings.get("budget"))
        if state.divisi == 2:
            raise decode_module.OutOfBudget(2, 1)
        return real(prep, state, **settings)

    monkeypatch.setattr(separate_module, "HINT_BRANCHES", 10**9)
    monkeypatch.setattr(separate_module, "_decode", watched)
    assert run("rules", doc_of({"notes": SIX[:4]}), targets("vn1", "vn2")).overflow.divisi_hint == 3
    assert budgets == [None, 10**9, 10**9]  # the render has none; each search of the hint has the budget


def test_the_hint_is_searched_as_wide_as_the_render(monkeypatch):
    # Six notes at once on four tracks: the render, then one search of the hint (divisi 2 seats them all), both
    # keeping the render's own number of paths, the program's or the one asked for.
    widths = []
    real = separate_module._decode

    def watched(prep, state, **settings):
        widths.append(settings.get("width", decode_module.WIDTH))
        return real(prep, state, **settings)

    monkeypatch.setattr(separate_module, "_decode", watched)
    doc = doc_of({"notes": SIX})
    state = replace(default_state(doc), targets=targets("vn1", "vn2", "va", "vc"))
    for width, used in ((None, decode_module.WIDTH), (1, 1), (8, 8)):
        widths.clear()
        assert separate(doc, state, engine="rules", width=width).overflow.divisi_hint == 2
        assert widths == [used, used], width


# Sample sketches as they open, with the targets of the quartet or of a first violin and a cello, on which the render
# leaves notes short of a seat and names a divisi or once named one: .one sketches, and two .human ones, chosen so
# that the test takes well under a minute. (A search of the hint narrower than the render's own named divisi 2 for
# both Borodin sketches with the quartet, which leave a note short at 2, and 3 for the Dvorak sketch and the played
# first movement of Eine kleine Nachtmusik with a first violin and a cello, which leave one and six short at 3.)
HINTED = [(f"{piece}.one.mid", instruments) for instruments, pieces in (
    (("vn1", "vn2", "va", "vc"), ("bach-bwv1043-double-concerto", "borodin-quartet-2", "grieg-aases-death",
                                  "haydn-op76-3-emperor", "mozart-k525-2", "tchaikovsky-quartet-1")),
    (("vn1", "vc"), ("bach-bwv1043-double-concerto", "dvorak-quartet-12-american", "haydn-op76-3-emperor",
                     "tchaikovsky-quartet-1"))) for piece in pieces]
HINTED += [("borodin-quartet-2.human.mid", ("vn1", "vn2", "va", "vc")), ("mozart-k525-1.human.mid", ("vn1", "vc"))]


@pytest.mark.parametrize("name, instruments", HINTED)
def test_a_divisi_the_render_names_seats_every_note_when_the_piece_is_rendered_with_it(name, instruments):
    doc = parse_midi((SAMPLES / "sketches" / name).read_bytes())
    state = replace(default_state(doc), targets=targets(*instruments))
    found = separate(doc, state, engine="rules").overflow
    assert found.short > 0
    if found.divisi_hint is not None:
        assert separate(doc, replace(state, divisi=found.divisi_hint), engine="rules", hint=False).overflow.short == 0


# Its limit (helpers.in_time), measured on 2026-12-17 in the balanced power mode (its file alone three times, all the
# tests three times): the render with its hint (which searches as wide as the render) 3.01 to 3.17 s. R_max = 3.169 /
# 0.0978 = 32.4 (its slowest over the python gauge's fastest). H 3.1 (the old 25 s over the slowest seen before, 8.1 s
# late in a long process that had rendered a hundred pieces). 3.1 × 32.4 = 100.5: 110. Tenfold: 110 / (3.061 / 0.1443)
# = 5.2. Without the hint's budget the render took 40 s in a process of its own.
HALLELUJAH_TIMES = 110


def test_the_played_hallelujah_as_it_opens_is_rendered_with_its_hint_in_time():
    # The played sketch with its wind and choir parts in use, the five strings: many notes lack a seat, divisi 2 is
    # ruled out by the count of seats, and the search at divisi 3 would take about 40 s before finding notes short
    # still. Its budget cuts it short: no divisi is named.
    doc = parse_midi((SAMPLES / "sketches" / "handel-hallelujah.human.mid").read_bytes())
    state = replace(default_state(doc), targets=targets(*STRINGS))
    result = in_time(lambda: separate(doc, state, engine="rules"), gauge=python_gauge, times=HALLELUJAH_TIMES)
    assert result.overflow.short > 0 and result.overflow.divisi_hint is None


# Its limit (helpers.in_time), measured on 2026-12-17 in the balanced power mode (its file alone three times, all the
# tests three times): the render and the search of its divisi hint 1.11 to 1.17 s. R_max = 1.166 / 0.0978 = 11.9 (its
# slowest over the python gauge's fastest). H 3 (the old 10 s over the slowest seen before, 3.3 s in a process slowed
# by the work it did before). 3 × 11.9 = 35.8: 36. Tenfold: 36 / (1.135 / 0.1443) = 4.6.
PIECE_TIMES = 36


def test_a_piece_is_separated_in_time():
    # The render and the search of its divisi hint (as wide as the render's own).
    doc = sample("mozart-k525-1.mid")
    state = replace(default_state(doc), targets=targets("vn1", "vn2", "va", "vc"))
    result = in_time(lambda: separate(doc, state), gauge=python_gauge, times=PIECE_TIMES)
    assert set(result.placement) == {id for id, _ in playing(doc, state)}


QUARTET = targets("vn1", "vn2", "va", "vc")


def test_the_program_separates_with_the_rules_unless_told_otherwise(monkeypatch):
    doc = doc_of({"notes": [(beat, 1, pitch, 80) for beat in range(8) for pitch in (79, 72, 64, 48)]})
    assert render(doc, QUARTET).engine == "rules"
    # auto-arrange chooses by the rules engine's own trials: dealing a candidate is not asked for
    def dealt(*args, **kwargs):
        raise AssertionError("auto-arrange dealt a candidate")

    monkeypatch.setattr(auto_module, "_by_dealing", dealt)
    assert [t.instrument for t in auto_targets(doc, default_state(doc))] == ["vn1", "vn2", "va", "vc"]


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("doubling", (False, True))
def test_the_placement_comes_in_the_order_the_notes_play_whatever_the_engine(engine, doubling):
    # By start, and of one start in the order of the tracks and of their notes: the order of `sounding`. (The rules
    # engine computes chord by chord, each from its highest note down; its answer comes in the same order as
    # dealing's, so that a render that follows another holds its notes in the same order.)
    low, high = [(beat, 1, 48 + beat, 80) for beat in range(8)], [(beat, 1, 72 + beat, 80) for beat in range(8)]
    doc = doc_of({"notes": low}, {"notes": high}, {"notes": [(beat + 0.5, 0.5, 60, 80) for beat in range(8)]})
    state = replace(default_state(doc), targets=QUARTET, doubling=doubling)
    found = separate(doc, state, engine=engine)
    assert list(found.placement) == [note.id for note in sounding(doc, state)]
    assert list(found.placement)[:3] == ["1:0", "2:0", "3:0"]  # (the low note first, though dealt or sought later)


@needs_runtime
def test_the_engine_is_chosen_by_name_and_an_unknown_name_is_refused():
    doc = doc_of({"notes": FOUR})
    state = replace(default_state(doc), targets=targets("vn1"))
    assert ENGINES == ("model", "rules", "deal") and DEFAULT_ENGINE == "rules"
    assert render(doc, targets("vn1")).engine == "rules"  # the program's
    assert separate(doc, state, engine="deal") == separate(doc, state, engine="deal", width=3)  # width is not read by deal
    assert separate(doc, state, engine="rules").engine == "rules"
    assert separate(doc, state, engine="model").engine == "model"  # the program's model can be used
    with pytest.raises(ValueError, match="model, rules, deal"):
        separate(doc, state, engine="nothing")


# --- the engine of the trained model --------------------------------------------------------------------------------

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "dev"))

import pin_separation  # noqa: E402

RULES_WEIGHTS, RULES_CENTRES = rules.load()


@pytest.fixture
def weighed(monkeypatch):
    """Makes the program's model weigh its search with these weights and centres (the trained network's scores as
    they are), whatever its description says."""
    def weigh(weights, centres=RULES_CENTRES):
        trained = model.load()
        assert isinstance(trained, model.Model), trained
        monkeypatch.setattr(model, "usable", lambda: replace(trained, weights=weights, centres=centres))
    return weigh


def scored_renders(monkeypatch):
    """The states the network scores pieces for while it is watched, with the scores it gives."""
    made = []
    real = model.scores

    def watched(trained, prep, state):
        found = real(trained, prep, state)
        made.append((state, prep, found))
        return found

    monkeypatch.setattr(model, "scores", watched)
    return made


@needs_runtime
def test_with_model_and_link_at_zero_the_model_engine_is_the_rules_engine(weighed):
    # The engine of the trained model, its search weighed as the rules with the network's two terms at 0: every sample
    # sketch placed as the rules' pins hold it, to the bit (the network's scores are made and given to the search).
    weighed(replace(RULES_WEIGHTS, model=0.0, link=0.0))
    pinned = json.loads((ROOT / "tests" / "pinned" / "rules.json").read_text(encoding="utf-8"))
    assert {path.name: pin_separation.pin(path, "model") for path in pin_separation.sketch_files()} == pinned
    assert pin_separation.separated(pin_separation.sketch_files()[0], "model").result.engine == "model"


@needs_runtime
def test_the_model_engine_renders_with_its_models_weights_and_the_scores_of_the_state(monkeypatch, weighed):
    # The search of a render, and those of its divisi hint, are given the model's weights and centres and one set of
    # the network's scores: those of the notes with the state's targets and fixed notes (the divisi is none of its
    # input).
    own = replace(RULES_WEIGHTS, model=1.5, link=0.75)
    centres = {**RULES_CENTRES, "va": 60.0}
    weighed(own, centres)
    made = scored_renders(monkeypatch)
    asked = []
    real = separate_module._decode
    monkeypatch.setattr(separate_module, "_decode",
                        lambda prep, state, **settings: asked.append(settings) or real(prep, state, **settings))
    doc = doc_of({"notes": SIX})
    state = replace(default_state(doc), targets=targets("vn1", "vn2", "va", "vc"), manual={"1:5": ("t1",)})
    result = separate(doc, state, engine="model")
    assert result.engine == "model" and result.overflow.divisi_hint == 2 and result.placement["1:5"] == ("t1",)
    assert len(made) == 1 and made[0][0] is state
    assert len(asked) == 2 and asked[1]["budget"] == separate_module.HINT_BRANCHES  # the render, then the hint
    assert all(settings["weights"] == own and settings["centres"] == centres and settings["scores"] is made[0][2]
               for settings in asked)


@needs_runtime
def test_the_model_engine_with_no_string_target_or_every_note_fixed_renders_as_rules_would():
    # Where the search has nothing to choose (no target that is not other, or every note fixed by hand or deleted),
    # the engine of the model places what the rules place, and says it ran. (The network still scores the notes.)
    rng = random.Random(20261229)
    for case in range(24):
        doc, state = random_case(rng)
        kinds = ((), ("other",), ("vn1", "other"), ("vn1", "va", "vc"))[case % 4]
        made = tuple(TargetState(f"t{i}", kind) for i, kind in enumerate(kinds, 1))
        manual = {}
        if any(kind != "other" for kind in kinds):  # every note fixed: on one or two targets, or deleted
            ids = [t.id for t in made]
            manual = {note_id(track.id, i): tuple(rng.sample(ids, rng.randint(0, 2)))
                      for track in doc.tracks for i in range(len(track.notes))}
        trial = replace(state, targets=made, manual=manual)
        found = separate(doc, trial, engine="model")
        assert found.engine == "model" and replace(found, engine="rules") == separate(doc, trial, engine="rules")


@needs_runtime
def test_a_fixed_note_is_known_to_the_model_and_stays_where_it_was(monkeypatch, weighed):
    # The trained network is told what is known of the notes: a note fixed by hand (here a violin's note put on the
    # viola) and the notes of a source pinned to an instrument. It takes them as that instrument's, and the notes round
    # them are scored otherwise too. The fixed note stays where it was put, however heavily the network is weighed.
    # (Put where its instrument cannot play it, a G5 on the cello, the network still finds it unlikely there, if less.)
    weighed(replace(RULES_WEIGHTS, model=50.0, link=50.0))
    upper = [(beat / 2, 0.5, (76, 77, 79, 81, 79, 77, 76, 74)[beat % 8], 80) for beat in range(24)]
    lower = [(beat, 1, (48, 50, 52, 53, 55, 53, 52, 50)[beat % 8], 80) for beat in range(12)]
    doc = doc_of({"notes": upper + lower})
    quartet = targets("vn1", "vn2", "va", "vc")
    plain = replace(default_state(doc), targets=quartet)
    by_start = sorted((note.tick, note.pitch, note_id("1", i)) for i, note in enumerate(doc.tracks[0].notes))
    moved = next(id for tick, pitch, id in by_start if pitch == 79)  # an upper note, put on the viola, the cello
    made = scored_renders(monkeypatch)
    results = [separate(doc, replace(plain, manual=manual), engine="model")
               for manual in ({}, {moved: ("t3",)}, {moved: ("t4",)})]
    assert [state.manual for state, _, _ in made] == [{}, {moved: ("t3",)}, {moved: ("t4",)}]
    assert results[1].placement[moved] == ("t3",) and results[2].placement[moved] == ("t4",)
    assert results[0].placement[moved] not in (("t3",), ("t4",))
    (_, prep, before), (_, _, on_viola), (_, _, on_cello) = made
    x, va, vc = next(i for i, note in enumerate(prep.notes) if note.id == moved), STRINGS.index("va"), STRINGS.index("vc")
    assert on_viola.instrument[x, va] < 0.1 < before.instrument[x, va]  # p over 0.9 once known
    assert on_cello.instrument[x, vc] < before.instrument[x, vc]
    others = [i for i in range(len(prep.notes)) if i != x]
    assert not np.array_equal(on_viola.instrument[others], before.instrument[others])  # the notes round it too
    # A pinned source: its notes are known as its instrument's (here the upper line named a viola's), and only on its
    # instrument's track.
    named = doc_of({"name": "Viola", "notes": upper}, {"notes": lower})
    unnamed = doc_of({"notes": upper}, {"notes": lower})
    made.clear()
    found = [separate(piece, replace(default_state(piece), targets=quartet), engine="model")
             for piece in (unnamed, named)]
    (_, prep, free), (_, _, pinned) = made
    va = STRINGS.index("va")
    ups = [i for i, note in enumerate(prep.notes) if note.source == "1"]
    assert pinned.instrument[ups, va].max() < 0.1 < free.instrument[ups, va].min()
    assert all(found[1].placement[prep.notes[i].id] in (("t3",), ("t5",)) for i in ups)  # the viola, or other
