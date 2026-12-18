"""Standard MIDI Files in and out: `read_midi_file` reads a file opened by its path, `parse_midi`
reads the bytes of a file into a Document, and `write_midi` writes the file again with the result
tracks after its own.

A Document holds the tracks that have notes, each with its notes and the controller events the
file holds for it, and the file's tempo map, time signatures and key signatures. A result track
carries a mark (`MARK`) by which it is known when the file is opened again.
"""

import io
import os
import stat
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Mapping

import mido

from .instruments import TRACK_NAMES
from .tempo import TempoMap

if TYPE_CHECKING:
    from .project import ProjectState

Event = tuple[int, int]  # (tick, value 0..127)

# The text a track this program wrote begins with (a text meta event at its start).
MARK = "strings-separator:result"

# The largest MIDI file the program takes: one whose bytes in base64, with its name, fit in the page's largest request
# (server._LARGEST_REQUEST, 64 MiB, less 64 KiB): (64 * 1024 * 1024 - 64 * 1024) // 4 * 3.
LARGEST_FILE = 50_282_496

# The largest denominator of a time signature that is read (a 128th: its byte 7); one above it is read as none.
_LARGEST_DENOMINATOR = 128


class UnsupportedMidi(ValueError):
    """The bytes are not a MIDI file this program can work on, or a path names no such file; the
    message says why (in English, without the file's name: whoever says it puts the name before it),
    and `kind` which of the reasons it is: "unreadable", "format2" or "smpte" (parse_midi),
    "not_a_file" or "too_large" (read_midi_file)."""

    def __init__(self, message: str, kind: str):
        super().__init__(message)
        self.kind = kind


def read_midi_file(path: Path) -> bytes:
    """The bytes of a file opened by its path. What is there but is no regular file (a device, a folder,
    a pipe) is not read: "not_a_file"; nor a file larger than LARGEST_FILE (as the module holds it when
    called): "too_large". A file that is not there, or cannot be read, raises OSError, in the words reading
    says it in (the C runtime's, English, as its strerror)."""
    try:
        found = path.stat()
    except OSError as error:  # (on Windows a failed stat says why in the system's language: said as reading says it)
        if error.errno is None:
            raise
        raise OSError(error.errno, os.strerror(error.errno), str(path)) from error
    if not stat.S_ISREG(found.st_mode):
        raise UnsupportedMidi("is not a file (it is a device or a folder)", "not_a_file")
    if found.st_size > LARGEST_FILE:
        raise UnsupportedMidi(f"is too large to be a MIDI file (more than {LARGEST_FILE:,} bytes)", "too_large")
    return path.read_bytes()


@dataclass(frozen=True)
class Note:
    tick: int
    dur: int
    pitch: int
    vel: int
    channel: int


@dataclass(frozen=True)
class Track:
    """A track that has notes. `id` names it in the file ("3": the file's fourth track chunk;
    "0:5": channel 6 of a format 0 file's one chunk); `number` counts the tracks with notes from 1,
    which is what a person sees. `cc` is what the file holds: controller number -> events."""

    id: str
    number: int
    name: str
    program: int | None
    channels: tuple[int, ...]
    notes: tuple[Note, ...]
    cc: Mapping[int, tuple[Event, ...]]
    made_here: bool = False  # a result track this program wrote (it carries MARK)


@dataclass(frozen=True)
class Document:
    ppq: int
    length: int  # the last tick of the longest track
    tempo: TempoMap
    time_sigs: tuple[tuple[int, int, int], ...]  # (tick, numerator 1 or more, denominator 1 to 128), the first at tick 0
    key_sigs: tuple[tuple[int, int, bool], ...]  # (tick, fifths -7..7, minor?); empty when the file names none
    tracks: tuple[Track, ...]


@dataclass
class _Voice:
    """What one channel of one track chunk holds."""

    notes: list[Note] = field(default_factory=list)
    cc: dict[int, list[Event]] = field(default_factory=lambda: defaultdict(list))
    program: int | None = None


