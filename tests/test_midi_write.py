import functools
import io
import random
from collections import Counter
from dataclasses import replace
from pathlib import Path

import mido
import pytest

from helpers import make_midi
from strings_separator.midi_io import MARK, _chunks, parse_midi, write_midi
from strings_separator.project import SourceState, TargetState, default_state, playing
from strings_separator.separate import auto_targets, separate

SAMPLES = Path(__file__).resolve().parents[1] / "samples"


def targets(*instruments):
    return tuple(TargetState(f"t{i}", instrument) for i, instrument in enumerate(instruments, 1))


def saved(data, targets, placement, **settings):
    doc = parse_midi(data)
    return write_midi(data, doc, replace(default_state(doc), targets=targets, placement=placement, **settings))


def chunks_of(data):
    return _chunks(data)


def view(out):
    """For every result track of a file: (its name, its mark, its channels, its notes)."""
    found = []
    for chunk in mido.MidiFile(file=io.BytesIO(out)).tracks[1:]:
        name = next((m.name for m in chunk if m.type == "track_name"), None)
        text = next((m.text for m in chunk if m.type == "text"), None)
        channels = {m.channel for m in chunk if m.type == "note_on"}
        if text and text.startswith(MARK):
            found.append((name, text, channels))
    return found


def two_sources(**kwargs):
    return make_midi([{"name": "A", "notes": [(0, 1, 72, 90), (1, 1, 74, 80)]},
                      {"name": "B", "notes": [(0, 1, 48, 70)]}], **kwargs)


def test_the_tracks_of_the_file_come_back_byte_for_byte_with_the_targets_after_them():
    data = make_midi([{"name": "Piano", "notes": [(0, 1, 72, 90), (0, 1, 48, 70)], "cc": {1: [(0, 40)]}}])
    out = saved(data, targets("vn1", "vc"), {"1:0": ("t2",), "1:1": ("t1",)})      # notes sort as (tick, channel, pitch): 48 is 1:0
    _, before, _ = chunks_of(data)
    header, after, _ = chunks_of(out)
    assert after[:2] == before and len(after) == 4
    assert int.from_bytes(header[10:12], "big") == 4 and header[12:] == chunks_of(data)[0][12:]
    doc = parse_midi(out)
    assert [(t.id, t.name, t.made_here) for t in doc.tracks] == [("1", "Piano", False), ("2", "Violin 1", True), ("3", "Cello", True)]
    assert [(n.tick, n.dur, n.pitch, n.vel) for n in doc.tracks[1].notes] == [(0, 480, 72, 90)]
    assert [(n.tick, n.dur, n.pitch, n.vel) for n in doc.tracks[2].notes] == [(0, 480, 48, 70)]
    assert doc.tracks[1].cc == {} and doc.tracks[1].program is None                # notes and nothing else


def test_without_targets_the_file_is_given_back_as_it_came():
    data = two_sources()
    assert saved(data, (), {}) == data


def test_a_format_0_file_becomes_format_1_with_its_chunk_first():
    data = make_midi([{"channel": 0, "notes": [(0, 1, 72, 90), (1, 1, 74, 90)]},
                      {"channel": 5, "notes": [(0, 1, 60, 80), (1, 1, 62, 80)]}], format=0)
    out = saved(data, targets("vn1"), {"0:0:0": ("t1",), "0:0:1": ("t1",), "0:5:0": ("t1",), "0:5:1": ("t1",)})
    header, chunks, _ = chunks_of(out)
    assert int.from_bytes(header[8:10], "big") == 1 and int.from_bytes(header[10:12], "big") == 2
    assert chunks[0] == chunks_of(data)[1][0]
    assert view(out)[0][1] == f"{MARK} instrument=vn1 format0"
    assert [(t.id, t.made_here) for t in parse_midi(out).tracks] == [("0:0", False), ("0:5", False), ("1", True)]


def test_a_note_in_two_tracks_is_written_in_both():
    data = two_sources()
    out = saved(data, targets("vn1", "va"), {"1:0": ("t1", "t2"), "1:1": (), "2:0": ("t2",)})
    doc = parse_midi(out)
    assert [[n.pitch for n in t.notes] for t in doc.tracks[2:]] == [[72], [48, 72]]


