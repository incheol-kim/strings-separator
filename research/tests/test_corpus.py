"""The scores as one MIDI file a work with a track for each string part, MusicNet's quartets with whose each
track is, and the table of the works: on small scores and MIDI files made here, and on small made-up copies of
the fetched folders."""

import csv
import dataclasses
import hashlib
import io
import json
import math
import re
import tarfile
import zipfile
from fractions import Fraction as F
from pathlib import Path

import mido
import pytest

import convert_scores
from lab import corpus
from lab.corpus import (Incomplete, Recording, Work, _write, choose, convert, convert_musicnet, load,
                        musicnet_differences, musicnet_parts, musicnet_recordings, musicnet_table, musicnet_works,
                        read_index, sketch_of, to_midi, write_index)
from lab.fetch import Entry, write_manifest
from lab.musicxml import XNote, XPart, XScore
from strings_separator.instruments import STRINGS
from strings_separator.meter import bar_ticks
from strings_separator.midi_io import parse_midi
from strings_separator.sketch import merge, truth_from_json, truth_to_json


def part(id, name, notes) -> XPart:
    """A part of (onset, length, pitch) notes, in the order the reader gives them."""
    made = [XNote(F(onset), F(length), pitch, "1", 1) for onset, length, pitch in notes]
    return XPart(id, name, tuple(sorted(made, key=lambda n: (n.onset, n.pitch, n.length))), {})


def make_score(parts, *, tempos=((0, 100.0),), meters=((0, 4, 4),), measures=None, length=None, uneven=0) -> XScore:
    """A score whose measures are 4/4 bars over its notes unless they are given."""
    if length is None:
        end = max((n.onset + n.length for p in parts for n in p.notes), default=F(4))
        length = F(math.ceil(end / 4) * 4)
    if measures is None:
        measures = tuple(F(at) for at in range(0, int(length), 4))
    return XScore(tuple(parts), tuple((F(t), bpm) for t, bpm in tempos), tuple((F(t), n, d) for t, n, d in meters),
                  tuple(F(m) for m in measures), F(length), uneven, "A Title", "A Composer")


def notes_of(track):
    return [(n.tick, n.dur, n.pitch) for n in track.notes]


def expected(xpart, ppq, shift=0):
    return sorted((int(n.onset * ppq), int(n.length * ppq), n.pitch + shift) for n in xpart.notes)


# --- the MIDI file of a work ----------------------------------------------------------------------------------


def test_the_midi_reads_back_as_the_same_notes():
    score = make_score([
        part("P1", "Violin 1", [(0, 1, 76), (1, F(1, 2), 74), (F(3, 2), F(5, 2), 72)]),
        part("P2", "Violin 2", [(0, 2, 67), (2, 2, 69)]),
        part("P3", "Flute", [(0, 4, 84)]),
        part("P4", "Viola", [(0, 4, 60)]),
        part("P5", "Violoncello", [(0, 1, 48), (0, 1, 55), (1, 3, 43)]),  # a double stop
    ])
    chosen = [(score.parts[0], "vn1"), (score.parts[1], "vn2"), (score.parts[3], "va"), (score.parts[4], "vc")]
    midi, parts, flags = to_midi(score, chosen)
    doc = parse_midi(midi)
    assert parts == {"1": "vn1", "2": "vn2", "3": "va", "4": "vc"}
    assert [track.id for track in doc.tracks] == ["1", "2", "3", "4"]
    assert [track.name for track in doc.tracks] == ["Violin 1", "Violin 2", "Viola", "Violoncello"]
    for track, (xpart, _) in zip(doc.tracks, chosen):
        assert notes_of(track) == expected(xpart, doc.ppq)
        assert {note.vel for note in track.notes} == {80}
    assert doc.ppq == 480
    assert flags == ()


def test_each_track_has_its_channel_and_program():
    names = ["Violin 1", "Violin 2", "Violin 3", "Viola 1", "Viola 2", "Viola 3", "Violoncello 1", "Violoncello 2",
             "Violoncello 3", "Violone", "Kontrabässe"]
    instruments = ["vn1", "vn2", "vn2", "va", "va", "va", "vc", "vc", "vc", "cb", "cb"]
    parts = [part(f"P{n}", name, [(0, 1, 60 - n)]) for n, name in enumerate(names, 1)]
    midi, mapping, _ = to_midi(make_score(parts), list(zip(parts, instruments)))
    doc = parse_midi(midi)
    assert [track.channels for track in doc.tracks] == [(0,), (1,), (2,), (3,), (4,), (5,), (6,), (7,), (8,),
                                                        (10,), (11,)]  # 9 is the drums'
    assert [track.program for track in doc.tracks] == [40, 40, 40, 41, 41, 41, 42, 42, 42, 43, 43]
    assert [track.name for track in doc.tracks] == names
    assert list(mapping.values()) == instruments


def test_ppq_makes_every_time_whole():
    triplets = [(F(n, 3), F(1, 3), 60) for n in range(3)]
    quintuplets = [(1 + F(n, 5), F(1, 5), 62) for n in range(5)]
    thirty_seconds = [(2 + F(n, 8), F(1, 8), 64) for n in range(8)]
    septuplets = [(3 + F(n, 7), F(1, 7), 65) for n in range(7)]
    nonuplets = [(4 + F(n, 9), F(1, 9), 67) for n in range(9)]
    violin = part("P1", "Violin 1", triplets + quintuplets + thirty_seconds + septuplets + nonuplets)
    others = [part("P2", "Violin 2", [(0, 8, 55)]), part("P3", "Viola", [(0, 8, 48)])]
    score = make_score([violin, *others])
    midi, _, flags = to_midi(score, [(violin, "vn1"), (others[0], "vn2"), (others[1], "va")])
    doc = parse_midi(midi)
    assert doc.ppq == 10080 and doc.ppq % 480 == 0  # 480 · 7 · 3: the smallest multiple of 480 they all fit
    assert notes_of(doc.tracks[0]) == expected(violin, doc.ppq)
    assert all((n.onset * doc.ppq).denominator == 1 and (n.length * doc.ppq).denominator == 1 for n in violin.notes)
    assert "rounded" not in flags


def test_a_score_too_fine_is_rounded_and_flagged():
    violin = part("P1", "Violin 1", [(0, F(1, 11), 60), (F(1, 11), F(1, 13), 62), (1, F(1, 40000), 64),
                                     (2, F(1, 17), 65)])
    others = [part("P2", "Violin 2", [(0, 4, 55)]), part("P3", "Viola", [(0, 4, 48)])]
    midi, _, flags = to_midi(make_score([violin, *others]), [(violin, "vn1"), (others[0], "vn2"), (others[1], "va")])
    doc = parse_midi(midi)
    assert doc.ppq == 15360
    assert "rounded" in flags
    notes = notes_of(doc.tracks[0])
    assert all(dur > 0 for _, dur, _ in notes)
    assert notes == [(0, 1396, 60), (1396, 1182, 62), (15360, 1, 64), (30720, 904, 65)]  # each end to its nearest tick


def test_a_shared_bass_staff_becomes_two_tracks():
    violins = [part("P1", "Violin 1", [(0, 4, 72)]), part("P2", "Violin 2", [(0, 4, 67)])]
    bass = part("P3", "Violoncello e Contrabbasso", [(0, 1, 48), (1, 3, 43)])
    midi, parts, flags = to_midi(make_score([*violins, bass]), [(violins[0], "vn1"), (violins[1], "vn2"),
                                                                (bass, "vc+cb")])
    doc = parse_midi(midi)
    assert parts == {"1": "vn1", "2": "vn2", "3": "vc", "4": "cb"}
    assert notes_of(doc.tracks[2]) == expected(bass, doc.ppq)
    assert notes_of(doc.tracks[3]) == expected(bass, doc.ppq, shift=-12)
    assert [track.name for track in doc.tracks[2:]] == ["Violoncello e Contrabbasso"] * 2
    assert [track.program for track in doc.tracks[2:]] == [42, 43]
    assert flags == ("shared_bass",)


def test_a_continuo_is_a_cello_and_flagged():
    violins = [part("P1", "Violin 1", [(0, 4, 72)]), part("P2", "Violin 2", [(0, 4, 67)])]
    continuo = part("P3", "Continuo", [(0, 4, 43)])
    midi, parts, flags = to_midi(make_score([*violins, continuo]), [(violins[0], "vn1"), (violins[1], "vn2"),
                                                                    (continuo, "continuo")])
    doc = parse_midi(midi)
    assert parts == {"1": "vn1", "2": "vn2", "3": "vc"}
    assert doc.tracks[2].program == 42
    assert flags == ("continuo",)


def test_flags_are_sorted_and_each_once():
    parts = [part("P1", "Violin 1", [(0, 4, 72)]), part("P2", "Bassi", [(0, 4, 48)]), part("P3", "Bassi", [(0, 4, 43)]),
             part("P4", "Continuo", [(0, 4, 43)])]
    _, _, flags = to_midi(make_score(parts, uneven=1), list(zip(parts, ["vn1", "vc+cb", "vc+cb", "continuo"])))
    assert flags == ("continuo", "shared_bass", "uneven")


def test_tempo_and_meter_go_into_the_file():
    violin = part("P1", "Violin 1", [(0, 12, 72)])
    others = [part("P2", "Violin 2", [(0, 12, 67)]), part("P3", "Viola", [(0, 12, 60)])]
    score = make_score([violin, *others], tempos=((0, 96.0), (8, 60.0)), meters=((0, 3, 4), (6, 2, 4)),
                       measures=(0, 3, 6, 8, 10), length=12)
    midi, _, _ = to_midi(score, [(violin, "vn1"), (others[0], "vn2"), (others[1], "va")])
    doc = parse_midi(midi)
    assert doc.tempo.changes == ((0, 625_000), (8 * doc.ppq, 1_000_000))
    assert doc.time_sigs == ((0, 3, 4), (6 * doc.ppq, 2, 4))
    assert doc.length == 12 * doc.ppq  # the file ends where the last measure does


