import errno
import io
import os
from dataclasses import replace
from pathlib import Path

import mido
import pytest

from helpers import make_midi
from strings_separator import meter, midi_io
from strings_separator.midi_io import Note, UnsupportedMidi, _chunks, marker, own_chunks, parse_midi, write_midi
from strings_separator.project import TargetState, default_state
from strings_separator.separate import separate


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


def test_a_time_signature_of_no_beats_and_a_tempo_of_nothing_are_read_as_none():
    # 3/4 at 0, 0/4 at beat 3, 2/4 at beat 6; a tempo of 0 at beat 2; one note from 0 to beat 8.5 (tick 4080)
    nothing = mido.MetaMessage("set_tempo", tempo=0)
    doc = parse_midi(make_midi([{"notes": [(0, 8.5, 60, 80)]}], time_sigs=[(0, 3, 4), (3, 0, 4), (6, 2, 4)],
                               extra_meta=[(2, nothing)]))
    assert doc.time_sigs == ((0, 3, 4), (2880, 2, 4))
    assert meter.bar_ticks(doc) == (0, 1440, 2880, 3840, 4800)
    assert doc.tempo.changes == ((0, 500_000),) and doc.tempo.bpm == 120
    only = parse_midi(make_midi([{"notes": [(0, 1, 60, 80)]}], tempos=[], time_sigs=[(0, 0, 4)], extra_meta=[(0, nothing)]))
    assert only.time_sigs == ((0, 4, 4),) and only.tempo.changes == ((0, 500_000),)


def time_signature(numerator: int, power: int):
    """A time signature as its bytes say it: numerator / 2 ** power (mido decodes any power of its byte)."""
    return mido.UnknownMetaMessage(0x58, data=(numerator, power, 24, 8))


@pytest.mark.parametrize("power", [8, 255], ids=["3/256", "3/2**255"])
def test_a_time_signature_whose_denominator_is_above_128_is_read_as_none(power):
    # as above: 3/4 at 0, the odd one at beat 3, 2/4 at beat 6; one note from 0 to beat 8.5 (tick 4080)
    doc = parse_midi(make_midi([{"notes": [(0, 8.5, 60, 80)]}], time_sigs=[(0, 3, 4), (6, 2, 4)],
                               extra_meta=[(3, time_signature(3, power))]))
    assert doc.time_sigs == ((0, 3, 4), (2880, 2, 4))
    assert meter.bar_ticks(doc) == (0, 1440, 2880, 3840, 4800)
    only = parse_midi(make_midi([{"notes": [(0, 1, 60, 80)]}], time_sigs=[], extra_meta=[(0, time_signature(3, power))]))
    assert only.time_sigs == ((0, 4, 4),)


def test_a_time_signature_whose_denominator_is_128_is_read():
    doc = parse_midi(make_midi([{"notes": [(0, 1, 60, 80)]}], time_sigs=[], extra_meta=[(0, time_signature(96, 7))]))
    assert doc.time_sigs == ((0, 96, 128),) and meter.bar_ticks(doc) == (0, 1440)


def test_a_file_is_read_by_its_path_only_when_it_is_a_file_of_a_size_the_program_takes(tmp_path, monkeypatch):
    good = tmp_path / "a.mid"
    good.write_bytes(make_midi([{"notes": [(0, 1, 60, 80)]}]))
    assert midi_io.read_midi_file(good) == good.read_bytes()
    for no_file in (tmp_path, Path(os.devnull)):  # a folder, and a device (NUL on Windows, /dev/null elsewhere)
        with pytest.raises(UnsupportedMidi) as refused:
            midi_io.read_midi_file(no_file)
        assert refused.value.kind == "not_a_file", no_file
        assert str(refused.value) == "is not a file (it is a device or a folder)"
    monkeypatch.setattr(midi_io, "LARGEST_FILE", good.stat().st_size - 1)
    with pytest.raises(UnsupportedMidi) as refused:
        midi_io.read_midi_file(good)
    assert refused.value.kind == "too_large"
    assert str(refused.value) == f"is too large to be a MIDI file (more than {good.stat().st_size - 1:,} bytes)"
    monkeypatch.setattr(midi_io, "LARGEST_FILE", good.stat().st_size)  # the largest the program takes is taken
    assert midi_io.read_midi_file(good) == good.read_bytes()
    with pytest.raises(FileNotFoundError) as refused:
        midi_io.read_midi_file(tmp_path / "none.mid")
    # in the C runtime's words, as reading says it, on every system (Windows says a failed stat in its own language)
    assert refused.value.strerror == "No such file or directory" and refused.value.errno == errno.ENOENT


