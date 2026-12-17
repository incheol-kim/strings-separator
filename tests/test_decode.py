"""The engine that follows the lines of the music, on small pieces made by hand: what it is for (a line
keeps its track), what it must never do (the hard constraints, whatever the size of a chord), how its
cost adds up, and how fast it is. A beat is a quarter note and half a second (120 a minute)."""

import itertools
import math
import random
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

import strings_separator.separate.decode as decode_module
from helpers import in_time, make_midi, python_gauge
from strings_separator.instruments import STRINGS
from strings_separator.midi_io import parse_midi
from strings_separator.project import TargetState, default_state, divisi_of, in_score_order, note_id, playing
from strings_separator.separate import separate
from strings_separator.separate.decode import WIDTH, Decoded, decode
from strings_separator.separate.features import CANDIDATES
from strings_separator.separate.model import FAR, Scores
from strings_separator.separate.prepare import Prepared, prepared
from strings_separator.separate.rules import Weights, crossing, height, step

ROOT = Path(__file__).resolve().parents[1]
SKETCHES = ROOT / "samples" / "sketches"
sys.path.insert(0, str(ROOT / "tools" / "dev"))

import pin_separation  # noqa: E402

QUARTET = tuple(TargetState(f"t{i}", instrument) for i, instrument in enumerate(("vn1", "vn2", "va", "vc"), 1))

# Two kinds of test are here. Those that prove a mechanism of the search (judging by seconds, the limit, the sum of
# the cost, split, pull, the centres given, the search against every placement) carry their own weights and centres,
# OWN and OWN_CENTRES (the values the engine had before its weights were fitted): what they prove must not hang on a
# fit. The examples of what the music should come out as (a line keeps its track, a voice comes back after a rest,
# a fixed note draws its phrase, ...) and the test pieces read the shipped weights: a fit that breaks one of those is
# for a person to look at, not to be adjusted to.
OWN = Weights(tilt=0.15, outside=1.0, leap=1.0, rest=2.0, enter=8.0, cross=3.0, cross_step=0.5, legato=4.0, share=6.0,
              split=6.0, spill=60.0, pull=1.0)
OWN_CENTRES = {"vn1": 74.0, "vn2": 67.0, "va": 60.0, "vc": 50.0, "cb": 42.0}


def doc_of(*tracks, bpm=120):
    """A document of tracks given as lists of (start beat, length in beats, pitch), or as dicts for
    `make_midi` with such notes."""
    specs = [track if isinstance(track, dict) else {"notes": track} for track in tracks]
    specs = [{**spec, "notes": [(*note, 80) for note in spec["notes"]]} for spec in specs]
    return parse_midi(make_midi(specs, tempos=((0, bpm),)))


def voices(*parts):
    """One track made of the notes of several parts (as a sketch is), each part a list of
    (start beat, length in beats, pitch)."""
    return doc_of([note for part in parts for note in part])


def render(doc, targets=QUARTET, **settings):
    return separate(doc, replace(default_state(doc), targets=targets, **settings), engine="rules")


def on(result, doc):
    """For every target of the result the pitches of the notes on it, sorted."""
    pitch = {note_id(track.id, i): note.pitch for track in doc.tracks for i, note in enumerate(track.notes)}
    return {t.id: sorted(pitch[id] for id, where in result.placement.items() if t.id in where) for t in result.targets}


def on_own(doc, targets):
    """For every target the pitches the search puts on it, sorted, under the tests' own weights and centres."""
    state = replace(default_state(doc), targets=targets)
    found = decode(prepared(doc, state), state, weights=OWN, centres=OWN_CENTRES)
    pitch = {note_id(track.id, i): note.pitch for track in doc.tracks for i, note in enumerate(track.notes)}
    return {t.id: sorted(pitch[id] for id, where in found.placement.items() if t.id in where) for t in targets}


def quarters(beat, pitches):
    return [(beat + k, 1, pitch) for k, pitch in enumerate(pitches)]


def test_a_line_keeps_its_track_when_an_upper_track_falls_silent():
    # vn1 holds E5 for 4 beats; vn2 plays G4 for 1 beat and rests; va plays C4 B3 C4 D4; vc plays C3 four times
    doc = voices([(0, 4, 76)], [(0, 1, 67)], quarters(0, (60, 59, 60, 62)), quarters(0, (48, 48, 48, 48)))
    result = render(doc)
    assert on(result, doc) == {"t1": [76], "t2": [67], "t3": [59, 60, 60, 62], "t4": [48, 48, 48, 48]}
    assert result.engine == "rules" and result.targets == QUARTET


def test_a_line_may_pass_under_a_held_note_of_the_track_below():
    # vc holds F3 for 4 beats, va plays A3 G3 E3 G3 above and once below it; the violins rest. (A step higher,
    # B3 A3 under the second violin's centre, the line is cheaper on the second violin with the viola holding.)
    doc = voices([(0, 4, 53)], quarters(0, (57, 55, 52, 55)))
    result = render(doc)
    assert on(result, doc)["t3"] == [52, 55, 55, 57] and on(result, doc)["t4"] == [53]


def test_a_voice_that_comes_back_after_a_rest_takes_its_own_track_again():
    # vn2 plays G4 A4, rests 2 beats while the others go on, then B4 C5: all four on t2. The first violin
    # rests on the beat the second comes back, so that the upper track is free for it then.
    vn1 = [(0, 1, 76), (1, 1, 77), (2, 1, 79), (3, 1, 77), (5, 1, 76)]
    vn2 = [(0, 1, 67), (1, 1, 69), (4, 1, 71), (5, 1, 72)]
    doc = voices(vn1, vn2, quarters(0, (60, 62, 64, 65, 64, 62)), quarters(0, (48,) * 6))
    result = render(doc)
    assert on(result, doc)["t2"] == [67, 69, 71, 72]
    assert on(result, doc)["t1"] == [76, 76, 77, 77, 79]


def test_a_melody_over_a_long_note_stays_whole():
    # vn1 plays eight eighths stepwise above a whole note of vn2: t1 holds all eight, t2 the long note
    melody = [(k / 2, 0.5, pitch) for k, pitch in enumerate((72, 74, 76, 77, 79, 77, 76, 74))]
    doc = voices(melody, [(0, 4, 67)])
    result = render(doc)
    assert on(result, doc)["t1"] == sorted(pitch for _, _, pitch in melody)
    assert on(result, doc)["t2"] == [67]


LINE = (72, 74, 76, 77, 79, 77, 76, 74)


def test_a_fixed_note_draws_its_phrase_with_it():
    # eight stepwise notes that go to t1; with the fourth fixed on t2 the whole phrase is on t2
    doc = voices(quarters(0, LINE))
    free = render(doc, QUARTET)
    assert on(free, doc)["t1"] == sorted(LINE)
    fixed = render(doc, QUARTET, manual={note_id("1", 3): ("t2",)})
    assert on(fixed, doc)["t2"] == sorted(LINE) and on(fixed, doc)["t1"] == []


def test_a_hands_legato_is_taken_only_on_one_track():
    # The upper voice holds E5 for two beats and goes on to D5; the lower voice enters on G4 0.075 s before
    # the E5 ends, which the pair rule would take as a hand's legato of one track, and goes on under the D5.
    doc = voices([(0, 2, 76), (2, 1, 74)], [(1.85, 2, 67)])
    two = render(doc, QUARTET[:2])
    assert on(two, doc) == {"t1": [74, 76], "t2": [67]}  # no track holds an overlap of the two voices
    one = render(doc, QUARTET[:1])
    assert on(one, doc) == {"t1": [74, 76], "t2": [67]}  # t2 is the other track made for the second voice
    assert one.targets == (QUARTET[0], TargetState("t2", "other", auto=True))


# --- the hard constraints whatever the size of a chord ----------------------------------------------------------


def holds(doc, state, result):
    """Every note that plays is placed once, a fixed note where it was put, any other on one target of its
    instrument and range; no two notes of one pitch overlap as written on a track, and no track sounds more
    notes at once than its divisi, counting by how notes sound within the track."""
    prep = prepared(doc, state)
    assert set(result.placement) == {note.id for note in prep.notes}
    index = {note.id: i for i, note in enumerate(prep.notes)}
    targets = {t.id: t for t in result.targets}
    for target in result.targets:
        if target.instrument == "other":
            continue
        mine = [index[id] for id, where in result.placement.items() if target.id in where]
        stops = {}
        for i in mine:
            later = [j for j in mine if prep.notes[j].start > prep.notes[i].start and prep.legato(i, j)]
            stops[i] = min([prep.ends[i]] + [prep.starts[j] for j in later])
        for i in mine:
            note = prep.notes[i]
            if note.id in state.manual:
                continue
            low, high = state.ranges[target.instrument]
            assert low <= note.pitch <= high
            assert state.sources[note.source].instrument in ("other", target.instrument)
            assert not any(prep.notes[j].pitch == note.pitch and prep.notes[j].start < note.end
                           and note.start < prep.notes[j].end for j in mine if j != i)
            times = [prep.starts[i]] + [prep.starts[j] for j in mine if prep.starts[i] < prep.starts[j] < stops[i]]
            most = max(sum(1 for j in mine if prep.starts[j] <= at < stops[j]) for at in times)
            assert most <= divisi_of(state, targets[target.id])


def cluster(count, low=40, step_by=4, beat=0, length=1):
    return [(beat, length, low + step_by * k) for k in range(count)]


EIGHT = tuple(TargetState(f"t{i}", instrument)
              for i, instrument in enumerate(("vn1", "vn1", "vn2", "vn2", "va", "va", "vc", "cb"), 1))


# Its limit (helpers.in_time, the best of three renders), measured on 2026-12-17 in the balanced power mode (its file
# alone three times, all the tests three times): the render 0.045 to 0.062 s. R_max = 0.0624 / 0.0978 = 0.638 (its
# slowest over the python gauge's fastest). H 4 (the old 2 s over the slowest 0.062 s; at most 4). 4 × 0.638 = 2.55:
# 2.6. Tenfold: 2.6 / (0.047 / 0.1443) = 8.0.
TWELVE_TIMES = 2.6