@pytest.mark.parametrize("meters, measures, length, signatures", [
    # a pickup of one beat, then two bars of 4/4
    (((0, 4, 4),), (0, 1, 5), 9, [(0, 1, 4), (1, 4, 4)]),
    # a bar of 4/4 split in the middle (a repeat sign in it): two halves of 2/4, then 4/4 again
    (((0, 4, 4),), (0, 4, 6, 8), 12, [(0, 4, 4), (4, 2, 4), (8, 4, 4)]),
    # a pickup of two eighths in 6/8 keeps the eighths (2/8, not 1/4)
    (((0, 6, 8),), (0, 1, 4), 7, [(0, 2, 8), (1, 6, 8)]),
    # a pickup of one eighth in 2/2: the smallest beat that fits
    (((0, 2, 2),), (0, F(1, 2), F(9, 2)), F(17, 2), [(0, 1, 8), (F(1, 2), 2, 2)]),
    # a last bar of two beats
    (((0, 4, 4),), (0, 4), 6, [(0, 4, 4), (4, 2, 4)]),
    # no signature is a triplet's third long: the shortest of the beat in force that holds the pickup (1/4), so
    # that no bar line falls inside it; 4/4 again where the next bar begins
    (((0, 4, 4),), (0, F(1, 3), F(13, 3)), F(25, 3), [(0, 1, 4), (F(1, 3), 4, 4)]),
    # a bar of 3/4 a tick longer (a tuplet rounded in one part): 4/4 holds it, 3/4 again after it
    (((0, 3, 4),), (0, 3 + F(1, 480), 6 + F(1, 480)), 9 + F(1, 480), [(0, 4, 4), (3 + F(1, 480), 3, 4)]),
    # a bar of 10/3 quarters in 4/4 is held by 4/4 itself: written again where the next bar begins all the same
    (((0, 4, 4),), (0, F(10, 3), F(22, 3)), F(34, 3), [(0, 4, 4), (F(10, 3), 4, 4)]),
    # the score names no time signature: 4/4, as MIDI's
    ((), (0, 4, 7), 11, [(0, 4, 4), (4, 3, 4), (7, 4, 4)]),
])
def test_the_bar_lines_follow_the_score(meters, measures, length, signatures):
    parts = [part("P1", "Violin 1", [(0, F(1, 3), 72), (F(1, 3), 1, 74)]), part("P2", "Violin 2", [(0, 1, 67)]),
             part("P3", "Viola", [(0, 1, 60)])]
    score = make_score(parts, meters=meters, measures=measures, length=length)
    midi, _, _ = to_midi(score, list(zip(parts, ["vn1", "vn2", "va"])))
    doc = parse_midi(midi)
    assert doc.time_sigs == tuple((int(at * doc.ppq), n, d) for at, n, d in signatures)
    assert bar_ticks(doc) == tuple(int(F(at) * doc.ppq) for at in (*measures, length))


def test_a_score_with_uneven_measures_is_flagged():
    parts = [part("P1", "Violin 1", [(0, 4, 72)]), part("P2", "Violin 2", [(0, 4, 67)]), part("P3", "Viola", [(0, 4, 60)])]
    chosen = list(zip(parts, ["vn1", "vn2", "va"]))
    assert to_midi(make_score(parts, uneven=2), chosen)[2] == ("uneven",)
    assert to_midi(make_score(parts, uneven=0), chosen)[2] == ()


def test_a_score_without_a_tempo_says_so():
    parts = [part("P1", "Violin 1", [(0, 4, 72)]), part("P2", "Violin 2", [(0, 4, 67)]), part("P3", "Viola", [(0, 4, 60)])]
    midi, _, _ = to_midi(make_score(parts, tempos=()), list(zip(parts, ["vn1", "vn2", "va"])))
    doc = parse_midi(midi)
    assert doc.tempo.changes == ((0, 500_000),)
    assert doc.tempo.bpm == 120


def test_notes_of_one_pitch_at_once_become_one_and_are_counted():
    # Two voices in unison (the longer stays), and a note struck again while it sounds (it ends there).
    violin = part("P1", "Violin 1", [(0, 1, 60), (0, 2, 60), (1, 2, 64), (2, 2, 64), (3, 1, 67)])
    others = [part("P2", "Violin 2", [(0, 4, 55)]), part("P3", "Viola", [(0, 4, 48)])]
    written = _write(make_score([violin, *others]), [(violin, "vn1"), (others[0], "vn2"), (others[1], "va")])
    doc = parse_midi(written.midi)
    assert notes_of(doc.tracks[0]) == [(0, 960, 60), (480, 480, 64), (960, 960, 64), (1440, 480, 67)]
    assert written.doubled == 2  # one merged, one cut
    assert written.notes == {"vn1": 4, "vn2": 1, "va": 1}


def test_a_note_of_no_length_is_refused():
    violin = part("P1", "Violin 1", [(0, 0, 60)])
    others = [part("P2", "Violin 2", [(0, 4, 55)]), part("P3", "Viola", [(0, 4, 48)])]
    with pytest.raises(ValueError, match="no length"):
        to_midi(make_score([violin, *others]), [(violin, "vn1"), (others[0], "vn2"), (others[1], "va")])


def test_a_part_without_notes_gets_no_track():
    parts = [part("P1", "Violin 1", [(0, 4, 72)]), part("P2", "Violin 2", []), part("P3", "Viola", [(0, 4, 60)])]
    midi, mapping, _ = to_midi(make_score(parts), list(zip(parts, ["vn1", "vn2", "va"])))
    assert mapping == {"1": "vn1", "2": "va"}
    assert [track.name for track in parse_midi(midi).tracks] == ["Violin 1", "Viola"]


# --- the table of the works -----------------------------------------------------------------------------------


def a_work(id, **fields) -> Work:
    values = dict(corpus="quartets", composer="Haydn, Joseph", work=f"Haydn,_Joseph/{id}", title="Quartet",
                  file=f"quartets/{id}.mid", parts={"1": "vn1", "2": "vn2", "3": "va", "4": "vc"},
                  notes={"vn1": 10, "vn2": 9, "va": 8, "vc": 7}, tempo_stated=True, left_out={"grace": 2},
                  flags=("uneven",))
    values.update(fields)
    return Work(id=id, **values)


def test_the_index_is_written_and_read_back(tmp_path):
    works = [a_work("sq9"), a_work("Beethoven_Op.21_1", corpus="orchestra", flags=(), left_out={}),
             a_work("sq10", composer="Kalliwoda, Johann Wenzel", tempo_stated=False)]
    write_index(tmp_path, works)
    assert read_index(tmp_path) == tuple(sorted(works, key=lambda w: w.id))
    rows = json.loads((tmp_path / "index.json").read_text(encoding="utf-8"))
    assert [row["id"] for row in rows] == ["Beethoven_Op.21_1", "sq10", "sq9"]
    assert list(rows[0]) == ["id", "corpus", "composer", "work", "title", "file", "parts", "notes", "tempo_stated",
                             "left_out", "flags"]


# --- converting a small made-up copy of the fetched folders ----------------------------------------------------

STEPS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


GRACE_A4 = "<note><grace/><pitch><step>A</step><octave>4</octave></pitch><voice>1</voice></note>"
CHORD_C5 = "<note><chord/><pitch><step>C</step><octave>5</octave></pitch><duration>1</duration><voice>1</voice></note>"


def mxl(parts: dict[str, list[str]], *, tempo: float | None = 100.0) -> bytes:
    """A compressed MusicXML score of one 4/4 measure: for each part name, its quarter notes ("C4", "G3"...)
    and notes written out that take no time of their own (a grace note, a chord's note)."""
    names = "".join(f'<score-part id="P{n}"><part-name>{name}</part-name></score-part>'
                    for n, name in enumerate(parts, 1))
    body = ""
    for n, items in enumerate(parts.values(), 1):
        notes = "".join(item if item.startswith("<") else
                        f"<note><pitch><step>{item[0]}</step><octave>{item[-1]}</octave></pitch>"
                        "<duration>1</duration><voice>1</voice></note>" for item in items)
        quarters = sum(1 for item in items if not item.startswith("<"))
        rests = "<note><rest/><duration>1</duration><voice>1</voice></note>" * (4 - quarters)
        sound = f'<direction><sound tempo="{tempo}"/></direction>' if tempo is not None and n == 1 else ""
        body += (f'<part id="P{n}"><measure number="1"><attributes><divisions>1</divisions>'
                 f"<time><beats>4</beats><beat-type>4</beat-type></time></attributes>{sound}{notes}{rests}"
                 "</measure></part>")
    text = (f'<?xml version="1.0" encoding="UTF-8"?><score-partwise version="4.0"><part-list>{names}</part-list>'
            f"{body}</score-partwise>")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("META-INF/container.xml",
                         '<container><rootfiles><rootfile full-path="score.xml"/></rootfiles></container>')
        archive.writestr("score.xml", text)
    return out.getvalue()


QUARTET = {"Violin 1": ["E5", "D5"], "Violin 2": ["C5"], "Viola": ["G4", "A4", "B4"], "Violoncello": ["C3"]}


