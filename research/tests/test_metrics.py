"""The measures of the score sheet, on small tables made by hand."""

import itertools

import numpy as np
import pytest

from lab.metrics import (accuracy, candidate_distances, head_links, jumps, link_scores, links, place_among,
                         predecessors)
from strings_separator.separate.features import CANDIDATES, candidate_place


def f(*names):
    return frozenset(names)


def test_accuracy_counts_the_notes_on_a_true_instrument():
    truth = {"a": f("vn1"), "b": f("vn2"), "c": f("va"), "d": f("vc")}
    guess = {"a": f("vn1"), "b": f("vn2"), "c": f("va"), "d": f("cb")}
    assert accuracy(truth, guess) == (3, 4)


def test_a_note_of_two_instruments_is_right_on_either():
    assert accuracy({"a": f("vn1", "vn2")}, {"a": f("vn2")}) == (1, 1)
    assert accuracy({"a": f("vn1")}, {"a": f("vn2", "vn1")}) == (1, 1)


def test_other_and_missing_are_wrong():
    truth = {"a": f("vn1"), "b": f("vn1")}
    assert accuracy(truth, {"a": f("other")}) == (0, 2)


def test_a_note_of_guess_that_truth_lacks_is_ignored():
    assert accuracy({"a": f("vn1")}, {"a": f("vn1"), "z": f("va")}) == (1, 1)


def test_links_join_neighbouring_onsets():
    assert links({"t": [(0, "a"), (480, "b"), (960, "c")]}) == {("a", "b"), ("b", "c")}


def test_links_do_not_need_the_notes_in_order():
    assert links({"t": [(960, "c"), (0, "a"), (480, "b")]}) == {("a", "b"), ("b", "c")}


def test_a_chord_links_to_every_note_of_the_next():
    assert links({"t": [(0, "a"), (0, "b"), (480, "c")]}) == {("a", "c"), ("b", "c")}


def test_links_never_cross_tracks():
    assert links({"x": [(0, "a"), (480, "b")], "y": [(0, "c"), (480, "d")]}) == {("a", "b"), ("c", "d")}


def test_link_scores_of_a_perfect_and_of_a_swapped_answer():
    true = links({"A": [(0, "a1"), (1, "a2"), (2, "a3"), (3, "a4")], "B": [(0, "b1"), (1, "b2"), (2, "b3"), (3, "b4")]})
    assert link_scores(true, true) == (1.0, 1.0, 1.0)
    # The parts change places after the second note: of 6 true and 6 guessed links 4 are the same.
    swapped = links({"X": [(0, "a1"), (1, "a2"), (2, "b3"), (3, "b4")], "Y": [(0, "b1"), (1, "b2"), (2, "a3"), (3, "a4")]})
    precision, recall, f1 = link_scores(true, swapped)
    assert (precision, recall) == (4 / 6, 4 / 6)
    assert abs(f1 - 4 / 6) < 1e-12


def test_link_scores_do_not_need_the_names():
    one = links({"A": [(0, "a"), (1, "b")], "B": [(0, "c"), (1, "d")]})
    other = links({"Q": [(0, "c"), (1, "d")], "R": [(0, "a"), (1, "b")]})
    assert link_scores(one, other) == (1.0, 1.0, 1.0)


def test_nothing_guessed_scores_zero():
    true = links({"A": [(0, "a"), (1, "b")]})
    assert link_scores(true, frozenset()) == (0.0, 0.0, 0.0)
    assert link_scores(frozenset(), frozenset()) == (0.0, 0.0, 0.0)


def test_jumps_count_the_changes_of_track():
    melody = {"m": [(i, n) for i, n in enumerate("abcde")]}
    assert jumps(melody, dict(zip("abcde", ["t1", "t1", "t2", "t2", "t1"]))) == 2


def test_jumps_of_a_chord_count_once_when_no_track_is_shared():
    parts = {"m": [(0, "a"), (0, "b"), (1, "c")]}
    assert jumps(parts, {"a": "t1", "b": "t2", "c": "t2"}) == 0
    assert jumps(parts, {"a": "t1", "b": "t2", "c": "t3"}) == 1