def test_a_chord_of_twelve_notes_on_eight_targets_is_decided_in_time():
    doc = doc_of(cluster(12) + cluster(12, low=42, beat=1) + cluster(12, low=41, step_by=5, beat=2, length=2))
    state = replace(default_state(doc), targets=EIGHT)
    result = in_time(lambda: separate(doc, state, engine="rules"), gauge=python_gauge, times=TWELVE_TIMES, runs=3)
    holds(doc, state, result)
    assert result.overflow.short == 3 * 4  # eight of every twelve seated


FIVE = tuple(TargetState(f"t{i}", kind) for i, kind in enumerate(("vn1", "vn2", "va", "vc", "cb"), 1))


class Watched(int):
    """A LIMIT that remembers the most branches of one chord the search compared it with, and how many chords the
    safety net ended (`nets`: the search finds itself past the limit once in each). The search asks `looked > LIMIT`;
    Python asks the right side first when it is a subclass of the left side's type."""

    def __new__(cls, value):
        made = super().__new__(cls, value)
        made.most = 0
        made.nets = 0
        return made

    def __lt__(self, looked):
        self.most = max(self.most, looked)
        over = int(self) < looked
        self.nets += over
        return over


def test_a_chord_with_many_more_notes_than_seats_is_searched_whole_without_the_net(monkeypatch):
    # Twelve notes at once on five tracks of divisi 1 (seven must go to no track), LIMIT as shipped: the search looks
    # at fewer branches than LIMIT, and its cost equals the brute-force minimum of the law test.
    doc = doc_of(cluster(12))
    state = replace(default_state(doc), targets=FIVE)
    prep = prepared(doc, state)
    limit = Watched(decode_module.LIMIT)
    monkeypatch.setattr(decode_module, "LIMIT", limit)
    found = decode(prep, state, weights=OWN, centres=OWN_CENTRES)
    assert 0 < limit.most < limit
    assert len(found.reasons) == 7
    assert found.cost == pytest.approx(cheapest_by_trying_every_placement(prep, state, OWN), abs=1e-9)


def test_a_chord_with_seats_to_spare_is_searched_whole_without_the_net(monkeypatch):
    # Nine voices a fourth apart, a beat each for four beats, on five tracks of divisi 2: a seat for every note. A way
    # that puts a lower note on an upper track looks as cheap as the others until its crossings are counted: unless
    # the search counts those a way surely has as it goes down, it looks at more branches of a chord than LIMIT (about
    # 32,000; about 6,000 when it counts them).
    doc = doc_of([(beat, 1, 40 + 5 * voice) for beat in range(4) for voice in range(9)])
    state = replace(default_state(doc), targets=FIVE, divisi=2)
    limit = Watched(decode_module.LIMIT)
    monkeypatch.setattr(decode_module, "LIMIT", limit)
    found = decode(prepared(doc, state), state, weights=OWN, centres=OWN_CENTRES)
    assert 0 < limit.most < limit
    assert "short" not in found.reasons.values()


def opening(name, targets, divisi):
    """A sample sketch as it opens (every track the file keeps in use as `default_state` has it), with these targets
    and this divisi."""
    doc = parse_midi((SKETCHES / name).read_bytes())
    return doc, replace(default_state(doc), targets=targets, divisi=divisi)


# The branches the search looks at in the first 300 chords of the long sample as it opens at divisi 2, under the
# tests' own weights, and the chords the safety net ends there. Measured: 552,707 branches and 23 chords; without the
# bound on the shares still to pay, 734,172 and 34. The count is the same on every run; the ceilings leave about 8%
# and three chords for small changes elsewhere, and the search without that bound is well beyond either.
OPENING_BRANCHES = 600_000
OPENING_NETS = 26


def test_at_divisi_two_the_long_sample_is_searched_within_its_count(monkeypatch):
    # The long sample as it opens, the five strings at divisi 2, its first 300 chords (1,270 notes): many of its chords
    # of strings and winds hold more notes than there are tracks, so that some notes must share one and pay share.
    # Unless the search counts the shares the notes still to place must pay, a way that spreads its first notes one a
    # track looks cheaper than it is, and the search tries nearly every way of spreading them. Counted, not timed: the
    # branches looked at over all the chords, by the search's budget, and the chords the net ended. (Those it still
    # ends are tutti chords of 13 to 21 notes on the ten seats.)
    doc, state = opening("beethoven-coriolan.one.mid", FIVE, 2)
    whole = prepared(doc, state)
    notes = sum(len(chord) for chord in whole.chords[:300])
    prep = Prepared(whole.notes[:notes], whole.chords[:300], whole.starts[:notes], whole.ends[:notes])
    limit = Watched(decode_module.LIMIT)
    monkeypatch.setattr(decode_module, "LIMIT", limit)
    decode(prep, state, weights=OWN, centres=OWN_CENTRES, budget=OPENING_BRANCHES)
    assert limit.nets <= OPENING_NETS


def test_a_chord_over_the_limit_is_still_placed_and_the_same_every_time(monkeypatch):
    monkeypatch.setattr(decode_module, "LIMIT", 50)
    doc = doc_of(cluster(12) + cluster(12, low=42, beat=1) + cluster(10, low=50, step_by=3, beat=1.5))
    state = replace(default_state(doc), targets=EIGHT, divisi=2)
    first, again = (separate(doc, state, engine="rules") for _ in range(2))
    assert first == again and list(first.placement.items()) == list(again.placement.items())
    holds(doc, state, first)
    prep = prepared(doc, state)
    once, twice = (decode(prep, state, weights=OWN, centres=OWN_CENTRES) for _ in range(2))
    assert once == twice
    # the safety net did take over: a search 4,000 times as large finds a cheaper placement (the whole search is
    # too large here: twelve notes on eight tracks must share some, and the bound cannot see which before they
    # are placed)
    monkeypatch.setattr(decode_module, "LIMIT", 200_000)
    assert decode(prep, state, weights=OWN, centres=OWN_CENTRES).cost < once.cost


def test_a_search_with_a_budget_stops_when_it_is_spent_and_one_out_of_reach_changes_nothing():
    # Chords of twelve notes on eight targets, one a beat for eight beats: each chord takes the search many branches.
    doc = doc_of([note for beat in range(8) for note in cluster(12, low=40 + beat, beat=beat)])
    state = replace(default_state(doc), targets=EIGHT)
    prep = prepared(doc, state)
    whole = decode(prep, state)
    for budget in (0, 1_000, 10_000):
        with pytest.raises(decode_module.OutOfBudget) as spent:
            decode(prep, state, budget=budget)
        # checked between chords: past the budget by no more than one chord may look at
        assert budget < spent.value.looked <= budget + decode_module.LIMIT + 1, budget
    for budget in (10**9, None):  # out of reach, or none: the same to the bit
        found = decode(prep, state, budget=budget)
        assert found == whole and list(found.placement.items()) == list(whole.placement.items())
    with pytest.raises(ValueError):
        decode(prep, state, budget=-1)


def test_the_same_music_at_another_tempo_is_judged_by_its_seconds():
    # The upper voice plays C5 after a rest of a beat, the lower voice G4 just before it: whether the C5 goes on
    # with the upper voice depends on how long the rest is in seconds.
    def piece(bpm, scale=1):
        return doc_of([(0, 1 * scale, 76), (0, 2 * scale, 67), (2 * scale, 1 * scale, 72)], bpm=bpm)

    def where(doc):
        return on_own(doc, QUARTET[:2])

    assert where(piece(240)) == {"t1": [72, 76], "t2": [67]}  # a rest of 0.25 s: the C5 goes on above
    assert where(piece(40)) == {"t1": [76], "t2": [67, 72]}  # a rest of 1.5 s: below, where the G4 ends
    # the same seconds written with twice the beats at twice the tempo: the same judgement and the same cost
    fast, written = piece(240), piece(480, scale=2)
    assert where(fast) == where(written)
    costs = [decode(prepared(doc, state), state, weights=OWN, centres=OWN_CENTRES).cost
             for doc in (fast, written) for state in [replace(default_state(doc), targets=QUARTET[:2])]]
    assert costs[0] == pytest.approx(costs[1], abs=1e-9)


def test_two_notes_of_one_pitch_and_start_go_to_two_tracks():
    doc = doc_of([(0, 1, 72), (1, 1, 74)], [(0, 1, 72), (1, 1, 74)])
    result = render(doc, QUARTET[:2])
    assert result.placement == {"1:0": ("t1",), "1:1": ("t1",), "2:0": ("t2",), "2:1": ("t2",)}
    one = render(doc, QUARTET[:1], divisi=2)  # one pitch never twice at once on a track, whatever the divisi
    assert sorted(one.placement.values()).count(("t1",)) == 2 and one.overflow.short == 2


# Its limits (helpers.in_time, the best of three renders), one for each divisi and pedal: their renders differ some
# twenty times in length, and one multiple for all would let the shorter grow more than ten times slower and pass.
# Measured on 2026-12-17 in the balanced power mode (its file alone three times, all the tests three times), R_max the
# render's slowest over the python gauge's fastest (0.0978 s), H 4 (the old 2 s over less than 0.1 s; at most 4),
# tenfold over the gauge's slowest (0.1443 s):
#   divisi 1:            0.024 to 0.032 s; R_max 0.0322 / 0.0978 = 0.329; 4 × 0.329 = 1.32: 1.4; tenfold 6.4
#   divisi 1, the pedal: 0.003 to 0.004 s; R_max 0.0040 / 0.0978 = 0.041; 4 × 0.041 = 0.16, held at 1; tenfold 38
#   divisi 3:            0.067 to 0.090 s; R_max 0.0899 / 0.0978 = 0.920; 4 × 0.920 = 3.68: 3.7; tenfold 6.9
#   divisi 3, the pedal: 0.083 to 0.094 s; R_max 0.0943 / 0.0978 = 0.965; 4 × 0.965 = 3.86: 3.9; tenfold 6.7
# The one at divisi 1 with the pedal is held at one gauge, as no limit is shorter: its render is far smaller than the
# gauge, and a limit of a few milliseconds would be the first to fail on a busy or another computer for no fault of the
# program. What the test guards is a blow-up of the search on thirty notes at once, many times the gauge, which one
# gauge still catches; that render may grow ten times slower and pass (26 to 38 times, by the gauge's level).
THIRTY_TIMES = {(1, False): 1.4, (1, True): 1, (3, False): 3.7, (3, True): 3.9}