def made_up_sources(raw):
    """Three quartet files (two in one folder: the movements of one work, the second with a grace note and a
    unison; one with a part named "Strings"), three orchestral movements (two of one symphony, one without a
    tempo; an aria with only two string parts), one file that is broken, and the tables."""
    def put(path, data):
        (raw / path).parent.mkdir(parents=True, exist_ok=True)
        (raw / path).write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))

    put("quartets/scores/Haydn,_Joseph/String_Quartet_Op.1/sq11.mxl", mxl(QUARTET))
    put("quartets/scores/Haydn,_Joseph/String_Quartet_Op.1/sq12.mxl",
        mxl({**QUARTET, "Violin 2": ["C5", CHORD_C5, "C5"], "Viola": [GRACE_A4, "G4", "A4", "B4"]}))
    put("quartets/scores/Smyth,_Ethel/String_Quartet/sq13.mxl", mxl({**QUARTET, "Strings": ["C4"]}))
    put("quartets/scores/Smyth,_Ethel/String_Quartet_2/sq14.mxl", b"not a score")
    put("quartets/data/scores.tsv",
        "id\tpath\tname\tlink\tmusescore_version\timslp\tset_id\n"
        "11\tHaydn,_Joseph/String_Quartet_Op.1\tString Quartet, Op.1\tx\t3.6.2\t#1\t5\n"
        "12\tHaydn,_Joseph/String_Quartet_Op.1\tString Quartet, Op.1\tx\t3.6.2\t#1\t5\n"
        "13\tSmyth,_Ethel/String_Quartet\tString Quartet in E minor\tx\t3.6.2\t#2\t6\n"
        "14\tSmyth,_Ethel/String_Quartet_2\tString Quartet 2\tx\t3.6.2\t#3\t7\n")
    symphony = {"Flute 1": [GRACE_A4, "C6"], "Violin 1": ["E5"], "Violin 2": ["C5"], "Viola": ["G4"], "Violoncello": ["C3"],
                "Contrabass": ["C3"], "Bass": ["C3"]}
    put("orchestra/data/Haydn,_Franz/Symphony_No.104/1/Haydn_104_1.mxl", mxl(symphony))
    put("orchestra/data/Haydn,_Franz/Symphony_No.104/2/Haydn_104_2.mxl", mxl(symphony, tempo=None))
    put("orchestra/data/Bach,_Johann_Sebastian/B_Minor_Mass,_BWV.232/02/Bach_BWV.232_02.mxl",
        mxl({"Violin": ["E5"], "Soprano 1 solo": ["E5"], "Continuo": ["C3"]}))
    put("orchestra/data/scores.tsv",
        "id\tpath\tname\tset_id\tcomments\n"
        "2\tBach,_Johann_Sebastian/B_Minor_Mass,_BWV.232/02\tChriste eleison\t1\t\n")
    put("orchestra/data/sets.tsv",
        "id\tpath\tname\tscores\timslp_link\tcomposer_id\n"
        '1\tBach,_Johann_Sebastian/B_Minor_Mass,_BWV.232\tMass in B minor, BMV 232\t24\t"https://x"\t1339\n')


def files_under(folder):
    return {path.relative_to(folder).as_posix(): path.read_bytes() for path in folder.rglob("*") if path.is_file()}


NO_HAND = {}  # the made-up corpora hold none of the works whose parts BY_HAND reads


def named(raw: Path) -> Path:
    """Manifests beside `raw` that name every file under it now, as a pin would: their folder."""
    manifests = raw.parent / "manifests"
    manifests.mkdir(exist_ok=True)
    for folder in sorted(path for path in raw.iterdir() if path.is_dir()):
        entries = [Entry(file.relative_to(folder).as_posix(), "https://example.org/x", file.stat().st_size,
                         hashlib.sha256(file.read_bytes()).hexdigest())
                   for file in sorted(folder.rglob("*")) if file.is_file()]
        write_manifest(manifests / f"{folder.name}.json",
                       {"source": folder.name, "licence": "CC0-1.0", "origin": "https://example.org"}, entries)
    return manifests


@pytest.fixture
def converted(tmp_path):
    raw, parts = tmp_path / "raw", tmp_path / "parts"
    made_up_sources(raw)
    works, left_out = convert(raw, parts, tmp_path / "left_out.json", named(raw), by_hand=NO_HAND)
    return raw, parts, works, left_out


def test_converting_twice_gives_the_same_bytes(tmp_path, converted):
    raw, parts, _, _ = converted
    convert(raw, tmp_path / "again", tmp_path / "left_out_again.json", named(raw), by_hand=NO_HAND)
    first, second = files_under(parts), files_under(tmp_path / "again")
    assert sorted(first) == ["index.json", "names.json", "orchestra/Haydn_104_1.mid", "orchestra/Haydn_104_2.mid",
                             "quartets/sq11.mid", "quartets/sq12.mid"]
    assert first == second
    assert (tmp_path / "left_out.json").read_bytes() == (tmp_path / "left_out_again.json").read_bytes()


def test_a_stale_file_of_an_earlier_run_is_removed(tmp_path, converted):
    raw, parts, _, _ = converted
    (parts / "quartets" / "sq99.mid").write_bytes(b"from before")
    convert(raw, parts, tmp_path / "left_out.json", named(raw), by_hand=NO_HAND)
    assert not (parts / "quartets" / "sq99.mid").exists()


def test_the_works_are_named_from_the_folders_and_the_tables(converted):
    _, parts, works, _ = converted
    assert read_index(parts) == works
    by_id = {work.id: work for work in works}
    assert [(w.id, w.corpus, w.composer, w.work, w.title, w.file) for w in works] == [
        ("Haydn_104_1", "orchestra", "Haydn, Joseph", "Haydn,_Franz/Symphony_No.104", "Symphony No.104, 1",
         "orchestra/Haydn_104_1.mid"),
        ("Haydn_104_2", "orchestra", "Haydn, Joseph", "Haydn,_Franz/Symphony_No.104", "Symphony No.104, 2",
         "orchestra/Haydn_104_2.mid"),
        ("sq11", "quartets", "Haydn, Joseph", "Haydn,_Joseph/String_Quartet_Op.1", "String Quartet, Op.1",
         "quartets/sq11.mid"),
        ("sq12", "quartets", "Haydn, Joseph", "Haydn,_Joseph/String_Quartet_Op.1", "String Quartet, Op.1",
         "quartets/sq12.mid"),
    ]
    assert by_id["Haydn_104_1"].parts == {"1": "vn1", "2": "vn2", "3": "va", "4": "vc", "5": "cb"}
    assert by_id["Haydn_104_1"].notes == {"vn1": 1, "vn2": 1, "va": 1, "vc": 1, "cb": 1}
    assert by_id["sq11"].notes == {"vn1": 2, "vn2": 1, "va": 3, "vc": 1}
    assert by_id["Haydn_104_1"].tempo_stated and not by_id["Haydn_104_2"].tempo_stated


def test_what_the_string_parts_leave_out_is_counted(converted):
    _, _, works, _ = converted
    by_id = {work.id: work for work in works}
    # The viola's grace note, and the second violin's unison C5 written as a chord (one note in the file);
    # the C5 that follows it is a note of its own.
    assert by_id["sq12"].left_out == {"grace": 1, "doubled": 1}
    assert by_id["sq12"].notes == {"vn1": 2, "vn2": 2, "va": 3, "vc": 1}
    assert by_id["sq11"].left_out == {}
    assert by_id["Haydn_104_1"].left_out == {}  # the flute's grace note is no string's


def test_a_work_with_a_name_that_may_be_strings_is_left_out(tmp_path, converted):
    _, parts, works, left_out = converted
    assert left_out["sq13"] == "a part that may be strings: 'Strings'"
    assert "sq13" not in {work.id for work in works}
    assert not (parts / "quartets" / "sq13.mid").exists()
    assert json.loads((tmp_path / "left_out.json").read_text(encoding="utf-8")) == left_out


def test_works_with_fewer_than_three_string_parts_or_unreadable_are_left_out(tmp_path, converted):
    _, _, _, left_out = converted
    assert list(left_out) == ["Bach_BWV.232_02", "sq13", "sq14"]  # by id
    assert left_out["Bach_BWV.232_02"] == "fewer than three string parts (2)"
    assert left_out["sq14"].startswith("cannot be read: ")


def test_a_part_read_by_hand(tmp_path):
    raw = tmp_path / "raw"
    made_up_sources(raw)
    # the second violin no player's, the viola a violin
    by_hand = {("sq11", "P2"): ("Violin 2", None), ("sq11", "P3"): ("Viola", "vn2")}
    works, _ = convert(raw, tmp_path / "parts", tmp_path / "left_out.json", named(raw), by_hand=by_hand)
    sq11 = next(work for work in works if work.id == "sq11")
    assert sq11.parts == {"1": "vn1", "2": "vn2", "3": "vc"}
    assert sq11.notes == {"vn1": 2, "vn2": 3, "vc": 1}


def test_a_work_with_a_part_of_an_unknown_name_is_left_out(tmp_path):
    raw = tmp_path / "raw"
    made_up_sources(raw)
    unknown = raw / "quartets/scores/Smyth,_Ethel/String_Quartet_3/sq15.mxl"
    unknown.parent.mkdir(parents=True)
    unknown.write_bytes(mxl({**QUARTET, "Kontrabas": ["C3"]}))  # Dutch, which no word list here reads
    works, left_out = convert(raw, tmp_path / "parts", tmp_path / "left_out.json", named(raw), by_hand=NO_HAND)
    assert left_out["sq15"] == "a part that may be strings: 'Kontrabas'"
    assert "sq15" not in {work.id for work in works}