def test_deleted_notes_are_written_only_when_asked():
    data = two_sources()
    placement = {"1:0": ("t1",), "1:1": (), "2:0": ("t1",)}
    off = saved(data, targets("vn1"), placement)
    assert [name for name, *_ in view(off)] == ["Violin 1"]
    assert all(74 not in [n.pitch for n in t.notes] for t in parse_midi(off).tracks[2:])
    on = saved(data, targets("vn1"), placement, include_deleted=True)
    assert [(name, text) for name, text, _ in view(on)] == [("Violin 1", f"{MARK} instrument=vn1"),
                                                           ("Deleted", f"{MARK} instrument=deleted")]
    assert [n.pitch for n in parse_midi(on).tracks[-1].notes] == [74]


def test_no_deleted_track_without_deleted_notes():
    data = two_sources()
    out = saved(data, targets("vn1"), {"1:0": ("t1",), "1:1": ("t1",), "2:0": ("t1",)}, include_deleted=True)
    assert [name for name, *_ in view(out)] == ["Violin 1"]


def test_an_empty_target_is_written_too():
    data = two_sources()
    out = saved(data, targets("vn1", "vc"), {"1:0": ("t1",), "1:1": ("t1",), "2:0": ("t1",)})
    assert len(chunks_of(out)[1]) == len(chunks_of(data)[1]) + 2
    assert [(name, text) for name, text, _ in view(out)] == [("Violin 1", f"{MARK} instrument=vn1"),
                                                            ("Cello", f"{MARK} instrument=vc")]
    assert [t.name for t in parse_midi(out).tracks] == ["A", "B", "Violin 1"]


def test_tracks_of_one_instrument_are_numbered():
    out = saved(two_sources(), targets("vn1", "vn1", "vn1"), {})
    assert [name for name, *_ in view(out)] == ["Violin 1", "Violin 1 (2)", "Violin 1 (3)"]


def test_a_track_out_of_use_is_not_written_into_the_targets():
    data = two_sources()
    doc = parse_midi(data)
    state = default_state(doc)
    state = replace(state, targets=targets("vn1"), placement={"1:0": ("t1",), "1:1": ("t1",), "2:0": ("t1",)},
                    sources={**state.sources, "2": replace(state.sources["2"], use=False)})
    out = write_midi(data, doc, state)
    assert [n.pitch for n in parse_midi(out).tracks[-1].notes] == [72, 74]
    assert chunks_of(out)[1][:3] == chunks_of(data)[1]


def test_opening_a_result_and_saving_again_does_not_pile_up():
    data = two_sources()
    first = saved(data, targets("vn1", "vc"), {"1:0": ("t1",), "1:1": ("t1",), "2:0": ("t2",)})
    doc = parse_midi(first)
    second = write_midi(first, doc, replace(default_state(doc), targets=targets("vn1", "vc"),
                                            placement={"1:0": ("t2",), "1:1": ("t1",), "2:0": ("t2",)}))
    assert len(chunks_of(second)[1]) == len(chunks_of(first)[1])
    assert chunks_of(second)[1][:3] == chunks_of(data)[1]
    again = parse_midi(second)
    assert [(t.id, t.notes) for t in again.tracks if not t.made_here] == \
           [(t.id, t.notes) for t in parse_midi(data).tracks]
    assert [n.pitch for n in again.tracks[-1].notes] == [48, 72]            # the new placement, not the old


def test_the_same_for_a_file_that_was_format_0():
    data = make_midi([{"channel": 0, "notes": [(0, 1, 72, 90), (1, 1, 74, 90)]},
                      {"channel": 5, "notes": [(0, 1, 60, 80), (1, 1, 62, 80)]}], format=0)
    place = {"0:0:0": ("t1",), "0:0:1": ("t1",), "0:5:0": ("t1",), "0:5:1": ("t1",)}
    first = saved(data, targets("vn1"), place)
    doc = parse_midi(first)
    second = write_midi(first, doc, replace(default_state(doc), targets=targets("vn1"), placement=place))
    third = write_midi(second, parse_midi(second), replace(default_state(parse_midi(second)),
                                                           targets=targets("vn1"), placement=place))
    for out in (first, second, third):
        assert [t.id for t in parse_midi(out).tracks if not t.made_here] == ["0:0", "0:5"]
        assert len(chunks_of(out)[1]) == 2
        assert chunks_of(out)[1][0] == chunks_of(data)[1][0]
        assert view(out)[0][1].endswith("format0")


