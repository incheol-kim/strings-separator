import re

import pytest

from strings_separator.messages import LANGUAGES, TEXT, say

KINDS_OF_BAD_STATE = ("shape", "source", "instrument", "target", "other", "range", "note")
KINDS_OF_BAD_SAVE_NAME = ("empty", "characters", "extension", "source")


def test_every_sentence_is_in_three_languages_with_the_same_blanks():
    assert LANGUAGES == ("ko", "en", "ja")
    for key, sentences in TEXT.items():
        assert len(sentences) == 3 and all(sentences), key
        blanks = [set(re.findall(r"\{(\w+)\}", sentence)) for sentence in sentences]
        assert blanks[0] == blanks[1] == blanks[2], key


def test_a_name_before_its_sentence_is_followed_by_the_same_colon_in_every_language():
    for key, sentences in TEXT.items():
        for sentence in sentences:
            assert not sentence.startswith("{name}："), key  # "{name}: " as every other sentence writes it


def test_say_fills_the_blanks():
    assert say("file.cannot_read", "en", name="a.mid", why="gone") == "a.mid: cannot be read (gone)"


def test_an_unknown_language_is_korean():
    assert say("midi.format2", "fr", name="x") == say("midi.format2", "ko", name="x")
    assert say("midi.format2", "ko", name="x") != say("midi.format2", "en", name="x")


def test_the_server_names_things_as_the_page_does():
    """The page (web/i18n.js and the rows) calls its button "Render" and the track for what fits
    nowhere "other" in every language, and a note 음 in Korean and ノート in Japanese: the server's
    sentences use the same names."""
    for place, language in enumerate(LANGUAGES):
        assert "Render" in TEXT["save.unplaced"][place], language
        assert "other" in TEXT["state.other"][place], language
    for key, (korean, english, japanese) in TEXT.items():
        assert not any(word in korean for word in ("분리", "기타", "노트")), key
        assert "separate" not in english.lower(), key
        assert not any(word in japanese for word in ("分離", "その他", "音を")), key


@pytest.mark.parametrize("kind", KINDS_OF_BAD_STATE)
def test_a_state_that_is_wrong_has_a_sentence_for_each_kind(kind):
    assert f"state.{kind}" in TEXT


@pytest.mark.parametrize("kind", KINDS_OF_BAD_SAVE_NAME)
def test_a_name_that_cannot_be_saved_has_a_sentence_for_each_kind(kind):
    assert f"save.{kind}" in TEXT