def test_the_staves_of_the_sound_of_harmonics_in_the_berg_are_read_none_by_hand():
    # Berg, Op.3 (sq8955300): P1 and P6 are named "Klang", a name that may be strings; read by hand, the work stays.
    def named(id, name):
        return part(id, name, [(0, 1, 90)])
    parts = [named("P1", "Klang"), named("P2", "Violin 1"), named("P3", "Violin 2"), named("P4", "Viola"),
             named("P5", "Violoncello"), named("P6", "Klang")]
    chosen, why = choose(make_score(parts), "sq8955300")
    assert why is None
    assert [(p.id, instrument) for p, instrument in chosen] == [("P2", "vn1"), ("P3", "vn2"), ("P4", "va"),
                                                                ("P5", "vc")]
    assert choose(make_score(parts), "sq1")[1] == "a part that may be strings: 'Klang', 'Klang'"


def test_the_names_of_every_part_are_kept_for_the_check(converted):
    _, parts, _, _ = converted
    names = json.loads((parts / "names.json").read_text(encoding="utf-8"))
    assert names["quartets"] == {"Strings": 1, "Viola": 3, "Violin 1": 3, "Violin 2": 3, "Violoncello": 3}
    assert names["orchestra"]["Bass"] == 2 and names["orchestra"]["Continuo"] == 1


def test_sketch_merge_takes_what_was_written(converted):
    _, parts, works, _ = converted
    for work in works:
        doc, mapping = load(parts, work)
        assert mapping == work.parts
        sketch = merge(doc, mapping)
        written = {(track.id, note.tick, note.pitch) for track in doc.tracks for note in track.notes}
        at_once = {(tick, pitch) for _, tick, pitch in written}  # notes of several parts at one time and pitch: one
        assert len(sketch.truth) == len(at_once)
        assert sum(work.notes.values()) == len(written)
        assert {track for answer in sketch.truth.values() for track in answer} <= set(mapping)


# --- the sketches of a work, kept beside the parts ---------------------------------------------------------------

FOUR = [part("P1", "Violin 1", [(0, 1, 76), (1, 1, 74), (2, 2, 72)]), part("P2", "Violin 2", [(0, 2, 69), (2, 2, 67)]),
        part("P3", "Viola", [(0, 1, 60), (1, 1, 62), (2, 1, 64), (3, 1, 65)]), part("P4", "Violoncello", [(0, 4, 48)])]


def a_data_dir(tmp_path, parts=FOUR, id="sq1"):
    """A data folder holding one quartet's parts file, as the converter writes it: (the folder, the work)."""
    midi, mapping, flags = to_midi(make_score(parts), [(p, {"Violin 1": "vn1", "Violin 2": "vn2", "Viola": "va",
                                                             "Violoncello": "vc"}[p.name]) for p in parts])
    data = tmp_path / "data"
    (data / "parts" / "quartets").mkdir(parents=True)
    (data / "parts" / "quartets" / f"{id}.mid").write_bytes(midi)
    return data, a_work(id, parts=mapping, flags=flags)


def sketch_files(data):
    return sorted(path.name for path in (data / "sketches" / "quartets").iterdir())


def test_a_sketch_is_made_once_and_read_again(tmp_path, monkeypatch):
    data, work = a_data_dir(tmp_path)
    first = sketch_of(data, work)
    assert sketch_files(data) == ["sq1.one.made.json", "sq1.one.mid", "sq1.one.truth.json"]
    folder = data / "sketches" / "quartets"
    doc, parts = load(data / "parts", work)
    made = merge(doc, parts)
    assert (folder / "sq1.one.mid").read_bytes() == made.midi
    assert json.loads((folder / "sq1.one.truth.json").read_text(encoding="utf-8")) == truth_to_json(made, parts)
    times = [(folder / name).stat().st_mtime_ns for name in sketch_files(data)]

    def no_merge(*args, **kwargs):
        raise AssertionError("a stored sketch was made again")
    monkeypatch.setattr(corpus, "merge", no_merge)
    again = sketch_of(data, work)
    assert [(folder / name).stat().st_mtime_ns for name in sketch_files(data)] == times
    assert again == first
    sketch_doc, instruments, tracks = first
    assert sketch_doc == parse_midi(made.midi)
    assert tracks == made.truth
    assert instruments == {id: frozenset(parts[track] for track in played) for id, played in made.truth.items()}


def test_the_variants_are_kept_under_their_names(tmp_path):
    data, work = a_data_dir(tmp_path)
    doc, parts = load(data / "parts", work)
    two = sketch_of(data, work, layout="two")
    human = sketch_of(data, work, human=1)
    played = sketch_of(data, work, human=1, overlaps="played")
    assert sketch_files(data) == ["sq1.human.made.json", "sq1.human.mid", "sq1.human.truth.json",
                                  "sq1.played.made.json", "sq1.played.mid", "sq1.played.truth.json",
                                  "sq1.two.made.json", "sq1.two.mid", "sq1.two.truth.json"]
    assert two[2] == merge(doc, parts, layout="two").truth
    assert (data / "sketches" / "quartets" / "sq1.human.mid").read_bytes() == merge(doc, parts, human=1).midi
    assert human[2] == merge(doc, parts, human=1).truth
    assert (data / "sketches" / "quartets" / "sq1.played.mid").read_bytes() == merge(doc, parts, human=1,
                                                                                     overlaps="played").midi
    assert played[2] == merge(doc, parts, human=1, overlaps="played").truth
    assert corpus.VARIANTS["played"] == {"layout": "one", "human": 1, "overlaps": "played"}
    # The record of the variants of before says what it said then; the played one names its overlaps.
    assert record_of(data, "sq1.human")["settings"] == {"layout": "one", "human": 1, "drop": []}
    assert record_of(data, "sq1.played")["settings"] == {"layout": "one", "human": 1, "overlaps": "played", "drop": []}
    # A file name holds no seed and no layout of a shaken sketch: only the variants are kept.
    for settings in ({"human": 2}, {"layout": "two", "human": 1}, {"layout": "three"}, {"overlaps": "played"},
                     {"human": 2, "overlaps": "played"}):
        with pytest.raises(ValueError, match="variant"):
            sketch_of(data, work, **settings)


DATA = Path(__file__).resolve().parents[1] / "data"


@pytest.mark.skipif(not (DATA / "sketches").is_dir() or not (DATA / "parts" / "index.json").exists(),
                    reason="needs the kept sketches of the fetched data")
def test_short_overlaps_leave_every_kept_sketch_as_it_was():
    # The kept shaken sketches of the validation works (the only variant made before the played overlaps that is
    # shaken), made again now from their parts files: the bytes their records say were written. (All of the kept
    # sketches of every variant take a minute and a half; these, a few seconds.) This guards only while the records
    # are the ones written before the program's code last changed: a run after that makes the sketches again and
    # writes new records. The guard that lasts is the pinned hashes of the program's tests/test_sketch.py.
    from lab.splits import read_split
    where = read_split(Path(__file__).resolve().parents[1] / "splits.json")
    works = {(work.corpus, work.id): work for work in read_index(DATA / "parts")}
    checked = 0
    for record_file in sorted((DATA / "sketches").glob("*/*.human.made.json")):
        corpus_name, id = record_file.parent.name, record_file.name[:-len(".human.made.json")]
        if where.get(id) != "val":
            continue
        record = json.loads(record_file.read_text(encoding="utf-8"))
        assert record["settings"] == {"layout": "one", "human": 1, "drop": []}, id
        doc, parts = load(DATA / "parts", works[(corpus_name, id)])
        assert record["parts"] == parts, id
        made = merge(doc, parts, human=1, overlaps="short")
        assert hashlib.sha256(made.midi).hexdigest() == record["midi"], id
        checked += 1
    assert checked > 0


def test_dropping_an_instrument_leaves_its_notes_out(tmp_path):
    data, work = a_data_dir(tmp_path)
    _, whole, _ = sketch_of(data, work)
    _, instruments, tracks = sketch_of(data, work, drop=("vn2",))
    assert "sq1.one.drop-vn2.mid" in sketch_files(data) and "sq1.one.drop-vn2.truth.json" in sketch_files(data)
    assert {instrument for answer in instruments.values() for instrument in answer} == {"vn1", "va", "vc"}
    assert len(instruments) == len(whole) - 2  # the second violin's two notes, which no other part plays
    assert {track for played in tracks.values() for track in played} == {"1", "3", "4"}
    # Several instruments: named in the standard order, whatever order they come in.
    _, instruments, _ = sketch_of(data, work, layout="two", drop=("va", "vn2"))
    assert "sq1.two.drop-vn2-va.mid" in sketch_files(data)
    assert {instrument for answer in instruments.values() for instrument in answer} == {"vn1", "vc"}
    with pytest.raises(ValueError, match="horn"):
        sketch_of(data, work, drop=("horn",))


def test_the_truth_names_instruments(tmp_path):
    # Both violins begin a C5 at once: one note of the sketch, and its answer both instruments and both tracks.
    unison = [part("P1", "Violin 1", [(0, 1, 72), (1, 1, 76)]), part("P2", "Violin 2", [(0, 2, 72)]),
              part("P3", "Viola", [(0, 2, 60)]), part("P4", "Violoncello", [(0, 2, 48)])]
    data, work = a_data_dir(tmp_path, unison)
    doc, instruments, tracks = sketch_of(data, work)
    (sketch,) = doc.tracks
    by_pitch = {note.pitch: f"{sketch.id}:{index}" for index, note in enumerate(sketch.notes)}
    assert len(sketch.notes) == 4
    assert instruments[by_pitch[72]] == frozenset({"vn1", "vn2"}) and tracks[by_pitch[72]] == ("1", "2")
    assert instruments[by_pitch[76]] == frozenset({"vn1"}) and tracks[by_pitch[76]] == ("1",)
    assert instruments[by_pitch[48]] == frozenset({"vc"})