def _read(data: bytes) -> mido.MidiFile:
    try:
        file = mido.MidiFile(file=io.BytesIO(data))
    except Exception as error:  # mido raises errors of several kinds for bytes it cannot read
        file = _read_passing_over(data, error)
    if file.type == 2:
        raise UnsupportedMidi("MIDI format 2 (a file of independent sequences) is not supported", "format2")
    if file.ticks_per_beat <= 0 or file.ticks_per_beat & 0x8000:
        raise UnsupportedMidi("SMPTE time division is not supported (the file counts time in frames, not in beats)", "smpte")
    return file


# The kind a meta event mido cannot decode is read as (_passable): sequencer specific, which mido reads whatever its
# bytes are, and which this program passes over.
_PASSED_OVER = 0x7F
# The header of a format 0 file of one track: what a meta event is tried in (_decodes).
_ONE_TRACK = b"MThd" + (6).to_bytes(4, "big") + bytes([0, 0, 0, 1, 0x01, 0xE0])


def _read_passing_over(data: bytes, error: Exception) -> mido.MidiFile:
    """The file mido refused (with `error`), as mido reads it when each meta event it cannot decode is passed over: a
    key signature whose mode is neither major nor minor (some sequencers write 255), a time signature or a tempo of
    fewer bytes than its kind has. mido refuses a whole file for one such event, though none is needed to separate
    the notes. mido reads a copy of the bytes in which each such event is of a kind the program passes over, with its
    length and bytes as they were (_passable); the file's own bytes are not touched: write_midi writes its chunks back
    as they came. When there is no such event, or the copy cannot be read either, the file is unreadable, for `error`."""
    passable = _passable(data)
    if passable is not None:
        try:
            return mido.MidiFile(file=io.BytesIO(passable))
        except Exception:  # (something else is wrong with the bytes: mido's first word on them says it)
            pass
    raise UnsupportedMidi(f"not a MIDI file that can be read ({str(error) or type(error).__name__})", "unreadable") from error


def _passable(data: bytes) -> bytes | None:
    """A copy of the bytes in which each meta event mido cannot decode is of the kind _PASSED_OVER, its length and its
    bytes as they were (so every chunk keeps its size); None when there is no such event."""
    copy = bytearray(data)
    for kind, end in _meta_events(data):
        if not _decodes(data[kind - 1:end]):
            copy[kind] = _PASSED_OVER
    return bytes(copy) if copy != data else None


def _decodes(event: bytes) -> bool:
    """Whether mido decodes a meta event (its bytes from 0xFF on), tried as mido reads it in a file."""
    chunk = b"\x00" + event  # (at the first tick of a track of its own)
    try:
        mido.MidiFile(file=io.BytesIO(_ONE_TRACK + b"MTrk" + len(chunk).to_bytes(4, "big") + chunk))
    except Exception:
        return False
    return True


def _number(data: bytes, at: int) -> tuple[int, int]:
    """The variable-length number of a MIDI file at a place (seven bits a byte, the high bit set on all but the last):
    (its value, the place after it). IndexError when the bytes end first."""
    value = 0
    while True:
        byte, at = data[at], at + 1
        value = (value << 7) | (byte & 0x7F)
        if byte < 0x80:
            return value, at


def _meta_events(data: bytes) -> list[tuple[int, int]]:
    """Each meta event of the track chunks the header counts, as (the place of its kind byte, the place after its
    bytes). The chunks are walked as mido reads them: a data byte where a status byte would stand takes the status
    before it (any but a meta event's), a sysex's bytes are counted by the number before them, and a channel message
    has one data byte or two. The walk ends, with what it found, where the bytes cannot be walked so: a chunk that is
    no track chunk, an event that runs past its chunk or past the bytes, a status of the system's other than a sysex
    (which mido reads or refuses by tables of its own, and which files do not hold)."""
    found = []
    try:
        at = 8 + int.from_bytes(data[4:8], "big")
        for _ in range(int.from_bytes(data[10:12], "big")):
            if data[at:at + 4] != b"MTrk":
                break
            end, at, status = at + 8 + int.from_bytes(data[at + 4:at + 8], "big"), at + 8, None
            while at < end:
                _, at = _number(data, at)  # the time before the event
                byte, at = data[at], at + 1
                carried = byte < 0x80
                if carried:
                    if status is None:
                        return found
                    byte = status
                elif byte != 0xFF:
                    status = byte
                if byte == 0xFF:
                    length, start = _number(data, at + 1)
                    found.append((at, start + length))
                    at = start + length
                elif byte in (0xF0, 0xF7):  # (a sysex whose status was carried drops the byte that carried it, as mido does)
                    length, at = _number(data, at)
                    at += length
                elif byte < 0xF0:
                    at += (1 if 0xC0 <= byte < 0xE0 else 2) - carried
                else:
                    return found
            if at != end:
                return found
    except IndexError:
        pass
    return found


