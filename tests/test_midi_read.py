import io

import mido
import pytest

from helpers import make_midi
from strings_separator.midi_io import Note, UnsupportedMidi, marker, parse_midi


def test_notes_names_and_numbers():
    doc = parse_midi(make_midi([
        {"name": "Violin I", "notes": [(0, 1, 67, 80), (1, 2, 69, 70)]},
        {"name": "Cello", "channel": 1, "program": 42, "notes": [(0, 4, 48, 64)]},
    ]))
    assert doc.ppq == 480
    assert [(t.id, t.number, t.name) for t in doc.tracks] == [("1", 1, "Violin I"), ("2", 2, "Cello")]
    assert doc.tracks[0].notes == (Note(0, 480, 67, 80, 0), Note(480, 960, 69, 70, 0))
    assert doc.tracks[0].program is None and doc.tracks[0].channels == (0,)
    assert doc.tracks[1].program == 42 and doc.tracks[1].channels == (1,)
    assert doc.length == 1920


def test_a_track_without_notes_gets_no_number():
    doc = parse_midi(make_midi([
        {"name": "Violin", "notes": [(0, 1, 67, 80)]},
        {"name": "Markers"},
        {"name": "Viola", "notes": [(0, 1, 60, 80)]},
    ]))
    assert [(t.id, t.number, t.name) for t in doc.tracks] == [("1", 1, "Violin"), ("3", 2, "Viola")]


def test_format_0_gives_a_track_for_each_channel():
    doc = parse_midi(make_midi([
        {"name": "Strings", "channel": 0, "program": 40, "notes": [(0, 1, 67, 80)], "cc": {11: [(0, 90)]}},
        {"channel": 1, "program": 42, "notes": [(1, 1, 48, 80)], "cc": {11: [(1, 50)]}},
    ], format=0))
    assert [(t.id, t.number, t.name, t.channels, t.program) for t in doc.tracks] == [
        ("0:0", 1, "Strings (ch 1)", (0,), 40), ("0:1", 2, "Strings (ch 2)", (1,), 42)]
    assert doc.tracks[0].cc[11] == ((0, 90),) and doc.tracks[1].cc[11] == ((480, 50),)
    assert [n.pitch for n in doc.tracks[1].notes] == [48]


def test_format_0_without_a_name():
    doc = parse_midi(make_midi([{"channel": 3, "notes": [(0, 1, 67, 80)]}], format=0))
    assert doc.tracks[0].name == "ch 4"


def test_cc_events_are_kept_by_number():
    doc = parse_midi(make_midi([{"notes": [(0, 2, 67, 80)], "cc": {11: [(0, 100), (1, 64)], 64: [(0.5, 127)]}}]))
    assert doc.tracks[0].cc[11] == ((0, 100), (480, 64))
    assert doc.tracks[0].cc[64] == ((240, 127),)
    assert 1 not in doc.tracks[0].cc


def test_tempo_and_time_signatures_from_any_track():
    data = make_midi([{"notes": [(0, 8, 67, 80)]}], tempos=[(0, 120), (2, 60)], time_sigs=[(0, 3, 4), (3, 6, 8)])
    doc = parse_midi(data)
    assert doc.tempo.changes == ((0, 500_000), (960, 1_000_000))
    assert doc.time_sigs == ((0, 3, 4), (1440, 6, 8))
    assert doc.tempo.seconds(1440) == pytest.approx(2.0)


def test_without_tempo_or_time_signature_it_is_120_and_four_four():
    doc = parse_midi(make_midi([{"notes": [(0, 1, 67, 80)]}], tempos=[], time_sigs=[]))
    assert doc.tempo.changes == ((0, 500_000),)
    assert doc.time_sigs == ((0, 4, 4),)


def test_a_note_left_on_ends_with_the_track():
    doc = parse_midi(make_midi([{"notes": [(0, None, 67, 80), (2, 1, 72, 80)]}]))
    assert doc.tracks[0].notes == (Note(0, 1440, 67, 80, 0), Note(960, 480, 72, 80, 0))


def test_the_same_pitch_twice_ends_the_first_first():
    doc = parse_midi(make_midi([{"notes": [(0, 2, 67, 80), (1, 2, 67, 70)]}]))
    assert doc.tracks[0].notes == (Note(0, 960, 67, 80, 0), Note(480, 960, 67, 70, 0))


def test_a_track_of_two_channels_is_one_track():
    doc = parse_midi(make_midi([{"name": "Violins", "channel": 0, "notes": [(0, 1, 67, 80)],
                                 "more": [(5, [(1, 1, 64, 80)])]}]))
    assert len(doc.tracks) == 1
    assert doc.tracks[0].channels == (0, 5)
    assert [(n.pitch, n.channel) for n in doc.tracks[0].notes] == [(67, 0), (64, 5)]


@pytest.mark.parametrize("encoding", ["utf-8", "cp949"])
def test_korean_track_name(encoding):
    doc = parse_midi(make_midi([{"name": "바이올린 1", "name_encoding": encoding, "notes": [(0, 1, 67, 80)]}]))
    assert doc.tracks[0].name == "바이올린 1"


def test_smpte_time_is_refused():
    data = bytearray(make_midi([{"notes": [(0, 1, 67, 80)]}]))
    data[12:14] = bytes([0xE7, 0x28])  # the header's division: 25 frames a second, 40 ticks a frame
    with pytest.raises(UnsupportedMidi, match="SMPTE"):
        parse_midi(bytes(data))


def test_format_2_is_refused():
    with pytest.raises(UnsupportedMidi, match="format 2"):
        parse_midi(make_midi([{"notes": [(0, 1, 67, 80)]}], format=2))


