"""Sketches: the parts of a piece merged into one or two tracks as somebody would play them on a
keyboard, with the tracks each note of the sketch came from."""

import hashlib
from collections import defaultdict

import mido
import pytest

import strings_separator.sketch as sketch_module
from helpers import make_midi
from strings_separator.meter import bar_ticks
from strings_separator.midi_io import parse_midi
from strings_separator.project import note_id
from strings_separator.sketch import merge, truth_from_json, truth_to_json

PPQ = 480
BAR = 4 * PPQ
PARTS = {"1": "vn1", "2": "vn2", "3": "va", "4": "vc"}


def quartet(*more):
    """Eight bars of a quartet, tracks "1" to "4", then the tracks given. In bar 3 the two violins
    begin a G5 together (the first violin's longer and louder); in bar 5 the viola strikes the G3 the
    cello is holding; in bar 6 the first violin repeats a C5 with no gap between. The tempo changes
    in bar 2 and in bar 4, the key in bar 2."""
    vn1 = [(0, 1, 76, 90), (1, 1, 74, 90), (2, 2, 72, 90), (4, 4, 71, 90), (8, 2, 79, 100), (10, 2, 76, 90),
           (12, 4, 74, 90), (16, 4, 72, 90), (20, 1, 72, 90), (21, 1, 72, 90), (22, 1, 72, 90), (23, 1, 72, 90),
           (24, 4, 71, 90), (28, 4, 72, 90)]
    vn2 = [(0, 4, 67, 70), (4, 4, 67, 70), (8, 1, 79, 70), (9, 3, 72, 70), (12, 8, 67, 70), (20, 8, 64, 70),
           (28, 4, 64, 70)]
    va = [(0, 8, 60, 60), (8, 8, 64, 60), (16, 1, 60, 60), (17, 3, 55, 60), (20, 12, 60, 60)]
    vc = [(0, 8, 48, 80), (8, 4, 52, 80), (12, 4, 50, 80), (16, 4, 55, 80), (20, 12, 48, 80)]
    tracks = [{"name": "Violin 1", "notes": vn1}, {"name": "Violin 2", "notes": vn2},
              {"name": "Viola", "notes": va}, {"name": "Cello", "notes": vc}, *more]
    keys = [(0, mido.MetaMessage("key_signature", key="D")), (4, mido.MetaMessage("key_signature", key="Bm"))]
    return parse_midi(make_midi(tracks, ppq=PPQ, tempos=((0, 120), (6, 100), (12, 90)), extra_meta=keys))


def sketched(sketch):
    """The sketch read back, and for each of its merged tracks (name -> [(tick, dur, pitch, vel, answer)])."""
    doc = parse_midi(sketch.midi)
    tracks = {}
    for track in doc.tracks:
        if track.name.startswith("Sketch"):
            tracks[track.name] = [(n.tick, n.dur, n.pitch, n.vel, sketch.truth[note_id(track.id, i)])
                                  for i, n in enumerate(track.notes)]
    return doc, tracks


def overlaps(notes):
    """The pairs of notes of one pitch where the second begins before the first has ended."""
    by_pitch = defaultdict(list)
    for tick, dur, pitch, *_ in notes:
        by_pitch[pitch].append((tick, tick + dur))
    found = []
    for spans in by_pitch.values():
        spans.sort()
        found += [(a, b) for a, b in zip(spans, spans[1:]) if a[1] > b[0]]
    return found


def test_all_parts_in_one_track():
    sketch = merge(quartet(), PARTS)
    doc, tracks = sketched(sketch)
    assert [track.name for track in doc.tracks] == ["Sketch"]
    assert set(sketch.truth) == {note_id(doc.tracks[0].id, i) for i in range(len(doc.tracks[0].notes))}


def test_a_note_two_parts_play_together_is_one_note_with_both_as_its_answer():
    _, tracks = sketched(merge(quartet(), PARTS))
    together = [note for note in tracks["Sketch"] if note[0] == 2 * BAR and note[2] == 79]
    assert together == [(2 * BAR, 2 * PPQ, 79, 100, ("1", "2"))]          # the longer end, the louder velocity