def test_a_note_missing_from_where_is_a_track_of_its_own():
    melody = {"m": [(0, "a"), (1, "b"), (2, "c")]}
    assert jumps(melody, {"a": "t1", "c": "t1"}) == 2
    # Two unplaced notes in a row are two tracks, not one.
    assert jumps({"m": [(0, "a"), (1, "b"), (2, "c")]}, {"a": "t1"}) == 2


def test_link_scores_with_unequal_counts_tell_precision_from_recall():
    true = frozenset({("a", "b"), ("b", "c")})
    guessed = frozenset({("a", "b")})  # a subset of the truth: all of it right, half of the truth found
    precision, recall, f1 = link_scores(true, guessed)
    assert (precision, recall) == (1.0, 0.5)
    assert abs(f1 - 2 / 3) < 1e-12
    precision, recall, f1 = link_scores(guessed, true)  # the other way round
    assert (precision, recall) == (0.5, 1.0)
    assert abs(f1 - 2 / 3) < 1e-12


def test_link_scores_f1_is_the_harmonic_mean_not_the_average():
    true = frozenset({(str(i), str(i + 1)) for i in range(4)})
    guessed = frozenset({("0", "1"), ("x", "y"), ("u", "v"), ("w", "z")})  # 1 of 4 right, 1 of 4 found
    assert link_scores(true, guessed) == (0.25, 0.25, 0.25)
    one = frozenset({("0", "1")})
    precision, recall, f1 = link_scores(true, one)  # precision 1, recall 1/4
    assert abs(f1 - 2 * 1 * 0.25 / 1.25) < 1e-12


def test_a_note_is_right_when_guess_and_truth_share_an_instrument_and_that_is_all():
    # No special case for "other": the rule is only that the two sets share one.
    assert accuracy({"a": f("other")}, {"a": f("other")}) == (1, 1)
    assert accuracy({"a": f("vn1")}, {"a": f("other")}) == (0, 1)


def test_a_chord_links_to_every_note_of_the_next_chord():
    chords = {"t": [(0, "a"), (0, "b"), (480, "c"), (480, "d")]}
    assert links(chords) == {("a", "c"), ("a", "d"), ("b", "c"), ("b", "d")}


def test_jumps_with_partly_shared_tracks_count_nothing():
    parts = {"m": [(0, "a"), (0, "b"), (1, "c"), (1, "d")]}
    assert jumps(parts, {"a": "t1", "b": "t2", "c": "t2", "d": "t3"}) == 0


# --- notes that begin together within a window (a hand does not strike a chord on one tick) ----------------------


def test_notes_that_begin_within_the_window_are_one_group():
    track = {"t": [(0, "a"), (20, "b"), (500, "c")]}
    assert links(track, within=30) == {("a", "c"), ("b", "c")}
    assert links(track, within=0) == links(track) == {("a", "b"), ("b", "c")}


def test_a_group_is_measured_from_its_first_note_not_chained():
    # Each note 20 after the one before: the third is 40 after the first, so it begins a group of its own.
    track = {"t": [(0, "a"), (20, "b"), (40, "c"), (60, "d"), (500, "e")]}
    assert links(track, within=30) == {("a", "c"), ("b", "c"), ("a", "d"), ("b", "d"), ("c", "e"), ("d", "e")}


def test_a_note_exactly_the_window_after_the_first_joins_it():
    assert links({"t": [(0, "a"), (30, "b"), (500, "c")]}, within=30) == {("a", "c"), ("b", "c")}
    assert links({"t": [(0, "a"), (30.5, "b"), (500, "c")]}, within=30) == {("a", "b"), ("b", "c")}


def test_jumps_take_the_same_groups():
    melody = {"m": [(0, "a"), (20, "b"), (500, "c")]}
    where = {"a": "t1", "b": "t2", "c": "t2"}
    assert jumps(melody, where, within=30) == 0  # {t1, t2} then {t2}: a track shared
    assert jumps(melody, where, within=0) == jumps(melody, where) == 1  # t1 to t2
    # Measured from the first note: {a, b} on t1, then {c, d} on t2, a jump (one chained group would have none).
    chained = {"m": [(0, "a"), (20, "b"), (40, "c"), (60, "d")]}
    assert jumps(chained, {"a": "t1", "b": "t1", "c": "t2", "d": "t2"}, within=30) == 1
    # Exactly the window after the first joins it.
    assert jumps({"m": [(0, "a"), (30, "b")]}, {"a": "t1", "b": "t2"}, within=30) == 0