def test_a_result_track_taken_back_into_the_work_stays_in_the_file():
    data = two_sources()
    first = saved(data, targets("vn1"), {"1:0": ("t1",), "1:1": ("t1",), "2:0": ("t1",)})
    doc = parse_midi(first)
    state = default_state(doc)
    state = replace(state, targets=targets("vc"), placement={"3:0": ("t1",)},
                    sources={**state.sources, "3": replace(state.sources["3"], removed=False)})
    second = write_midi(first, doc, state)
    assert chunks_of(second)[1][:4] == chunks_of(first)[1]
    assert len(chunks_of(second)[1]) == 5
    assert [n.pitch for n in parse_midi(second).tracks[-1].notes] == [48]


def test_more_than_sixteen_targets_go_round_the_channels():
    place = {"1:0": tuple(f"t{i}" for i in range(1, 18))}
    out = saved(two_sources(), targets(*["vn1"] * 17), place)
    assert [next(iter(c)) for _, _, c in view(out)] == [*range(9), *range(10, 16), 0, 1]


def test_bytes_after_the_last_chunk_stay_at_the_end():
    data = two_sources()
    out = saved(data + b"junk", targets("vn1"), {"1:0": ("t1",)})
    assert out.endswith(b"junk")
    assert len(parse_midi(out[:-4]).tracks) == 3


@pytest.mark.parametrize("tail", [bytes(8), bytes(16), b"junkjunkjunk",
                                  b"MTrk\x00\x00\x00\x04\x00\xff\x2f\x00"],   # a chunk the header does not count
                         ids=["8 zeros", "16 zeros", "junk", "uncounted chunk"])
def test_any_bytes_after_the_last_chunk_stay_at_the_end_as_they_are(tail):
    data = two_sources()
    out = saved(data + tail, targets("vn1"), {"1:0": ("t1",)})
    header, chunks, rest = chunks_of(out)
    assert rest == tail and out.endswith(tail)
    assert chunks[:3] == chunks_of(data)[1] and int.from_bytes(header[10:12], "big") == 4
    assert [t.name for t in parse_midi(out).tracks] == ["A", "B", "Violin 1"]


def overlapping_at_106():
    """Two tracks whose notes of one pitch (106, above every violin) overlap: in beats 0-4 the second
    track's note lies inside the first's, in beats 8-12 it begins while the first's sounds."""
    return make_midi([{"notes": [(0, 4, 106, 90), (8, 2, 106, 80)]},
                      {"notes": [(1, 1, 106, 70), (9, 3, 106, 60)]}])


def written_back(data, state):
    """The file saved with the state, and its result tracks read back, by name."""
    out = write_midi(data, parse_midi(data), state)
    return out, {t.name: t for t in parse_midi(out).tracks if t.made_here}


def test_notes_of_one_pitch_that_overlap_in_other_read_back_with_their_own_lengths():
    data = overlapping_at_106()
    doc = parse_midi(data)
    found = separate(doc, replace(default_state(doc), targets=targets(*["vn1"] * 8)))   # other is ninth: channel 8
    state = replace(default_state(doc), targets=found.targets, placement=found.placement)
    out, made = written_back(data, state)
    other = made["Other"]
    assert sorted((n.tick, n.dur, n.pitch, n.vel) for n in other.notes) == \
           sorted((n.tick, n.dur, n.pitch, n.vel) for track in doc.tracks for n in track.notes)
    assert [(n.tick, n.channel) for n in other.notes] == [(0, 8), (480, 10), (3840, 8), (4320, 10)]  # never 9
    assert write_midi(data, doc, state) == out


def test_notes_of_one_pitch_fixed_by_hand_onto_one_track_read_back_with_their_own_lengths():
    data = make_midi([{"notes": [(0, 4, 72, 90)]}, {"notes": [(1, 1, 72, 70)]}])
    doc = parse_midi(data)
    state = replace(default_state(doc), targets=targets("vn1", "va"), manual={"1:0": ("t1",), "2:0": ("t1",)})
    found = separate(doc, state)
    _, made = written_back(data, replace(state, targets=found.targets, placement=found.placement))
    assert [(n.tick, n.dur, n.vel, n.channel) for n in made["Violin 1"].notes] == [(0, 1920, 90, 0), (480, 480, 70, 1)]


@functools.cache
def handel():
    data = (SAMPLES / "handel-hallelujah.mid").read_bytes()
    return data, parse_midi(data)


