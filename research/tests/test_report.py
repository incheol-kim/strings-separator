"""The data report: every count of report_data.py worked out by hand on parts made here, and the report of a small
made-up corpus (never the fetched data)."""

import io
import json
import re
from collections import Counter
from fractions import Fraction
from pathlib import Path

import mido
import numpy as np
import pytest

import report_data
from lab.corpus import Incomplete, Work, read_index, write_index
from report_data import (Tally, crossings, exact_seconds, interval_range, keyboard, measure, notes_of, octaves,
                         outside, overlapping, percentile, rest_range, rows_of, sounding, steps, unisons)
from strings_separator.midi_io import parse_midi
from strings_separator.sketch import merge
from strings_separator.tempo import TempoMap

PROGRAM = {"vn1": 40, "vn2": 40, "va": 41, "vc": 42, "cb": 43}


def midi_of(tracks, tempos=((0, 500_000),)) -> bytes:
    """A format 1 file at 480 ticks a quarter: a first chunk with the tempos, then a chunk for each (name, notes),
    the notes (tick, end, pitch), each chunk on a channel of its own."""
    file = mido.MidiFile(type=1, ticks_per_beat=480)
    conductor, now = mido.MidiTrack(), 0
    for tick, tempo in tempos:
        conductor.append(mido.MetaMessage("set_tempo", tempo=tempo, time=tick - now))
        now = tick
    file.tracks.append(conductor)
    for channel, (name, notes) in enumerate(tracks):
        track = mido.MidiTrack([mido.MetaMessage("track_name", name=name),
                                mido.Message("program_change", channel=channel, program=40)])
        events = sorted([(end, 0, pitch) for _, end, pitch in notes] + [(tick, 1, pitch) for tick, _, pitch in notes])
        now = 0
        for at, on, pitch in events:  # at one tick the ends first
            track.append(mido.Message("note_on" if on else "note_off", channel=channel, note=pitch,
                                      velocity=80 if on else 0, time=at - now))
            now = at
        file.tracks.append(track)
    out = io.BytesIO()
    file.save(file=out)
    return out.getvalue()


# --- one keyboard: what the one-track sketch holds ----------------------------------------------------------------


def test_a_keyboard_plays_a_unison_once_and_a_key_struck_again_ends_the_note_it_sounded():
    notes = [(480, 600, 67), (0, 480, 60), (0, 960, 60), (240, 720, 64), (480, 960, 64)]
    assert keyboard(notes) == [(0, 960, 60), (240, 480, 64), (480, 960, 64), (480, 600, 67)]
    # only the note sounding when the key is struck again is ended; one already over is not touched
    assert keyboard([(0, 2000, 60), (100, 300, 60), (500, 700, 60)]) == [(0, 100, 60), (100, 300, 60), (500, 700, 60)]


def test_the_keyboard_holds_what_the_programs_one_track_sketch_holds():
    tracks = [("a", [(0, 480, 72), (480, 1920, 74), (1920, 2400, 76)]),
              ("b", [(0, 960, 72), (960, 1440, 74), (1440, 1920, 67)]),  # a unison, then 74 struck again
              ("c", [(0, 480, 60), (0, 480, 64), (480, 960, 60), (1000, 1100, 76)]),
              ("d", [(0, 1920, 48), (240, 480, 52)])]
    doc = parse_midi(midi_of(tracks))
    parts = {"1": "vn1", "2": "vn2", "3": "va", "4": "vc"}
    sketch = parse_midi(merge(doc, parts).midi)
    played = sorted((note.tick, note.tick + note.dur, note.pitch) for note in sketch.tracks[0].notes)
    assert keyboard(note for _, notes in notes_of(doc, parts).values() for note in notes) == sorted(
        played, key=lambda note: (note[0], note[2]))


def test_the_notes_of_a_document_are_those_of_its_parts():
    doc = parse_midi(midi_of([("Violin", [(0, 480, 72)]), ("Tempo", [(0, 10, 90)]), ("Cello", [(240, 960, 48)])]))
    assert notes_of(doc, {"1": "vn1", "3": "vc"}) == {"1": ("vn1", [(0, 480, 72)]), "3": ("vc", [(240, 960, 48)])}


# --- 2: how many notes sound at every onset -----------------------------------------------------------------------