def _decoded(data: bytes, encoding: str) -> str | None:
    try:
        return data.decode(encoding)
    except UnicodeDecodeError:
        return None


def _korean_pairs(data: bytes) -> bool:
    """Whether every byte above ASCII stands in a pair whose two bytes are 0xA1-0xFE: the shape of Korean in
    KS X 1001, the common syllables of CP949 (EUC-KR)."""
    place = 0
    while place < len(data):
        if data[place] < 0x80:
            place += 1
        elif place + 1 < len(data) and 0xA1 <= data[place] <= 0xFE and 0xA1 <= data[place + 1] <= 0xFE:
            place += 2
        else:
            return False
    return True


def _latin(data: bytes) -> bool:
    """Whether the bytes have the shape of Latin text (Latin-1, CP1252: "Kontrabässe", "Violín 1"): no byte in
    0x80-0x9F and no two bytes above ASCII side by side. Shift-JIS writes kana and the common kanji with a first
    byte in 0x81-0x9F, and half-width katakana in runs; but it reads a lone byte of 0xE0-0xEF or 0xFA-0xFB with
    the ASCII letter after it as a kanji."""
    high = [byte >= 0x80 for byte in data]
    return not any(0x80 <= byte <= 0x9F for byte in data) and not any(a and b for a, b in zip(high, high[1:]))


def _japanese(data: bytes, text: str | None, korean: str | None) -> bool:
    """Whether the bytes read as CP932 (Shift-JIS) are read right: they are not shaped as Latin text (_latin); no
    control character of 0x80-0x9F and no character of the private use area, which stand for bytes Shift-JIS has
    no character for; and no half-width katakana while CP949 reads the bytes too, since the bytes of a Korean
    name are half-width katakana in CP932."""
    if text is None or _latin(data) or any("\x80" <= c <= "\x9f" or unicodedata.category(c) == "Co" for c in text):
        return False
    return korean is None or not any("\uff61" <= c <= "\uff9f" for c in text)


def _text(raw: str) -> str:
    """A name as its writer meant it. mido reads text as Latin-1, which keeps the bytes. Files hold
    UTF-8, or the code page of the Windows they were written on: CP949 on a Korean one, CP932 (Shift-JIS)
    on a Japanese one. The two code pages read many of each other's bytes, so they are told apart by
    their shapes, in this order: UTF-8 when it reads the bytes; CP949 when every byte above ASCII pairs
    as KS X 1001 does (Korean of the common syllables); CP932 when it reads them right (_japanese); CP949
    when it reads them (Korean with a syllable of the extended set); else the bytes as Latin-1, which is
    also how Latin text ("Kontrabässe" in CP1252) is read. (A name in half-width katakana whose bytes all
    pair so is read as Korean; a Korean name of nothing but syllables of the extended set that CP932
    reads right is read as Japanese; a Japanese name of nothing but less common kanji, whose first bytes
    are 0xE0-0xEA, with an ASCII character after each, is read as Latin-1.)"""
    data = raw.encode("latin-1", errors="replace")
    utf8 = _decoded(data, "utf-8")
    if utf8 is not None:
        return utf8
    korean = _decoded(data, "cp949")
    if korean is not None and _korean_pairs(data):
        return korean
    japanese = _decoded(data, "cp932")
    if _japanese(data, japanese, korean):
        return japanese
    return korean if korean is not None else raw


_FIFTHS = {"C": 0, "G": 1, "D": 2, "A": 3, "E": 4, "B": 5, "F#": 6, "C#": 7,
           "F": -1, "Bb": -2, "Eb": -3, "Ab": -4, "Db": -5, "Gb": -6, "Cb": -7}
_RELATIVE_MAJOR = {"A": "C", "E": "G", "B": "D", "F#": "A", "C#": "E", "G#": "B", "D#": "F#", "A#": "C#",
                   "D": "F", "G": "Bb", "C": "Eb", "F": "Ab", "Bb": "Db", "Eb": "Gb", "Ab": "Cb"}


