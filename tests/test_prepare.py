import random
from dataclasses import replace
from pathlib import Path

import pytest

from helpers import make_midi, without_notes
from strings_separator.midi_io import parse_midi
from strings_separator.project import default_state, playing
from strings_separator.separate.prepare import Prepared, Sounding, chords, legato_pair, prepared, sounding

ROOT = Path(__file__).resolve().parents[1]


def one_track(notes, **track):
    """A document of one track and the state it opens with. Notes are (start beat, length in beats,
    pitch); a beat is 480 ticks and half a second."""
    doc = parse_midi(make_midi([{"notes": [(*note, 80) for note in notes], **track}]))
    return doc, default_state(doc)


def untils(doc, state):
    return [note.until for note in sounding(doc, state)]


def test_a_note_sounds_as_long_as_it_is_written():
    doc, state = one_track([(0, 1, 60), (1, 1, 62)])
    assert sounding(doc, state) == [Sounding("1:0", "1", 60, 0, 480, 480, 480, 80),
                                    Sounding("1:1", "1", 62, 480, 960, 960, 960, 80)]


def test_a_slight_overlap_is_legato_not_a_chord():
    doc, state = one_track([(0, 1.1, 60), (1, 1, 62)])
    assert untils(doc, state)[0] == 480


def test_an_overlap_under_a_tenth_of_a_second_is_legato_whatever_follows():
    # a two-second note; the later note begins 0.19 beat, 0.095 s, before its end
    for later in (1, 0.19):  # one goes on, the other ends with the earlier note
        doc, state = one_track([(0, 4, 60), (3.81, later, 64)])
        assert untils(doc, state)[0] == 1829


def test_a_longer_overlap_is_legato_when_the_later_note_goes_on_longer_than_it_overlapped():
    for later in (1, 0.81):  # an overlap of 0.4 beat, 0.2 s; the later note goes on 0.6 beat, or 0.41 beat
        doc, state = one_track([(0, 4, 60), (3.6, later, 64)])
        assert untils(doc, state)[0] == 1728


def test_a_longer_overlap_is_not_legato_when_the_later_note_does_not_outlast_it():
    for later in (0.4, 0.2, 0.7, 0.8):  # ends with the earlier, ends before it, goes on 0.3 beat, goes on as long
        doc, state = one_track([(0, 4, 60), (3.6, later, 64)])
        assert untils(doc, state)[0] == 1920


# A time exactly on a bound, exact in ticks, is a written time: it counts as neither shorter nor longer than the
# bound. The tempo map's seconds are floats that
# are not exact at these tempos (a tick is 1/800, 1/600 or 1/1200 of a second), so such a time lands a hair above
# its bound at some places of a piece and a hair below at others; every figure is put at many places.
PLACES = [960 + 2525 * k for k in range(16)]  # where the earlier notes end; the figures never touch each other


def legato_at(bpm, overlap, later, *, earlier=960):
    """Whether rule 2 cut the earlier note of each figure, at each of PLACES, as a set: one track at `bpm`, ppq 480;
    a figure is an earlier note of `earlier` ticks and a later note that begins `overlap` ticks before its end and
    lasts `later` ticks."""
    notes = []
    for place in PLACES:
        notes += [((place - earlier) / 480, earlier / 480, 60), ((place - overlap) / 480, later / 480, 64)]
    doc = parse_midi(make_midi([{"notes": [(*note, 80) for note in notes]}], tempos=((0, bpm),)))
    cut = {note.start: note.until < note.end for note in sounding(doc, default_state(doc))}
    return {cut[place - earlier] for place in PLACES}


def test_an_overlap_of_exactly_a_tenth_of_a_second_is_not_shorter_than_a_tenth_wherever_it_falls():
    for bpm, tenth in ((100, 80), (75, 60), (150, 120)):  # a tenth of a second in ticks
        assert legato_at(bpm, tenth, tenth) == {False}  # the later note ends with the earlier one
        assert legato_at(bpm, tenth, 960) == {True}  # legato only because the later note goes on (the second clause)
        assert legato_at(bpm, tenth - 1, tenth - 1) == {True}  # a tick shorter
        assert legato_at(bpm, tenth + 1, tenth + 1) == {False}  # a tick longer, and nothing outlasts it