def test_a_note_of_no_length_and_thirty_notes_on_one_tick_are_each_placed_once():
    short = [(0, 1 / 480, 61), (0.5, 1 / 480, 63)]  # a tick long: as near nothing as a note that plays can be
    thirty = cluster(30, low=40, step_by=2, beat=1)  # even pitches: none strikes a key of the short notes again
    doc = doc_of({"notes": short + thirty, "cc": {64: [(0, 127), (2, 0)]}})  # the pedal down for two beats
    for divisi in (1, 3):
        for pedal in (False, True):
            state = replace(default_state(doc), targets=QUARTET, divisi=divisi, pedal=pedal)
            result = in_time(lambda: separate(doc, state, engine="rules"), gauge=python_gauge,
                             times=THIRTY_TIMES[divisi, pedal], runs=3)
            holds(doc, state, result)
            assert len(result.placement) == 32
            seated = sum(1 for where in result.placement.values() if where[0] != "t5")
            # With the pedal the two short notes are held through the chord (to beat 2): counted there by their
            # held end, they take two of its seats, or give theirs to two of its notes.
            assert seated == (4 * divisi if pedal else 2 + 4 * divisi)


def test_a_note_goes_to_a_far_track_only_when_the_near_ones_are_taken():
    # five notes at once on vn1 vn2 va vc (divisi 1): four seated in order of pitch, one to other, none on a
    # track out of order
    doc = doc_of([(0, 1, 81), (0, 1, 76), (0, 1, 67), (0, 1, 60), (0, 1, 48)])
    result = render(doc)
    placed = on(result, doc)
    assert len(placed["t5"]) == 1 and result.overflow.short == 1
    seated = [placed[t.id] for t in QUARTET]
    assert all(len(pitches) == 1 for pitches in seated)
    assert [pitches[0] for pitches in seated] == sorted((pitches[0] for pitches in seated), reverse=True)


# --- above and below are the score's, whatever the order of the targets ----------------------------------------


def test_above_and_below_are_the_scores_whatever_the_order_of_the_targets():
    # Four lines that come close and cross (the upper two in the middle of the bar, the lower two at its end), on the
    # four targets of a quartet listed in every order: every note is on the same instrument and the cost is the same
    # as with the targets in the score's order. A track is above another by its instrument, not by its row.
    doc = voices(quarters(0, (79, 77, 76, 74, 72, 71, 72, 74)), quarters(0, (67, 69, 71, 72, 74, 76, 74, 72)),
                 quarters(0, (60, 62, 64, 65, 64, 62, 60, 59)), quarters(0, (48, 50, 52, 53, 55, 57, 60, 62)))

    def placed(targets):
        state = replace(default_state(doc), targets=targets)
        found = decode(prepared(doc, state), state, weights=OWN, centres=OWN_CENTRES)
        instrument = {target.id: target.instrument for target in targets}
        return ({id: tuple(instrument[t] for t in where) for id, where in found.placement.items()}, found.reasons,
                found.cost)

    score = placed(QUARTET)
    for order in itertools.permutations(QUARTET):
        assert placed(order) == score, [target.instrument for target in order]


UPPER_LINE = quarters(0, (76, 77, 79, 77, 76, 74, 72, 74))
LOWER_LINE = quarters(0, (67, 69, 71, 69, 67, 65, 64, 65))


def test_of_two_tracks_of_one_instrument_the_earlier_is_the_upper():
    # Two violin lines that never cross, on two targets of the first violin: the upper line is on the one listed first,
    # whichever that is. So it stays with a viola listed between them, though by the rows the later one would stand
    # under the viola: the viola's line, in the compass a violin holds too, keeps the viola.
    a, b, viola = TargetState("t1", "vn1"), TargetState("t2", "vn1"), TargetState("t3", "va")
    doc = voices(UPPER_LINE, LOWER_LINE)
    pitches = lambda line: sorted(pitch for _, _, pitch in line)
    for first, second in ((a, b), (b, a)):
        assert on_own(doc, (first, second)) == {first.id: pitches(UPPER_LINE), second.id: pitches(LOWER_LINE)}
    third = quarters(0, (60, 59, 57, 55, 57, 59, 60, 62))
    doc = voices(UPPER_LINE, LOWER_LINE, third)
    for first, second in ((a, b), (b, a)):
        assert on_own(doc, (first, viola, second)) == {first.id: pitches(UPPER_LINE), second.id: pitches(LOWER_LINE),
                                                       viola.id: pitches(third)}, first.id


def test_a_violin_added_below_a_quartet_plays_as_a_violin():
    # A quartet and a first violin added at the bottom of the rows, as the page adds one, and five lines: every note
    # is on the same target as with that violin listed under the first, and each line keeps a track of its own.
    lines = (quarters(0, (84, 83, 81, 79, 81, 83, 84, 86)), UPPER_LINE, LOWER_LINE,
             quarters(0, (60, 59, 57, 55, 57, 59, 60, 62)), quarters(0, (48, 47, 45, 43, 45, 47, 48, 50)))
    doc = voices(*lines)
    added = TargetState("t5", "vn1")
    below = render(doc, (*QUARTET, added))
    listed = render(doc, (QUARTET[0], added, *QUARTET[1:]))
    assert below.placement == listed.placement and below.overflow == listed.overflow
    assert below.targets == (*QUARTET, added)
    assert on(below, doc) == {target: sorted(pitch for _, _, pitch in line)
                              for target, line in zip(("t1", "t5", "t2", "t3", "t4"), lines)}


# --- the cost --------------------------------------------------------------------------------------------------


def test_the_cost_is_the_sum_of_the_terms_on_a_small_example():
    # Two pinned parts, so that every note has one track or none: the violin's E5 and G5 begin together (one of
    # them must go to other), its D5 enters 0.075 s before the E5 ends (a hand's legato on one track), its B4
    # comes after a rest of half a second below the cello's C5 (a crossing).
    violin = {"name": "Violin", "notes": [(0, 1, 79), (0, 2, 76), (1.85, 1.15, 74), (4, 1, 71)]}
    cello = {"name": "Cello", "notes": [(0, 4, 48), (4, 1, 72)]}
    doc = doc_of(violin, cello)
    state = replace(default_state(doc), targets=(TargetState("t1", "vn1"), TargetState("t2", "vc")))
    prep = prepared(doc, state)
    found = decode(prep, state, weights=OWN, centres=OWN_CENTRES)
    ids = {note.pitch: note.id for note in prep.notes}
    assert found.placement == {ids[76]: ("t1",), ids[48]: ("t2",), ids[74]: ("t1",), ids[71]: ("t1",),
                               ids[72]: ("t2",)}
    assert found.reasons == {ids[79]: "short"}
    w = OWN
    begins = {note.pitch: at for note, at in zip(prep.notes, prep.starts)}
    held = {note.pitch: at for note, at in zip(prep.notes, prep.ends)}

    def h(pitch, instrument):
        return height(pitch, instrument, w, OWN_CENTRES)

    # added as the engine adds them: chord by chord, a chord's notes from the highest down, each note's height,
    # step and legato, then the chord's crossings
    total = 0.0
    total += w.spill                                                       # G5: no seat
    total += h(76, "vn1"); total += w.enter                                # E5 enters the violin
    total += h(48, "vc"); total += w.enter                                 # C3 enters the cello
    total += h(74, "vn1"); total += step(2, 0.0, w)                        # D5 after the E5, overlapping it,
    total += w.legato * (held[76] - begins[74])                            # ... which it ends by legato
    total += h(72, "vc"); total += step(24, 0.0, w)                        # C5 as the C3 ends
    total += h(71, "vn1"); total += step(3, begins[71] - held[74], w)      # B4 after a rest
    total += crossing(1, w)                                                # B4 under the cello's C5, once
    assert found.cost == pytest.approx(total, abs=1e-9)


def test_a_held_note_joined_by_another_pays_share_and_the_one_that_joins_it_pays_split_only_while_a_track_that_could_take_it_is_silent():
    # vn1 may take two notes: the E5 is held, the C5 joins it (both fixed there). The E5, joined, pays share. The
    # cello could take the C5: silent, the C5 pays split as well; holding a C3 of its own, it does not.
    w, h = OWN, lambda pitch, instrument: height(pitch, instrument, OWN, OWN_CENTRES)
    targets = (TargetState("t1", "vn1", divisi=2), TargetState("t2", "vc"))
    for cello in (False, True):
        doc = doc_of([(0, 4, 76), (1, 1, 72)], *([[(0, 4, 48)]] if cello else []))
        ids = {note.pitch: note_id(track.id, i) for track in doc.tracks for i, note in enumerate(track.notes)}
        manual = {ids[76]: ("t1",), ids[72]: ("t1",), **({ids[48]: ("t2",)} if cello else {})}
        state = replace(default_state(doc), targets=targets, manual=manual)
        found = decode(prepared(doc, state), state, weights=w, centres=OWN_CENTRES)
        total = 0.0
        total += h(76, "vn1"); total += w.enter                                # the first chord
        if cello:
            total += h(48, "vc"); total += w.enter
        total += h(72, "vn1"); total += step(4, 0.0, w)                        # the C5 after the E5 it joins
        total += w.share                                                       # the E5 is joined
        if not cello:
            total += w.split                                                   # the cello is silent then
        assert found.cost == pytest.approx(total, abs=1e-9), cello


def all_on(doc, targets, track="t1", **settings):
    """A state with every note of the document fixed on one track."""
    every = {note_id(t.id, i): (track,) for t in doc.tracks for i in range(len(t.notes))}
    return replace(default_state(doc), targets=targets, manual=every, **settings)