def _fifths(key: str) -> tuple[int, bool]:
    """mido's name of a key ("C", "Am", "F#", "Ebm") as (its place on the circle of fifths, minor?)."""
    minor = key.endswith("m")
    tonic = key[:-1] if minor else key
    return _FIFTHS[_RELATIVE_MAJOR[tonic] if minor else tonic], minor


def marker(instrument: str, format0: bool) -> str:
    """The text of a result track's mark: whose part it is, and whether the file it was made
    from was format 0 (its first chunk then holds one track a channel)."""
    return f"{MARK} instrument={instrument}" + (" format0" if format0 else "")


def doc_to_json(doc: Document) -> dict:
    """The document as the page gets it: notes as [tick, length, pitch, velocity], the sustain
    pedal (CC 64) of each track as [tick, value]. The file's other controllers are not in it."""
    return {
        "ppq": doc.ppq,
        "length": doc.length,
        "seconds": float(doc.tempo.seconds(doc.length)),
        "tempo": [list(change) for change in doc.tempo.changes],
        "timeSigs": [list(signature) for signature in doc.time_sigs],
        "keySigs": [list(key) for key in doc.key_sigs],
        "tracks": [{"id": track.id, "number": track.number, "name": track.name, "program": track.program,
                    "channels": list(track.channels), "madeHere": track.made_here,
                    "notes": [[note.tick, note.dur, note.pitch, note.vel] for note in track.notes],
                    "pedal": [list(event) for event in track.cc.get(64, ())]}
                   for track in doc.tracks],
    }


def parse_midi(data: bytes) -> Document:
    """The file's bytes as a Document. A time signature of no beats (numerator 0) or of a denominator above 128, and a
    tempo of nothing (0), are read as none, so that the one before goes on, and a meta event mido cannot decode is
    passed over (_read_passing_over):
    the command line, the server, the roll and the score read the same bars. The bytes stay as they are (write_midi)."""
    file = _read(data)
    tempos, signatures, keys = [], [], []
    length = 0
    chunks = []  # for each track chunk: (its name or None, {channel: _Voice}, is it a result track)
    format0 = file.type == 0

    for chunk in file.tracks:
        now = 0
        name = None
        made_here = False
        voices: dict[int, _Voice] = defaultdict(_Voice)
        sounding = defaultdict(list)  # (channel, pitch) -> [(tick, velocity), ...], the earliest first
        for message in chunk:
            now += message.time
            kind = message.type
            if kind == "set_tempo":
                if message.tempo > 0:  # a tempo of nothing is none: the one before it goes on (at first 120)
                    tempos.append((now, message.tempo))
            elif kind == "time_signature":
                # A time signature of no beats, or of a beat shorter than a 128th (mido decodes any power of two its
                # byte says, 2 ** 255 too), is none: the one before it goes on (at first 4/4). Its bars would be a
                # tick long, as many as the piece has ticks.
                if message.numerator > 0 and message.denominator <= _LARGEST_DENOMINATOR:
                    signatures.append((now, message.numerator, message.denominator))
            elif kind == "key_signature":
                keys.append((now, *_fifths(message.key)))
            elif kind == "text":
                if message.text.startswith(MARK):
                    made_here = True
                    format0 = format0 or "format0" in message.text.split()
            elif kind == "track_name":
                if name is None:
                    name = _text(message.name).strip()
            elif kind == "note_on" and message.velocity > 0:
                sounding[(message.channel, message.note)].append((now, message.velocity))
            elif kind in ("note_off", "note_on"):
                begun = sounding[(message.channel, message.note)]
                if begun:  # of two of one pitch the one begun first ends first
                    start, velocity = begun.pop(0)
                    voices[message.channel].notes.append(Note(start, now - start, message.note, velocity, message.channel))
            elif kind == "control_change":
                voices[message.channel].cc[message.control].append((now, message.value))
            elif kind == "program_change":
                if voices[message.channel].program is None:
                    voices[message.channel].program = message.program
        for (channel, pitch), begun in sounding.items():  # a note left on ends with its track
            for start, velocity in begun:
                voices[channel].notes.append(Note(start, now - start, pitch, velocity, channel))
        length = max(length, now)
        chunks.append((name, voices, made_here))

    tracks = []
    for index, (name, voices, made_here) in enumerate(chunks):
        with_notes = sorted(channel for channel, voice in voices.items() if voice.notes)
        if not with_notes:
            continue
        if format0 and index == 0:  # one chunk for everything: each channel is a track
            for channel in with_notes:
                voice = voices[channel]
                label = f"{name} (ch {channel + 1})" if name else f"ch {channel + 1}"
                tracks.append(_track(f"0:{channel}", len(tracks) + 1, label, [voice], [channel], made_here))
        else:
            tracks.append(_track(str(index), len(tracks) + 1, name or "", list(voices.values()), with_notes, made_here))

    signature_at = {0: (4, 4)}
    for tick, numerator, denominator in sorted(signatures, key=lambda s: s[0]):
        signature_at[tick] = (numerator, denominator)
    key_at = {}
    for tick, fifths, minor in sorted(keys, key=lambda k: k[0]):  # stable: of a tick the later stays
        key_at[tick] = (fifths, minor)
    return Document(
        ppq=file.ticks_per_beat,
        length=length,
        tempo=TempoMap.of(file.ticks_per_beat, tempos),
        time_sigs=tuple((tick, *signature) for tick, signature in sorted(signature_at.items())),
        key_sigs=tuple((tick, *key) for tick, key in sorted(key_at.items())),
        tracks=tuple(tracks),
    )