def test_a_sketch_left_without_its_answer_is_made_again(tmp_path):
    data, work = a_data_dir(tmp_path)
    first = sketch_of(data, work)
    folder = data / "sketches" / "quartets"
    # An interrupted run: the sketch written, its answer not.
    (folder / "sq1.one.truth.json").unlink()
    (folder / "sq1.one.mid").write_bytes(b"what an interrupted run left")
    assert sketch_of(data, work) == first
    assert sketch_files(data) == ["sq1.one.made.json", "sq1.one.mid", "sq1.one.truth.json"]  # nothing half-written
    # An answer that is not this sketch's (of another variant) is not trusted either.
    sketch_of(data, work, layout="two")
    (folder / "sq1.one.truth.json").write_bytes((folder / "sq1.two.truth.json").read_bytes())
    assert sketch_of(data, work) == first


def test_the_code_stamp_is_every_top_level_module_of_the_program():
    import strings_separator
    folder = Path(strings_separator.__file__).parent
    files = sorted(folder.glob("*.py"), key=lambda file: file.name)
    names = [file.name for file in files]
    assert {"sketch.py", "midi_io.py", "tempo.py", "meter.py", "project.py", "instruments.py"} <= set(names)
    assert list((folder / "separate").glob("*.py"))  # the engines' subpackage, which is not hashed
    digest = hashlib.sha256()
    for file in files:
        data = file.read_bytes()
        digest.update(f"{file.name}\0{len(data)}\0".encode("utf-8"))
        digest.update(data)
    assert corpus.code_stamp() == digest.hexdigest()


def counting_merges(monkeypatch) -> list:
    """Every call of `merge` from the corpus code, counted."""
    calls = []

    def counted(*args, **kwargs):
        calls.append(args[1])
        return merge(*args, **kwargs)
    monkeypatch.setattr(corpus, "merge", counted)
    return calls


def record_of(data, name="sq1.one"):
    return json.loads((data / "sketches" / "quartets" / f"{name}.made.json").read_text(encoding="utf-8"))


def test_a_kept_sketch_has_a_record_of_what_made_it(tmp_path):
    data, work = a_data_dir(tmp_path)
    sketch_of(data, work, drop=("vn2",))
    folder = data / "sketches" / "quartets"
    record = record_of(data, "sq1.one.drop-vn2")
    assert list(record) == ["source", "parts", "settings", "code", "midi", "truth"]
    assert record["source"] == hashlib.sha256((data / "parts" / work.file).read_bytes()).hexdigest()
    assert record["parts"] == {"1": "vn1", "3": "va", "4": "vc"}
    assert record["settings"] == {"layout": "one", "human": None, "drop": ["vn2"]}
    assert record["code"] == corpus.code_stamp()
    assert record["midi"] == hashlib.sha256((folder / "sq1.one.drop-vn2.mid").read_bytes()).hexdigest()
    assert record["truth"] == hashlib.sha256((folder / "sq1.one.drop-vn2.truth.json").read_bytes()).hexdigest()
    assert (folder / "sq1.one.drop-vn2.made.json").read_bytes().endswith(b"}\n")


def test_a_changed_parts_mapping_makes_the_sketch_again(tmp_path):
    data, work = a_data_dir(tmp_path)
    _, before, _ = sketch_of(data, work)
    corrected = dataclasses.replace(work, parts={**work.parts, "1": "vn2", "2": "vn1"})  # the violins read again
    _, after, _ = sketch_of(data, corrected)
    swap = {"vn1": "vn2", "vn2": "vn1"}
    assert after == {id: frozenset(swap.get(i, i) for i in played) for id, played in before.items()} != before
    assert record_of(data)["parts"] == corrected.parts


def test_a_changed_parts_file_makes_the_sketch_again(tmp_path):
    data, work = a_data_dir(tmp_path)
    sketch_of(data, work)
    lower = [part(p.id, p.name, [(n.onset, n.length, n.pitch - 12) for n in p.notes]) for p in FOUR]
    midi, _, _ = to_midi(make_score(lower), list(zip(lower, ("vn1", "vn2", "va", "vc"))))
    (data / "parts" / work.file).write_bytes(midi)
    doc, _, _ = sketch_of(data, work)
    assert doc == parse_midi(merge(parse_midi(midi), work.parts).midi)


def test_another_variants_answer_beside_a_sketch_is_not_trusted(tmp_path):
    data, work = a_data_dir(tmp_path)
    first = sketch_of(data, work)
    sketch_of(data, work, human=1)
    folder = data / "sketches" / "quartets"
    shaken = (folder / "sq1.human.truth.json").read_bytes()
    # The shaken sketch has the same notes, so its answer names the same note ids, in another order.
    assert truth_from_json(json.loads(shaken))[0].keys() == first[2].keys()
    assert truth_from_json(json.loads(shaken))[0] != first[2]
    (folder / "sq1.one.truth.json").write_bytes(shaken)
    assert sketch_of(data, work) == first


def test_a_changed_code_stamp_makes_the_sketch_again(tmp_path, monkeypatch):
    data, work = a_data_dir(tmp_path)
    first = sketch_of(data, work)
    calls = counting_merges(monkeypatch)
    monkeypatch.setattr(corpus, "code_stamp", lambda: "another program")
    assert sketch_of(data, work) == first
    assert len(calls) == 1 and record_of(data)["code"] == "another program"


def test_a_sketch_without_its_record_is_made_again(tmp_path, monkeypatch):
    data, work = a_data_dir(tmp_path)
    first = sketch_of(data, work)
    (data / "sketches" / "quartets" / "sq1.one.made.json").unlink()
    calls = counting_merges(monkeypatch)
    assert sketch_of(data, work) == first
    assert len(calls) == 1 and record_of(data)["code"] == corpus.code_stamp()


def test_an_interruption_before_the_record_leaves_nothing_trusted(tmp_path, monkeypatch):
    data, work = a_data_dir(tmp_path)
    first = sketch_of(data, work)
    corrected = dataclasses.replace(work, parts={**work.parts, "1": "vn2", "2": "vn1"})
    put = corpus._put

    def interrupted_at_the_record(path, data):
        if path.name.endswith(".made.json"):
            raise KeyboardInterrupt
        put(path, data)
    monkeypatch.setattr(corpus, "_put", interrupted_at_the_record)
    with pytest.raises(KeyboardInterrupt):
        sketch_of(data, corrected)
    monkeypatch.setattr(corpus, "_put", put)
    # The new sketch and answer are written, the record is not: neither the new pair nor the old record is trusted,
    # whichever state the next run asks for.
    calls = counting_merges(monkeypatch)
    assert sketch_of(data, work) == first
    assert len(calls) == 1


# --- MusicNet: the reference MIDI files of its quartets, a set to compare with ------------------------------------


def midi_file(tracks, *, tempo=True) -> bytes:
    """A format 1 file at 480 ticks a quarter: a first chunk (with a tempo unless told not), then a chunk for each
    (name or None, channel, program, notes), the notes (tick, length, pitch)."""
    file = mido.MidiFile(type=1, ticks_per_beat=480)
    file.tracks.append(mido.MidiTrack([mido.MetaMessage("set_tempo", tempo=500_000)] if tempo else []))
    for name, channel, program, notes in tracks:
        track = mido.MidiTrack()
        if name is not None:
            track.append(mido.MetaMessage("track_name", name=name))
        track.append(mido.Message("program_change", channel=channel, program=program))
        events = sorted([(tick + length, 0, pitch) for tick, length, pitch in notes]
                        + [(tick, 1, pitch) for tick, _, pitch in notes])  # at one tick the ends first
        now = 0
        for at, on, pitch in events:
            track.append(mido.Message("note_on" if on else "note_off", channel=channel, note=pitch,
                                      velocity=80 if on else 0, time=at - now))
            now = at
        file.tracks.append(track)
    out = io.BytesIO()
    file.save(file=out)
    return out.getvalue()


def quarters(pitch, first_bar, last_bar):
    """Quarter notes of one pitch through the bars (of 4/4, counted from 1)."""
    return [(at, 480, pitch) for at in range((first_bar - 1) * 1920, last_bar * 1920, 480)]


def parts_of(tracks, id="mn1", **by_hand):
    return musicnet_parts(parse_midi(midi_file(tracks)), id, **by_hand)


# Four players through bars 1-3, the cello only through bars 1-2.
CELLO_RESTS = [(None, 0, 40, quarters(76, 1, 3)), (None, 1, 40, quarters(69, 1, 3)), (None, 2, 41, quarters(60, 1, 3)),
               (None, 3, 42, quarters(48, 1, 2))]


def test_a_quartet_midi_gets_its_four_parts():
    tracks = [(None, 0, 40, quarters(76, 1, 2)), (None, 1, 40, quarters(69, 1, 2)), (None, 2, 41, quarters(60, 1, 2)),
              (None, 3, 42, quarters(48, 1, 2))]
    assert parts_of(tracks) == ({"1": "vn1", "2": "vn2", "3": "va", "4": "vc"}, None)


def test_a_pizzicato_track_goes_to_its_instrument():
    pizzicato = (None, 4, 45, [(3840, 480, 45), (4320, 480, 50), (4800, 480, 43), (5280, 480, 47)])  # in bar 3
    assert parts_of([*CELLO_RESTS, pizzicato]) == ({"1": "vn1", "2": "vn2", "3": "va", "4": "vc", "5": "vc"}, None)


def test_a_pizzicato_track_goes_to_an_instrument_that_rests_not_only_to_the_nearest():
    # Its middle pitch (55) is nearer the viola's (60) than the cello's (48), but the viola plays all along.
    pizzicato = (None, 4, 45, [(3840, 480, 53), (4320, 480, 55), (4800, 480, 57), (5280, 480, 55)])
    assert parts_of([*CELLO_RESTS, pizzicato])[0]["5"] == "vc"