def test_dividing_the_sketch_by_its_answers_gives_the_parts_back():
    doc = quartet()
    _, tracks = sketched(merge(doc, PARTS))
    for track in doc.tracks:
        back = {(tick, pitch) for tick, _, pitch, _, answer in tracks["Sketch"] if track.id in answer}
        assert back == {(n.tick, n.pitch) for n in track.notes}, track.name


def test_a_key_struck_again_cuts_the_note_before_it():
    _, tracks = sketched(merge(quartet(), PARTS))
    g3 = [note for note in tracks["Sketch"] if note[2] == 55]
    assert g3 == [(4 * BAR, PPQ, 55, 80, ("4",)), (4 * BAR + PPQ, 3 * PPQ, 55, 60, ("3",))]
    assert overlaps(tracks["Sketch"]) == []


def test_two_tracks_upper_and_lower():
    sketch = merge(quartet(), PARTS, layout="two")
    doc, tracks = sketched(sketch)
    assert [track.name for track in doc.tracks] == ["Sketch upper", "Sketch lower"]
    assert {part for *_, answer in tracks["Sketch upper"] for part in answer} == {"1", "2"}
    assert {part for *_, answer in tracks["Sketch lower"] for part in answer} == {"3", "4"}
    assert len(sketch.truth) == sum(len(track.notes) for track in doc.tracks)


def test_tracks_that_are_kept_come_along_unmerged():
    flute = {"name": "Flute", "program": 73, "notes": [(8, 2, 79, 50), (12, 1, 84, 50)], "cc": {7: [(0, 100)]}}
    harp = {"name": "Harp", "notes": [(0, 4, 60, 50)]}
    doc = quartet(flute, harp)
    sketch = merge(doc, PARTS, keep=["5"])
    out, tracks = sketched(sketch)
    assert [track.name for track in out.tracks] == ["Sketch", "Flute"]          # the harp is neither: it goes
    kept = out.tracks[1]
    assert [(n.tick, n.dur, n.pitch, n.vel) for n in kept.notes] == [(2 * BAR, 2 * PPQ, 79, 50), (3 * BAR, PPQ, 84, 50)]
    assert kept.program == 73 and kept.cc == {}
    assert all(id.startswith(f"{out.tracks[0].id}:") for id in sketch.truth)
    assert [answer for tick, _, pitch, _, answer in tracks["Sketch"] if (tick, pitch) == (2 * BAR, 79)] == [("1", "2")]


def test_tracks_that_are_kept_keep_their_channels():
    drums = {"name": "Percussion", "channel": 9, "notes": [(0, 1, 42, 80), (4, 1, 38, 80)]}
    flute = {"name": "Flute", "channel": 5, "program": 73, "notes": [(0, 2, 79, 60)]}
    doc = quartet(drums, flute)
    for layout in ("one", "two"):
        out = parse_midi(merge(doc, PARTS, layout=layout, keep=["5", "6"]).midi)
        by_name = {track.name: track for track in out.tracks}
        assert by_name["Percussion"].channels == (9,) and by_name["Flute"].channels == (5,), layout
        assert by_name["Flute"].program == 73
        assert all(9 not in track.channels for track in out.tracks if track.name.startswith("Sketch")), layout


def test_sketch_tracks_take_the_lowest_channels_no_kept_track_uses():
    winds = [{"name": f"Wind {channel}", "channel": channel, "notes": [(0, 1, 60 + channel, 60)]}
             for channel in range(9)]
    doc = quartet(*winds)
    kept = [str(5 + place) for place in range(9)]          # on channels 0 to 8: the next free is 10, not the drums' 9
    for layout, alone, beside in (("one", [(0,)], [(10,)]), ("two", [(0,), (1,)], [(10,), (11,)])):
        for keep, wanted in (((), alone), (kept, beside)):
            out = parse_midi(merge(doc, PARTS, layout=layout, keep=keep).midi)
            assert [track.channels for track in out.tracks if track.name.startswith("Sketch")] == wanted, (layout, keep)


