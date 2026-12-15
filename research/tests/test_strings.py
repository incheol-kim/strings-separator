"""Reading a part's instrument from its name: the rules, and every name the fetched scores hold."""

import pytest

from lab.strings import instrument_of, maybe_strings


def readings(names):
    return {name: instrument_of(name) for name in names}


def test_the_names_of_a_quartet():
    assert readings(["Violin 1", "Violin 2", "Viola", "Violoncello"]) == {
        "Violin 1": "vn1", "Violin 2": "vn2", "Viola": "va", "Violoncello": "vc"}


def test_other_languages_and_short_forms():
    assert readings(["Violino I", "2nd Violin", "Violine II", "Bratsche", "Vc.", "Violoncelle", "Kontrabass",
                     "Contrabbasso", "Double Bass", "Vln. 1"]) == {
        "Violino I": "vn1", "2nd Violin": "vn2", "Violine II": "vn2", "Bratsche": "va", "Vc.": "vc",
        "Violoncelle": "vc", "Kontrabass": "cb", "Contrabbasso": "cb", "Double Bass": "cb", "Vln. 1": "vn1"}
    assert readings(["First Violins", "Violini secondi", "Violon 1", "Vl. 2", "Vla.", "Cello", "Cb.", "Kontrabässe",
                     "Basso", "Violone", "ViolinII", "Vln1"]) == {
        "First Violins": "vn1", "Violini secondi": "vn2", "Violon 1": "vn1", "Vl. 2": "vn2", "Vla.": "va",
        "Cello": "vc", "Cb.": "cb", "Kontrabässe": "cb", "Basso": "cb", "Violone": "cb", "ViolinII": "vn2",
        "Vln1": "vn1"}


def test_a_violin_without_a_number_is_the_first():
    assert readings(["Violin", "Violino", "Violins", "Principal Violin", "Violino piccolo", "Violin 3",
                     "Violin III"]) == {
        "Violin": "vn1", "Violino": "vn1", "Violins": "vn1", "Principal Violin": "vn1", "Violino piccolo": "vn1",
        "Violin 3": "vn2", "Violin III": "vn2"}


def test_additions_do_not_change_the_instrument():
    assert readings(["Violin 1 div(2)", "Viola 2", "Violoncello 1", "Violin 1 solo", "Violin 1 tutti",
                     "Violin solo", "Violoncello solo", "Viola 3", "Violin 2 div.", "Violins (section)"]) == {
        "Violin 1 div(2)": "vn1", "Viola 2": "va", "Violoncello 1": "vc", "Violin 1 solo": "vn1",
        "Violin 1 tutti": "vn1", "Violin solo": "vn1", "Violoncello solo": "vc", "Viola 3": "va",
        "Violin 2 div.": "vn2", "Violins (section)": "vn1"}


def test_a_shared_bass_staff():
    assert readings(["Violoncello e Contrabbasso", "Violoncello and Double Bass", "Vc. e Cb.", "Bassi",
                     "Violoncelli e Bassi", "Violoncello e Violone"]) == dict.fromkeys(
        ["Violoncello e Contrabbasso", "Violoncello and Double Bass", "Vc. e Cb.", "Bassi", "Violoncelli e Bassi",
         "Violoncello e Violone"], "vc+cb")


def test_continuo():
    assert readings(["Continuo", "Basso continuo", "Basso Continuo"]) == dict.fromkeys(
        ["Continuo", "Basso continuo", "Basso Continuo"], "continuo")


def test_what_is_no_string():
    names = ["Flute", "Bassoon", "Bass Clarinet", "Bass", "Basset Horn", "Timpani", "Soprano", "Piano", "Klang",
             # the traps of the fetched scores: a bass that is no double bass, a singer, a keyboard
             "Contrabassoon", "Kontrafagott", "Contrafagotto", "Bass Trombone", "Bass Drum", "Bass Tuba",
             "Bass solo", "Bass 1", "Alto", "Alto solo", "Tenor", "Harpsichord", "Organo continuo",
             "B basso Horn 1 [sic, B not Bb]", "Contrabass Clarinet"]
    assert readings(names) == dict.fromkeys(names, None)