def test_at_every_onset_the_notes_that_begin_and_those_still_held_are_counted():
    notes = [(0, 960, 60), (0, 480, 64), (480, 960, 67), (960, 1440, 72)]
    assert sounding(notes) == Counter({2: 2, 1: 1})  # 0: 60 64; 480: 60 held, 67; 960: 72 (the others end there)
    assert sounding([(0, 480, 60 + step) for step in range(7)]) == Counter({7: 1})
    assert sounding([(0, 0, 60), (0, 480, 64), (480, 480, 67)]) == Counter({2: 1, 1: 1})  # a note of no length too


def test_the_sketch_of_a_work_ends_a_held_note_where_another_part_strikes_its_pitch_again():
    # the first violin holds C5 from 0 to 960, the second strikes C5 at 480 and lets it go at 720, the viola
    # begins at 720
    parts = {"1": ("vn1", [(0, 960, 72)]), "2": ("vn2", [(480, 720, 72)]), "3": ("va", [(720, 960, 60)])}
    tally = measure(parts, exact_seconds(TempoMap.of(480, [])))
    # in the sketch the held C5 ends at 480, so one note sounds at every onset; left as written, the held C5
    # would sound beside the struck one at 480 and beside the viola at 720
    assert tally.sketch == 3 and tally.sounding == Counter({1: 3})


# --- 3: notes over another of their own part ----------------------------------------------------------------------


def test_a_note_that_begins_while_another_of_its_part_sounds_or_with_it_is_counted():
    assert overlapping([(0, 480, 60), (0, 480, 67), (480, 960, 62)]) == 2  # a double stop: both of its notes
    assert overlapping([(0, 960, 60), (480, 960, 64), (960, 1440, 62)]) == 1  # the 64 under the held 60
    assert overlapping([(0, 480, 60), (480, 960, 62)]) == 0  # one after the other


def test_the_parts_of_one_instrument_are_counted_together_and_apart():
    parts = {"1": ("vn1", [(0, 960, 76)]),
             "2": ("va", [(0, 480, 60), (480, 960, 62)]),
             "3": ("va", [(0, 480, 57), (480, 960, 62)])}  # a divided viola: a chord, then a unison
    tally = measure(parts, exact_seconds(TempoMap.of(480, [])))
    assert tally.notes == Counter({"vn1": 1, "va": 4})
    assert (tally.in_part["va"], tally.over_in_part["va"]) == (4, 0)  # each part plays one note at a time
    assert (tally.in_instrument["va"], tally.over_in_instrument["va"]) == (3, 2)  # 57 and 60 together; 62 once
    assert (tally.in_instrument["vn1"], tally.over_in_instrument["vn1"]) == (1, 0)
    assert tally.sketch == 4 and tally.unisons == Counter({"any": 1, ("va", "va"): 1})
    assert tally.sounding == Counter({3: 1, 2: 1})  # 0: 76 60 57; 480: 76 held, 62


# --- 4: unisons and the octave of the cello and the bass ----------------------------------------------------------


def test_a_unison_counts_once_for_every_pair_of_instruments_that_play_it():
    parts = {"1": ("vn1", [(0, 480, 72), (480, 960, 74), (1440, 1920, 79)]),
             "2": ("vn2", [(0, 480, 72), (480, 960, 67), (1440, 1920, 79)]),
             "3": ("va", [(0, 480, 60), (480, 960, 67), (1440, 1920, 79)]),
             "4": ("vc", [(0, 480, 48), (480, 960, 52), (1000, 1440, 45)]),
             "5": ("cb", [(0, 480, 36), (480, 960, 40), (960, 1440, 33)])}
    pairs, notes = unisons(parts)
    assert notes == 11  # 72 60 48 36 | 74 67 52 40 | 33 | 45 | 79
    assert pairs == Counter({"any": 3, "instruments": 3, ("vn1", "vn2"): 2, ("vn2", "va"): 2, ("vn1", "va"): 1})
    assert octaves(parts["4"][1], parts["5"][1]) == 2  # 36 under 48 and 40 under 52; the 45 begins after the 33


def test_two_parts_of_one_instrument_in_unison_are_a_pair_of_their_own():
    parts = {"1": ("vc", [(0, 480, 48), (480, 960, 50)]), "2": ("vc", [(0, 480, 48), (480, 960, 43)]),
             "3": ("cb", [(0, 480, 36)])}
    pairs, notes = unisons(parts)
    assert (pairs, notes) == (Counter({"any": 1, ("vc", "vc"): 1}), 4)
    assert pairs["instruments"] == 0  # two parts, one instrument