def _track(id: str, number: int, name: str, voices: list[_Voice], channels: list[int], made_here: bool) -> Track:
    notes = sorted((note for voice in voices for note in voice.notes), key=lambda n: (n.tick, n.channel, n.pitch))
    cc = defaultdict(list)
    for voice in voices:
        for number_, events in voice.cc.items():
            cc[number_].extend(events)
    program = next((voice.program for voice in voices if voice.notes and voice.program is not None), None)
    return Track(
        id=id,
        number=number,
        name=name,
        program=program,
        channels=tuple(channels),
        notes=tuple(notes),
        cc={number_: tuple(sorted(events, key=lambda e: e[0])) for number_, events in sorted(cc.items())},
        made_here=made_here,
    )


def _chunks(data: bytes) -> tuple[bytes, list[bytes], bytes]:
    """A file as (its header chunk, the track chunks its header counts each whole, whatever follows
    them). Only for bytes `_read` has read: the chunks it counts are there."""
    size = 8 + int.from_bytes(data[4:8], "big")
    header, at, chunks = data[:size], size, []
    for _ in range(int.from_bytes(header[10:12], "big")):
        size = 8 + int.from_bytes(data[at + 4:at + 8], "big")
        chunks.append(data[at:at + size])
        at += size
    return header, chunks, data[at:]


_CHANNELS = (*range(9), *range(10, 16))  # the channels of the result tracks, in turn (9 is the drums')


def _chunk_of(track: mido.MidiTrack) -> bytes:
    """A track as the chunk a file holds it in."""
    file = mido.MidiFile(type=1)
    file.tracks.append(track)
    out = io.BytesIO()
    file.save(file=out)
    return out.getvalue()[14:]  # what follows the header chunk (eight bytes and its six)


def _channels_of(notes: list[Note], channel: int) -> list[int]:
    """The channel of each note of a result track whose own channel is `channel`.

    On one channel MIDI cannot say which of two sounding notes of one pitch an end belongs to, so a
    note whose pitch is still sounding on the track's channel goes on the next channel on which that
    pitch is silent: the track's own first, then those after it in `_CHANNELS`, wrapping round (never
    the drums' 9). Notes are taken by tick, then pitch, then their order in `notes`. A track in which
    no pitch overlaps itself is on its own channel only. (Should a pitch sound on all fifteen at
    once, the note stays on the track's own channel.)
    """
    turn = _CHANNELS.index(channel)
    order = _CHANNELS[turn:] + _CHANNELS[:turn]
    ends: dict[tuple[int, int], int] = {}  # (channel, pitch) -> where the notes put there so far end
    chosen = [channel] * len(notes)
    for place in sorted(range(len(notes)), key=lambda p: (notes[p].tick, notes[p].pitch)):
        note = notes[place]
        free = next((c for c in order if ends.get((c, note.pitch), note.tick) <= note.tick), channel)
        chosen[place] = free
        ends[(free, note.pitch)] = max(ends.get((free, note.pitch), 0), note.tick + note.dur)
    return chosen