# Meta events as some sequencers write them, which mido cannot decode (it refuses the whole file for one): written as
# they are given, by their type byte and their bytes.
ODD_KEY = mido.UnknownMetaMessage(0x59, data=(0xFE, 255))  # a key signature of two flats whose mode is 255
SHORT_TIME = mido.UnknownMetaMessage(0x58, data=(3, 2))      # a time signature of two bytes of its four
SHORT_TEMPO = mido.UnknownMetaMessage(0x51, data=(7,))       # a tempo of one byte of its three
KNOWN_KEY = mido.MetaMessage("key_signature", key="F#m")


def two_parts(*meta) -> bytes:
    """A violin and a cello, in 3/4, with these meta events [(beat, message)] in the conductor track."""
    return make_midi([{"name": "Violin", "notes": [(0, 2, 76, 80), (2, 2, 79, 80)]},
                      {"name": "Cello", "notes": [(0, 4, 48, 80)]}], time_sigs=[(0, 3, 4)], extra_meta=meta)


@pytest.mark.parametrize("odd", [ODD_KEY, SHORT_TIME, SHORT_TEMPO], ids=["key of mode 255", "short time signature", "short tempo"])
def test_mido_refuses_these_meta_events(odd):
    with pytest.raises((mido.KeySignatureError, IndexError)):  # (mido itself refuses the whole file for one of them)
        mido.MidiFile(file=io.BytesIO(two_parts((0, odd))))


def test_a_key_signature_mido_cannot_decode_does_not_stop_the_file():
    doc = parse_midi(two_parts((0, ODD_KEY), (4, KNOWN_KEY)))
    plain = parse_midi(two_parts((4, KNOWN_KEY)))
    assert doc.tracks == plain.tracks and [track.name for track in doc.tracks] == ["Violin", "Cello"]
    assert doc.key_sigs == ((1920, 3, True),)  # the key mido cannot decode is taken as unknown: not there
    assert (doc.time_sigs, doc.tempo.changes, doc.length) == (plain.time_sigs, plain.tempo.changes, plain.length)


def test_a_meta_event_mido_cannot_decode_is_found_among_notes_controllers_bends_and_a_sysex():
    # format 0: everything in one chunk, the channel messages written with running status, the odd events between them
    def piece(*meta):
        return make_midi([{"name": "Strings", "program": 40, "notes": [(0, 1, 76, 80), (1, 1, 79, 80), (2, 2, 81, 80)],
                           "cc": {64: [(0.5, 127), (1.5, 0)], 11: [(1, 90)]}, "bends": [(1.5, 100)]},
                          {"program": 42, "notes": [(0, 2, 48, 80), (2, 2, 43, 80)]}], format=0,
                         extra_meta=[(1, mido.Message("sysex", data=[0x7E, 0x7F, 0x09, 0x01])), *meta])
    data = piece((1, ODD_KEY), (1.5, SHORT_TIME), (3, SHORT_TEMPO), (3, KNOWN_KEY))
    doc, plain = parse_midi(data), parse_midi(piece((3, KNOWN_KEY)))
    assert doc.tracks == plain.tracks and len(doc.tracks) == 2
    assert doc.key_sigs == ((1440, 3, True),) and doc.time_sigs == ((0, 4, 4),) and doc.tempo.changes == ((0, 500_000),)


def test_the_walk_finds_the_meta_events_mido_reads_in_every_test_piece():
    for path in sorted((Path(__file__).resolve().parents[1] / "samples").glob("*.mid")):
        data = path.read_bytes()
        read = [message for track in mido.MidiFile(file=io.BytesIO(data)).tracks for message in track if message.is_meta]
        found = midi_io._meta_events(data)
        assert len(found) == len(read) > 0, path.name
        assert [data[kind] for kind, _ in found] == [message.bytes()[1] for message in read], path.name