def test_pizzicato_tracks_that_sound_together_keep_the_order_of_the_instruments():
    # Both violins rest in bar 3, where two pizzicato tracks sound, the lower first in the file. Below both
    # violins' middles, either way round is as near: the higher track is the first violin's.
    tracks = [(None, 0, 40, quarters(76, 1, 2)), (None, 2, 40, quarters(69, 1, 2)), (None, 4, 41, quarters(60, 1, 3)),
              (None, 6, 42, quarters(48, 1, 3)), (None, 3, 45, quarters(58, 3, 3)), (None, 1, 45, quarters(66, 3, 3))]
    assert parts_of(tracks) == ({"1": "vn1", "2": "vn2", "3": "va", "4": "vc", "5": "vn2", "6": "vn1"}, None)


def test_the_names_say_whose_the_notes_are_over_the_program_and_the_order():
    # The second violin's track before the first's, the first violin's unisons on a track of their own with a
    # viola's program (one channel cannot sound two notes of one pitch), a cello's pizzicato named.
    tracks = [("Violin 2 arco", 0, 40, quarters(69, 1, 2)), ("Violin 1 arco", 1, 40, quarters(76, 1, 2)),
              ("Viola", 2, 41, quarters(60, 1, 2)), ("Cello", 3, 42, quarters(48, 1, 2)),
              ("Violin1 Sub", 4, 41, quarters(76, 2, 2)), ("Cello pizz", 5, 45, quarters(43, 3, 3))]
    assert parts_of(tracks) == ({"1": "vn2", "2": "vn1", "3": "va", "4": "vc", "5": "vn1", "6": "vc"}, None)


def test_a_midi_that_cannot_be_told_is_left_out():
    three = [(None, channel, 40, quarters(pitch, 1, 2)) for channel, pitch in enumerate((76, 72, 69))]
    parts, why = parts_of([*three, (None, 3, 41, quarters(60, 1, 2)), (None, 4, 42, quarters(48, 1, 2))])
    assert parts == {}
    assert why == "3 violin tracks without a number in their names, for 2 violins"


@pytest.mark.parametrize("extra, why", [
    ((None, 4, 73, quarters(84, 1, 1)), "track 5 (''): program 73 and no name of a string"),
    (("Contrabass", 4, 42, quarters(40, 3, 3)), "track 5 ('Contrabass'): a name of no quartet's instrument"),
    (("Staff-5", 4, 45, quarters(50, 1, 1)), "pizzicato track 5: no instrument rests while it sounds"),
])
def test_what_cannot_be_told_is_said(extra, why):
    assert parts_of([*CELLO_RESTS, extra]) == ({}, why)


def test_a_quartet_without_one_of_its_instruments_is_left_out():
    assert parts_of(CELLO_RESTS[:2] + CELLO_RESTS[3:]) == ({}, "no track for va")


def test_a_track_read_by_hand_as_no_part_is_none_of_the_parts():
    # A track that only doubles, at one pitch and time, notes of the others (a sequencer's colour), named so that
    # no rule reads it; by its program it would be a viola's.
    doubling = ("Tempo", 0, 41, quarters(76, 1, 1))
    assert parts_of([*CELLO_RESTS, doubling], id="mn7")[0]["5"] == "va"
    assert parts_of([*CELLO_RESTS, doubling], id="mn7", by_hand={("mn7", "5"): None}) == (
        {"1": "vn1", "2": "vn2", "3": "va", "4": "vc"}, None)


def recording(composer, composition, catalogue) -> Recording:
    return Recording("mn1", composer, f"{composer}|{composition}, {catalogue}", composition, catalogue, None)


def test_works_are_matched_by_their_catalogue_numbers():
    haydn, mozart = "Haydn, Joseph", "Mozart, Wolfgang Amadeus"
    quartets = [
        a_work("sq1", composer=haydn, work="Haydn/Op64_5", title="String Quartet in D major, Hob.III:63, Op.64 No.5"),
        a_work("sq2", composer=haydn, work="Haydn/Op64_4", title="String Quartet in G major, Hob.III:66, Op.64, No.4"),
        a_work("sq3", composer="Brahms, Johannes", work="Brahms/Op51_1", title="String Quartet No.1, Op.51 No.1"),
        a_work("sq4", composer="Brahms, Johannes", work="Brahms/Op51_2", title="String Quartet No.2, Op.51 No.2"),
        a_work("sq5", composer="Dvořák, Antonín", work="Dvorak/Op51", title="String Quartet No.10, Op.51"),
        a_work("sq13", composer=haydn, work="Haydn/Op51", title="Die Worte des Erlösers am Kreuze, Hob.III:50–56, Op.51"),
        a_work("sq6", composer=mozart, work="Mozart/K464", title="String Quartet No.18 in A major, K.464 (Op. 10, No. 5)"),
        a_work("sq7", composer=mozart, work="Mozart/K464", title="String Quartet No.18 in A major, K.464 (Op. 10, No. 5)"),
        a_work("sq8", composer=mozart, work="Mozart/K464", title="Menuetto"),  # a movement's file named otherwise
        a_work("sq9", composer=mozart, work="Mozart/K421", title="String Quartet No.15 in D minor, K.421/417b (Op. 10, No. 2)"),
        a_work("sq10", composer=mozart, work="Mozart/K156", title="String Quartet No.3 in G major, K.156 (K. 134b)"),
        a_work("sq11", composer="Beethoven, Ludwig van", work="Beethoven/Op59_3", title="String Quartet No.9, Op.59 No.3"),
        a_work("sq12", composer="Ravel, Maurice", work="Ravel/Quartet", title="String Quartet in F major"),
    ]
    found = [recording(haydn, "Quartet No 53 in D major", "OP64NO5"),
             recording("Brahms, Johannes", "String Quartet in C minor", "OP51NO1"),
             recording("Dvořák, Antonín", "String Quartet No 10 in E-flat major", "OP51"),
             recording(mozart, "String Quartet No 18 in A major", "K464"),
             recording(mozart, "String Quartet No 15 in D minor", "K421"),
             recording(mozart, "String Quartet No 99", "K134"),  # K. 134b is a number of another catalogue
             recording("Beethoven, Ludwig van", "String Quartet No 8 in E minor", "OP59NO2"),
             recording("Ravel, Maurice", "String Quartet in F", "35")]
    works = musicnet_works(found, quartets, by_hand={})
    assert works == {
        "Beethoven, Ludwig van|String Quartet No 8 in E minor, OP59NO2": [],
        "Brahms, Johannes|String Quartet in C minor, OP51NO1": ["sq3"],
        "Dvořák, Antonín|String Quartet No 10 in E-flat major, OP51": ["sq5"],
        "Haydn, Joseph|Quartet No 53 in D major, OP64NO5": ["sq1"],
        "Mozart, Wolfgang Amadeus|String Quartet No 15 in D minor, K421": ["sq9"],
        "Mozart, Wolfgang Amadeus|String Quartet No 18 in A major, K464": ["sq6", "sq7", "sq8"],
        "Mozart, Wolfgang Amadeus|String Quartet No 99, K134": [],
        "Ravel, Maurice|String Quartet in F, 35": [],
    }
    assert list(works) == sorted(works)
    by_hand = {"Ravel, Maurice|String Quartet in F, 35": ("sq12",)}
    assert musicnet_works(found, quartets, by_hand=by_hand)["Ravel, Maurice|String Quartet in F, 35"] == ["sq12"]


QUARTET_TRACKS = [("Violin 1", 0, 40, quarters(76, 1, 2)), ("Violin 2", 1, 40, quarters(69, 1, 2)),
                  ("Viola", 2, 41, quarters(60, 1, 2)), ("Cello", 3, 42, quarters(48, 1, 2))]
THREE_VIOLINS = [(None, channel, 40, quarters(pitch, 1, 1)) for channel, pitch in enumerate((76, 72, 69))] + [
    (None, 3, 41, quarters(60, 1, 1)), (None, 4, 42, quarters(48, 1, 1))]


def made_up_musicnet(raw) -> dict[str, bytes]:
    """MusicNet's metadata and archive, small: four movements of a Haydn quartet (the second with a cello's
    pizzicato track, the third the first's bytes again, the fourth a link in the archive), two of a Mozart
    quartet (one no MIDI file, one with three violins), and a piano piece. Returns the members' bytes by name."""
    plain = midi_file(QUARTET_TRACKS)
    members = {"musicnet_midis/Haydn/2104_op1_1.mid": plain,
               "musicnet_midis/Haydn/2105_op1_2.mid": midi_file([*QUARTET_TRACKS, ("Cello pizz", 4, 45,
                                                                                    quarters(43, 3, 3))]),
               "musicnet_midis/Haydn/2106_op1_3.mid": plain,
               "musicnet_midis/Mozart/2108_k465_1.mid": b"not a MIDI file",
               "musicnet_midis/Mozart/2109_k465_2.mid": midi_file(THREE_VIOLINS),
               "musicnet_midis/Bach/2200_bwv846.mid": plain}
    (raw / "musicnet").mkdir(parents=True)
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as archive:
        folder = tarfile.TarInfo("musicnet_midis/Haydn")
        folder.type = tarfile.DIRTYPE
        archive.addfile(folder)
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
        link = tarfile.TarInfo("musicnet_midis/Haydn/2107_op1_4.mid")
        link.type, link.linkname = tarfile.SYMTYPE, "../../../outside.mid"
        archive.addfile(link)
    (raw / "musicnet" / "musicnet_midis.tar.gz").write_bytes(out.getvalue())
    rows = [(2104, "Haydn", "Quartet No 53 in D major", "1. Allegro moderato", "String Quartet", "OP1"),
            (2105, "Haydn", "Quartet No 53 in D major", "2. Adagio, cantabile", "String Quartet", "OP1"),
            (2106, "Haydn", "Quartet No 53 in D major", "3. Menuetto", "String Quartet", "OP1"),
            (2107, "Haydn", "Quartet No 53 in D major", "4. Finale", "String Quartet", "OP1"),
            (2108, "Mozart", "String Quartet No 19 in C major", "1. Adagio - Allegro", "String Quartet", "K465"),
            (2109, "Mozart", "String Quartet No 19 in C major", "2. Andante cantabile", "String Quartet", "K465"),
            (2200, "Bach", "Das wohltemperierte Klavier", "1. Prelude", "Solo Piano", "BWV846")]
    with (raw / "musicnet" / "musicnet_metadata.csv").open("w", encoding="utf-8", newline="") as file:
        table = csv.writer(file, quoting=csv.QUOTE_NONNUMERIC)
        table.writerow(["id", "composer", "composition", "movement", "ensemble", "source", "transcriber",
                        "catalog_name", "seconds"])
        for id, composer, composition, movement, ensemble, catalogue in rows:
            table.writerow([id, composer, composition, movement, ensemble, "A Source", "Someone", catalogue, 300])
    return members


