"""The network's input: a row of numbers for every note that plays, made alike by the program and by training."""

import dataclasses

import numpy as np
import pytest

from helpers import make_midi
from strings_separator.midi_io import parse_midi
from strings_separator.project import default_state, state_from_json
from strings_separator.separate.features import (CANDIDATES, CONTEXT, FEATURES, FEATURES_VERSION, WINDOW,
                                                 candidate_place, features, known, spans)
from strings_separator.separate.prepare import prepared

STRINGS = ("vn1", "vn2", "va", "vc", "cb")


def piece(velocity=80):
    """A keyboard track ("Piano", no instrument) and a cello track, at 120 beats a minute (a beat is half a second).
    Beat 0: the piano's C5 G4 C4 (a beat long) over the cello's C3 (four beats); beat 1: the piano's D5 (two beats);
    beat 1.5: its G3 (half a beat)."""
    keys = [(0, 1, 72, velocity), (0, 1, 67, velocity), (0, 1, 60, velocity), (1, 2, 74, velocity),
            (1.5, 0.5, 55, velocity)]
    return parse_midi(make_midi([{"name": "Piano", "notes": keys}, {"name": "Cello", "notes": [(0, 4, 48, 70)]}]))


def state_of(doc, targets=("vn1", "vn2", "va", "vc"), manual=None):
    """The state the program opens the file with, with targets of these instruments (t1, t2, ... in turn) and the
    notes fixed by hand ({note id: target ids}), read as the page sends them."""
    return state_from_json({"targets": [{"id": f"t{k}", "instrument": instrument}
                                        for k, instrument in enumerate(targets, 1)],
                            "manual": {id: list(on) for id, on in (manual or {}).items()}}, doc)


def column(name):
    return FEATURES.index(name)


def test_the_columns_are_named_once_each_in_their_order():
    assert FEATURES_VERSION == 1
    assert len(set(FEATURES)) == len(FEATURES)
    assert FEATURES[:11] == ("pitch", "gap", "held", "chord", "from_top", "from_bottom", "above", "none_above",
                             "below", "none_below", "sounding")
    assert FEATURES[11:] == (*(f"formation_{i}" for i in STRINGS), *(f"known_{i}" for i in STRINGS), "unknown")
    assert not any("velocity" in name for name in FEATURES)


def test_each_column_of_a_small_piece():
    doc = piece()
    state = state_of(doc)
    prep = prepared(doc, state)
    assert [note.pitch for note in prep.notes] == [72, 67, 60, 48, 74, 55]  # by chord, from the highest down
    got = features(prep, state)
    assert got.dtype == np.float32 and got.shape == (6, len(FEATURES))

    def want(pitch, gap, held, chord, top, above, below, sounding):
        size = len(chord)
        return [(pitch - 60) / 12, gap, np.log1p(held / 0.01), size / 4, top / 4, (size - 1 - top) / 4,
                0 if above is None else (above - pitch) / 12, float(above is None),
                0 if below is None else (pitch - below) / 12, float(below is None), sounding / 4]

    first = (72, 67, 60, 48)
    rows = [want(72, 0, 0.5, first, 0, None, 67, 0), want(67, 0, 0.5, first, 1, 72, 60, 0),
            want(60, 0, 0.5, first, 2, 67, 48, 0), want(48, 0, 2.0, first, 3, 60, None, 0),
            # The piano's chord has ended as the D5 begins (an end on the start is not sounding); the cello sounds.
            want(74, np.log1p(50), 1.0, (74,), 0, None, None, 1),
            want(55, np.log1p(25), 0.25, (55,), 0, None, None, 2)]
    np.testing.assert_allclose(got[:, :11], np.array(rows), rtol=0, atol=1e-6)


def test_velocity_is_left_out():
    loud, soft = piece(velocity=120), piece(velocity=20)
    assert np.array_equal(features(prepared(loud, state_of(loud)), state_of(loud)),
                          features(prepared(soft, state_of(soft)), state_of(soft)))


def test_the_formation_is_the_targets_instruments():
    doc = piece()
    for targets, wanted in ((("vn1", "vn2", "va", "vc"), (1, 1, 1, 1, 0)),
                            (("vc", "vn1", "other", "vn1"), (1, 0, 0, 1, 0)),  # in any order; two of one count once
                            (("other",), (0, 0, 0, 0, 0)), ((), (0, 0, 0, 0, 0)),
                            (STRINGS, (1, 1, 1, 1, 1))):
        state = state_of(doc, targets)
        got = features(prepared(doc, state), state)
        formation = got[:, [column(f"formation_{i}") for i in STRINGS]]
        assert np.array_equal(formation, np.tile(np.array(wanted, dtype=np.float32), (len(got), 1))), targets