def test_an_overlap_of_exactly_a_quarter_of_a_second_is_never_legato():
    for bpm, quarter in ((100, 200), (75, 150), (150, 300)):  # a quarter of a second in ticks
        assert legato_at(bpm, quarter, 960) == {False}  # though the later note goes on long after
        assert legato_at(bpm, quarter - 1, 960) == {True}


def test_a_later_note_that_goes_on_exactly_as_long_as_it_overlapped_is_not_legato():
    for bpm, overlap in ((100, 160), (75, 120), (150, 180)):  # 0.2, 0.2 and 0.15 s
        assert legato_at(bpm, overlap, 2 * overlap) == {False}
        assert legato_at(bpm, overlap, 2 * overlap + 1) == {True}  # it goes on a tick longer


def test_the_bounds_are_a_tenth_and_a_quarter_of_a_second():
    # at 100 beats a minute a tick is 1/800 s: 72 ticks are 0.09 s, 88 are 0.11, 192 are 0.24 and 208 are 0.26
    assert legato_at(100, 72, 72) == {True}  # shorter than the first bound, nothing outlasts it
    assert legato_at(100, 88, 88) == {False}
    assert legato_at(100, 192, 960) == {True}  # shorter than the second, and the later note goes on
    assert legato_at(100, 208, 960) == {False}


def test_the_later_note_outlasts_by_its_own_end_when_the_notes_are_given_out_of_order():
    # The later note is given first (the first track); it goes on 0.6 beat after the earlier one (the second track)
    # ends, over an overlap of 0.4 beat (0.2 s): legato. The earlier note's own end would not outlast anything.
    doc = parse_midi(make_midi([{"notes": [(3.6, 1, 64, 80)]}, {"notes": [(0, 4, 60, 80)]}]))
    assert {note.id: note.until for note in sounding(doc, default_state(doc))}["2:0"] == 1728


def test_with_the_pedal_toggle_the_later_note_outlasts_by_its_pedalled_end():
    # Written, the later note ends with the earlier one (0.2 s of overlap, nothing after); the pedal of its own
    # track holds it to beat 6, a second after the earlier note's end, and the earlier note's track has no pedal.
    doc = parse_midi(make_midi([{"notes": [(0, 4, 60, 80)]},
                                {"notes": [(3.6, 0.4, 64, 80)], "cc": {64: [(3.5, 127), (6, 0)]}}]))
    state = default_state(doc)
    assert {note.id: note.until for note in sounding(doc, state)}["1:0"] == 1920
    assert {note.id: note.until for note in sounding(doc, replace(state, pedal=True))}["1:0"] == 1728


def test_the_bounds_are_seconds_through_a_change_of_tempo():
    # 120 beats a minute, then 30 from beat 3.9: the later note begins 0.05 beat before the change and the earlier
    # note ends 0.1 beat after it, an overlap of 0.025 + 0.2 = 0.225 s (0.075 s at the first tempo)
    for later, legato in ((0.15, False), (1, True)):  # ends with the earlier note, or goes on two seconds after
        doc = parse_midi(make_midi([{"notes": [(0, 4, 60, 80), (3.85, later, 64, 80)]}], tempos=((0, 120), (3.9, 30))))
        assert untils(doc, default_state(doc))[0] == (1848 if legato else 1920)


def test_an_overlap_over_a_quarter_of_a_second_is_never_legato():
    doc, state = one_track([(0, 4, 60), (3.4, 4, 64)])  # 0.3 s
    assert untils(doc, state)[0] == 1920


def test_the_half_of_the_note_bounds_both_ways_of_legato():
    doc, state = one_track([(0, 0.3, 60), (0.1, 2, 64)])  # 0.1 s of a note of 0.15 s
    assert untils(doc, state)[0] == 144
    doc, state = one_track([(0, 0.9, 60), (0.425, 2, 64)])  # 0.2375 s of a note of 0.45 s
    assert untils(doc, state)[0] == 432