# --- 5: pitches -----------------------------------------------------------------------------------------------


def test_a_percentile_is_the_lowest_pitch_that_so_many_of_the_notes_reach():
    pitches = Counter({55: 50, 60: 30, 90: 20})
    assert [percentile(pitches, q) for q in (1, 5, 25, 50, 75, 95, 99)] == [55, 55, 55, 55, 60, 90, 90]
    many = Counter({48: 7, 50: 1, 61: 13, 62: 2, 79: 5, 93: 1})
    found = np.repeat(list(many), list(many.values()))  # as convert_scores.py --check takes them
    for q in (1, 5, 25, 50, 75, 95, 99):
        assert percentile(many, q) == int(np.percentile(found, q, method="inverted_cdf"))


def test_the_notes_outside_a_range_are_counted():
    pitches = Counter({50: 1, 55: 3, 88: 2, 89: 1, 104: 1})
    assert outside(pitches, (55, 103)) == 2
    assert outside(pitches, (55, 88)) == 3


# --- 6: the steps of a part ---------------------------------------------------------------------------------------


def test_seconds_are_exact_through_the_tempo_changes():
    seconds = exact_seconds(TempoMap.of(480, [(0, 500_000), (960, 1_000_000)]))
    assert [seconds(tick) for tick in (0, 480, 960, 1008, 1440)] == [0, Fraction(1, 2), 1, Fraction(11, 10), 2]
    assert seconds(1440) == Fraction(2) and isinstance(seconds(1008), Fraction)


def test_intervals_and_rests_go_into_the_ranges_the_brief_names():
    assert [interval_range(n) for n in (0, 1, 2, 3, 4, 5, 7, 8, 12, 13, 30)] == [
        "0", "1", "2", "3-4", "3-4", "5-7", "5-7", "8-12", "8-12", "13+", "13+"]
    edges = ("0", "1/20", "1/10", "1/4", "2/5", "1/2", "4/5", "3/2", "2", "3")
    assert [rest_range(Fraction(seconds)) for seconds in edges] == [
        "0", "<=0.1", "<=0.1", "0.1-0.4", "0.1-0.4", "0.4-0.8", "0.4-0.8", "0.8-2", ">=2", ">=2"]


def test_a_part_steps_from_the_highest_note_of_each_onset_to_the_next():
    seconds = exact_seconds(TempoMap.of(480, [(0, 500_000)]))  # 480 ticks are half a second
    part = [(0, 480, 60), (480, 960, 62), (960, 1200, 62),
            (1440, 2100, 64), (1440, 1920, 67),  # the 67 is the highest: its end counts, not the 64's
            (2400, 2880, 80), (2800, 3000, 79)]
    intervals, rests = steps(part, seconds)
    assert intervals == Counter({"2": 1, "0": 1, "5-7": 1, "13+": 1, "1": 1})
    # touching, touching, 240 ticks (0.25 s), from 1920 to 2400 (0.5 s), overlapping
    assert rests == Counter({"0": 3, "0.1-0.4": 1, "0.4-0.8": 1})
    edges = [(0, 480, 60), (576, 600, 60), (984, 1000, 60), (1768, 1800, 60), (3720, 3800, 60)]
    assert steps(edges, seconds)[1] == Counter({"<=0.1": 1, "0.1-0.4": 1, "0.4-0.8": 1, ">=2": 1})


# --- 7: neighbours that cross -------------------------------------------------------------------------------------


def test_two_neighbours_cross_where_the_upper_ones_lowest_is_below_the_lower_ones_highest():
    onsets = [0, 480, 960, 1440]
    upper = [(0, 960, 64), (960, 1440, 76), (1440, 1920, 67)]
    lower = [(0, 480, 67), (960, 1440, 67), (1440, 1920, 67)]
    # 0: 64 under 67; 480: the lower rests; 960: apart; 1440: a unison is no crossing
    assert crossings(onsets, upper, lower) == (3, 1)
    assert crossings([0], [(0, 480, 72), (0, 480, 62)], [(0, 480, 65)]) == (1, 1)  # a chord's lowest note
    assert crossings([0, 480], [(0, 480, 72)], [(480, 960, 74)]) == (0, 0)  # never sound together