def term_cost(doc, state, term="share"):
    """What the shares (or the splits) of a placement cost when the term weighs 50, against 0."""
    prep = prepared(doc, state)
    weighed = [decode(prep, state, weights=replace(OWN, **{term: value}), centres=OWN_CENTRES).cost
               for value in (0.0, 50.0)]
    return weighed[1] - weighed[0]


def test_a_note_held_under_four_later_notes_pays_share_once_and_they_pay_none():
    # On a track of divisi 2 (the only one, so that none is silent), G4 is held five beats and C5 D5 E5 F5 follow
    # it a beat each from beat 1, all fixed there: the G4 is joined four times and pays once; the four pay nothing.
    doc = doc_of([(0, 5, 67)] + quarters(1, (72, 74, 76, 77)))
    state = all_on(doc, (TargetState("t1", "vn1", divisi=2),))
    w, h = OWN, lambda pitch: height(pitch, "vn1", OWN, OWN_CENTRES)
    total = 0.0
    total += h(67); total += w.enter                                           # the G4 enters the track
    total += h(72); total += step(5, 0.0, w)                                   # the C5 over it
    total += w.share                                                           # the G4 is joined: it pays
    total += h(74); total += step(2, 0.0, w)                                   # each next note from the one before
    total += h(76); total += step(2, 0.0, w)
    total += h(77); total += step(1, 0.0, w)
    assert decode(prepared(doc, state), state, weights=w, centres=OWN_CENTRES).cost == pytest.approx(total, abs=1e-9)
    assert term_cost(doc, state) == pytest.approx(50.0)


def test_two_notes_of_a_chord_together_on_a_track_both_pay_share_whichever_begins_first():
    # E5 and C5 of one chord on one track of divisi 2: struck on one tick, or either one 20 ms after the other
    # (within the first one's length), they are together, and both pay; the cost is the same each way.
    costs = []
    for e5, c5 in ((0, 0), (0, 0.04), (0.04, 0)):
        doc = doc_of([(e5, 1, 76), (c5, 1, 72)])
        state = all_on(doc, (TargetState("t1", "vn1", divisi=2),))
        assert len(prepared(doc, state).chords) == 1
        assert term_cost(doc, state) == pytest.approx(100.0), (e5, c5)
        costs.append(decode(prepared(doc, state), state, weights=OWN, centres=OWN_CENTRES).cost)
    assert costs[1] == pytest.approx(costs[0], abs=1e-9) and costs[2] == pytest.approx(costs[0], abs=1e-9)


def test_a_note_joined_twice_pays_share_once():
    # G4 held three beats; C5 and D5 begin on it one after the other (beats 1 and 2), not together with each other.
    doc = doc_of([(0, 3, 67)] + quarters(1, (72, 74)))
    state = all_on(doc, (TargetState("t1", "vn1", divisi=2),))
    assert term_cost(doc, state) == pytest.approx(50.0)


def test_two_notes_of_a_chord_together_on_a_track_both_pay_split_whichever_begins_first():
    # As above, with a second track that could take either note silent: both pay split, whichever begins first.
    targets = (TargetState("t1", "vn1", divisi=2), TargetState("t2", "vn2"))
    for e5, c5 in ((0, 0.04), (0.04, 0)):
        doc = doc_of([(e5, 1, 76), (c5, 1, 72)])
        assert term_cost(doc, all_on(doc, targets), "split") == pytest.approx(100.0), (e5, c5)


def test_two_notes_of_a_chord_that_never_sound_together_on_one_track_cost_no_share_or_split():
    # One chord (within 50 ms): the E5 ends 25 ms in, the D5 begins 31 ms in. Fixed on one track of divisi 1 while
    # the other is silent, they never sound together: whatever share and split weigh, the cost is the same.
    doc = doc_of([(0, 0.05, 76), (0.062, 1, 74)])
    state = replace(default_state(doc), targets=QUARTET[:2], manual={"1:0": ("t1",), "1:1": ("t1",)})
    prep = prepared(doc, state)
    assert prep.chords == ((0, 1),)
    costs = {decode(prep, state, weights=replace(OWN, share=share, split=split), centres=OWN_CENTRES).cost
             for share, split in ((0.0, 0.0), (100.0, 0.0), (0.0, 100.0), (100.0, 100.0))}
    assert len(costs) == 1


def close_doc(rng):
    """Short notes on a grid of a sixteenth of a beat (31 ms at 120 a minute), so that a chord (50 ms) often holds
    notes that do not sound together."""
    notes = [(rng.randint(0, 64) / 16, rng.randint(1, 8) / 32, rng.randint(48, 84)) for _ in range(rng.randint(8, 24))]
    return doc_of(notes)


def test_at_divisi_1_share_and_split_change_neither_the_placement_nor_the_cost():
    # No note may sound with another on a track of divisi 1, so neither term can be charged.
    rng = random.Random(1214)
    for case in range(20):
        doc = close_doc(rng) if case % 2 else random_doc(rng)
        state = replace(default_state(doc), targets=QUARTET)
        prep = prepared(doc, state)
        found = [decode(prep, state, weights=replace(OWN, share=share, split=split), centres=OWN_CENTRES)
                 for share, split in ((0.0, 0.0), (30.0, 0.0), (0.0, 30.0))]
        assert all(other.placement == found[0].placement and other.cost == found[0].cost for other in found), case


def test_on_tracks_of_divisi_2_three_lines_keep_a_track_each_and_a_fourth_voice_joins_one():
    # vn1, vn2 and va may each take two notes. Three lines move in quarters, one in each register, over a G3 held
    # for four beats: each line keeps a track of its own (no track takes two lines while another has one), and the
    # G3, with no fourth track, joins one of them rather than going to other.
    # It is so by what each way costs, not by how few ways the search keeps: a far wider search places it alike.
    lines = (quarters(0, (76, 77, 79, 77)), quarters(0, (67, 69, 71, 69)), quarters(0, (60, 62, 64, 62)))
    lines_keep_their_tracks_and_the_held_note_joins_one(lines, [(0, 4, 55)])


THREE = tuple(TargetState(f"t{i}", kind, divisi=2) for i, kind in enumerate(("vn1", "vn2", "va"), 1))


def lines_keep_their_tracks_and_the_held_note_joins_one(lines, held):
    """Each of the lines on a track of its own of THREE and the held note on one of them, at the search's own
    width and at one far wider, alike."""
    doc = voices(*lines, held)
    pitch = held[0][2]
    state = replace(default_state(doc), targets=THREE)
    results = [separate(doc, state, engine="rules", width=width) for width in (WIDTH, 64)]
    assert results[0].placement == results[1].placement
    for result in results:
        assert result.targets == THREE and result.overflow.short == 0  # no other track was made
        placed = on(result, doc)
        for target, line in zip(THREE, lines):
            assert [p for p in placed[target.id] if p != pitch] == sorted(p for _, _, p in line)
        assert sum(placed[target.id].count(pitch) for target in THREE) == 1


def test_a_voice_held_under_eight_notes_of_a_line_sits_on_a_track_not_on_other():
    # Every track of divisi 2 has a line in eighths; an A3 held four beats under eight eighths of the viola's line
    # joins a track: it pays share once or twice, not once a note of the line.
    lines = ([(k / 2, 0.5, (76, 77, 79, 77)[k % 4]) for k in range(8)],
             [(k / 2, 0.5, (67, 69, 71, 69)[k % 4]) for k in range(8)],
             [(k / 2, 0.5, (62, 64, 65, 64)[k % 4]) for k in range(8)])
    lines_keep_their_tracks_and_the_held_note_joins_one(lines, [(0, 4, 57)])


def test_a_step_to_or_from_a_fixed_note_is_multiplied_by_pull():
    # One violin line C5 D5 E5 F5 with the E5 fixed: the steps D5-E5 and E5-F5 cost pull times, C5-D5 does not.
    doc = doc_of(quarters(0, (72, 74, 76, 77)))
    state = replace(default_state(doc), targets=QUARTET[:1], manual={note_id("1", 2): ("t1",)})
    prep = prepared(doc, state)
    w = replace(OWN, pull=2.0)
    found = decode(prep, state, weights=w, centres=OWN_CENTRES)
    assert found.placement == {note_id("1", k): ("t1",) for k in range(4)}

    def h(pitch):
        return height(pitch, "vn1", w, OWN_CENTRES)

    total = 0.0
    total += h(72); total += w.enter
    total += h(74); total += step(2, 0.0, w)
    total += h(76); total += 2.0 * step(2, 0.0, w)
    total += h(77); total += 2.0 * step(1, 0.0, w)
    assert found.cost == pytest.approx(total, abs=1e-9)


def test_the_centres_given_are_the_ones_used():
    # F#4 is nearer the viola's centre than the first violin's; with the viola's centre put at D3 it is not.
    doc = doc_of([(0, 1, 66)])
    state = replace(default_state(doc), targets=(TargetState("t1", "vn1"), TargetState("t2", "va")))
    prep = prepared(doc, state)
    assert decode(prep, state, weights=OWN, centres=OWN_CENTRES).placement == {"1:0": ("t2",)}
    assert decode(prep, state, weights=OWN, centres={**OWN_CENTRES, "va": 50.0}).placement == {"1:0": ("t1",)}


@pytest.mark.parametrize("bad", (-1.0, float("nan"), float("inf")))
def test_a_weight_below_zero_or_not_finite_is_refused(bad):
    # the search cuts with the sum so far, which must never fall
    doc = doc_of([(0, 1, 72)])
    state = replace(default_state(doc), targets=QUARTET)
    with pytest.raises(ValueError, match="cross"):
        decode(prepared(doc, state), state, weights=replace(OWN, cross=bad))


def random_doc(rng):
    notes = [(rng.randint(0, 48) / 4, rng.randint(1, 12) / 4, rng.randint(36, 96)) for _ in range(rng.randint(10, 40))]
    return doc_of(notes)