def test_rubbish_is_refused():
    with pytest.raises(UnsupportedMidi):
        parse_midi(b"hello")
    with pytest.raises(UnsupportedMidi):
        parse_midi(b"")


@pytest.mark.parametrize("data", [b"", b"rubbish", make_midi([{"notes": [(0, 1, 67, 80)]}])[:-6]],
                         ids=["empty", "rubbish", "cut short"])
def test_what_cannot_be_read_says_what_went_wrong(data):
    with pytest.raises(UnsupportedMidi) as refused:
        parse_midi(data)
    message = str(refused.value)
    assert message.startswith("not a MIDI file that can be read (") and not message.endswith("()")
    assert "EOFError" in message                                   # the file ends before its chunks do


def test_key_signatures_are_read_as_fifths():
    data = make_midi([{"notes": [(0, 1, 60, 80)]}],
                     extra_meta=[(0, mido.MetaMessage("key_signature", key="Eb")),
                                 (4, mido.MetaMessage("key_signature", key="F#m"))])
    assert parse_midi(data).key_sigs == ((0, -3, False), (1920, 3, True))


def test_a_file_that_names_no_key_has_none():
    assert parse_midi(make_midi([{"notes": [(0, 1, 60, 80)]}])).key_sigs == ()


def test_the_pedal_is_kept_with_the_other_controllers():
    data = make_midi([{"notes": [(0, 1, 60, 80)], "cc": {64: [(0, 127), (2, 0)]}}])
    assert parse_midi(data).tracks[0].cc[64] == ((0, 127), (960, 0))


def test_a_track_this_program_wrote_is_known_by_its_mark():
    data = make_midi([{"name": "Piano", "notes": [(0, 1, 60, 80)]},
                      {"name": "Violin 1", "text": [marker("vn1", False)], "notes": [(0, 1, 72, 80)]}])
    doc = parse_midi(data)
    assert [(t.id, t.number, t.made_here) for t in doc.tracks] == [("1", 1, False), ("2", 2, True)]


def test_the_mark_says_what_it_is():
    assert marker("vn1", False) == "strings-separator:result instrument=vn1"
    assert marker("deleted", True) == "strings-separator:result instrument=deleted format0"


def was_format_0() -> bytes:
    """Format 1: chunk 0 is named "Song" and has notes on channels 0 and 5; chunk 1 is a result
    track whose mark says the file was format 0."""
    file = mido.MidiFile(type=1, ticks_per_beat=480)
    song = mido.MidiTrack([mido.MetaMessage("track_name", name="Song"),
                           mido.Message("note_on", channel=0, note=60, velocity=80, time=0),
                           mido.Message("note_off", channel=0, note=60, velocity=0, time=480),
                           mido.Message("note_on", channel=5, note=48, velocity=80, time=0),
                           mido.Message("note_off", channel=5, note=48, velocity=0, time=480),
                           mido.MetaMessage("end_of_track", time=0)])
    result = mido.MidiTrack([mido.MetaMessage("track_name", name="Violin 1"),
                             mido.MetaMessage("text", text=marker("vn1", True)),
                             mido.Message("note_on", channel=1, note=72, velocity=80, time=0),
                             mido.Message("note_off", channel=1, note=72, velocity=0, time=480),
                             mido.MetaMessage("end_of_track", time=0)])
    file.tracks.extend([song, result])
    out = io.BytesIO()
    file.save(file=out)
    return out.getvalue()


def test_a_file_that_was_format_0_gives_its_first_chunk_by_channel_again():
    doc = parse_midi(was_format_0())
    assert [(t.id, t.name, t.made_here) for t in doc.tracks] == [
        ("0:0", "Song (ch 1)", False), ("0:5", "Song (ch 6)", False), ("1", "Violin 1", True)]
    assert [t.number for t in doc.tracks] == [1, 2, 3]


def _format_2():
    file = mido.MidiFile(type=2, ticks_per_beat=480)
    track = mido.MidiTrack([mido.Message("note_on", note=60, velocity=80, time=0),
                            mido.Message("note_off", note=60, velocity=0, time=480)])
    file.tracks.append(track)
    out = io.BytesIO()
    file.save(file=out)
    return out.getvalue()


def _smpte():
    data = bytearray(make_midi([{"notes": [(0, 1, 67, 80)]}]))
    data[12:14] = bytes([0xE7, 0x28])
    return bytes(data)


@pytest.mark.parametrize("data, kind", [(b"hello", "unreadable"), (_format_2(), "format2"), (_smpte(), "smpte")], ids=["unreadable", "format2", "smpte"])
def test_what_is_refused_says_which_kind_it_is(data, kind):
    with pytest.raises(UnsupportedMidi) as refused:
        parse_midi(data)
    assert refused.value.kind == kind


def test_the_document_as_json():
    from strings_separator.midi_io import doc_to_json
    doc = parse_midi(make_midi([{"name": "Violin", "notes": [(0, 1, 67, 80)], "cc": {64: [(0, 127), (1, 0)], 11: [(0, 5)]}}],
                               tempos=[(0, 120), (2, 60)], time_sigs=[(0, 3, 4)],
                               extra_meta=[(0, mido.MetaMessage("key_signature", key="Am"))]))
    got = doc_to_json(doc)
    assert got["tracks"] == [{"id": "1", "number": 1, "name": "Violin", "program": None, "channels": [0], "madeHere": False,
                              "notes": [[0, 480, 67, 80]], "pedal": [[0, 127], [480, 0]]}]
    assert (got["ppq"], got["length"], got["tempo"], got["timeSigs"], got["keySigs"]) == (
        480, 960, [[0, 500000], [960, 1000000]], [[0, 3, 4]], [[0, 0, True]])
    assert got["seconds"] == pytest.approx(1.0)