def test_a_kept_track_keeps_a_name_in_any_script():
    doc = quartet({"name": "트라이앵글", "notes": [(0, 1, 72, 60)]})
    assert parse_midi(merge(doc, PARTS, keep=["5"]).midi).tracks[-1].name == "트라이앵글"


def test_a_range_of_bars():
    doc = quartet()
    sketch = merge(doc, PARTS, bars=(3, 4))
    out, tracks = sketched(sketch)
    start, end = 2 * BAR, 4 * BAR
    wanted = {(n.tick - start, n.pitch) for track in doc.tracks for n in track.notes if start <= n.tick < end}
    assert {(tick, pitch) for tick, _, pitch, *_ in tracks["Sketch"]} == wanted
    assert min(tick for tick, *_ in tracks["Sketch"]) == 0
    assert max(tick + dur for tick, dur, *_ in tracks["Sketch"]) == 2 * BAR      # vn2's G4 of bar 4 is cut
    assert out.tempo.changes == ((0, mido.bpm2tempo(100)), (BAR, mido.bpm2tempo(90)))
    assert out.key_sigs == ((0, 2, True),) and out.time_sigs == ((0, 4, 4),)
    assert bar_ticks(out) == (0, BAR, 2 * BAR)


def test_a_shaken_range_of_bars_ends_with_its_last_bar():
    doc = quartet()                                         # in bars 3-4 four notes end on the last bar line
    lines = bar_ticks(parse_midi(merge(doc, PARTS, bars=(3, 4)).midi))
    for seed in range(5):
        out = parse_midi(merge(doc, PARTS, bars=(3, 4), human=seed).midi)
        assert out.length <= 2 * BAR and bar_ticks(out) == lines, seed


def test_a_key_struck_twice_at_the_very_end_of_a_shaken_range_stays_inside_it():
    # a C5 struck on the second-last and on the last tick of the bar: shaking may push both to the bar line
    notes = [(0, 3, 60, 80), (1918 / PPQ, 1 / PPQ, 72, 80), (1919 / PPQ, 1 / PPQ, 72, 80), (4, 4, 64, 80)]
    doc = parse_midi(make_midi([{"name": "Violin 1", "notes": notes}], ppq=PPQ))
    for seed in range(20):
        out = parse_midi(merge(doc, {"1": "vn1"}, bars=(1, 1), human=seed).midi)
        found = [(n.tick, n.dur, n.pitch) for n in out.tracks[0].notes]
        assert sorted(pitch for *_, pitch in found) == [60, 72, 72], seed
        assert all(dur >= 1 and tick < BAR and tick + dur <= BAR for tick, dur, _ in found), (seed, found)
        assert overlaps([(tick, dur, pitch) for tick, dur, pitch in found]) == [], seed


def test_the_same_seed_gives_the_same_bytes():
    doc = quartet()
    assert merge(doc, PARTS, human=7).midi == merge(doc, PARTS, human=7).midi
    assert merge(doc, PARTS, human=7).midi != merge(doc, PARTS, human=8).midi


def test_a_humanised_sketch_keeps_every_note_and_its_answer():
    doc = quartet()
    plain, human = merge(doc, PARTS), merge(doc, PARTS, human=7)
    out, tracks = sketched(plain)
    _, shaken = sketched(human)
    before = sorted(tracks["Sketch"], key=lambda n: (n[2], n[0]))   # of one pitch the notes keep their order:
    after = sorted(shaken["Sketch"], key=lambda n: (n[2], n[0]))    # paired by pitch, then by place
    assert len(before) == len(after)
    for (tick, _, pitch, _, answer), (moved, _, pitch_, vel, answer_) in zip(before, after):
        assert (pitch_, answer_) == (pitch, answer)
        assert abs(out.tempo.seconds(moved) - out.tempo.seconds(tick)) <= 0.012 + 1e-9
        assert 30 <= vel <= 120
    assert overlaps(shaken["Sketch"]) == []
    assert [n[0] for n in before] != [n[0] for n in after] and [n[3] for n in before] != [n[3] for n in after]