# A bass word that is the size of the instrument named after it (nothing between them but blanks, a hyphen, keys
# and numbers); keys that look like basses; "basso" as a horn's key or a clarinet's size.
SURELY_NO_STRING = ["Contrabass Clarinet", "Contrabass Trombone", "Contrabass Tuba", "Contrabass Sarrusophone",
                    "Bb Contrabass Clarinet", "Kontrabass-Klarinette", "Contrabass-Tuba", "Kontrabass-Posaune",
                    "Contrabass Bb Clarinet", "Contrabass in Bb Clarinet", "Contrabass 1 Tuba",
                    "Contrabass Saxophone in Bb", "Contrabassoon", "Kontrafagott", "Clarinetto basso",
                    "Bb basso Horn 1", "Clarinet in Db", "Db Clarinet", "Db, Ab Timpani", "Horn in Cb"]


@pytest.mark.parametrize("name", SURELY_NO_STRING)
def test_a_bass_that_is_the_size_of_another_instrument_is_no_string(name):
    assert instrument_of(name) is None
    assert not maybe_strings(name)


@pytest.mark.parametrize("name", [
    # A double bass beside a wind or a keyboard otherwise: it may share the staff, or be a size written another way.
    # Never read (a wrong reading would be silent); doubted, so that the work is left out and listed.
    "Violone e Cembalo", "Contrabasso e Fagotto", "Double Bass & Bassoon", "Kontrabass und Kontrafagott",
    "Basso (Fagotto e Violone)", "Contrabbasso, Fagotto", "Contrabass/Tuba", "Contrabassi ed Oboi",
    "Contrabass + Tuba", "Fagotti e Bassi", "Bassi e Fagotti", "Contrabass (Clarinet)", "Contrabass, Clarinet",
    "Contrabass: Tuba",
    # "e" is a joining word before it is the key of E
    "Contrabass E Clarinet",
    # a short form joined to another instrument by a word or a sign is a double bass, not a key
    "Cb. e Fagotto", "Fagotto e Cb.", "Cb. & Fagotto", "Fagotto + Db",
])
def test_a_double_bass_beside_a_wind_or_a_keyboard_is_doubtful(name):
    assert instrument_of(name) is None
    assert maybe_strings(name)


@pytest.mark.parametrize("name, reading", [
    # A name with a violin, viola or cello word, or with no other instrument's word, is read as ever.
    ("Violoncello e Fagotto", "vc"), ("Violoncello e Cembalo", "vc"), ("Violoncello e Contrabbasso", "vc+cb"),
    ("Vc. e Cb.", "vc+cb"), ("Bassi", "vc+cb"), ("Basso", "cb"), ("Cb.", "cb"), ("Contrabass", "cb"),
])
def test_a_double_bass_with_no_other_instrument_beside_it_is_read(name, reading):
    assert instrument_of(name) == reading


def test_names_that_may_be_strings():
    unread = ["Strings", "Archi", "Viole", "String Quartet", "Viola da gamba", "Viola d'amore", "Basses",
              "Violins I & II", "Violini I e II", "Violino e Viola", "Violino e Basso", "Violini, Viole e Bassi"]
    assert readings(unread) == dict.fromkeys(unread, None)
    assert all(maybe_strings(name) for name in unread)
    for name in ["Flute", "Bassoon", "Contrabassoon", "Bass Clarinet", "Bass", "Bass Drum", "Alto",
                 "Timpani", "Basset Horn", "Harpsichord"]:
        assert not maybe_strings(name), name
    for name in ["Violin 1", "Contrabass", "Bassi", "Continuo"]:  # read: nothing left to doubt
        assert not maybe_strings(name), name


@pytest.mark.parametrize("name", [
    # abbreviations
    "Vle.", "Br.", "Brat.", "D.B.", "V. 1", "V. II", "Vls.", "Vli", "Ctb.",
    # other languages and scripts
    "Contrabajo", "Contrabaixo", "Kontrabas", "Contrabas", "Viool 1", "Altviool", "Cordes", "Fiddle",
    "Скрипка I", "Контрабас", "バイオリン", "ヴィオラ",
    # a name that says nothing
    "", "  ", "1", "--", "(2)", "Klang", "Staff 3",
])
def test_a_name_that_cannot_be_read_may_be_strings(name):
    # Whatever is not surely another instrument's or a singer's leaves its work out with a word, never quietly.
    assert instrument_of(name) is None
    assert maybe_strings(name)