def tiny_case(rng, crowded=False):
    """A handful of notes of distinct pitches on a grid of eighths of a beat (so that a hand's legato happens),
    in one or two source tracks, now and then named (pinned) or with the pedal; two or three targets, divisi 1
    or 2 (the piece's or a target's own), now and then a note fixed on one or two targets or deleted.

    `crowded`: more notes than seats. Five to seven notes on one or two beats of the grid, each a few
    milliseconds off its beat, so that the notes of a chord begin apart (within the chord's window): now and
    then one so short that it ends before the next begins, or legato with it. A target's own divisi may be 3,
    and now and then two or three notes that overlap are fixed on one target, which overfills it when they
    sound together beyond its divisi. (Those draws come after all the others and only in a crowded case, so
    that the cases that are not crowded are drawn as they always were.)"""
    if crowded:
        beats = rng.sample(range(17), rng.randint(1, 2))
        pitches = rng.sample(range(45, 86), rng.randint(5, 7))
        notes = [(rng.choice(beats) / 8 + rng.choice((0, 0, 0, 3, 6, 10, 20)) / 480,
                  rng.randint(1, 12) / 8 if rng.random() < 0.7 else rng.choice((2, 6, 12, 24)) / 480, pitch)
                 for pitch in pitches]
    else:
        pitches = rng.sample(range(45, 86), rng.randint(3, 7))
        notes = [(rng.randint(0, 16) / 8, rng.randint(1, 12) / 8, pitch) for pitch in pitches]
    cut = rng.randint(1, len(notes) - 1) if rng.random() < 0.4 else len(notes)
    tracks = [{"notes": part} for part in (notes[:cut], notes[cut:]) if part]
    for track in tracks:
        name = rng.choice(("", "", "Violin", "Viola", "Cello"))
        if name:
            track["name"] = name
        if rng.random() < 0.5:
            track["cc"] = {64: [(rng.randint(0, 8) / 4, 127), (rng.randint(8, 24) / 8, 0)]}
    doc = doc_of(*tracks)
    chosen = rng.sample(("vn1", "vn2", "va", "vc"), rng.randint(2, 3))
    kinds = [kind for kind in ("vn1", "vn2", "va", "vc") if kind in chosen]  # in the order of the score
    own = (None, None, 1, 2, 3) if crowded else (None, None, 1, 2)
    targets = tuple(TargetState(f"t{i}", kind, divisi=rng.choice(own)) for i, kind in enumerate(kinds, 1))
    every = [note_id(track.id, i) for track in doc.tracks for i in range(len(track.notes))]
    manual = {}
    if rng.random() < 0.5:
        manual[rng.choice(every)] = tuple(rng.sample([t.id for t in targets], rng.randint(0, 2)))
    state = replace(default_state(doc), targets=targets, divisi=rng.choice((1, 2)), pedal=rng.random() < 0.5,
                    manual=manual)
    if crowded and rng.random() < 0.3:
        written = [(note_id(track.id, i), note) for track in doc.tracks for i, note in enumerate(track.notes)]
        first, note = rng.choice(written)
        over = [id for id, other in written
                if id != first and other.tick < note.tick + note.dur and note.tick < other.tick + other.dur]
        if over:
            on = (rng.choice(targets).id,)
            fixed = {id: on for id in (first, *rng.sample(over, min(len(over), rng.randint(1, 2))))}
            state = replace(state, manual={**manual, **fixed})
    return doc, state


def cheapest_by_trying_every_placement(prep, state, w, centres=OWN_CENTRES, scores=None):
    """The least cost of a placement the hard constraints allow, every placement tried. Both are worked out here
    from their definitions, apart from the search.

    The notes are placed chord by chord, a chord's fixed notes first and then its other notes from the highest
    down. A free note may sit on a track of its source's instrument and in range when no note of its pitch known
    there (placed before it, or fixed on the track) overlaps it as written, and at its start and at the start of
    every known note that begins while it sounds at most the track's divisi sound, itself counted. On a track a
    note sounds to its held end or to the start of the first later note there that the pair rule takes, of those
    known (with the note being placed). The cost is the one the engine's docstring states, added in its order, above
    and below by the score's order of the tracks; with the network's `scores`, its two terms as well."""
    notes = prep.notes
    tracks = in_score_order(target for target in state.targets if target.instrument != "other")
    index = {target.id: k for k, target in enumerate(tracks)}
    fixed = {i: sorted({index[id] for id in state.manual[note.id] if id in index})
             for i, note in enumerate(notes) if note.id in state.manual}
    allowed = [[k for k, target in enumerate(tracks)
                if state.sources[note.source].instrument in ("other", target.instrument)
                and state.ranges[target.instrument][0] <= note.pitch <= state.ranges[target.instrument][1]]
               for note in notes]
    chord_of = {i: c for c, chord in enumerate(prep.chords) for i in chord}
    order = [i for chord in prep.chords
             for i in [*(j for j in chord if j in fixed), *(j for j in chord if j not in fixed)]]
    start, end, held = [n.start for n in notes], [n.end for n in notes], [n.held for n in notes]
    legato = prep.legato

    def stop(n, among):
        return min([held[n]] + [start[k] for k in among if legato(n, k)])

    def link(a, x):
        """The network's -log p that x continues a in its part, a note that is none of x's candidates (farther back,
        among the notes the network read, `Scores.candidate`) taken as one that begins a part."""
        place = scores.candidate(a, x)
        return float(scores.candidates[x, place]) if place is not None else float(scores.start[x])

    def may_sit(x, t, known):
        if any(notes[k].pitch == notes[x].pitch and start[k] < end[x] and start[x] < end[k] for k in known):
            return False
        until = stop(x, known)
        for time in [start[x]] + [start[k] for k in known if start[x] < start[k] < until]:
            if 1 + sum(1 for k in known if start[k] <= time < stop(k, [*known, x])) > divisi_of(state, tracks[t]):
                return False
        return True

    def cost_of(where):
        placed = [fixed[i] if i in fixed else ([where[i]] if where[i] is not None else []) for i in range(len(notes))]
        on = [[i for i in range(len(notes)) if t in placed[i]] for t in range(len(tracks))]

        def ender(a, t):
            later = [k for k in on[t] if legato(a, k)]
            return min(later, key=lambda k: (start[k], k)) if later else None

        total = 0.0
        paid, joined = set(), []  # (note, track) that paid share; those the chord joins
        for c, chord in enumerate(prep.chords):
            since = min(start[i] for i in chord)

            def ended_here(k, t):
                e = ender(k, t)
                return e is not None and chord_of[e] == c

            def sounding(u, at):  # on track u at tick `at` once the chord is placed: the chord's own, then older ones
                own = [k for k in on[u] if chord_of[k] == c and not ended_here(k, u)]
                older = [k for k in on[u] if chord_of[k] < c and not ended_here(k, u)
                         and (start[ender(k, u)] if ender(k, u) is not None else held[k]) > at]
                return own + older

            for x in chord:
                if x not in fixed and not placed[x]:
                    total += w.spill
                for t in placed[x]:
                    total += height(notes[x].pitch, tracks[t].instrument, w, centres)
                    if scores is not None:
                        total += w.model * float(scores.instrument[x, STRINGS.index(tracks[t].instrument)])
                    earlier = [a for a in on[t] if chord_of[a] < c]
                    if not earlier:
                        total += w.enter
                        if scores is not None:
                            total += w.link * float(scores.start[x])
                    else:
                        def stop_before(a):  # in seconds, by the notes before this chord
                            e = ender(a, t)
                            return (start[e], prep.starts[e]) if e is not None and chord_of[e] < c else \
                                (held[a], prep.ends[a])

                        last = max(chord_of[a] for a in earlier)
                        front = [a for a in earlier if chord_of[a] == last or stop_before(a)[0] > since]
                        times = {a: w.pull if a in fixed or x in fixed else 1.0 for a in front}
                        ways = [step(abs(notes[x].pitch - notes[a].pitch), max(0.0, prep.starts[x] - stop_before(a)[1]),
                                     w) * times[a] for a in front]
                        if scores is not None:
                            # after each note of the front, with the network's link from it; or taking the line up
                            # anew (entering, times pull where a step from the front is) as the start of a part
                            ways = [way + w.link * link(a, x) for way, a in zip(ways, front)]
                            ways.append(min(w.enter * times[a] for a in front) + w.link * float(scores.start[x]))
                        total += min(ways)
                    for a in on[t]:
                        if ender(a, t) == x:
                            total += w.legato * (prep.ends[a] - prep.starts[x])
            pairs = set()
            for x in chord:
                for t in placed[x]:
                    for u in range(len(tracks)):
                        line = sounding(u, start[x]) if u != t else []
                        if not line:
                            continue
                        e = (min if u < t else max)(line, key=lambda k: notes[k].pitch)
                        beyond = notes[x].pitch - notes[e].pitch if u < t else notes[e].pitch - notes[x].pitch
                        if beyond <= 0:
                            continue
                        if chord_of[e] == c:
                            if frozenset(((x, t), (e, u))) in pairs:
                                continue
                            pairs.add(frozenset(((x, t), (e, u))))
                        total += crossing(beyond, w)
            # Who is together, joined and paid, over the whole placement. On a track a note x of the chord is
            # together with an older note that sounds at x's start (not ended by the chord's legato), which x joins,
            # and with a note of the chord whose sounding overlaps x's (the later begins before the earlier is held
            # to its end, neither ended by legato), the two joining each other. A joined note pays share the first
            # time it is joined on that track; a note together with any pays split when a track it may go to is
            # silent at its start.
            together = set()
            for t in range(len(tracks)):
                own = [k for k in on[t] if chord_of[k] == c]
                older = [k for k in on[t] if chord_of[k] < c and not ended_here(k, t)]
                fresh = [k for k in own if not ended_here(k, t)]
                for x in own:
                    for k in older:
                        if (start[ender(k, t)] if ender(k, t) is not None else held[k]) > start[x]:
                            together.add((x, t))
                            joined.append((k, t))
                for x in fresh:
                    for m in fresh:
                        first, later = sorted((x, m), key=start.__getitem__)
                        if x != m and start[later] < held[first]:
                            together.add((x, t))
                            joined.append((x, t))
            for note in joined:
                if note not in paid:
                    paid.add(note)
                    total += w.share
            joined.clear()
            for x in chord:
                for t in placed[x]:
                    if (x, t) in together and any(v != t and not sounding(v, start[x]) for v in allowed[x]):
                        total += w.split
        return total

    best = []

    def walk(p, where):
        if p == len(order):
            best.append(cost_of(where))
            return
        x = order[p]
        if x in fixed:
            walk(p + 1, where)
            return
        for t in [*allowed[x], None]:
            if t is not None:
                known = [k for k in order[:p] if k not in fixed and where[k] == t] + [f for f in fixed if t in fixed[f]]
                if not may_sit(x, t, known):
                    continue
            walk(p + 1, {**where, x: t})

    walk(0, {})
    return min(best)