def test_short_overlaps_leave_every_sketch_as_it_was():
    # The bytes the shaking made before it could be told how a note is held over: "short" (the default) is that.
    doc = quartet()
    before = {(("human", 1),): "2ce0c348011e45fdd52eda8682cb264eca1704791b51dc8a9af00d2c1e4422ad",
              (("human", 7),): "f8bc2d88b6ab39709e1ef3162729447ef1bd9fd65ee07a9e89be1734310eb1fb",
              (("human", 7), ("layout", "two")): "e152bf81928980dc94fd42d97dd70b937ea67de53ab7fb4d58f98002a2ffd0e3",
              (("human", 3), ("bars", (3, 4))): "647be3c269c4ca608f6a41dbb1adb5014af3f51399110bc6d255d324a9b2d93d"}
    for settings, sha256 in before.items():
        assert hashlib.sha256(merge(doc, PARTS, **dict(settings)).midi).hexdigest() == sha256, settings
        assert merge(doc, PARTS, **dict(settings), overlaps="short").midi == merge(doc, PARTS, **dict(settings)).midi
    assert merge(doc, PARTS, overlaps="played").midi == merge(doc, PARTS).midi  # nothing is shaken without a seed


def legato_line(notes, ppq=960):
    """One part of `notes` quarter notes, each ending where the next begins, on twelve pitches in turn (a key comes
    back six seconds later), at 120 beats a minute."""
    line = [(beat, 1, 60 + beat % 12, 80) for beat in range(notes)]
    return parse_midi(make_midi([{"name": "Violin 1", "notes": line}], ppq=ppq))


def held_over(doc, sketch):
    """For every note of the part but the last (each followed by the next), how much longer the shaken sketch holds
    it than it is written, in milliseconds: the shaking's change of its end."""
    shaken = sorted(parse_midi(sketch.midi).tracks[0].notes, key=lambda note: note.tick)
    written = doc.tracks[0].notes
    assert [note.pitch for note in shaken] == [note.pitch for note in written]
    per_tick = 1000 * doc.tempo.seconds(1)  # one tempo throughout
    return [(after.dur - before.dur) * per_tick for before, after in zip(written[:-1], shaken[:-1])]


def test_played_overlaps_follow_the_measured_distribution():
    # Measured on a player's keyboard takes of string parts: of the notes followed by the next of their part, 91 %
    # held over into it, by (0, 10], (10, 30], (30, 60], (60, 100] or (100, 250] ms in the shares 4 : 23 : 78 : 70 : 38;
    # the others let go early by up to 30 ms, as in the short shaking.
    doc = legato_line(2001)
    changes = held_over(doc, merge(doc, {"1": "vn1"}, human=5, overlaps="played"))
    assert len(changes) == 2000
    held = [change for change in changes if change > 0]
    assert abs(len(held) / len(changes) - 0.91) <= 0.03
    assert all(-30 - 1 <= change <= 0 for change in changes if change <= 0)  # a tick of rounding either way
    bins = ((0, 10, 4), (10, 30, 23), (30, 60, 78), (60, 100, 70), (100, 250, 40))
    for low, high, weight in bins:
        share = sum(low < change <= high for change in held) / len(held)
        assert abs(share - weight / 215) <= 0.03, (low, high, share)
    assert max(held) <= 250 + 1
    # The short shaking holds 60 % over, by up to 60 ms.
    short = held_over(doc, merge(doc, {"1": "vn1"}, human=5))
    assert abs(sum(change > 0 for change in short) / len(short) - 0.6) <= 0.03 and max(short) <= 60 + 1


def test_the_played_overlaps_are_the_measured_ones_cut_at_250_ms():
    # 215 overlaps were measured; the two longer than 250 ms count as 250 ms, in the last range.
    draws = [sketch_module._played_ms((k + 0.5) / 2150) for k in range(2150)]
    bins = ((0, 10), (10, 30), (30, 60), (60, 100), (100, 250))
    assert [sum(low < ms <= high for ms in draws) for low, high in bins] == [40, 230, 780, 700, 400]