# Every part name of the fetched scores (a survey of the part lists of all 292 files) with its reading,
# but "Klang" (Berg's two staves of the sound of harmonics: unread, so maybe strings, and read none by hand in
# lab.corpus.BY_HAND). The names of NO_STRINGS_IN_THE_SCORES are read None and are surely no strings.
IN_THE_SCORES = {
    # quartets
    "Violin 1": "vn1", "Violin 2": "vn2", "Viola": "va", "Violoncello": "vc",
    # orchestra: the strings
    "Violin": "vn1", "Violins": "vn1", "Principal Violin": "vn1", "Violin solo": "vn1", "Violin 1 solo": "vn1",
    "Violin 1 tutti": "vn1", "Violin 1 div(2)": "vn1", "Violin 1 div(3)": "vn1", "Violin 3": "vn2",
    "Viola 1": "va", "Viola 2": "va", "Viola 3": "va", "Violoncello 1": "vc", "Violoncello 2": "vc",
    "Violoncello 3": "vc", "Violoncello solo": "vc", "Contrabass": "cb", "Violone": "cb", "Continuo": "continuo",
}
NO_STRINGS_IN_THE_SCORES = [
    "A Bass Clarinet", "A Clarinet 1", "A Clarinet 2", "A Horn 1", "A Horn 2", "Alto", "Alto 1", "Alto 2",
    "Alto solo", "Alto Trombone", "B basso Horn 1 [sic, B not Bb]", "B basso Horn 2 [sic, B not Bb]",
    "B Horn 3 [NB: B natural]", "B Horn 4 [NB: B natural]", "B Trumpet 1 [NB: B natural]",
    "B Trumpet 1 [sic, B not Bb]", "B Trumpet 2 [NB: B natural]", "B Trumpet 2 [sic, B not Bb]", "B, D, E Timpani",
    "Bass", "Bass 1", "Bass 2", "Bass Drum", "Bass Sarrusophone", "Bass solo", "Bass Trombone", "Bass Tuba",
    "Bassoon", "Bassoon 1", "Bassoon 2", "Bb (alto) Horn 1", "Bb (alto) Horn 2", "Bb (basso) Horn 1",
    "Bb (basso) Horn 2", "Bb (basso) Horn 3", "Bb (basso) Horn 4", "Bb basso Horn 1", "Bb basso Horn 2",
    "Bb Clarinet", "Bb Clarinet 1", "Bb Clarinet 2", "Bb Horn 1", "Bb Horn 2", "Bb Trumpet 1", "Bb Trumpet 2",
    "C Clarinet 1", "C Clarinet 2", "C Horn 1", "C Horn 2", "C Horn 3", "C Horn 4", "C Trumpet 1", "C Trumpet 2",
    "C, G Timpani", "Celesta", "Contrabassoon", "Cymbal", "Cymbals", "D Horn 1", "D Horn 2", "D Trumpet 1",
    "D Trumpet 2", "D, A Timpani", "E Horn 1", "E Horn 1 (orig. E and A)", "E Horn 2", "E Horn 2 (orig. E and A)",
    "E Horn 3", "E Horn 4", "E Trumpet 1", "E Trumpet 2", "Eb Horn 1", "Eb Horn 2", "Eb Horn 3", "Eb Horn 4",
    "Eb Trumpet 1", "Eb Trumpet 2", "English Horn", "F Horn 1", "F Horn 2", "F Horn 3", "F Horn 4", "F Trumpet 1",
    "F Trumpet 2", "F Trumpet 3", "F, Bb Timpani", "F, F Timpani", "Flute", "Flute 1", "Flute 2", "G Horn 1",
    "G Horn 2", "Harp", "Harpsichord", "Hunting Horn", "Oboe 1", "Oboe 2", "Oboe 3", "Oboe d’amore 1",
    "Oboe d’amore 2", "Pauken", "Piccolo", "Soprano", "Soprano 1", "Soprano 1 solo", "Soprano 2", "Soprano 2 solo",
    "Soprano 2 solo (sic)", "Soprano solo", "Tambourine", "Tenor", "Tenor 1", "Tenor 2", "Tenor solo",
    "Tenor Trombone", "Tenor Trombone 1", "Tenor Trombone 2", "Timpani", "Traverso", "Traverso 1", "Traverso 2",
    "Triangle", "Tromba 1", "Tromba 2", "Tromba 3", "Trombone 1", "Trombone 2", "Trombone 3", "Tuba",
]


@pytest.mark.parametrize("name", sorted(IN_THE_SCORES))
def test_every_string_name_of_the_fetched_scores(name):
    assert instrument_of(name) == IN_THE_SCORES[name]
    assert not maybe_strings(name)


@pytest.mark.parametrize("name", NO_STRINGS_IN_THE_SCORES)
def test_every_other_name_of_the_fetched_scores_is_surely_no_string(name):
    assert instrument_of(name) is None
    assert not maybe_strings(name)