def test_the_first_later_note_that_passes_is_the_one():
    # the first later note ends with the earlier one and fails; the second goes on and passes
    doc, state = one_track([(0, 4, 60), (3.6, 0.4, 64), (3.7, 1, 67)])
    assert untils(doc, state)[0] == 1776


def test_an_overlap_of_more_than_half_the_note_is_a_chord():
    doc, state = one_track([(0, 1, 60), (0.4, 1, 64)])
    assert untils(doc, state)[0] == 480


def test_a_long_overlap_is_a_chord_even_under_half_the_note():
    doc, state = one_track([(0, 8, 48), (6, 2, 72)])  # an overlap of two beats, a second
    assert untils(doc, state)[0] == 3840


PEDAL = {64: [(0, 127), (4, 0)]}


def test_the_pedal_is_not_looked_at_when_the_toggle_is_off():
    doc, state = one_track([(0, 0.5, 60)], cc=PEDAL)
    assert untils(doc, state) == [240]


def test_with_the_toggle_a_note_sounds_until_the_pedal_is_lifted():
    doc, state = one_track([(0, 0.5, 60)], cc=PEDAL)
    assert untils(doc, replace(state, pedal=True)) == [1920]


def test_a_pedal_never_lifted_holds_to_the_end():
    doc, state = one_track([(0, 0.5, 60), (6, 1, 62)], cc={64: [(0, 127)]})
    assert untils(doc, replace(state, pedal=True))[0] == doc.length


def test_a_half_pedal_below_64_is_up():
    doc, state = one_track([(0, 0.5, 60)], cc={64: [(0, 63)]})
    assert untils(doc, replace(state, pedal=True)) == [240]


def test_the_same_key_struck_again_ends_the_held_note():
    doc, state = one_track([(0, 0.5, 60), (2, 0.5, 60)], cc={64: [(0, 127), (8, 0)]})
    assert untils(doc, replace(state, pedal=True))[0] == 960


def test_notes_that_begin_within_the_window_are_one_chord():
    # 0.05 and 0.09 of a beat are 0.025 and 0.045 seconds at 120
    doc, state = one_track([(0, 1, 64), (0.05, 1, 60), (0.09, 1, 67), (1, 1, 72)])
    assert [[note.pitch for note in chord] for chord in chords(doc, sounding(doc, state))] == [[67, 64, 60], [72]]


def test_only_the_notes_that_play_are_prepared():
    doc = parse_midi(make_midi([{"notes": [(0, 1, 60, 80)]},
                                {"notes": [(0, 1, 64, 80), (1, 1, 65, 80)]},
                                {"notes": [(0, 1, 67, 80)]}]))
    state = default_state(doc)
    state = replace(state, sources={**state.sources, "1": replace(state.sources["1"], use=False)})
    assert [note.id for note in sounding(doc, state)] == ["2:0", "3:0", "2:1"]  # by start, then as they play


def test_held_is_the_written_end_without_the_pedal_and_the_pedalled_end_with_it():
    # a note of one beat whose end falls while the pedal is down, until beat 4
    doc = parse_midi(make_midi([{"notes": [(0, 1, 60, 80)], "cc": {64: [(0.5, 127), (4, 0)]}}]))
    state = default_state(doc)
    assert [n.held for n in sounding(doc, state)] == [480]
    assert [n.held for n in sounding(doc, replace(state, pedal=True))] == [1920]


def assert_prepared_as_without(doc, state, gone):
    """`Prepared.without(gone)` is what `prepared` makes of the document without those notes: every other note
    whole (its times, its held end and where legato ends it), in the same order, the same chords and the same
    seconds; only its id is its id in the document it came from."""
    alone, names = without_notes(doc, gone)
    expected = prepared(alone, replace(default_state(alone), sources=state.sources, pedal=state.pedal))
    found = prepared(doc, state).without(gone)
    assert [replace(note, id=names[note.id]) for note in found.notes] == list(expected.notes)
    assert (found.chords, found.starts, found.ends) == (expected.chords, expected.starts, expected.ends)
    return found, expected