def parts_line(*parts, ppq=960):
    """Parts of legato notes, each (pitches, [length in beats, ...]): the lengths in turn, each note ending where the
    next begins, the part's own pitches in turn; at 120 beats a minute."""
    tracks = []
    for pitches, lengths in parts:
        beat, line = 0.0, []
        for k, length in enumerate(lengths):
            line.append((beat, length, pitches[k % len(pitches)], 80))
            beat += length
        tracks.append({"name": f"Part {len(tracks) + 1}", "notes": line})
    return parse_midi(make_midi(tracks, ppq=ppq))


def overlaps_of(doc, sketch, pitches):
    """For each pair of a part's notes that follow one another in `doc` (the part playing `pitches` only), as the
    sketch shakes them: (overlap, from the first's start to the second's, the first's end, the second's end) in
    ticks. The sketch's notes of a pitch keep their order."""
    written = sorted((n for track in doc.tracks for n in track.notes if n.pitch in pitches),
                     key=lambda n: (n.pitch, n.tick))
    shaken = sorted((n for n in parse_midi(sketch.midi).tracks[0].notes if n.pitch in pitches),
                    key=lambda n: (n.pitch, n.tick))
    assert len(written) == len(shaken)
    pairs = sorted(zip(written, shaken), key=lambda pair: pair[0].tick)
    return [(a.tick + a.dur - b.tick, b.tick - a.tick, a.tick + a.dur, b.tick + b.dur)
            for (before, a), (after, b) in zip(pairs, pairs[1:]) if after.tick == before.tick + before.dur]


FAST = tuple(range(72, 84))  # sixteenths: 125 ms from a start to the next
SHORT_AFTER_LONG = tuple(range(48, 60))  # a beat, then a 64th (31 ms), in turn


def test_played_overlaps_stay_within_what_a_player_holds():
    # A player holds a note over by at most 0.77 of the time from its start to the next note's, and never past the
    # next note's end: in fast notes and before a very short one the drawn overlap is cut to that.
    doc = parts_line((FAST, [0.25] * 400), (SHORT_AFTER_LONG, [1, 1 / 16] * 50))
    held = 0
    for seed in range(5):
        sketch = merge(doc, {"1": "vn1", "2": "vc"}, human=seed, overlaps="played")
        for pitches in (FAST, SHORT_AFTER_LONG):
            for overlap, spacing, end, next_end in overlaps_of(doc, sketch, pitches):
                if overlap > 0:
                    held += 1
                    assert overlap <= 0.77 * spacing + 1e-6 and end <= next_end, (seed, pitches)
    assert held > 1500


def test_the_cut_leaves_slow_parts_as_drawn(monkeypatch):
    doc = parts_line((FAST, [2] * 300), (SHORT_AFTER_LONG, [1.5] * 400))  # a second, and three quarters of one
    cut = [merge(doc, {"1": "vn1", "2": "vc"}, human=seed, overlaps="played").midi for seed in range(3)]
    monkeypatch.setattr(sketch_module, "_held_within", lambda *args: None)
    assert [merge(doc, {"1": "vn1", "2": "vc"}, human=seed, overlaps="played").midi for seed in range(3)] == cut


def test_played_overlaps_change_only_how_long_a_note_is_held_over():
    doc = quartet()
    for seed in range(3):
        _, short = sketched(merge(doc, PARTS, human=seed))
        _, played = sketched(merge(doc, PARTS, human=seed, overlaps="played"))
        same = [(tick, pitch, vel, answer) for tick, _, pitch, vel, answer in short["Sketch"]]
        assert [(tick, pitch, vel, answer) for tick, _, pitch, vel, answer in played["Sketch"]] == same, seed
        assert [note[1] for note in short["Sketch"]] != [note[1] for note in played["Sketch"]], seed
        assert overlaps(played["Sketch"]) == [], seed


def test_the_overlaps_are_short_or_played():
    with pytest.raises(ValueError, match="overlaps"):
        merge(quartet(), PARTS, human=1, overlaps="long")


def test_truth_json_round_trip():
    sketch = merge(quartet(), PARTS, layout="two")
    data = truth_to_json(sketch, PARTS)
    assert data["parts"] == PARTS and set(data["tracks"]) == {"1", "2"}
    assert "1+2" in data["tracks"]["1"]
    assert truth_from_json(data) == (sketch.truth, PARTS)