def raw_file(events: bytes) -> bytes:
    """A format 0 file of one track chunk (480 ticks a beat) holding these events, as they are written."""
    return b"MThd" + (6).to_bytes(4, "big") + bytes([0, 0, 0, 1, 0x01, 0xE0]) + b"MTrk" + len(events).to_bytes(4, "big") + events


def carried(mode: int) -> bytes:
    """Written by hand, since mido's writer sets every status down again after a meta event or a sysex: the status of
    a note carried across a meta event, a sysex whose status is carried (mido drops the byte that carries it), then a
    key signature of two flats of this mode."""
    return raw_file(bytes([
        0x00, 0x90, 60, 80,              # tick 0: note on, 60
        0x00, 0xFF, 0x01, 3, *b"abc",    # a text event (it sets no status)
        0x00, 67, 80,                    # the status of the note before it, carried: note on, 67
        0x83, 0x60, 60, 0,               # tick 480, carried again: 60 ends
        0x00, 0xF0, 3, 0x7E, 0x7F, 0xF7,  # a sysex: its status carries on, as mido reads
        0x00, 0x01, 2, 0x7D, 0x7F,       # a sysex by the carried status: 0x01 dropped, two bytes
        0x00, 0x90, 67, 0,               # 67 ends
        0x00, 0xFF, 0x59, 2, 0xFE, mode,  # a key signature of two flats
        0x00, 0xFF, 0x2F, 0,             # the end of the track
    ]))


def test_a_status_carried_across_a_meta_event_and_a_carried_sysex_are_walked_as_mido_reads_them():
    data, fixed = carried(255), carried(0)  # (mode 255: mido cannot decode it; 0: major, Bb)
    assert len(midi_io._meta_events(data)) == 3
    read = [message for message in mido.MidiFile(file=io.BytesIO(fixed)).tracks[0] if not message.is_meta]
    assert [message.type for message in read] == ["note_on", "note_on", "note_on", "sysex", "sysex", "note_on"]
    doc, plain = parse_midi(data), parse_midi(fixed)
    assert doc.tracks == plain.tracks
    assert [(note.tick, note.dur, note.pitch) for note in doc.tracks[0].notes] == [(0, 480, 60), (0, 480, 67)]
    assert (doc.key_sigs, plain.key_sigs) == ((), ((480, -2, False),))
    state = replace(default_state(doc), targets=(TargetState("t1", "vn1"), TargetState("t2", "vn2")))
    found = separate(doc, state, engine="rules")
    out = write_midi(data, doc, replace(state, targets=found.targets, placement=found.placement))
    assert _chunks(out)[1][0] == _chunks(data)[1][0] and len(_chunks(out)[1]) == 3  # its chunk as it was, then the two
    assert sorted(note.pitch for track in parse_midi(out).tracks if track.made_here for note in track.notes) == [60, 67]


def test_a_file_that_is_broken_besides_is_unreadable_as_before():
    cut = two_parts((0, ODD_KEY))[:-6]  # an odd key signature, and the file cut short
    with pytest.raises(UnsupportedMidi) as refused:
        parse_midi(cut)
    assert refused.value.kind == "unreadable" and "Could not decode key" in str(refused.value)  # mido's first word


def test_a_meta_event_shorter_than_its_kind_does_not_stop_the_file():
    doc = parse_midi(two_parts((1, mido.MetaMessage("set_tempo", tempo=1_000_000)), (2, SHORT_TIME), (3, SHORT_TEMPO)))
    plain = parse_midi(two_parts((1, mido.MetaMessage("set_tempo", tempo=1_000_000))))
    assert doc.tracks == plain.tracks
    assert doc.time_sigs == ((0, 3, 4),) and doc.tempo.changes == ((0, 500_000), (480, 1_000_000))  # read as none