def test_a_piece_prepared_without_some_of_its_notes_is_the_document_without_them():
    # The piece as the trained network reads it when the hand has taken notes out of the strings (`Prepared.without`):
    # what `prepared` makes of the document without those notes. A chord begins anew at its new first note: of 0.00,
    # 0.04 and 0.06 s the first two are one chord, and without the first the last two are.
    doc, state = one_track([(0, 1, 60), (0.08, 1, 50), (0.12, 1, 70)])
    found, _ = assert_prepared_as_without(doc, state, {"1:0"})
    assert prepared(doc, state).chords == ((0, 1), (2,)) and found.chords == ((0, 1),)
    assert [note.pitch for note in found.notes] == [70, 50]
    # Under the pedal a key struck again ends the note before it; without that strike the note sounds on to the next
    # one (or until the pedal is lifted).
    doc, state = one_track([(0, 0.5, 60), (2, 0.5, 60), (4, 0.5, 60), (5, 0.5, 64)], cc={64: [(0, 127), (8, 0)]})
    state = replace(state, pedal=True)
    assert [note.held for note in prepared(doc, state).notes] == [960, 1920, 3840, 3840]
    found, _ = assert_prepared_as_without(doc, state, {"1:1"})
    assert [note.held for note in found.notes] == [1920, 3840, 3840]
    assert_prepared_as_without(doc, state, {"1:2", "1:3"})
    # Random pieces, with notes of both tracks taken out here and there, the pedal toggle on in some.
    rng = random.Random(1214)
    for _ in range(60):
        doc, state = random_notes(rng)
        ids = [id for id, _ in playing(doc, state)]
        assert_prepared_as_without(doc, state, set(rng.sample(ids, rng.randint(0, len(ids)))))
    # A sample sketch, with notes taken out one here and one there, and fifty in a row.
    doc = parse_midi((ROOT / "samples" / "sketches" / "mozart-k525-2.one.mid").read_bytes())
    state = default_state(doc)
    ids = [note.id for note in prepared(doc, state).notes]
    assert_prepared_as_without(doc, state, set(ids[7::83]) | set(ids[600:650]))
    assert prepared(doc, state).without(()) == prepared(doc, state)


def test_a_piece_prepared_by_hand_cannot_be_prepared_again_without_notes():
    doc, state = one_track([(0, 1, 60), (1, 1, 62)])
    whole = prepared(doc, state)
    made = Prepared(whole.notes, whole.chords, whole.starts, whole.ends)  # without the document it came from
    assert made == whole
    with pytest.raises(ValueError, match="document"):
        made.without({"1:0"})


def test_the_velocity_of_a_note_is_carried():
    doc = parse_midi(make_midi([{"notes": [(0, 1, 60, 33), (1, 1, 62, 101)]}]))
    assert [n.velocity for n in sounding(doc, default_state(doc))] == [33, 101]


def random_notes(rng):
    """A document of two tracks of random overlapping notes with random changes of tempo, and the
    state it opens with (the pedal toggle on in some)."""
    tracks = [{"notes": [(rng.randrange(0, 160) / 16, rng.choice((1, 2, 3, 8, 20)) / 16 + rng.randrange(0, 4) / 2,
                          rng.randrange(40, 90), rng.randrange(20, 120)) for _ in range(rng.randrange(1, 14))]}
              for _ in range(2)]
    tempos = {0: rng.randrange(40, 200)}
    tempos.update((rng.randrange(1, 100) / 8, rng.randrange(40, 200)) for _ in range(rng.randrange(0, 4)))
    doc = parse_midi(make_midi(tracks, tempos=sorted(tempos.items())))
    return doc, replace(default_state(doc), pedal=rng.random() < 0.3)


