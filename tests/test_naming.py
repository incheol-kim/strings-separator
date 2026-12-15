import pytest

from strings_separator.naming import BadSaveName, SaveName, bump, default_name, on_incremental, resolve


@pytest.mark.parametrize("source, name", [
    ("song.mid", "song_sep.mid"),
    ("song.MIDI", "song_sep.mid"),
    ("Song Final.MID", "Song Final_sep.mid"),
    ("quartet.midi", "quartet_sep.mid"),
    ("take", "take_sep.mid"),
    ("my.song.v2.mid", "my.song.v2_sep.mid"),
    ("곡.mid", "곡_sep.mid"),
])
def test_default_name(source, name):
    assert default_name(source) == name


@pytest.mark.parametrize("name, with_number", [
    ("song_sep.mid", "song_sep_001.mid"),       # none yet: 001 is added
    ("song_sep_003.mid", "song_sep_003.mid"),   # one is there: it stays
    ("song_2024.mid", "song_2024.mid"),         # four digits are a number too
    ("song_12.mid", "song_12_001.mid"),         # two digits are not
    ("song", "song_001"),
])
def test_incremental_on_adds_001_once(name, with_number):
    assert on_incremental(name) == with_number


@pytest.mark.parametrize("name, next_name", [
    ("song_sep_001.mid", "song_sep_002.mid"),
    ("song_sep_009.mid", "song_sep_010.mid"),
    ("song_sep_999.mid", "song_sep_1000.mid"),
    ("song_sep.mid", "song_sep_001.mid"),       # nothing to count up: it begins
])
def test_bump(name, next_name):
    assert bump(name) == next_name


def test_resolve_plain_keeps_the_name_and_writes_over(tmp_path):
    (tmp_path / "song_sep.mid").write_bytes(b"old")
    assert resolve(tmp_path, "song_sep.mid", False, None) == SaveName("song_sep.mid", "song_sep.mid")


def test_resolve_incremental_begins_at_001(tmp_path):
    assert resolve(tmp_path, "song_sep.mid", True, None) == SaveName("song_sep_001.mid", "song_sep_002.mid")


def test_resolve_incremental_gives_the_next_free_number(tmp_path):
    for taken in ("song_sep_001.mid", "song_sep_002.mid"):
        (tmp_path / taken).write_bytes(b"old")
    assert resolve(tmp_path, "song_sep_001.mid", True, None) == SaveName("song_sep_003.mid", "song_sep_004.mid")


def test_resolve_incremental_keeps_a_number_that_is_free(tmp_path):
    assert resolve(tmp_path, "song_sep_007.mid", True, None) == SaveName("song_sep_007.mid", "song_sep_008.mid")


def test_the_source_is_never_the_target(tmp_path):
    source = tmp_path / "song.mid"
    source.write_bytes(b"source")
    with pytest.raises(BadSaveName, match="source"):
        resolve(tmp_path, "song.mid", False, source)
    with pytest.raises(BadSaveName):
        resolve(tmp_path, "SONG.MID", False, source)  # the same file on Windows and macOS
    assert resolve(tmp_path, "song_sep.mid", False, source).final == "song_sep.mid"


def test_incremental_steps_past_the_source(tmp_path):
    source = tmp_path / "song_001.mid"
    source.write_bytes(b"source")
    assert resolve(tmp_path, "song_001.mid", True, source) == SaveName("song_002.mid", "song_003.mid")


@pytest.mark.parametrize("name", ["", "   ", "a/b.mid", "a\\b.mid", "a?.mid", 'a".mid', "a:b.mid", "a*.mid",
                                  "<a>.mid", "a|b.mid", "..", ".mid"])
def test_bad_names(tmp_path, name):
    with pytest.raises(BadSaveName):
        resolve(tmp_path, name, False, None)


@pytest.mark.parametrize("name, final", [("take", "take.mid"), ("take.txt", "take.txt.mid"), ("take.MIDI", "take.MIDI"),
                                         ("  take.mid  ", "take.mid")])
def test_an_extension_is_added_and_blanks_around_go(tmp_path, name, final):
    assert resolve(tmp_path, name, False, None).final == final


# --- a source that is itself one of the program's saves ---------------------------------------------

@pytest.mark.parametrize("source, name", [
    ("song_sep.mid", "song_sep_001.mid"),            # the next of its row, not song_sep_sep.mid
    ("song_sep_001.mid", "song_sep_002.mid"),
    ("song_sep_003.mid", "song_sep_004.mid"),
    ("song_sep_099.mid", "song_sep_100.mid"),
    ("Song_SEP_007.MID", "Song_SEP_008.mid"),
    ("demo.mid", "demo_sep.mid"),                    # "sep" in a name is not "_sep" at its end
    ("song_sep_draft.mid", "song_sep_draft_sep.mid"),
    ("song_sep_12.mid", "song_sep_12_sep.mid"),      # a number of the row has three digits and more
])
def test_a_save_of_the_program_that_is_opened_goes_on_in_its_row(source, name):
    assert default_name(source) == name


def test_the_next_number_is_one_that_is_not_there(tmp_path):
    source = tmp_path / "song_sep_001.mid"
    for name in ("song_sep_001.mid", "song_sep_002.mid", "song_sep_003.mid"):
        (tmp_path / name).write_bytes(b"x")
    offered = default_name(source.name)
    assert offered == "song_sep_002.mid" and on_incremental(offered) == offered
    assert resolve(tmp_path, offered, True, source) == SaveName("song_sep_004.mid", "song_sep_005.mid")
    (tmp_path / "song_sep_002.mid").unlink()
    assert resolve(tmp_path, offered, True, source).final == "song_sep_002.mid"