SCALED = replace(OWN, **{name: 2 * getattr(OWN, name) for name in OWN.__dataclass_fields__ if name != "spill"})
SOME_NONE = replace(OWN, tilt=0.0, rest=0.0, cross_step=0.0, legato=0.0, pull=0.0)


@pytest.mark.parametrize("weights", (OWN, SCALED, SOME_NONE), ids=("own", "doubled", "some_zero"))
def test_a_search_that_keeps_every_state_finds_the_cheapest_placement(weights):
    # Every case also with its targets listed the other way round (they are drawn in the score's order): above and
    # below are the score's for the search and for the oracle alike, whatever the order of the list.
    rng = random.Random(20261214)
    for case in range(60):
        doc, state = tiny_case(rng)
        for targets in (state.targets, tuple(reversed(state.targets))):
            listed = replace(state, targets=targets)
            prep = prepared(doc, listed)
            found = decode(prep, listed, weights=weights, centres=OWN_CENTRES, width=100_000)
            cheapest = cheapest_by_trying_every_placement(prep, listed, weights)
            assert found.cost == pytest.approx(cheapest, abs=1e-9), (case, [t.instrument for t in targets])


@pytest.mark.parametrize("weights", (OWN, SCALED, SOME_NONE), ids=("own", "doubled", "some_zero"))
def test_a_search_that_keeps_every_state_finds_the_cheapest_placement_when_chords_overflow(weights):
    # The law again, on pieces whose chords hold more notes than seats (and some tracks of divisi 2 or 3, and now and
    # then a track the hand overfilled), whose notes of a chord begin a few milliseconds apart.
    rng = random.Random(20261218)
    overflowing = 0
    for case in range(100):
        doc, state = tiny_case(rng, crowded=True)
        prep = prepared(doc, state)
        found = decode(prep, state, weights=weights, centres=OWN_CENTRES, width=100_000)
        assert found.cost == pytest.approx(cheapest_by_trying_every_placement(prep, state, weights), abs=1e-9), case
        overflowing += "short" in found.reasons.values()
    # In nearly half of them the cheapest placement leaves notes without a seat (47 to 54 of the 100 by the weights;
    # the other notes that go to no track there are pinned or out of range, which the seats do not decide).
    assert overflowing > 40


def test_the_branches_the_search_cuts_hold_no_way_it_would_keep(monkeypatch):
    # The law's search keeps every state, so it never has `width` ways of a chord to cut by, and the least a branch
    # can cost is never put to the test there. Here it is: at the widths the program uses, the search gives the same
    # placement and cost, to the bit, as the same search that cuts nothing (no branch is ever beyond the best found by
    # an infinite room). The limit is out of reach, so that neither stops early. The skip of a track whose seats are
    # all taken stays on in both: it cuts by the divisi, not by the cost, and leaves out only notes that `fits` would
    # refuse there, which the law tests hold against trying every placement.
    monkeypatch.setattr(decode_module, "LIMIT", 10**9)
    rng = random.Random(20261219)
    cases = [tiny_case(rng, crowded=case % 3 > 0) for case in range(150)]
    rng = random.Random(20261220)
    cases += [(doc, replace(default_state(doc), targets=QUARTET, divisi=rng.choice((1, 2))))
              for doc in (random_doc(rng) for _ in range(20))]
    for case, (doc, state) in enumerate(cases):
        prep = prepared(doc, state)
        for width in (1, 2, WIDTH):
            cut = decode(prep, state, weights=OWN, centres=OWN_CENTRES, width=width)
            with monkeypatch.context() as uncut:
                uncut.setattr(decode_module, "_ROOM", math.inf)
                whole = decode(prep, state, weights=OWN, centres=OWN_CENTRES, width=width)
            assert cut == whole, (case, width)


def test_a_note_below_a_track_that_a_note_draws_down_is_priced_against_the_new_line_in_the_cut_search(monkeypatch):
    # The cut search's bound counts, for a note put on a track above notes that already sit lower, what those notes
    # pay more against the track's line drawn down to the new note, and no more than the crossing that was already
    # paid against the old line. This piece makes that case happen (tracks of divisi 3 and 2 over a wide range, a
    # chord whose notes begin a few ticks apart): were the earlier crossing added instead of taken off, the bound
    # would be too high and the search would lose placements the uncut one keeps.
    monkeypatch.setattr(decode_module, "LIMIT", 10**9)
    notes = [(0, 1 / 2, 56), (0, 1, 57), (0, 1 / 4, 58), (0, 1.5208, 65), (0, 1 / 4, 72), (0, 1, 80), (0.0104, 1, 68),
             (1, 1, 56), (1, 3, 58), (1, 1, 59), (1, 1, 64), (1, 1, 75), (1.0208, 0.9792, 65), (1.0208, 1, 76),
             (2, 3, 60), (2, 1 / 2, 70), (2.0104, 1, 80)]
    doc = doc_of(notes)
    targets = (TargetState("t1", "vn1"), TargetState("t2", "va", divisi=3), TargetState("t3", "vc", divisi=3),
               TargetState("t4", "cb", divisi=2))
    ranges = {**default_state(doc).ranges, "vn1": (54, 71), "va": (51, 67), "vc": (70, 88), "cb": (58, 78)}
    state = replace(default_state(doc), targets=targets, divisi=2, ranges=ranges)
    prep = prepared(doc, state)
    for width in (1, 2, 4):
        cut = decode(prep, state, weights=OWN, centres=OWN_CENTRES, width=width)
        with monkeypatch.context() as uncut:
            uncut.setattr(decode_module, "_ROOM", math.inf)
            whole = decode(prep, state, weights=OWN, centres=OWN_CENTRES, width=width)
        assert cut == whole, width


def test_the_share_bound_never_cuts_a_way_it_would_keep(monkeypatch):
    # The bound on the shares the notes still to place must pay, where it acts: crowded pieces (more notes than seats
    # now and then) on tracks that may take two or three notes at once. At the widths the program uses, the search
    # gives the same placement and cost, to the bit, as the same search that cuts nothing (an infinite room turns this
    # cut off as it does the others). And on a piece of one chord, where keeping one way is exact, the cost the search
    # finds is the least of every placement: there the law is put to the test with the cuts on.
    monkeypatch.setattr(decode_module, "LIMIT", 10**9)
    rng = random.Random(20261213)
    sharing = single = 0
    for case in range(150):
        doc, state = tiny_case(rng, crowded=True)
        state = replace(state, divisi=2 + case % 2)
        prep = prepared(doc, state)
        for width in (1, 2, WIDTH):
            cut = decode(prep, state, weights=OWN, centres=OWN_CENTRES, width=width)
            with monkeypatch.context() as uncut:
                uncut.setattr(decode_module, "_ROOM", math.inf)
                whole = decode(prep, state, weights=OWN, centres=OWN_CENTRES, width=width)
            assert cut == whole, (case, width)
        if len(prep.chords) == 1:
            single += 1
            cheapest = cheapest_by_trying_every_placement(prep, state, OWN)
            found = decode(prep, state, weights=OWN, centres=OWN_CENTRES, width=1)
            assert found.cost == pytest.approx(cheapest, abs=1e-9), case
        sharing += decode(prep, state, weights=replace(OWN, share=0.0), centres=OWN_CENTRES).cost < cut.cost
    # the cheapest placement pays share in most of them, and many are of one chord
    assert sharing > 60 and single > 40


# --- the network's two terms -------------------------------------------------------------------------------------


def made_up_scores(rng, n, *, extreme=False):
    """Scores of n notes as the network gives them, drawn at random: -log p on the grid of 1e-4 from 0 up to 6, FAR
    for a candidate before the piece; with `extreme`, now and then 0 or FAR anywhere."""
    def value():
        if extreme and rng.random() < 0.3:
            return rng.choice((0.0, FAR))
        return round(rng.uniform(0.0, 6.0), 4)

    instrument = np.array([[value() for _ in STRINGS] for _ in range(n)], dtype=np.float64).reshape(n, len(STRINGS))
    start = np.array([value() for _ in range(n)], dtype=np.float64)
    candidates = np.array([[value() if place < x else FAR for place in range(CANDIDATES)] for x in range(n)],
                          dtype=np.float64).reshape(n, CANDIDATES)
    nothing = np.zeros((n, 0), dtype=np.float32)
    return Scores(instrument, nothing, nothing.copy(), start, candidates, np.arange(n))


def scores_of(prep, *, instrument=(), link=()):
    """Scores of the notes of `prep` where the network has no opinion: every instrument even (-log 0.5), every link
    option of a note (its candidates in the piece and the start of a part) as likely as the others. `instrument`
    ({note id: {instrument: -log p}}) and `link` ({(id of a, id of x): -log p}) set some."""
    n = len(prep.notes)
    index = {note.id: i for i, note in enumerate(prep.notes)}
    rows = np.full((n, len(STRINGS)), round(math.log(2), 4))
    for id, given in dict(instrument).items():
        for name, value in given.items():
            rows[index[id], STRINGS.index(name)] = value
    options = [min(x, CANDIDATES) + 1 for x in range(n)]
    start = np.array([round(math.log(k), 4) for k in options])
    candidates = np.array([[round(math.log(options[x]), 4) if place < x else FAR for place in range(CANDIDATES)]
                           for x in range(n)]).reshape(n, CANDIDATES)
    for (a, x), value in dict(link).items():
        candidates[index[x], index[x] - 1 - index[a]] = value
    nothing = np.zeros((n, 0), dtype=np.float32)
    return Scores(rows, nothing, nothing.copy(), start, candidates, np.arange(n))