def test_a_work_is_measured_whole():
    parts = {"1": ("vn1", [(0, 960, 64), (960, 1440, 76)]),
             "2": ("vn2", [(0, 480, 67), (960, 1440, 67)]),
             "3": ("va", [(480, 960, 55), (960, 1440, 55)]),
             "4": ("vc", [(0, 1440, 48)]),
             "5": ("cb", [(0, 1440, 50)])}  # the bass above the cello all through
    tally = measure(parts, exact_seconds(TempoMap.of(480, [(0, 500_000)])))
    assert tally.together == Counter({("vn1", "vn2"): 2, ("vn2", "va"): 1, ("va", "vc"): 2, ("vc", "cb"): 3})
    assert tally.crossed == Counter({("vn1", "vn2"): 1, ("vc", "cb"): 3})
    assert tally.pitches["vn1"] == Counter({64: 1, 76: 1}) and tally.octaves == 0
    # vn1 64 to 76 touching, vn2 67 to 67 after half a second, va 55 to 55 touching
    assert tally.intervals == Counter({"8-12": 1, "0": 2}) and tally.rests == Counter({"0": 2, "0.4-0.8": 1})


def test_tallies_add_up():
    one, two = Tally(), Tally()
    one.notes["vn1"] = one.sketch = one.pitches["vn1"][60] = 3
    two.notes.update({"vn1": 1, "va": 2})
    two.pitches["va"].update({55: 2})
    two.sketch, two.octaves = 2, 1
    one += two
    assert one.notes == Counter({"vn1": 4, "va": 2}) and one.sketch == 5 and one.octaves == 1
    assert one.pitches == {"vn1": Counter({60: 3}), "va": Counter({55: 2})}


# --- the report of a made-up corpus -------------------------------------------------------------------------------


def made_up(tmp_path):
    """Parts files and their index: two quartets in training (one work in two movements), one in validation, one
    in test and one held; a five-part orchestral work in training; and a MusicNet quartet with a track that is
    no part. Returns the parts folder and the split."""
    parts_dir = tmp_path / "parts"
    quartet = [("Violin 1", [(0, 480, 76), (480, 960, 79)]), ("Violin 2", [(0, 960, 67)]),
               ("Viola", [(0, 480, 60), (0, 480, 64), (480, 960, 62)]), ("Cello", [(0, 960, 48)])]
    five = quartet + [("Contrabass", [(0, 960, 36)])]
    rows = [("sq1", "quartets", "A/one", quartet), ("sq2", "quartets", "A/one", quartet),
            ("sq3", "quartets", "B/two", quartet), ("sq4", "quartets", "C/three", quartet),
            ("sq5", "quartets", "D/four", quartet), ("or1", "orchestra", "E/Symphony", five),
            ("mn1", "musicnet", "F|Quartet", quartet + [("Tempo", [(0, 10, 90)])])]
    works = []
    for id, corpus, work, tracks in rows:
        (parts_dir / corpus).mkdir(parents=True, exist_ok=True)
        (parts_dir / corpus / f"{id}.mid").write_bytes(midi_of(tracks))
        instruments = ("vn1", "vn2", "va", "vc", "cb")[:len(tracks) if corpus != "musicnet" else 4]
        notes = Counter()
        for instrument, (_, played) in zip(instruments, tracks):
            notes[instrument] += len(played)
        works.append(Work(id, corpus, work.split("/")[0], work, id, f"{corpus}/{id}.mid",
                          {str(place): instrument for place, instrument in enumerate(instruments, 1)}, dict(notes),
                          True, {}, ()))
    write_index(parts_dir, works)
    splits = {"sq1": "train", "sq2": "train", "sq3": "val", "sq4": "test", "sq5": "held", "or1": "train"}
    return parts_dir, splits


def test_each_set_is_given_for_each_of_its_corpora_and_for_both_together(tmp_path):
    parts_dir, splits = made_up(tmp_path)
    works = read_index(parts_dir)
    assert [(of_set, corpus, [work.id for work in members]) for of_set, corpus, members in rows_of(works, splits)] == [
        ("all", "quartets", ["sq1", "sq2", "sq3", "sq4", "sq5"]), ("all", "orchestra", ["or1"]),
        ("all", "both", ["or1", "sq1", "sq2", "sq3", "sq4", "sq5"]),
        ("train", "quartets", ["sq1", "sq2"]), ("train", "orchestra", ["or1"]),
        ("train", "both", ["or1", "sq1", "sq2"]),
        ("val", "quartets", ["sq3"]), ("test", "quartets", ["sq4"]), ("held", "quartets", ["sq5"]),
        ("musicnet", "musicnet", ["mn1"])]