@pytest.fixture
def musicnet(tmp_path):
    """The made-up score corpora converted, then the made-up MusicNet: (raw, parts, table file, works, left out,
    the members' bytes, what was said)."""
    raw, parts, table_file = tmp_path / "raw", tmp_path / "parts", tmp_path / "musicnet.json"
    made_up_sources(raw)
    members = made_up_musicnet(raw)
    manifests = named(raw)
    convert(raw, parts, tmp_path / "left_out.json", manifests, by_hand=NO_HAND)
    said = []
    works, left_out = convert_musicnet(raw, parts, table_file, manifests, say=said.append)
    return raw, parts, table_file, works, left_out, members, said


def test_the_musicnet_quartets_are_taken_in_as_received(musicnet):
    _, parts, _, works, _, members, _ = musicnet
    assert [work.id for work in works] == ["mn2104", "mn2105", "mn2106"]
    assert (parts / "musicnet" / "mn2105.mid").read_bytes() == members["musicnet_midis/Haydn/2105_op1_2.mid"]
    first = works[0]
    assert (first.corpus, first.composer, first.work, first.title, first.file) == (
        "musicnet", "Haydn, Joseph", "Haydn, Joseph|Quartet No 53 in D major, OP1",
        "Quartet No 53 in D major, OP1, 1. Allegro moderato", "musicnet/mn2104.mid")
    assert first.parts == {"1": "vn1", "2": "vn2", "3": "va", "4": "vc"}
    assert first.notes == {"vn1": 8, "vn2": 8, "va": 8, "vc": 8}
    assert first.tempo_stated and first.left_out == {} and first.flags == ()
    assert works[1].parts == {"1": "vn1", "2": "vn2", "3": "va", "4": "vc", "5": "vc"}
    assert works[1].notes == {"vn1": 8, "vn2": 8, "va": 8, "vc": 12}
    assert [work.id for work in read_index(parts)] == ["Haydn_104_1", "Haydn_104_2", "mn2104", "mn2105", "mn2106",
                                                       "sq11", "sq12"]
    assert read_index(parts)[2:5] == works


def test_musicnet_movements_that_cannot_be_taken_are_left_out_with_their_reason(musicnet):
    _, parts, table_file, _, left_out, _, _ = musicnet
    assert list(left_out) == ["mn2107", "mn2108", "mn2109"]
    assert left_out["mn2107"] == "no MIDI file in the archive"  # a link is no file
    assert left_out["mn2108"].startswith("cannot be read: ")
    assert left_out["mn2109"] == "3 violin tracks without a number in their names, for 2 violins"
    assert sorted(path.name for path in (parts / "musicnet").iterdir()) == ["mn2104.mid", "mn2105.mid", "mn2106.mid"]
    assert json.loads(table_file.read_text(encoding="utf-8"))["left_out"] == left_out


def test_a_movement_whose_file_is_an_earlier_ones_is_flagged(musicnet):
    by_id = {work.id: work for work in musicnet[3]}
    assert by_id["mn2106"].flags == ("duplicate",)
    assert by_id["mn2104"].flags == () and by_id["mn2105"].flags == ()


def test_the_musicnet_table_is_made_by_the_rule_when_there_is_none(musicnet):
    _, _, table_file, _, _, _, said = musicnet
    table = json.loads(table_file.read_text(encoding="utf-8"))
    assert list(table) == ["parts", "works", "left_out"]
    quartet = {"1": "vn1", "2": "vn2", "3": "va", "4": "vc"}
    assert table["parts"] == {"mn2104": quartet, "mn2105": {**quartet, "5": "vc"}, "mn2106": quartet}
    assert table["works"] == {"Haydn, Joseph|Quartet No 53 in D major, OP1": ["sq11", "sq12"],
                              "Mozart, Wolfgang Amadeus|String Quartet No 19 in C major, K465": []}
    assert any("musicnet.json" in line and "check" in line for line in said)


def test_the_musicnet_table_when_there_is_one_is_what_is_used(musicnet):
    raw, parts, table_file, _, _, _, _ = musicnet
    table = json.loads(table_file.read_text(encoding="utf-8"))
    table["parts"]["mn2105"].pop("5")  # the pizzicato track no part, by hand
    del table["parts"]["mn2106"]
    table["left_out"]["mn2106"] = "left out by hand"
    table_file.write_text(json.dumps(table), encoding="utf-8")
    said = []
    works, left_out = convert_musicnet(raw, parts, table_file, named(raw), say=said.append)
    by_id = {work.id: work for work in works}
    assert by_id["mn2105"].parts == {"1": "vn1", "2": "vn2", "3": "va", "4": "vc"}
    assert by_id["mn2105"].notes == {"vn1": 8, "vn2": 8, "va": 8, "vc": 8}
    assert left_out["mn2106"] == "left out by hand" and "mn2106" not in by_id
    assert not (parts / "musicnet" / "mn2106.mid").exists()  # a file of the run before
    assert not any("check" in line for line in said)


@pytest.mark.parametrize("change, says", [
    (lambda table: table["parts"].pop("mn2105"), "neither taken nor left out: mn2105"),
    (lambda table: table["parts"].update({"mn2200": {"1": "vn1"}}), "no quartet of MusicNet: mn2200"),
    (lambda table: table["parts"]["mn2104"].update({"9": "vn1"}), "mn2104 has no track 9 with notes"),
    (lambda table: table["parts"]["mn2104"].update({"4": "cello"}), "no instrument: cello"),
    (lambda table: table["works"].pop("Haydn, Joseph|Quartet No 53 in D major, OP1"), "its works are not"),
    (lambda table: table["parts"].update({"mn2107": {"1": "vn1"}}) or table["left_out"].pop("mn2107"),
     "mn2107 has no file in the archive"),
    (lambda table: table["parts"].update({"mn2108": {"1": "vn1"}}) or table["left_out"].pop("mn2108"),
     "mn2108 cannot be read"),
    (lambda table: table["works"]["Haydn, Joseph|Quartet No 53 in D major, OP1"].append("sq99"),
     "ids in its works that are no row of the quartets in the index: sq99"),
    (lambda table: table["works"]["Mozart, Wolfgang Amadeus|String Quartet No 19 in C major, K465"].append("sq11"),
     "ids under two works: sq11"),
])
def test_a_musicnet_table_that_does_not_fit_the_data_is_refused(musicnet, change, says):
    raw, parts, table_file, _, _, _, _ = musicnet
    table = json.loads(table_file.read_text(encoding="utf-8"))
    change(table)
    table_file.write_text(json.dumps(table), encoding="utf-8")
    with pytest.raises(ValueError, match=f"musicnet.json does not fit the data.*{re.escape(says)}") as raised:
        convert_musicnet(raw, parts, table_file, named(raw))
    if "does not fit the data (" in str(raised.value):  # what the whole table is checked for
        # The table was checked by eye: the likeliest cause is data not all fetched or converted, never the table.
        assert "not all fetched or converted" in str(raised.value) and "remove" not in str(raised.value)


def test_the_table_against_the_rules_names_every_difference(musicnet):
    # A hand edit in each of the table's three places: a track taken from a movement's parts, a score taken from a
    # work, another reason for a movement left out. Each shows, with the table's value against the rules'.
    raw, parts, table_file, _, _, _, _ = musicnet
    quartets = [work for work in read_index(parts) if work.corpus == "quartets"]
    rules = musicnet_table(musicnet_recordings(raw), quartets)
    table = json.loads(table_file.read_text(encoding="utf-8"))
    assert musicnet_differences(table, rules) == []
    table["parts"]["mn2105"].pop("5")
    table["works"]["Haydn, Joseph|Quartet No 53 in D major, OP1"] = ["sq11"]
    table["left_out"]["mn2109"] = "left out by hand"
    assert musicnet_differences(table, rules) == [
        "mn2105: the table 1 vn1, 2 vn2, 3 va, 4 vc; the rules 1 vn1, 2 vn2, 3 va, 4 vc, 5 vc",
        "mn2109: the table left out: left out by hand; "
        "the rules left out: 3 violin tracks without a number in their names, for 2 violins",
        "Haydn, Joseph|Quartet No 53 in D major, OP1: the table sq11; the rules sq11, sq12",
    ]
    table["works"]["Haydn, Joseph|Quartet No 53 in D major, OP1"] = []
    del table["parts"]["mn2106"]
    assert musicnet_differences(table, rules)[1:] == [
        "mn2106: the table nothing; the rules 1 vn1, 2 vn2, 3 va, 4 vc",
        "mn2109: the table left out: left out by hand; "
        "the rules left out: 3 violin tracks without a number in their names, for 2 violins",
        "Haydn, Joseph|Quartet No 53 in D major, OP1: the table no score; the rules sq11, sq12",
    ]