def separation_of(found, state):
    """A decoded placement as `holds` reads a separation: every note that found no seat on an other track."""
    other = TargetState("other", "other")
    return SimpleNamespace(targets=(*state.targets, other),
                           placement={**found.placement, **{id: (other.id,) for id in found.reasons}})


def test_a_note_the_model_is_sure_of_goes_to_that_instrument_where_the_rules_alone_would_not():
    # A line around G4, nearer the viola's centre than the first violin's: the rules put it on the viola. The network
    # sure that the first violin plays it (p 0.99 against 0.01 for the second violin and the viola), weighed in, the
    # search puts it on the first violin; weighed at 0 it changes nothing. A track is scored by its instrument: on a
    # second violin and a viola, where the rules choose the second violin, the network sure of the viola has it there.
    line = quarters(0, (64, 66, 67, 69, 67, 66, 64, 62))
    doc = doc_of(line)
    state = replace(default_state(doc), targets=(TargetState("t1", "vn1"), TargetState("t2", "va")))
    prep = prepared(doc, state)
    sure = scores_of(prep, instrument={note.id: {"vn1": 0.0101, "vn2": 4.6052, "va": 4.6052} for note in prep.notes})
    pitches = sorted(pitch for _, _, pitch in line)

    def placed(weights, scores=None, targets=state.targets):
        found = decode(prep, replace(state, targets=targets), weights=weights, centres=OWN_CENTRES, scores=scores)
        return {t.id: sorted(note.pitch for note in prep.notes if found.placement.get(note.id) == (t.id,))
                for t in targets}

    assert placed(OWN) == {"t1": [], "t2": pitches}
    assert placed(replace(OWN, model=1.0), sure) == {"t1": pitches, "t2": []}
    assert placed(replace(OWN, model=0.0, link=1.0), sure) == {"t1": [], "t2": pitches}
    second = (TargetState("t1", "vn2"), TargetState("t2", "va"))
    viola = scores_of(prep, instrument={note.id: {"vn1": 4.6052, "vn2": 4.6052, "va": 0.0101} for note in prep.notes})
    assert placed(OWN, None, second) == {"t1": pitches, "t2": []}
    assert placed(replace(OWN, model=1.0), viola, second) == {"t1": [], "t2": pitches}


def test_a_note_the_model_links_to_a_line_follows_it_where_the_rules_alone_would_not():
    # A5 over C5, then G5 over D5: by the intervals the upper line goes on to the G5 and the lower one to the D5. The
    # network says the two cross (the D5 continues the A5, the G5 the C5); weighed in, the search follows it.
    doc = voices([(0, 1, 81), (1, 1, 74)], [(0, 1, 72), (1, 1, 79)])
    state = replace(default_state(doc), targets=QUARTET[:2])
    prep = prepared(doc, state)
    by_pitch = {note.pitch: note.id for note in prep.notes}
    crossed = scores_of(prep, link={(by_pitch[81], by_pitch[74]): 0.05, (by_pitch[72], by_pitch[79]): 0.05,
                                    (by_pitch[81], by_pitch[79]): 4.0, (by_pitch[72], by_pitch[74]): 4.0})

    def placed(weights, scores=None):
        found = decode(prep, state, weights=weights, centres=OWN_CENTRES, scores=scores)
        return {t.id: sorted(note.pitch for note in prep.notes if found.placement[note.id] == (t.id,))
                for t in state.targets}

    assert placed(OWN) == {"t1": [79, 81], "t2": [72, 74]}
    assert placed(replace(OWN, link=3.0), crossed) == {"t1": [74, 81], "t2": [72, 79]}
    assert placed(replace(OWN, model=1.0), crossed) == {"t1": [79, 81], "t2": [72, 74]}


def test_the_cost_holds_the_networks_terms_and_a_part_back_after_its_candidates_links_as_one_that_begins():
    # Two pinned parts, so that every note has one track: a cello's C3, then fifty sixteenths of a violin while the
    # cello rests, then the cello's D3. Every note pays the network's -log p of its instrument (times model); a note
    # that enters a track, enter and its -log p of beginning a part; any other the cheapest of a step from a note of
    # the track's front with the -log p of the link from that note, and of taking the line up anew (enter and its -log
    # p of beginning a part). The D3's front, the C3, is more notes back than its candidates: that link is priced as a
    # beginning, so that a part that rests while the others play comes back on its own line.
    violin = {"name": "Violin", "notes": [(k / 4, 1 / 4, (72, 74, 76, 77, 79, 77, 76, 74)[k % 8]) for k in range(50)]}
    cello = {"name": "Cello", "notes": [(0, 1, 48), (12.5, 1, 50)]}
    doc = doc_of(violin, cello)
    state = replace(default_state(doc), targets=(TargetState("t1", "vn1"), TargetState("t2", "vc")))
    prep = prepared(doc, state)
    w = replace(OWN, rest=0.5, model=1.3, link=0.9)
    scores = made_up_scores(random.Random(1221), len(prep.notes))
    found = decode(prep, state, weights=w, centres=OWN_CENTRES, scores=scores)
    pitch = [note.pitch for note in prep.notes]
    cellos = [i for i, note in enumerate(prep.notes) if note.source == "2"]
    assert cellos == [1, 51] and found.reasons == {}
    assert found.placement == {note.id: ("t2",) if i in cellos else ("t1",) for i, note in enumerate(prep.notes)}
    total = 0.0
    before = {"t1": None, "t2": None}
    for i, note in enumerate(prep.notes):
        t, instrument = ("t2", "vc") if i in cellos else ("t1", "vn1")
        total += height(pitch[i], instrument, w, OWN_CENTRES)
        total += w.model * scores.instrument[i, STRINGS.index(instrument)]
        a = before[t]
        anew = w.enter + w.link * scores.start[i]
        if a is None:
            total += anew
        else:
            place = i - 1 - a
            linked = scores.candidates[i, place] if place < CANDIDATES else scores.start[i]
            rest = max(0.0, prep.starts[i] - prep.ends[a])
            total += min(step(abs(pitch[i] - pitch[a]), rest, w) + w.link * linked, anew)
        before[t] = i
    assert 51 - 1 - 1 >= CANDIDATES  # the D3's front is farther back than its candidates
    assert step(2, prep.starts[51] - prep.ends[1], w) < w.enter  # and a step from it is cheaper than entering
    assert found.cost == pytest.approx(total, abs=1e-9)


def test_a_front_note_is_a_candidate_by_its_place_among_the_notes_the_network_read():
    # The same two parts, twenty of the violin's sixteenths deleted by hand: the network reads the piece without them
    # (`model.scores`), so a note's candidates are the notes before it among those it read (`Scores.order`), and the
    # search asks the same. The violin's note after the gap continues the one before the gap at place 0, and the D3's
    # front, the C3, is now among its candidates: its link is priced by the network, no longer as a beginning.
    violin = {"name": "Violin", "notes": [(k / 4, 1 / 4, (72, 74, 76, 77, 79, 77, 76, 74)[k % 8]) for k in range(50)]}
    cello = {"name": "Cello", "notes": [(0, 1, 48), (12.5, 1, 50)]}
    doc = doc_of(violin, cello)
    gone = list(range(11, 31))  # violin notes, by their place in the piece
    first = prepared(doc, default_state(doc))
    state = replace(default_state(doc), targets=(TargetState("t1", "vn1"), TargetState("t2", "vc")),
                    manual={first.notes[i].id: () for i in gone})
    prep = prepared(doc, state)
    n = len(prep.notes)
    order = np.array([-1 if i in gone else i - sum(1 for g in gone if g < i) for i in range(n)])
    drawn = made_up_scores(random.Random(1214), n)
    candidates = np.array([[drawn.candidates[i, place] if place < order[i] else FAR for place in range(CANDIDATES)]
                           for i in range(n)])
    candidates[gone] = FAR
    rows, start = drawn.instrument.copy(), drawn.start.copy()
    rows[gone], start[gone] = FAR, FAR
    scores = Scores(rows, drawn.query, drawn.key, start, candidates, order)
    assert scores.candidate(10, 31) == 0 and scores.candidate(1, 51) == 29
    assert scores.candidate(20, 40) is None and scores.candidate(40, 20) is None  # one of them not read
    w = replace(OWN, rest=0.5, model=1.3, link=0.9)
    found = decode(prep, state, weights=w, centres=OWN_CENTRES, scores=scores)
    cellos = [1, 51]
    assert [i for i, note in enumerate(prep.notes) if note.source == "2"] == cellos and found.reasons == {}
    assert found.placement == {note.id: () if i in gone else ("t2",) if i in cellos else ("t1",)
                               for i, note in enumerate(prep.notes)}
    total = 0.0
    before = {"t1": None, "t2": None}
    for i, note in enumerate(prep.notes):
        if i in gone:
            continue
        t, instrument = ("t2", "vc") if i in cellos else ("t1", "vn1")
        total += height(note.pitch, instrument, w, OWN_CENTRES)
        total += w.model * scores.instrument[i, STRINGS.index(instrument)]
        a = before[t]
        anew = w.enter + w.link * scores.start[i]
        if a is None:
            total += anew
        else:
            place = order[i] - 1 - order[a]
            linked = scores.candidates[i, place] if place < CANDIDATES else scores.start[i]
            rest = max(0.0, prep.starts[i] - prep.ends[a])
            total += min(step(abs(note.pitch - prep.notes[a].pitch), rest, w) + w.link * linked, anew)
        before[t] = i
    assert found.cost == pytest.approx(total, abs=1e-9)
    # Numbered by the piece instead, the cost would be another.
    plain = Scores(rows, drawn.query, drawn.key, start, candidates, np.arange(n))
    assert decode(prep, state, weights=w, centres=OWN_CENTRES, scores=plain).cost != pytest.approx(total, abs=1e-6)