def test_the_report_counts_what_its_rows_hold(tmp_path):
    parts_dir, splits = made_up(tmp_path)
    text = report_data.run(parts_dir, splits, tmp_path / "out" / "data.md")
    lines = text.splitlines()
    # the training quartets: one composer's one work in two files, 7 notes each, no unison, so 7 in each sketch too
    assert "| train | quartets | vn1 vn2 va vc | 1 | 1 | 2 | 14 | 4 | 2 | 6 | 2 | 0 | 14 |" in lines
    assert "| all | quartets | vn1 vn2 va vc | 4 | 4 | 5 | 35 | 10 | 5 | 15 | 5 | 0 | 35 |" in lines
    assert "| train | both | vn1 vn2 va vc cb | 1 | 1 | 1 | 8 | 2 | 1 | 3 | 1 | 1 | 8 |" in lines
    assert "| musicnet | musicnet | vn1 vn2 va vc | 1 | 1 | 1 | 7 | 2 | 1 | 3 | 1 | 0 | 7 |" in lines  # no Tempo track
    # every quartet: two onsets, five notes sounding at the first (76 67 60 64 48), four at the second (79 67 62 48)
    assert "| val | quartets | 2 | 0.0 | 0.0 | 0.0 | 50.0 | 50.0 | 0.0 |" in lines
    # the viola's chord: 2 of its 3 notes; the other instruments none; 2 of the 7 notes in all
    assert "| test | quartets | 0.0 | 0.0 | 66.7 | 0.0 | - | 28.6 |" in lines
    # the five parts: six notes at the first onset, five at the second; the bass an octave under the cello
    assert "| train | orchestra | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 50.0 | 50.0 |" in lines
    assert "| train | orchestra | 1 | 0.00 | 0.00 | 0.00 | 0.00 | 0.0 | 100.0 |" in lines


def test_every_table_takes_its_shares_from_the_right_counts():
    def work(id, corpus, instruments):
        return Work(id, corpus, "Someone", id, id, f"{corpus}/{id}.mid",
                    {str(place): name for place, name in enumerate(instruments, 1)}, {}, True, {}, ())

    works = [work("sq1", "quartets", ("vn1", "vn2", "va", "vc")),
             work("or1", "orchestra", ("vn1", "vn2", "va", "vc", "cb"))]
    quartet, five = Tally(), Tally()
    quartet.notes.update({"vn1": 40, "vn2": 30, "va": 20, "vc": 10})
    quartet.sketch = 80
    quartet.sounding.update({1: 1, 2: 1, 6: 1, 7: 1})
    quartet.in_instrument.update({"vn1": 40, "vn2": 30, "va": 20, "vc": 10})
    quartet.over_in_instrument.update({"vn2": 3})
    quartet.in_part.update({"vn1": 40, "vn2": 30, "va": 20, "vc": 10})
    quartet.over_in_part.update({"vn2": 6})
    quartet.unisons.update({"any": 4, "instruments": 2, ("vn1", "vn2"): 2, ("va", "va"): 1})
    quartet.pitches["vn1"].update({60: 1, 89: 1})
    quartet.intervals.update({"0": 1, "2": 1, "13+": 2})
    quartet.rests.update({"0": 2, ">=2": 2})
    quartet.together.update({("vn1", "vn2"): 8})
    quartet.crossed.update({("vn1", "vn2"): 2})
    five.notes.update({"vn1": 10, "vn2": 10, "va": 10, "vc": 10, "cb": 10})
    five.sketch = 50
    five.in_instrument.update({"cb": 10})
    five.unisons.update({"any": 1, ("vc", "cb"): 1})
    five.octaves = 9
    five.pitches["cb"].update({20: 1, 27: 1, 40: 2})
    lines = report_data.report(works, {"sq1": "train", "or1": "train"}, {"sq1": quartet, "or1": five}).splitlines()
    assert "| train | both | all | 1 | 2 | 2 | 150 | 50 | 40 | 30 | 20 | 10 | 130 |" in lines  # one composer
    assert "| train | quartets | 4 | 25.0 | 25.0 | 0.0 | 0.0 | 0.0 | 50.0 |" in lines
    assert "| train | quartets | 0.0 | 10.0 | 0.0 | 0.0 | - | 3.0 |" in lines  # 3a
    assert "| train | quartets | 0.0 | 20.0 | 0.0 | 0.0 | - | 6.0 |" in lines  # 3b
    assert "| train | quartets | 80 | 5.00 | 2.50 | 2.50 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |" in lines
    assert "| train | quartets | 0.00 | 0.00 | 1.25 | 0.00 | - |" in lines
    # the unison of the cello and the bass: of the sketch's notes, then of the bass's (1 of 10), as the octave
    assert "| train | orchestra | 10 | 0.00 | 0.00 | 0.00 | 2.00 | 10.0 | 90.0 |" in lines
    assert "| train | both | 10 | 0.00 | 0.00 | 0.00 | 0.77 | 10.0 | 90.0 |" in lines  # 1 of the 130 notes of both
    assert ("| train | quartets | vn1 | 2 | 60 C4 | 60 C4 | 60 C4 | 60 C4 | 89 F6 | 89 F6 | 89 F6 | 0.0 | 0.0 | 50.0 |"
            in lines)
    assert ("| train | orchestra | cb | 4 | 20 G#0 | 20 G#0 | 20 G#0 | 27 D#1 | 40 E2 | 40 E2 | 40 E2 "
            "| 25.0 | 50.0 | 0.0 |" in lines)
    assert "| train | quartets | 4 | 25.0 | 0.0 | 25.0 | 0.0 | 0.0 | 0.0 | 50.0 | 50.0 |" in lines  # 6a
    assert "| train | quartets | 4 | 50.0 | 0.0 | 0.0 | 0.0 | 0.0 | 50.0 | 50.0 |" in lines  # 6b
    assert "| train | quartets | 25.0 of 8 | - | - | - |" in lines


