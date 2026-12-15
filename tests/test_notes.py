"""Which notes of a track are music at all: key switches and notes put in to hold a place are not."""

from strings_separator.midi_io import Note
from strings_separator.notes import aside

PPQ = 480
LOW, HIGH = 55, 108  # a violin string's range
BASS_LOW = 23  # the widest range, for a track that is not named


def notes(*spec):
    """(beat, beats, pitch) each."""
    return [Note(round(beat * PPQ), round(length * PPQ), pitch, 80, 0) for beat, length, pitch in spec]


def tune(low=67, start=0, count=16):
    return [(start + i, 1, low + [0, 2, 4, 5, 7, 9, 7, 5][i % 8]) for i in range(count)]


def test_a_plain_line_is_all_music():
    assert aside(notes(*tune()), PPQ, LOW, HIGH) == frozenset()
    assert aside(notes((0, 4, 60)), PPQ, LOW, HIGH) == frozenset()  # one note is music
    assert aside([], PPQ, LOW, HIGH) == frozenset()


def test_short_notes_far_below_and_outside_the_range_are_key_switches():
    line = notes((0, 0.1, 24), *tune(), (8, 0.1, 26), (12, 0.1, 24))
    assert aside(line, PPQ, LOW, HIGH) == {0, 17, 18}


def test_short_notes_far_above_the_music_and_outside_the_range_are_key_switches_too():
    line = notes(*tune(low=30), (4, 0.1, 72), (9, 0.1, 74))  # a contrabass with its switches above it
    assert aside(line, PPQ, BASS_LOW, 60) == {16, 17}


def test_a_sparse_bass_line_inside_the_range_is_music():
    line = notes((0, 40, 72), (4, 1, 36), (14, 1, 38), (24, 1, 41))
    assert aside(line, PPQ, BASS_LOW, HIGH) == frozenset()


def test_a_track_with_nothing_inside_the_range_is_no_music_at_all():
    line = notes((0, 0.1, 24), (4, 0.1, 25), (8, 0.1, 26))
    assert aside(line, PPQ, LOW, HIGH) == {0, 1, 2}


def test_a_group_that_reaches_into_the_range_is_music():
    line = notes(*tune(low=79), (3, 0.1, 50), (7, 0.1, 52), (11, 0.1, 55), (13, 0.1, 57))
    assert aside(line, PPQ, LOW, HIGH) == frozenset()


def test_a_long_group_outside_the_range_is_left_as_music():
    line = notes((0, 10, 67), (0, 8, 24))
    assert aside(line, PPQ, LOW, HIGH) == frozenset()


def test_an_octave_leap_is_music():
    line = notes(*[(i, 1, 48 if i % 2 else 60) for i in range(16)])  # nothing between the two, but only an octave
    assert aside(line, PPQ, LOW, HIGH) == frozenset()


def test_two_registers_that_both_have_their_time_are_music():
    line = notes(*[(i, 1, 28 if i % 2 else 43) for i in range(16)])  # more than an octave apart, half the time each
    assert aside(line, PPQ, BASS_LOW, HIGH) == frozenset()
    long_low = notes((0, 16, 31), *tune(low=67))  # a held bass under a tune, two octaves down
    assert aside(long_low, PPQ, BASS_LOW, HIGH) == frozenset()


def test_a_low_note_at_the_start_outside_the_range_holds_the_place():
    line = notes((0, 1, 36), (3, 1, 72), (4, 1, 75), (5, 1, 77), (6, 1, 79))
    assert aside(line, PPQ, LOW, HIGH) == {0}
    line = notes((0, 0.5, 48), *tune(low=60, start=8))  # only an octave below, but alone at 0 and a rest after it
    assert aside(line, PPQ, LOW, HIGH) == {0}
    two = notes((0, 2, 36), (0, 2, 48), (3, 1, 72), (4, 1, 75), (5, 1, 77), (6, 1, 79))  # a chord with a third of the time
    assert aside(two, PPQ, LOW, HIGH) == {0, 1}


def test_a_low_note_at_the_start_inside_the_range_is_music():
    line = notes((0, 1, 36), (3, 1, 72), (4, 1, 75), (5, 1, 77), (6, 1, 79))
    assert aside(line, PPQ, BASS_LOW, HIGH) == frozenset()


def test_a_piece_that_begins_low_and_goes_straight_on_is_music():
    assert aside(notes((0, 1, 48), *tune(low=60, start=1)), PPQ, LOW, HIGH) == frozenset()  # no rest after it
    assert aside(notes((0, 2, 55), (0, 2, 62), (0, 2, 71), (0, 2, 79), *tune(low=72, start=8)), PPQ, LOW, HIGH) == frozenset()  # a chord
    assert aside(notes((0, 1, 55), *tune(low=62, start=8)), PPQ, LOW, HIGH) == frozenset()  # not an octave below what follows
    assert aside(notes((4, 0.5, 48), *tune(low=60, start=12)), PPQ, LOW, HIGH) == frozenset()  # not at the beginning


def test_a_note_without_length_is_no_music():
    line = notes(*tune(), (3, 0, 70))
    assert aside(line, PPQ, LOW, HIGH) == {16}