def test_the_groups_do_not_depend_on_the_order_of_the_notes():
    notes = [(0, "b"), (0, "a"), (20, "c"), (40, "d"), (60, "e"), (500, "f"), (520, "g")]
    where = {"a": "t1", "b": "t2", "c": "t1", "d": "t2", "e": "t1", "f": "t2", "g": "t1"}
    found = {(links({"t": order}, within=30), jumps({"t": order}, where, within=30))
             for order in itertools.permutations(notes)}
    assert len(found) == 1


# --- the link head of the network alone ---------------------------------------------------------------------------


def logits(x, start, by_note=()):
    """A row of link logits of note x: -5 at every candidate place but those of the notes given ({note: logit}, at
    their places as the program numbers them, `features.candidate_place`), then the start."""
    row = np.full(CANDIDATES + 1, -5.0)
    row[CANDIDATES] = start
    for note, value in dict(by_note).items():
        row[candidate_place(x, note)] = value
    return row


def test_a_note_is_taken_to_continue_its_most_probable_candidate_on_its_own_instrument():
    chord = [0, 0, 1, 2, 3, 4]
    on = [f("vn1"), f("vc"), f("vn1", "vn2"), f("vc"), f("vn1"), f("vn1")]
    main = ["vn1", "vc", "vn2", "vc", "vn1", "vn1"]
    link = np.stack([
        logits(0, -1.0),  # no candidate: none
        logits(1, -1.0, {0: 9.0}),  # the note before it is of its own chord: never continued
        logits(2, -1.0, {1: 9.0, 0: 9.0}),  # neither note before it is on its instrument (vn2)
        logits(3, 1.0, {2: 5.0, 1: 2.0, 0: 7.0}),  # of those on the cello (note 1 only) the highest, over the start
        logits(4, 3.0, {2: 3.0, 0: 3.0}),  # as high as a candidate (a doubled note on vn1 and vn2, or note 0): none
        logits(5, 0.0, {4: 1.0, 2: 4.0, 0: 4.0})])  # of two candidates as high, the nearer
    assert predecessors(link, on, main, chord).tolist() == [-1, -1, -1, candidate_place(3, 1), -1,
                                                            candidate_place(5, 2)]
    assert predecessors(np.zeros((0, CANDIDATES + 1)), [], [], []).tolist() == []


def test_another_number_of_candidates_takes_the_nearest_notes_numbered_as_the_program_numbers_its_own():
    # Only an experiment of training asks for another number; the program's is CANDIDATES.
    for x in range(120):
        for a in range(-2, x + 2):
            assert place_among(x, a) == candidate_place(x, a)
            for candidates in (24, 96):
                place = place_among(x, a, candidates)
                assert place == (x - 1 - a if 0 <= a < x and x - 1 - a < candidates else None), (x, a, candidates)
                if place is not None and candidate_place(x, a) is not None:
                    assert place == candidate_place(x, a)
    assert candidate_distances(24).tolist() == list(range(1, 25))
    assert candidate_distances(96).tolist() == list(range(1, 97))
    # The link head read with 24 candidates: note 30 continues note 10 (place 19); its width is 25.
    chord = list(range(31))
    on, main = [f("vn1")] * 31, ["vn1"] * 31
    link = np.full((31, 25), -5.0)
    link[:, 24] = 0.0
    link[30, place_among(30, 10, 24)] = 2.0
    assert predecessors(link, on, main, chord, candidates=24).tolist() == [-1] * 30 + [19]
    with pytest.raises(ValueError, match="options"):
        predecessors(link, on, main, chord)  # the program's number reads 49 options


def test_the_link_heads_counts_take_a_predecessor_out_of_reach_as_a_true_link_never_found():
    predicted = np.array([-1, -1, -1, 1, -1, 2, 0])
    answers = np.array([-1, -1, 1, 1, -1, 2, 3])  # note 4's predecessor is further back than the candidates
    mask = np.array([1, 1, 1, 1, 0, 1, 1], dtype=np.float32)
    assert head_links(predicted, answers, mask) == (5, 3, 2)  # true, guessed, both