def test_a_note_fixed_by_hand_or_of_a_pinned_source_is_known_and_others_are_not():
    doc = piece()
    piano, cello = doc.tracks[0].id, doc.tracks[1].id
    assert default_state(doc).sources[cello].instrument == "vc"  # named so: pinned
    # The piano's notes by tick and pitch: C4, G4, C5, D5, G3. C5 fixed on the first violins, G4 on both violins,
    # C4 deleted by hand, G3 put on other; the D5 left alone.
    manual = {f"{piano}:2": ("t1",), f"{piano}:1": ("t1", "t2"), f"{piano}:0": (), f"{piano}:4": ("t5",)}
    state = state_of(doc, ("vn1", "vn2", "va", "vc", "other"), manual)
    prep = prepared(doc, state)
    by_id = {note.id: place for place, note in enumerate(prep.notes)}
    got = known(prep, state)
    assert got.dtype == np.float32 and got.shape == (6, 5)
    wanted = {f"{piano}:2": (1, 0, 0, 0, 0), f"{piano}:1": (1, 1, 0, 0, 0), f"{piano}:0": (0, 0, 0, 0, 0),
              f"{piano}:3": (0, 0, 0, 0, 0), f"{piano}:4": (0, 0, 0, 0, 0), f"{cello}:0": (0, 0, 0, 1, 0)}
    for id, row in wanted.items():
        assert tuple(got[by_id[id]]) == row, id
    rows = features(prep, state)
    assert np.array_equal(rows[:, [column(f"known_{i}") for i in STRINGS]], got)
    assert [rows[by_id[id], column("unknown")] for id in wanted] == [0, 0, 1, 1, 1, 0]
    # A pinned source's note fixed by hand elsewhere is known where the hand put it.
    state = state_of(doc, ("vn1", "vn2", "va", "vc"), {f"{cello}:0": ("t3",)})
    assert tuple(known(prep, state)[by_id[f"{cello}:0"]]) == (0, 0, 1, 0, 0)
    # A source set to no instrument is not pinned: its notes are unknown.
    loose = dataclasses.replace(state, manual={}, sources={**state.sources, cello: dataclasses.replace(
        state.sources[cello], instrument="other")})
    assert not known(prep, loose).any()


def test_the_rows_follow_the_prepared_notes_and_a_piece_without_notes_has_none():
    doc = piece()
    state = state_of(doc)
    prep = prepared(doc, state)
    assert (features(prep, state)[:, column("pitch")] * 12 + 60).tolist() == [note.pitch for note in prep.notes]
    empty = parse_midi(make_midi([{"name": "Piano", "notes": []}]))
    state = state_of(empty)
    for made in (features(prepared(empty, state), state), known(prepared(empty, state), state)):
        assert made.dtype == np.float32 and made.shape[0] == 0
    assert features(prepared(empty, state), state).shape == (0, len(FEATURES))


def test_a_notes_link_candidates_are_the_48_notes_before_it():
    # Of note x (an index into the prepared notes) the candidates are x - 1, x - 2, ... x - 48, at places 0 to 47.
    assert CANDIDATES == 48
    assert [candidate_place(60, a) for a in (59, 58, 12, 11, 60, 61)] == [0, 1, 47, None, None, None]
    assert [candidate_place(3, a) for a in (2, 0, -1)] == [0, 2, None]


def test_a_long_piece_is_cut_into_windows_of_one_length_with_context_on_each_side():
    # The rule training cuts its windows by and the program runs its model by.
    assert (WINDOW, CONTEXT) == (2048, 64) and CONTEXT >= CANDIDATES
    assert spans(0) == []
    assert spans(5, size=10, context=2) == [(0, 5, 0, 5)]
    assert spans(10, size=10, context=2) == [(0, 10, 0, 10)]
    # Windows of ten notes; the last one is taken back from the end of the piece, so it has more context before.
    assert spans(15, size=10, context=2) == [(0, 10, 0, 8), (5, 15, 8, 15)]
    assert spans(22, size=10, context=2) == [(0, 10, 0, 8), (6, 16, 8, 14), (12, 22, 14, 22)]
    for n in (1, 2047, 2048, 2049, 4032, 4033, 5000, 60_000):
        cut = spans(n)
        inner = [(inner_begin, inner_end) for _, _, inner_begin, inner_end in cut]
        assert inner == list(zip([0, *(end for _, end in inner[:-1])], [end for _, end in inner]))
        assert cut[-1][3] == n  # the inner parts are the piece, each note once
        for begin, end, inner_begin, inner_end in cut:
            assert end - begin == min(n, WINDOW)
            assert inner_begin == 0 or inner_begin - begin >= CONTEXT  # all of a note's candidates are in its window
            assert inner_end == n or end - inner_end == CONTEXT


@pytest.mark.parametrize("pedal", [False, True])
def test_held_and_sounding_follow_the_pedal(pedal):
    # The piano's C4 is written a beat long; with the pedal down to beat 3 it is held to there.
    keys = [(0, 1, 60, 80), (2, 1, 64, 80)]
    doc = parse_midi(make_midi([{"name": "Piano", "notes": keys, "cc": {64: [(0, 127), (3, 0)]}}]))
    state = dataclasses.replace(state_of(doc), pedal=pedal)
    got = features(prepared(doc, state), state)
    assert got[0, column("held")] == pytest.approx(np.log1p((1.5 if pedal else 0.5) / 0.01), abs=1e-6)
    assert got[1, column("sounding")] == (0.25 if pedal else 0)