def test_a_file_with_meta_events_mido_cannot_decode_separates_and_its_tracks_come_back_byte_for_byte():
    data = two_parts((0, ODD_KEY), (2, SHORT_TIME), (3, SHORT_TEMPO), (4, KNOWN_KEY))
    doc = parse_midi(data)
    state = replace(default_state(doc), targets=(TargetState("t1", "vn1"), TargetState("t2", "vc")))
    found = separate(doc, state, engine="rules")
    assert len(found.placement) == 3
    out = write_midi(data, doc, replace(state, targets=found.targets, placement=found.placement))
    _, before, _ = _chunks(data)
    _, after, _ = _chunks(out)
    assert after[:len(before)] == before and len(after) == len(before) + 2  # the source tracks as they were
    assert b"\xff\x59\x02\xfe\xff" in before[0] and b"\xff\x58\x02\x03\x02" in before[0] and b"\xff\x51\x01\x07" in before[0]
    assert own_chunks(out) == own_chunks(data)  # the same piece (the work kept on it is found again)
    again = parse_midi(out)
    assert [(track.name, track.made_here) for track in again.tracks] == [
        ("Violin", False), ("Cello", False), ("Violin 1", True), ("Cello", True)]
    assert sorted(note.pitch for track in again.tracks if track.made_here for note in track.notes) == [48, 76, 79]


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


@pytest.mark.parametrize("name, encoding", [
    # what a sequencer on a Japanese Windows writes, and UTF-8
    ("バイオリン1", "shift_jis"), ("チェロ", "shift_jis"), ("コントラバス", "shift_jis"), ("ヴィオラ", "shift_jis"),
    ("第2ヴァイオリン", "shift_jis"),
    ("バイオリン1", "utf-8"), ("チェロ", "utf-8"), ("コントラバス", "utf-8"), ("ヴィオラ", "utf-8"),
    # what a sequencer on a Korean Windows writes: the common syllables (KS X 1001), and one of the extended set
    ("바이올린 1", "cp949"), ("첼로", "cp949"), ("비올라", "cp949"), ("콘트라베이스", "cp949"), ("제2바이올린", "cp949"),
    ("똠 첼로", "cp949"),
])
def test_japanese_track_names_are_read_and_korean_ones_stay_korean(name, encoding):
    doc = parse_midi(make_midi([{"name": name, "name_encoding": encoding, "notes": [(0, 1, 67, 80)]}]))
    assert doc.tracks[0].name == name


def test_the_korean_name_of_the_extended_set_is_one_shift_jis_reads_too():
    # (what makes it a case: its first syllable is written outside KS X 1001's pairs, whose bytes are 0xA1-0xFE,
    # and Shift-JIS reads its bytes without a fault, as something else)
    written = "똠 첼로".encode("cp949")
    assert written[0] < 0xA1
    assert written.decode("cp932") != "똠 첼로"


@pytest.mark.parametrize("name, read", [
    # Shift-JIS writes half-width katakana a byte each, in 0xA1-0xDF, where KS X 1001 writes Korean in pairs. A
    # name whose bytes all pair so is read as Korean, which comes first; one that does not pair is Shift-JIS. What
    # each is read as is written here, so that a change of it is seen.
    ("ﾊﾞｲｵﾘﾝ", "艱껨枚"),
    ("ﾋﾞｵﾗ", "拒뒀"),
    ("ﾁｪﾛ", "ﾁｪﾛ"),
    ("ｺﾝﾄﾗﾊﾞｽ", "ｺﾝﾄﾗﾊﾞｽ"),
])
def test_what_a_name_in_half_width_katakana_is_read_as(name, read):
    doc = parse_midi(make_midi([{"name": name, "name_encoding": "shift_jis", "notes": [(0, 1, 67, 80)]}]))
    assert doc.tracks[0].name == read


@pytest.mark.parametrize("name", ["Kontrabässe", "Violín 1", "Flûte", "Célesta", "Violon 1ère", "Kontrabaß",
                                  "Violino 2º"])
def test_a_name_in_latin_1_with_its_accented_letters_reads_as_written(name):
    # Each letter above ASCII stands alone among ASCII letters, as Shift-JIS writes nothing, though it reads many
    # such bytes with the letter after them as one character.
    doc = parse_midi(make_midi([{"name": name, "name_encoding": "cp1252", "notes": [(0, 1, 40, 80)]}]))
    assert doc.tracks[0].name == name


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