def test_the_same_data_gives_the_same_bytes(tmp_path):
    parts_dir, splits = made_up(tmp_path)
    first, second = tmp_path / "a" / "data.md", tmp_path / "b" / "data.md"
    assert report_data.run(parts_dir, splits, first) == report_data.run(parts_dir, splits, second)
    data = first.read_bytes()
    assert data == second.read_bytes() and data.endswith(b"\n") and b"\r" not in data
    assert data.decode("utf-8").startswith("# What the training data holds\n")


def test_a_split_that_does_not_fit_the_index_is_refused(tmp_path):
    parts_dir, splits = made_up(tmp_path)
    with pytest.raises(Incomplete, match="not all fetched or converted.*not in the split: sq5") as raised:
        report_data.run(parts_dir, {id: where for id, where in splits.items() if id != "sq5"}, tmp_path / "x.md")
    assert "make_splits" not in str(raised.value)
    assert not (tmp_path / "x.md").exists()


def test_without_the_parts_files_it_says_how_to_make_them(tmp_path, capsys):
    assert report_data.main([], parts_dir=tmp_path / "nothing") == 1
    assert "convert_scores.py" in capsys.readouterr().out


@pytest.mark.parametrize("break_it, says", [
    (lambda parts_dir, splits_file: splits_file.unlink(), "There is no splits.json"),
    (lambda parts_dir, splits_file: (parts_dir / "quartets" / "sq3.mid").unlink(), "quartets/sq3.mid"),
    (lambda parts_dir, splits_file: splits_file.write_text(json.dumps({"works": {"sq1": "train"}}), encoding="utf-8"),
     "not in the split: or1, sq2, sq3")])
def test_the_command_ends_with_a_sentence_when_the_data_is_not_all_there(tmp_path, capsys, break_it, says):
    parts_dir, splits = made_up(tmp_path)
    splits_file = tmp_path / "splits.json"
    splits_file.write_text(json.dumps({"works": splits}), encoding="utf-8")
    break_it(parts_dir, splits_file)
    assert report_data.main([], parts_dir=parts_dir, splits_file=splits_file, out_file=tmp_path / "x.md") == 1
    said = capsys.readouterr().out
    assert says in said and "make_splits" not in said
    assert not (tmp_path / "x.md").exists()


def test_the_report_takes_what_it_shares_with_the_score_sheet_from_lab_not_from_the_command():
    source = Path(report_data.__file__).read_text(encoding="utf-8")
    assert not re.search(r"^(from|import) evaluate\b", source, re.M)