def test_until_is_the_start_of_the_first_later_note_the_whole_pair_rule_takes():
    rng = random.Random(5)
    cut = inside = 0
    for _ in range(100):
        doc, state = random_notes(rng)
        prep = prepared(doc, state)
        changes = doc.tempo.seconds  # a change of tempo inside a note: its seconds are not proportional to its ticks
        for i, note in enumerate(prep.notes):
            later = [j for j in range(len(prep.notes)) if note.start < prep.notes[j].start and prep.legato(i, j)]
            assert note.until == (min(prep.notes[j].start for j in later) if later else note.held)
            cut += note.until < note.held
            middle = (note.start + note.held) / 2
            inside += abs(changes(middle) - (prep.starts[i] + prep.ends[i]) / 2) > 1e-6
    assert cut > 50 and inside > 100  # the cases are not all of the plain kind


def test_legato_asks_the_whole_pair_rule_of_two_prepared_notes():
    def prep(*notes, pedal=False, **more):
        doc = parse_midi(make_midi([{"notes": [(*n, 80) for n in notes], **more}]))
        return prepared(doc, replace(default_state(doc), pedal=pedal))
    inside = prep((0, 4, 60), (3.9, 1, 64))  # 0.05 s of overlap, a twentieth of the note
    assert inside.legato(0, 1) is True
    assert prep((0, 4, 60), (3.9, 0.05, 64)).legato(0, 1) is True  # under a tenth, whatever follows
    assert inside.legato(1, 0) is False  # swapped: the earlier is not earlier
    assert prep((0, 0.2, 60), (0.05, 1, 64)).legato(0, 1) is False  # 0.075 s of overlap, but over half the note
    assert prep((0, 0.2, 60), (0.15, 1, 64)).legato(0, 1) is True  # 0.025 s, a quarter of it
    assert prep((0, 1, 60), (0.6, 2, 64)).legato(0, 1) is True  # 0.2 s, two fifths of the note, the later goes on longer
    assert prep((0, 1, 60), (1.5, 1, 64)).legato(0, 1) is False  # begins after the held end
    assert prep((0, 1, 60), (1, 1, 64)).legato(0, 1) is False  # begins exactly at it
    # With the pedal the held end counts: the later note begins after the written end, inside the held one.
    pedal = {"cc": {64: [(0, 127), (4, 0)]}}
    held = prep((0, 1, 60), (1.9, 3, 64), pedal=True, **pedal)
    assert held.legato(0, 1) is False  # held to beat 4: 2.1 beats of overlap, 1 s
    held = prep((0, 1, 60), (3.9, 3, 64), pedal=True, **pedal)
    assert held.legato(0, 1) is True  # 0.05 s of overlap with the held end
    assert prep((0, 1, 60), (3.9, 3, 64), **pedal).legato(0, 1) is False  # the toggle off: written end, no overlap


def test_the_pair_rule_goes_by_seconds_not_ticks():
    # The same two notes in ticks: the later one begins 0.4 beat before the earlier one ends and goes
    # on 0.6 beat after it. At 60 beats a minute the overlap is 0.4 s, at 240 it is 0.1 s.
    def legato(bpm):
        doc = parse_midi(make_midi([{"notes": [(0, 4, 60, 80), (3.6, 1, 64, 80)]}], tempos=((0, bpm),)))
        prep = prepared(doc, default_state(doc))
        return legato_pair(prep.ends[0], prep.starts[1], prep.ends[1])
    assert legato(60) is False
    assert legato(240) is True


def test_prepared_keeps_the_order_of_the_chords_and_gives_seconds():
    notes = [(0, 1, 60, 80), (0, 1, 67, 80), (0.01, 1, 64, 80), (1, 2, 62, 80), (2, 1, 59, 80)]
    doc = parse_midi(make_midi([{"notes": notes}], tempos=((0, 90), (1, 140))))
    state = default_state(doc)
    prep = prepared(doc, state)
    assert [prep.notes[i].id for chord in prep.chords for i in chord] == \
           [n.id for group in chords(doc, sounding(doc, state)) for n in group]
    assert len(prep.chords) == 3 and sorted(i for chord in prep.chords for i in chord) == list(range(5))
    assert prep.starts == tuple(doc.tempo.seconds([n.start for n in prep.notes]).tolist())
    assert prep.ends == tuple(doc.tempo.seconds([n.held for n in prep.notes]).tolist())