@pytest.mark.parametrize("terms", ((1.0, 0.7), (6.0, 4.0)), ids=("beside", "first"))
def test_the_bounds_stay_true_with_the_model_terms(terms, monkeypatch):
    # The network's two terms, with made-up scores, beside the rules' or above them: the law (a search that keeps
    # every state finds the cheapest placement, against trying every placement, on plain and crowded pieces), the cut
    # test (at the widths the program uses, the search places as the same search that cuts nothing, to the bit), and
    # on a piece of one chord the search at width 1 against every placement (the law with the cuts on).
    monkeypatch.setattr(decode_module, "LIMIT", 10**9)
    weights = replace(OWN, model=terms[0], link=terms[1])
    rng, draw = random.Random(20261221), random.Random(20261222)
    single = 0
    for case in range(150):
        doc, state = tiny_case(rng, crowded=case % 2 == 1)
        prep = prepared(doc, state)
        scores = made_up_scores(draw, len(prep.notes), extreme=case % 4 == 3)
        cheapest = cheapest_by_trying_every_placement(prep, state, weights, scores=scores)
        found = decode(prep, state, weights=weights, centres=OWN_CENTRES, width=100_000, scores=scores)
        assert found.cost == pytest.approx(cheapest, abs=1e-9), case
        for width in (1, 2, WIDTH):
            cut = decode(prep, state, weights=weights, centres=OWN_CENTRES, width=width, scores=scores)
            with monkeypatch.context() as uncut:
                uncut.setattr(decode_module, "_ROOM", math.inf)
                whole = decode(prep, state, weights=weights, centres=OWN_CENTRES, width=width, scores=scores)
            assert cut == whole, (case, width)
        if len(prep.chords) == 1:
            single += 1
            found = decode(prep, state, weights=weights, centres=OWN_CENTRES, width=1, scores=scores)
            assert found.cost == pytest.approx(cheapest, abs=1e-9), case
    assert single > 20


def test_with_the_network_terms_at_zero_the_search_places_as_without_scores():
    # To the bit (placement in order, reasons, cost), with notes fixed by hand and pull above and below 1 too: a step
    # to or from a fixed note may cost more than entering a track, and taking a line up anew must then cost as much.
    rng, draw = random.Random(20261225), random.Random(20261226)
    cases = [tiny_case(rng, crowded=case % 3 == 2) for case in range(90)]
    cases += [(doc, replace(default_state(doc), targets=QUARTET, divisi=rng.choice((1, 2)),
                            manual={note_id("1", k): (rng.choice(QUARTET).id,) for k in range(0, 10, 3)}))
              for doc in (random_doc(rng) for _ in range(20))]
    for case, (doc, state) in enumerate(cases):
        prep = prepared(doc, state)
        scores = made_up_scores(draw, len(prep.notes), extreme=case % 2 == 1)
        for pull in (0.6, 1.0, 1.7):
            weights = replace(OWN, pull=pull)
            plain = decode(prep, state, weights=weights, centres=OWN_CENTRES)
            zero = decode(prep, state, weights=weights, centres=OWN_CENTRES, scores=scores)
            assert zero == plain and list(zero.placement.items()) == list(plain.placement.items()), (case, pull)
            assert zero.cost.hex() == plain.cost.hex()


def test_the_hard_constraints_hold_whatever_the_scores():
    # Made-up scores, now and then 0 or FAR, weighed in far above the rules' terms: every note placed once, a fixed
    # note where it was put, any other on a target of its source's instrument and in range, no two of a pitch
    # overlapping and no track beyond its divisi (`holds`), on pieces with pinned sources, fixed notes (some
    # overfilling a track) and divisi from 1 to 3.
    rng, draw = random.Random(20261227), random.Random(20261228)
    cases = [tiny_case(rng, crowded=case % 2 == 1) for case in range(100)]
    cases += [(doc, replace(default_state(doc), targets=QUARTET, divisi=rng.choice((1, 2, 3))))
              for doc in (random_doc(rng) for _ in range(20))]
    for case, (doc, state) in enumerate(cases):
        prep = prepared(doc, state)
        scores = made_up_scores(draw, len(prep.notes), extreme=True)
        for weights in (replace(OWN, model=50.0, link=50.0), replace(OWN, model=0.3, link=8.0)):
            found = decode(prep, state, weights=weights, centres=OWN_CENTRES, scores=scores)
            holds(doc, state, separation_of(found, state))


def test_scores_that_are_not_of_the_piece_or_not_minus_log_probabilities_are_refused():
    doc = doc_of([(0, 1, 72), (1, 1, 74)])
    state = replace(default_state(doc), targets=QUARTET)
    prep = prepared(doc, state)
    scores = made_up_scores(random.Random(1), 2)
    decode(prep, state, scores=scores)
    for wrong in (made_up_scores(random.Random(1), 3), replace(scores, start=np.array([0.5, -0.1])),
                  replace(scores, instrument=np.full((2, 5), np.nan)),
                  replace(scores, candidates=np.full((2, CANDIDATES - 1), 1.0)), replace(scores, order=np.arange(3)),
                  replace(scores, order=np.array([0.0, 1.0]))):
        with pytest.raises(ValueError, match="scores"):
            decode(prep, state, scores=wrong)
    with pytest.raises(ValueError, match="link"):
        decode(prep, state, weights=replace(OWN, link=-1.0), scores=scores)


def test_the_decoded_answer_has_every_note_once():
    rng = random.Random(7)
    for _ in range(10):
        doc = random_doc(rng)
        state = replace(default_state(doc), targets=QUARTET)
        prep = prepared(doc, state)
        found = decode(prep, state)
        assert isinstance(found, Decoded)
        assert sorted([*found.placement, *found.reasons]) == sorted(note.id for note in prep.notes)


def test_the_width_is_one_or_more():
    doc = doc_of([(0, 1, 72)])
    state = replace(default_state(doc), targets=QUARTET)
    assert WIDTH >= 1
    with pytest.raises(ValueError):
        decode(prepared(doc, state), state, width=0)


# --- the test pieces -------------------------------------------------------------------------------------------


def test_the_rules_place_more_notes_right_than_dealing_on_the_sample_sketches():
    # The twelve one-track sketches, separated with one target for each instrument of their answer.
    files = [path for path in pin_separation.sketch_files() if path.name.endswith(".one.mid")]
    assert len(files) == 12
    right = {engine: {path.name: pin_separation.pin(path, engine)["right"] for path in files}
             for engine in ("deal", "rules")}
    assert sum(right["rules"].values()) > sum(right["deal"].values())
    assert right["rules"]["mozart-k525-2.one.mid"] > right["deal"]["mozart-k525-2.one.mid"]


# Its limit (helpers.in_time), measured on 2026-12-17 in the balanced power mode (its file alone three times, all the
# tests three times): 0.71 to 0.74 s. R_max = 0.743 / 0.0978 = 7.60 (its slowest over the python gauge's fastest).
# H 3.8 (the old 15 s over the slowest seen before, 3.9 s). 3.8 × 7.60 = 28.9: 29. Tenfold: 29 / (0.730 / 0.1443) = 5.7.
LONG_PIECE_TIMES = 29


def test_a_long_piece_is_separated_in_time():
    path = SKETCHES / "beethoven-coriolan.one.mid"
    in_time(lambda: pin_separation.pin(path, "rules"), gauge=python_gauge, times=LONG_PIECE_TIMES)


# Its limit (helpers.in_time), measured on 2026-12-17 in the balanced power mode (its file alone three times, all the
# tests three times): the render 2.55 to 2.68 s. R_max = 2.675 / 0.0978 = 27.4 (its slowest over the python gauge's
# fastest). H 4 (the old 15 s over the slowest 2.68 s is 5.6; at most 4). 4 × 27.4 = 109.4: 110. Tenfold:
# 110 / (2.611 / 0.1443) = 6.1.
WIND_PARTS_TIMES = 110


def test_the_long_sample_as_it_opens_with_its_wind_parts_is_rendered_in_time():
    # The file as it opens: the sketch track and the seven wind parts the file keeps beside it are all in use (not
    # strings by their names, so the engine may put their notes on any track), the five strings the targets. Many
    # of its chords of strings and winds hold more than twice as many notes as there are seats.
    doc = parse_midi((SKETCHES / "beethoven-coriolan.one.mid").read_bytes())
    state = replace(default_state(doc), targets=FIVE)
    result = in_time(lambda: separate(doc, state, engine="rules"), gauge=python_gauge, times=WIND_PARTS_TIMES)
    assert set(result.placement) == {id for id, _ in playing(doc, state)}


# Their limits (helpers.in_time): the render with its divisi hint (which searches at the render's width too), the five
# strings at divisi 2. Measured on 2026-12-17 in the balanced power mode (its file alone three times, all the tests
# three times), R_max the render's slowest over the python gauge's fastest: the long sample 12.4 to 12.8 s, R_max =
# 12.814 / 0.0978 = 131.05; the played Hallelujah 13.7 to 14.1 s, R_max = 14.098 / 0.0978 = 144.2. H 2.9 for both (the
# old 40 s over the slowest seen before, 13.7 s). 2.9 × 131.05 = 380.05: 390; 2.9 × 144.2 = 418.1: 420. Tenfold:
# 390 / (12.45 / 0.1443) = 4.5 and 420 / (13.73 / 0.1443) = 4.4.
OPENING_TIMES = 390
HALLELUJAH_TIMES = 420


@pytest.mark.parametrize("name, times", (("beethoven-coriolan.one.mid", OPENING_TIMES),
                                         ("handel-hallelujah.human.mid", HALLELUJAH_TIMES)),
                         ids=("beethoven-coriolan.one.mid", "handel-hallelujah.human.mid"))
def test_a_long_sample_as_it_opens_at_divisi_2_is_rendered_in_time(name, times):
    # The file as it opens (its wind, or wind and choir, parts in use beside the sketch), every track of divisi 2: many
    # chords hold more notes than there are tracks, so that some must share one and pay share.
    doc, state = opening(name, FIVE, 2)
    result = in_time(lambda: separate(doc, state, engine="rules"), gauge=python_gauge, times=times)
    assert set(result.placement) == {id for id, _ in playing(doc, state)}
