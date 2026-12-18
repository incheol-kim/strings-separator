import re
from pathlib import Path

import pytest

from strings_separator.instruments import DEFAULT_RANGES, TRACK_NAMES, WIDEST_RANGES, named, pitch_name, pitch_number


@pytest.mark.parametrize("name, instrument", [
    ("Violin I", "vn1"), ("Violin II", "vn2"), ("Violin 2", "vn2"), ("2nd Violin", "vn2"), ("Vln 1", "vn1"),
    ("Violin", "vn1"), ("vn", "vn1"), ("Vn2", "vn2"), ("Violino secondo", "vn2"), ("제2바이올린", "vn2"),
    ("바이올린", "vn1"), ("Viola", "va"), ("Vla.", "va"), ("비올라", "va"), ("Vc.", "vc"), ("Violoncello", "vc"),
    ("Cello 1", "vc"), ("첼로", "vc"), ("Kontrabass", "cb"), ("Double Bass", "cb"), ("Contrabass", "cb"),
    ("cb", "cb"), ("콘트라베이스", "cb"), ("Bass", "cb"), ("Basses", "cb"), ("베이스", "cb"), (":Bass", "cb"),
    ("Piano Quintet - Violin I", "vn1"), ("violin:", "vn1"), ("ViolinII", "vn2"),
    ("String Quartet No. 2 - Violin I", "vn1"), ("Op. 2 Violin 1", "vn1"), ("Quartet 1 Violin II", "vn2"),
    ("2 Violins", "vn2"),
    ("Bass Guitar", None), ("Electric Bass", None), ("Synth Bass", None), ("Fretless Bass", None),
    ("Slap Bass", None), ("Bass Drum", None), ("Bassoon", None), ("Bass Clarinet", None),
    ("Contrabass Clarinet", None), ("Basso continuo", None), ("Continuo", None), ("Flute", None),
    ("Piano", None), ("Strings", None), ("Clarinet in Bb", None), ("Choir Bass", None), ("", None), ("Track 3", None),
])
def test_the_instrument_a_name_plainly_says(name, instrument):
    assert named(name) == instrument


@pytest.mark.parametrize("name, instrument", [
    # Japanese
    ("バイオリン1", "vn1"), ("バイオリン 2", "vn2"), ("ヴァイオリン", "vn1"), ("第1ヴァイオリン", "vn1"),
    ("第2バイオリン", "vn2"), ("ビオラ", "va"), ("ヴィオラ", "va"), ("チェロ", "vc"), ("コントラバス", "cb"),
    ("ダブルベース", "cb"), ("ウッドベース", "cb"), ("ベース", "cb"),
    # written together, without spaces: read when every part of it is a word of these
    ("ファーストバイオリン", "vn1"), ("セカンドヴァイオリン", "vn2"), ("セカンド・バイオリン", "vn2"),
    ("第一バイオリン", "vn1"), ("第二ヴァイオリン", "vn2"), ("ヴァイオリンII", "vn2"), ("2ndヴァイオリン", "vn2"),
    ("퍼스트바이올린", "vn1"), ("세컨드바이올린", "vn2"),
    # full-width digits and letters, half-width katakana, Roman numerals: as the plain ones
    ("バイオリン２", "vn2"), ("ﾁｪﾛ", "vc"), ("ヴァイオリンⅡ", "vn2"), ("Ｖｉｏｌａ", "va"),
    # a word of another instrument written together with one of these is no string's
    ("コントラバスーン", None), ("コントラバスクラリネット", None), ("ベースギター", None), ("エレキベース", None),
    ("베이스기타", None), ("ピアノ", None), ("弦楽", None),
])
def test_japanese_words_and_words_written_together(name, instrument):
    assert named(name) == instrument


@pytest.mark.parametrize("name, instrument", [
    # a full-width colon is no staff:voice of LilyPond's
    ("バイオリン：第2", "vn2"), ("パート：バイオリン2", "vn2"), ("Violin：2", "vn2"),
    # a bass guitar in Korean or Japanese, also with Latin letters beside it
    ("Bass 기타", None), ("베이스 기타", None), ("ベース ギター", None), ("Bass기타", None), ("일렉 베이스", None),
    ("エレキ ベース", None),
])
def test_what_a_full_width_colon_and_the_words_of_a_bass_guitar_change(name, instrument):
    assert named(name) == instrument


@pytest.mark.parametrize("text, number", [("G3", 55), ("C4", 60), ("c4", 60), ("F#6", 90), ("Bb2", 46), ("48", 48), ("C-1", 0), ("G9", 127)])
def test_pitches_by_name_or_number(text, number):
    assert pitch_number(text) == number


@pytest.mark.parametrize("text", ["", "H2", "C", "128", "-1", "G10", "C4-"])
def test_what_is_no_pitch(text):
    with pytest.raises(ValueError):
        pitch_number(text)


def test_pitch_names():
    assert [pitch_name(n) for n in (55, 60, 61, 46)] == ["G3", "C4", "C#4", "A#2"]


def test_the_ranges():
    assert DEFAULT_RANGES == {"vn1": (55, 103), "vn2": (55, 103), "va": (48, 93), "vc": (36, 90), "cb": (24, 67)}
    assert WIDEST_RANGES["other"] == (min(low for low, _ in WIDEST_RANGES.values()), max(high for _, high in WIDEST_RANGES.values()))


def test_the_page_names_result_tracks_as_a_save_does():
    """The page (web/state.js) writes the result tracks' names itself, since it cannot import Python:
    they must be the names a save writes. (Their numbering, "Violin 1 (2)", is compared with a saved
    file by the smoke test of the page.)"""
    script = (Path(__file__).resolve().parents[1] / "web" / "state.js").read_text(encoding="utf-8")
    found = re.search(r"^export const TRACK_NAMES = \{(.*?)\};$", script, re.MULTILINE)
    assert found, "web/state.js has no line `export const TRACK_NAMES = { ... };`"
    assert dict(re.findall(r"(\w+): '([^']*)'", found.group(1))) == TRACK_NAMES