def test_making_the_musicnet_table_needs_the_quartets_converted(tmp_path):
    raw = tmp_path / "raw"
    made_up_musicnet(raw)
    with pytest.raises(ValueError, match="quartets"):
        convert_musicnet(raw, tmp_path / "parts", tmp_path / "musicnet.json", named(raw))
    assert not (tmp_path / "musicnet.json").exists()


def test_converting_one_kind_of_corpus_keeps_the_others(tmp_path, musicnet):
    raw, parts, table_file, _, _, _, _ = musicnet
    before = files_under(parts)
    (parts / "quartets" / "sq99.mid").write_bytes(b"from before")
    (parts / "musicnet" / "mn9999.mid").write_bytes(b"from before")
    convert_musicnet(raw, parts, table_file, named(raw))
    assert (parts / "quartets" / "sq99.mid").exists() and not (parts / "musicnet" / "mn9999.mid").exists()
    (parts / "musicnet" / "mn9999.mid").write_bytes(b"from before")
    convert(raw, parts, tmp_path / "left_out.json", named(raw), by_hand=NO_HAND)
    assert (parts / "musicnet" / "mn9999.mid").exists() and not (parts / "quartets" / "sq99.mid").exists()
    (parts / "musicnet" / "mn9999.mid").unlink()
    assert files_under(parts) == before  # every corpus's rows in the index, every file, the same bytes


def test_the_table_in_the_repository_is_consistent():
    table = json.loads((Path(__file__).parents[1] / "tables" / "musicnet.json").read_text(encoding="utf-8"))
    assert list(table) == ["parts", "works", "left_out"]
    assert table["parts"] and table["works"]
    assert {instrument for parts in table["parts"].values() for instrument in parts.values()} <= set(STRINGS)
    held = [id for ids in table["works"].values() for id in ids]
    assert held and all(re.fullmatch(r"sq\d+", id) for id in held)
    assert len(held) == len(set(held))  # no score in two works
    assert not set(table["parts"]) & set(table["left_out"])


# --- the fetched data the conversion reads, and what it leaves when it stops ----------------------------------------


@pytest.mark.parametrize("spoil, says", [
    (lambda raw: (raw / "quartets/scores/Smyth,_Ethel/String_Quartet/sq13.mxl").unlink(),
     "  quartets: missing: scores/Smyth,_Ethel/String_Quartet/sq13.mxl"),
    (lambda raw: (raw / "orchestra/data/sets.tsv").write_text("changed", encoding="utf-8"),
     "  orchestra: size differs: data/sets.tsv"),
    (lambda raw: (raw / "quartets/scores/Smyth,_Ethel/String_Quartet/sq16.mxl").write_bytes(mxl(QUARTET)),
     "  quartets: no manifest names: scores/Smyth,_Ethel/String_Quartet/sq16.mxl"),
])
def test_scores_that_are_not_what_the_manifests_name_are_not_converted(tmp_path, spoil, says):
    raw, parts = tmp_path / "raw", tmp_path / "parts"
    made_up_sources(raw)
    manifests = named(raw)
    spoil(raw)
    with pytest.raises(Incomplete) as raised:
        convert(raw, parts, tmp_path / "left_out.json", manifests, by_hand=NO_HAND)
    assert any(line.startswith(says) for line in str(raised.value).splitlines())
    assert "fetch_data.py" in str(raised.value)
    assert not parts.exists() and not (tmp_path / "left_out.json").exists()


def test_musicnet_that_is_not_what_its_manifest_names_is_not_converted(tmp_path, musicnet):
    raw, parts, table_file, _, _, _, _ = musicnet
    before = files_under(parts)
    (raw / "musicnet" / "musicnet_metadata.csv").write_text("id\n", encoding="utf-8")
    with pytest.raises(Incomplete, match="musicnet: size differs: musicnet_metadata.csv"):
        convert_musicnet(raw, parts, table_file, tmp_path / "manifests")
    assert files_under(parts) == before


def test_only_the_scores_the_manifests_name_are_read(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    made_up_sources(raw)
    manifests = named(raw)
    (raw / "quartets/scores/Smyth,_Ethel/String_Quartet/sq16.mxl").write_bytes(mxl(QUARTET))
    seen = corpus.check_fetched
    monkeypatch.setattr(corpus, "check_fetched", lambda *args: (seen(*args)[0], []))  # as if the stray went unseen
    works, left_out = convert(raw, tmp_path / "parts", tmp_path / "left_out.json", manifests, by_hand=NO_HAND)
    assert {work.id for work in works if work.corpus == "quartets"} | {id for id in left_out if id.startswith("sq")} \
        == {"sq11", "sq12", "sq13", "sq14"}


def interrupting(monkeypatch, name, after):
    """`corpus.<name>` as it is for its first `after` calls, then a Ctrl-C."""
    real, calls = getattr(corpus, name), []

    def once_too_often(*args, **kwargs):
        calls.append(args)
        if len(calls) > after:
            raise KeyboardInterrupt
        return real(*args, **kwargs)

    monkeypatch.setattr(corpus, name, once_too_often)


def test_an_interrupted_conversion_leaves_an_index_that_claims_nothing_of_what_it_was_converting(
        tmp_path, musicnet, monkeypatch):
    raw, parts, table_file, _, _, _, _ = musicnet
    interrupting(monkeypatch, "_write", after=1)  # one parts file of the scores written, then stopped
    with pytest.raises(KeyboardInterrupt):
        convert(raw, parts, tmp_path / "left_out.json", named(raw), by_hand=NO_HAND)
    assert {work.corpus for work in read_index(parts)} == {"musicnet"}
    monkeypatch.undo()
    convert(raw, parts, tmp_path / "left_out.json", named(raw), by_hand=NO_HAND)
    interrupting(monkeypatch, "parse_midi", after=1)  # MusicNet's likewise
    with pytest.raises(KeyboardInterrupt):
        convert_musicnet(raw, parts, table_file, named(raw))
    assert {work.corpus for work in read_index(parts)} == {"quartets", "orchestra"}


def test_a_part_read_by_hand_must_have_the_name_it_was_read_by(tmp_path):
    raw = tmp_path / "raw"
    made_up_sources(raw)
    with pytest.raises(ValueError, match="sq11 P2 .*'Violin II'.*'Violin 2'"):
        convert(raw, tmp_path / "parts", tmp_path / "left_out.json", named(raw),
                by_hand={("sq11", "P2"): ("Violin II", None)})


def test_a_hand_entry_whose_work_or_part_is_not_there_stops_the_conversion(tmp_path):
    raw = tmp_path / "raw"
    made_up_sources(raw)
    with pytest.raises(ValueError, match="sq99"):  # before anything is written
        convert(raw, tmp_path / "parts", tmp_path / "left_out.json", named(raw),
                by_hand={("sq99", "P1"): ("Violin", None)})
    assert not (tmp_path / "parts").exists()
    with pytest.raises(ValueError, match="sq11 P9"):
        convert(raw, tmp_path / "parts", tmp_path / "left_out.json", named(raw),
                by_hand={("sq11", "P9"): ("Violin", None)})


def test_every_part_read_by_hand_names_the_part_it_was_read_from():
    assert corpus.BY_HAND and all(isinstance(name, str) and name and (instrument is None or instrument in STRINGS)
                                  for name, instrument in corpus.BY_HAND.values())


def command_paths(tmp_path):
    return dict(raw_dir=tmp_path / "raw", parts_dir=tmp_path / "parts", manifests_dir=tmp_path / "manifests",
                left_out_file=tmp_path / "left_out.json", table_file=tmp_path / "musicnet.json")


def test_convert_scores_refuses_with_a_sentence_and_one_when_the_data_is_not_as_named(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(corpus, "BY_HAND", NO_HAND)
    raw = tmp_path / "raw"
    made_up_sources(raw)
    made_up_musicnet(raw)
    named(raw)
    paths = command_paths(tmp_path)
    (raw / "orchestra" / "data" / "stray.mxl").write_bytes(mxl(QUARTET))
    assert convert_scores.main([], **paths) == 1
    assert "  orchestra: no manifest names: data/stray.mxl" in capsys.readouterr().out.splitlines()
    assert not paths["parts_dir"].exists()
    (raw / "orchestra" / "data" / "stray.mxl").unlink()
    metadata = (raw / "musicnet" / "musicnet_metadata.csv").read_bytes()
    (raw / "musicnet" / "musicnet_metadata.csv").unlink()
    assert convert_scores.main([], **paths) == 1  # nothing converted while one corpus is wrong
    assert not paths["parts_dir"].exists()
    assert convert_scores.main(["musicnet"], **paths) == 1
    assert "  musicnet: missing: musicnet_metadata.csv" in capsys.readouterr().out.splitlines()
    (raw / "musicnet" / "musicnet_metadata.csv").write_bytes(metadata)
    assert convert_scores.main([], **paths) == 0
    assert {work.corpus for work in read_index(paths["parts_dir"])} == {"quartets", "orchestra", "musicnet"}


def test_convert_scores_check_before_anything_is_converted_says_so(tmp_path, capsys):
    raw = tmp_path / "raw"
    made_up_sources(raw)
    named(raw)
    assert convert_scores.main(["--check"], **command_paths(tmp_path)) == 1
    assert "convert_scores.py" in capsys.readouterr().out