def _result_chunk(name: str, text: str, channel: int, notes: list[Note]) -> bytes:
    # At one tick: the ends of notes first, then the beginnings, then the end of a note with no
    # length; among these by pitch, so that the same notes always give the same bytes.
    events = []
    for note, on in zip(notes, _channels_of(notes, channel)):
        events.append((note.tick, 1, note.pitch, mido.Message("note_on", channel=on, note=note.pitch, velocity=note.vel)))
        events.append((note.tick + note.dur, 0 if note.dur > 0 else 2, note.pitch,
                       mido.Message("note_off", channel=on, note=note.pitch, velocity=0)))
    track = mido.MidiTrack([mido.MetaMessage("track_name", name=name), mido.MetaMessage("text", text=text)])
    now = 0
    for tick, _, _, message in sorted(events, key=lambda e: e[:3]):
        track.append(message.copy(time=tick - now))
        now = tick
    track.append(mido.MetaMessage("end_of_track", time=0))
    return _chunk_of(track)


def write_midi(original: bytes, doc: Document, state: "ProjectState") -> bytes:
    """The file with the target tracks after its own.

    The file's track chunks come back byte for byte, in their order; only the chunk of a result
    track of an earlier save whose source is removed, and a result chunk with no note, are left
    out. After them comes a chunk for each target (an empty one too) and, when asked for and there
    are such notes, one for the deleted notes. Whatever follows the chunks the header counts stays
    at the very end. A file that was format 0 is written as format 1, and as format 0 again when
    its one chunk is all that is left.
    """
    from .project import playing  # project imports this module

    file = _read(original)
    header, chunks, rest = _chunks(original)
    format0 = file.type == 0 or any(
        message.type == "text" and message.text.startswith(MARK) and "format0" in message.text.split()
        for chunk in file.tracks for message in chunk)
    dropped = {int(track.id) for track in doc.tracks
               if track.made_here and track.id.isdigit() and state.sources[track.id].removed}
    for index, chunk in enumerate(file.tracks):  # a result track with no note is no track: it cannot be taken back
        marked = any(m.type == "text" and m.text.startswith(MARK) for m in chunk)
        if marked and not any(m.type == "note_on" and m.velocity > 0 for m in chunk):
            dropped.add(index)

    by_target: dict[str, list[Note]] = {target.id: [] for target in state.targets}
    deleted = []
    for id, note in playing(doc, state):
        where = state.placement.get(id)
        if where is not None and not where:
            deleted.append(note)
        for target_id in where or ():
            if target_id in by_target:
                by_target[target_id].append(note)

    wanted = [(target.instrument, by_target[target.id]) for target in state.targets]
    if state.include_deleted and deleted:
        wanted.append(("deleted", deleted))
    if not wanted and not dropped:
        return original

    seen: dict[str, int] = defaultdict(int)
    made = []
    for place, (instrument, found) in enumerate(wanted):
        seen[instrument] += 1
        name = TRACK_NAMES[instrument] + (f" ({seen[instrument]})" if seen[instrument] > 1 else "")
        made.append(_result_chunk(name, marker(instrument, format0), _CHANNELS[place % len(_CHANNELS)], found))

    kept = [chunk for index, chunk in enumerate(chunks) if index not in dropped]
    head = bytearray(header)
    if file.type == 0:
        head[8:10] = (1).to_bytes(2, "big")
    if format0 and not made and len(kept) == 1:  # the chunk of the format 0 file alone again: as it came
        head[8:10] = (0).to_bytes(2, "big")
    head[10:12] = (len(kept) + len(made)).to_bytes(2, "big")
    return bytes(head) + b"".join(kept) + b"".join(made) + rest


def own_chunks(data: bytes) -> tuple[bytes, list[bytes]]:
    """What of a file is the piece itself: the two bytes of its header that say how time is counted,
    and the track chunks that are not a result track this program wrote. The same piece before and
    after a save gives the same, whatever was added to it."""
    file = _read(data)
    header, chunks, _ = _chunks(data)
    own = [chunk for track, chunk in zip(file.tracks, chunks)
           if not any(m.type == "text" and m.text.startswith(MARK) for m in track)]
    return header[12:14], own