def test_every_result_track_of_a_real_piece_reads_back_as_it_was_placed():
    data, doc = handel()
    state = default_state(doc)
    state = replace(state, targets=auto_targets(doc, state))
    found = separate(doc, state)
    state = replace(state, targets=found.targets, placement=found.placement)
    out = parse_midi(write_midi(data, doc, state))
    made = {t.id: t for t in out.tracks if t.made_here}
    notes = dict(playing(doc, state))
    first = len(chunks_of(data)[1])
    for place, target in enumerate(found.targets):
        track = made.get(str(first + place))
        want = Counter((n.tick, n.dur, n.pitch, n.vel) for id, n in notes.items() if target.id in found.placement[id])
        assert Counter((n.tick, n.dur, n.pitch, n.vel) for n in (track.notes if track else ())) == want, target


def test_a_former_format_0_file_saved_again_without_targets_is_the_original():
    data = make_midi([{"channel": 0, "notes": [(0, 1, 72, 90), (1, 1, 74, 90)]},
                      {"channel": 5, "notes": [(0, 1, 60, 80), (1, 1, 62, 80)]}], format=0)
    first = saved(data, targets("vn1"), {"0:0:0": ("t1",), "0:0:1": ("t1",), "0:5:0": ("t1",), "0:5:1": ("t1",)})
    doc = parse_midi(first)
    assert write_midi(first, doc, default_state(doc)) == data                 # the result track is removed


def test_a_placement_given_as_an_empty_list_is_a_deleted_note():
    out = saved(two_sources(), targets("vn1"), {"1:0": ("t1",), "1:1": [], "2:0": ("t1",)}, include_deleted=True)
    assert [n.pitch for n in parse_midi(out).tracks[-1].notes] == [74]


def test_a_pitch_repeated_at_once_keeps_its_lengths():
    data = make_midi([{"name": "A", "notes": [(0, 1, 60, 80), (1, 1, 60, 80)]}])
    out = saved(data, targets("vn1"), {"1:0": ("t1",), "1:1": ("t1",)})
    assert [n.dur for n in parse_midi(out).tracks[-1].notes] == [480, 480]


def test_the_same_state_gives_the_same_bytes():
    data = two_sources()
    place = {"1:0": ("t1",), "1:1": ("t1",), "2:0": ("t1",)}
    assert saved(data, targets("vn1"), place) == saved(data, targets("vn1"), place)


def test_what_is_on_the_page_is_what_is_in_the_file():
    rng = random.Random(7)
    spec = [{"name": f"T{i}", "notes": [(rng.randrange(0, 16) / 2, rng.choice((0.5, 1, 2)), rng.randrange(48, 90), rng.randrange(30, 120))
                                        for _ in range(12)]} for i in range(3)]
    data = make_midi(spec)
    doc = parse_midi(data)
    result = separate(doc, replace(default_state(doc), targets=targets("vn1", "vn2", "va", "vc")))
    state = replace(default_state(doc), targets=result.targets, placement=result.placement)
    out = write_midi(data, doc, state)
    playing_notes = dict(playing(doc, state))
    made = {t.id: t for t in parse_midi(out).tracks if t.made_here}
    first = len(chunks_of(data)[1])
    for place, target in enumerate(result.targets):
        track = made.get(str(first + place))      # a target without notes is not a track on reading
        want = sorted((n.tick, n.dur, n.pitch, n.vel) for id, n in playing_notes.items() if target.id in result.placement[id])
        assert sorted((n.tick, n.dur, n.pitch, n.vel) for n in (track.notes if track else ())) == want


def test_an_empty_result_track_of_an_earlier_save_does_not_pile_up():
    data = two_sources()
    two = targets("vn1", "vc")
    first = saved(data, two, {"1:0": ("t1",), "1:1": ("t1",), "2:0": ("t1",)})          # the cello stays empty
    out = first
    for place in ({"1:0": ("t2",), "1:1": ("t1",), "2:0": ("t1",)}, {"1:0": ("t1",), "1:1": ("t1",), "2:0": ("t2",)}):
        doc = parse_midi(out)
        out = write_midi(out, doc, replace(default_state(doc), targets=two, placement=place))
        assert len(chunks_of(out)[1]) == len(chunks_of(first)[1])
        assert chunks_of(out)[1][:3] == chunks_of(data)[1]


def test_a_file_whose_only_change_is_leaving_out_an_empty_result_track_is_not_given_back_unchanged():
    data = two_sources()
    first = saved(data, targets("vn1", "vc"), {"1:0": ("t1",), "1:1": ("t1",), "2:0": ("t1",)})
    doc = parse_midi(first)
    state = replace(default_state(doc), sources={**default_state(doc).sources, "3": SourceState(False, False, "other", False)})
    out = write_midi(first, doc, state)
    assert len(chunks_of(out)[1]) == len(chunks_of(first)[1]) - 1
