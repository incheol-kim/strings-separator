"""The check a corpus added later passes before a note of it trains: works of the test pieces, of MusicNet, of the
test composers and of the split's sets kept out of training clash under any spelling; other works pass. And the
works training takes, which are the split's train works and the added works that pass. On works made up here,
with the committed split and MusicNet table (no fetched data)."""

import dataclasses
import io
import json
import shutil
import tarfile
from pathlib import Path

import pytest

from lab import corpus
from lab.corpus import CORPORA, Incomplete, Work, guard_for, musicnet_names, read_index, train_works, write_index
from lab.guard import _ALSO, TEST_PIECES, Clash, clashes
from lab.splits import read_split
from music_helpers import arranged, made_up, parts_of, write_midi
from strings_separator.midi_io import parse_midi

HERE = Path(__file__).resolve().parent.parent
SAMPLES = HERE.parent / "samples"
TEST_COMPOSERS = tuple(json.loads((HERE / "splits.json").read_text(encoding="utf-8"))["test_composers"])
MUSICNET = tuple(json.loads((HERE / "tables" / "musicnet.json").read_text(encoding="utf-8"))["works"])


def a_work(composer, title, *, id="x1", corpus="added", work=None) -> Work:
    return Work(id=id, corpus=corpus, composer=composer, work=f"{composer}/{title}" if work is None else work,
                title=title, file=f"{corpus}/{id}.mid", parts={"1": "vn1", "2": "vc"}, notes={"vn1": 10, "vc": 10},
                tempo_stated=True, left_out={}, flags=())


def check(work, **kept):
    return clashes([work], test_pieces=TEST_PIECES, musicnet=MUSICNET, test_composers=TEST_COMPOSERS, **kept)


# --- the test pieces --------------------------------------------------------------------------------------------


def test_the_test_pieces_are_the_twelve_files_of_samples():
    files = sorted(path.name for path in SAMPLES.glob("*.mid"))
    assert len(files) == 12
    assert sorted(piece.file for piece in TEST_PIECES) == files


@pytest.mark.parametrize("piece", TEST_PIECES, ids=lambda piece: piece.file)
def test_a_test_piece_under_its_own_names_clashes_with_itself(piece):
    for title in piece.titles:
        assert piece.file in {clash.against.split()[3] for clash in check(a_work(piece.composer, title))}


# (composer, title, the test piece it is)
OTHER_SPELLINGS = [
    ("Mozart, W.A.", "Serenade in G, K.525", "mozart-k525-1.mid"),
    ("Wolfgang Amadeus Mozart", "Serenade KV 525", "mozart-k525-1.mid"),
    ("W. A. Mozart", "Serenade, K. 525: II. Romanze", "mozart-k525-2.mid"),
    ("Mozart", "Serenade K 525", "mozart-k525-2.mid"),
    ("MOZART", "Eine kleine Nachtmusik", "mozart-k525-1.mid"),
    ("Mozart", "Eine Kleine Nachtmusik - 1st movement", "mozart-k525-1.mid"),
    ("MozartWA", "Serenade No. 13 in G", "mozart-k525-1.mid"),
    ("Mozart", "Serenade in G major", "mozart-k525-1.mid"),
    ("Mozart, Wolfgang Amadeus", "Clarinet Quintet in A, KV 581", "mozart-k581-clarinet-quintet.mid"),
    ("W.A. Mozart", "Quintet for Clarinet and Strings, K581: 2. Larghetto", "mozart-k581-clarinet-quintet.mid"),
    ("Mozart", "Klarinettenquintett A-Dur", "mozart-k581-clarinet-quintet.mid"),
    ("Haydn, Franz Joseph", "String Quartet Op. 76 No. 3", "haydn-op76-3-emperor.mid"),
    ("Joseph Haydn", "Quartet, Op.76/3", "haydn-op76-3-emperor.mid"),
    ("Haydn", "Streichquartett op76no3", "haydn-op76-3-emperor.mid"),
    ("HAYDN", "STRING QUARTET OP76NO3", "haydn-op76-3-emperor.mid"),
    ("Haydn", "Quartet in C, Opus 76, No. 3: II. Poco adagio cantabile in G major", "haydn-op76-3-emperor.mid"),
    ("Haydn", "String Quartet in C major, Hob. III:77", "haydn-op76-3-emperor.mid"),
    ("Haydn", "Quartet, Hob.III/77", "haydn-op76-3-emperor.mid"),
    ("Haydn", "Kaiserquartett", "haydn-op76-3-emperor.mid"),
    ("Haydn", "Emperor Quartet, 2nd movement", "haydn-op76-3-emperor.mid"),
    ("Haydn", "Six String Quartets, Op. 76", "haydn-op76-3-emperor.mid"),
    ("Bach, J.S.", "Concerto for 2 Violins, BWV 1043", "bach-bwv1043-double-concerto.mid"),
    ("Johann Sebastian Bach", "Double Violin Concerto in D minor", "bach-bwv1043-double-concerto.mid"),
    ("Bach", "Concerto in D minor, BWV1043: III. Allegro", "bach-bwv1043-double-concerto.mid"),
    ("J. S. Bach", "Doppelkonzert", "bach-bwv1043-double-concerto.mid"),
    ("Bach", "Concerto for Two Violins, BMV 1043", "bach-bwv1043-double-concerto.mid"),
    ("Bach", "Concerto in D minor, 1043", "bach-bwv1043-double-concerto.mid"),
    ("Beethoven", "Coriolan Overture", "beethoven-coriolan.mid"),
    ("Ludwig van Beethoven", "Ouvertüre zu Coriolan, Op. 62", "beethoven-coriolan.mid"),
    ("Beethoven, L. van", "Overture, Op.62", "beethoven-coriolan.mid"),
    ("Grieg", "Peer Gynt Suite No. 1: Åse's Death", "grieg-aases-death.mid"),
    ("Edvard Grieg", "Åses død, Op. 46 No. 2", "grieg-aases-death.mid"),
    ("Grieg, E.", "Death of Aase", "grieg-aases-death.mid"),
    ("Grieg", "Anitra's Dance", "grieg-anitras-dance.mid"),
    ("Grieg", "Anitras Tanz, op.46/3", "grieg-anitras-dance.mid"),
    ("Grieg", "Suite, Op. 46", "grieg-anitras-dance.mid"),
    ("Grieg", "Peer Gynt, Op. 23", "grieg-aases-death.mid"),
    ("Händel", "Hallelujah", "handel-hallelujah.mid"),
    ("Haendel, Georg Friedrich", "Der Messias: Halleluja", "handel-hallelujah.mid"),
    ("George Frideric Handel", "Hallelujah Chorus, HWV 56", "handel-hallelujah.mid"),
    ("Dvorak", "String Quartet in F major, Op. 96", "dvorak-quartet-12-american.mid"),
    ("DVORAK, Antonin", "American Quartet", "dvorak-quartet-12-american.mid"),
    ("Antonín Dvořák", "Quartet No. 12, B. 179", "dvorak-quartet-12-american.mid"),
    ("Dvořák", "Amerikanisches Quartett", "dvorak-quartet-12-american.mid"),
    ("Tschaikowsky", "Streichquartett Nr. 1, op. 11", "tchaikovsky-quartet-1.mid"),
    ("Chaikovsky, P.", "Andante cantabile", "tchaikovsky-quartet-1.mid"),
    ("Tchaikovsky", "String Quartet No.1, 2nd movement", "tchaikovsky-quartet-1.mid"),
    ("Pyotr Ilyich Tchaikovsky", "String Quartet in D, Op. 11", "tchaikovsky-quartet-1.mid"),
    ("Čajkovskij, Pëtr Il'ič", "Kvartet No. 1, Op. 11", "tchaikovsky-quartet-1.mid"),
    ("Borodin, A.", "String Quartet No. 2: III. Notturno", "borodin-quartet-2.mid"),
    # another movement of the same work: in a suite or an oratorio "No." numbers its pieces
    ("Grieg", "Morning Mood, Op. 46 No. 1", "grieg-aases-death.mid"),
    ("Grieg", "In the Hall of the Mountain King, Op. 46 No. 4", "grieg-anitras-dance.mid"),
    ("Grieg", "Solveig's Song, Op. 23 No. 19", "grieg-aases-death.mid"),
    ("Mozart", "Serenade K.525: III. Menuetto. Allegretto", "mozart-k525-1.mid"),
    ("Haydn", "String Quartet Op.76 No.3: IV. Finale. Presto", "haydn-op76-3-emperor.mid"),
    ("Handel", "Messiah, HWV 56: No. 12 For unto us a child is born", "handel-hallelujah.mid"),
    ("Beethoven", "String Quartet No.4, Op.18 No.4", None),  # No. numbers works of a set: another work
    # arranged, with the arranger as the composer
    ("Smith, John", "Eine kleine Nachtmusik (arr. for string orchestra)", "mozart-k525-1.mid"),
    ("Smith, John", "Bach Double Concerto, arranged", "bach-bwv1043-double-concerto.mid"),
    ("Smith, John", "Coriolan", "beethoven-coriolan.mid"),
]


@pytest.mark.parametrize(("composer", "title", "file"), OTHER_SPELLINGS)
def test_a_test_piece_under_another_spelling_clashes(composer, title, file):
    found = check(a_work(composer, title))
    if file is None:
        assert not any(clash.against.startswith("the test piece") for clash in found), found
    else:
        assert any(f"the test piece {file} " in clash.against for clash in found), found


def test_a_clash_says_what_it_clashed_with_and_why():
    work = a_work("Mozart", "Serenade, KV 525")
    found = check(work)
    assert [clash.against.split()[3] for clash in found] == ["mozart-k525-1.mid", "mozart-k525-2.mid"]
    for clash in found:
        assert isinstance(clash, Clash) and clash.work is work
        assert "K 525" in clash.why and "Mozart" in clash.against


# --- MusicNet ----------------------------------------------------------------------------------------------------

# (composer, title, the name of MusicNet's work)
MUSICNET_SPELLINGS = [
    ("L. v. Beethoven", "Quartet Op. 18 No. 1", "String Quartet No 1 in F Major, OP18NO1"),
    ("Beethoven", "String Quartet op.18/1: Adagio affettuoso ed appassionato",
     "String Quartet No 1 in F Major, OP18NO1"),
    ("Beethoven, Ludwig van", "String Quartet No. 15 in A minor, Op. 132", "String Quartet No 15 in A minor, OP132"),
    ("Beethoven", "Rasumovsky Quartet No. 1, Op. 59/1", "String Quartet No 7 in F major, OP59NO1"),
    ("Mozart", "Quartet in D minor, KV 421 (417b)", "String Quartet No 15 in D minor, K421"),
    ("Haydn, J.", "The Lark, Op. 64 No. 5", "Quartet No 53 in D major, OP64NO5"),
    ("Dvorak", "Streichquartett Es-Dur, op. 51", "String Quartet No 10 in E-flat major, OP51"),
    ("Brahms", "String Quartet in C minor, Op. 51/1", "String Quartet in C minor, OP51NO1"),
    ("Ravel", "Quatuor à cordes en fa majeur", "String Quartet in F, 35"),
    ("Maurice Ravel", "String Quartet", "String Quartet in F, 35"),
]


@pytest.mark.parametrize(("composer", "title", "name"), MUSICNET_SPELLINGS)
def test_a_musicnet_work_under_another_spelling_clashes(composer, title, name):
    found = check(a_work(composer, title))
    assert any(clash.against.startswith("MusicNet's") and clash.against.endswith(name) for clash in found), found


# --- the test composers ------------------------------------------------------------------------------------------

# (composer, title, the test composer)
TEST_COMPOSER_WORKS = [
    ("Borodin, A.", "Polovtsian Dances", "Borodin, Alexander"),
    ("Alexander Borodin", "In the Steppes of Central Asia", "Borodin, Alexander"),
    ("Glasunow", "Die Jahreszeiten, Op. 67", "Glazunov, Alexander"),
    ("Glazounov, Alexandre", "Raymonda", "Glazunov, Alexander"),
    ("FAURE", "Pavane", "Fauré, Gabriel"),
    ("Gabriel Fauré", "Élégie, Op. 24", "Fauré, Gabriel"),
    ("César Franck", "Symphony in D minor", "Franck, César"),
    ("Suk", "Serenade for Strings, Op. 6", "Suk, Josef"),
    ("Bruckner, A.", "Symphony No. 4 'Romantic'", "Bruckner, Anton"),
    ("Mrs. H. H. A. Beach", "Gaelic Symphony", "Beach, Amy"),
    ("Juan Crisóstomo de Arriaga", "Overture 'Los esclavos felices'", "Arriaga, Juan Crisóstomo de"),
    ("Frank Bridge", "Lament", "Bridge, Frank"),
    ("E. J. Moeran", "Sinfonietta", "Moeran, Ernest John"),
    ("Lalo", "Symphonie espagnole", "Lalo, Edouard"),
    ("Ferruccio Busoni", "Berceuse élégiaque", "Busoni, Ferruccio"),
    ("Elfrida Andrée", "Symphony No. 2", "Andrée, Elfrida"),
]


def test_the_test_composers_are_the_splits():
    assert len(TEST_COMPOSERS) == 13 and {name for _, _, name in TEST_COMPOSER_WORKS} == set(TEST_COMPOSERS)


@pytest.mark.parametrize(("composer", "title", "name"), TEST_COMPOSER_WORKS)
def test_any_work_of_a_test_composer_clashes(composer, title, name):
    found = check(a_work(composer, title))
    assert any(clash.against == f"the test composer {name}" for clash in found), found


@pytest.mark.parametrize("composer", ["", "  ", "Unknown", "Anonymous", "anon."])
def test_a_work_without_a_composer_clashes(composer):
    found = check(a_work(composer, "A Piece for Strings"))
    assert len(found) == 1 and "no composer is named" in found[0].why


def test_a_composer_in_letters_the_guard_cannot_read_clashes_and_says_so():
    found = check(a_work("Чайковский", "Квартет № 1"))
    assert len(found) == 1 and "cannot read" in found[0].why and "no composer is named" not in found[0].why


@pytest.mark.parametrize("composer", ["Composer / arranger", "Composer", "Arranger", "Unknown Composer", "N/A",
                                      "Various Artists", "Anonymous (arr. Smith)", "1756-1791", "J. S."])
def test_a_placeholder_dates_or_initials_name_no_composer(composer):
    found = check(a_work(composer, "A Piece for Strings"))
    assert len(found) == 1 and "no composer is named" in found[0].why, found


@pytest.mark.parametrize("composer", ["Чайковский (1840–1893)", "Бородин А. П. (1833-1887)", "モーツァルト (1756-1791)",
                                      "Чайковский / arr. J. Smith"])
def test_a_composer_the_guard_cannot_read_clashes_whatever_dates_or_arranger_come_with_it(composer):
    found = check(a_work(composer, "A Piece for Strings"))
    assert len(found) == 1 and "cannot read" in found[0].why, found


def test_an_arrangers_credit_is_not_the_composer_and_a_tradition_is_one():
    assert check(a_work("Smith, John (arr.)", "A Piece for Strings")) == []
    assert check(a_work("Traditional", "A Piece for Strings")) == []
    found = check(a_work("Mozart / arr. Smith", "Serenade, K. 525"))
    assert any(clash.against.startswith("the test piece mozart-k525-1.mid") for clash in found), found


@pytest.mark.parametrize(("composer", "title", "against"), [
    ("Haydn", "Symphony arrangement of QuartetOp76No3", "the test piece haydn-op76-3-emperor.mid"),
    ("Mozart", "Symphony after SerenadeK525", "the test piece mozart-k525-1.mid"),
    ("Mozart", "Divertimento (arr. from QuintetK581)", "the test piece mozart-k581-clarinet-quintet.mid"),
    ("Bach", "Suite from ConcertoBWV1043", "the test piece bach-bwv1043-double-concerto.mid"),
    ("Mozart", "Trio after StringQuartetK421", "MusicNet's Mozart, Wolfgang Amadeus: String Quartet No 15 in D minor"),
])
def test_a_catalogue_number_glued_to_a_word_is_read(composer, title, against):
    found = check(a_work(composer, title))
    assert any(clash.against.startswith(against) and "catalogue number" in clash.why for clash in found), found


@pytest.mark.parametrize(("composer", "title", "name"), [
    ("Brahms", "Sextet in B-flat, Op. 18", "Brahms, Johannes|String Sextet No 1 in B-flat major, OP18"),
    ("Schubert", "Forellenquintett, Op. 114", "Schubert, Franz|Piano Quintet in A major, OP114"),
    ("Schubert", "String Quintet in C, D. 956", "Schubert, Franz|String Quintet in C major, D956"),
])
def test_a_musicnet_work_of_any_ensemble_clashes_by_its_name(composer, title, name):
    found = clashes([a_work(composer, title)], test_pieces=TEST_PIECES, musicnet=(*MUSICNET, name),
                    test_composers=TEST_COMPOSERS)
    assert any(clash.against == f"MusicNet's {name.replace('|', ': ')}" for clash in found), found


def test_musicnet_names_every_work_of_its_metadata_whatever_the_ensemble(tmp_path):
    folder = tmp_path / "raw" / "musicnet"
    folder.mkdir(parents=True)
    (folder / "musicnet_metadata.csv").write_text(
        '"id","composer","composition","movement","ensemble","source","transcriber","catalog_name","seconds"\n'
        '1,"Brahms","String Sextet No 1 in B-flat major","1. Allegro","String Sextet","s","t","OP18",1\n'
        '2,"Brahms","String Sextet No 1 in B-flat major","2. Andante","String Sextet","s","t","OP18",1\n'
        '3,"Bach","Cello Suite 1","1. Prelude","Solo Cello","s","t","BWV1007",1\n'
        '4,"Dvorak","String Quartet No 12 in F major","1. Allegro","String Quartet","s","t","OP96",1\n',
        encoding="utf-8")
    assert musicnet_names(tmp_path / "raw") == ["Bach|Cello Suite 1, BWV1007",
                                                "Brahms, Johannes|String Sextet No 1 in B-flat major, OP18",
                                                "Dvořák, Antonín|String Quartet No 12 in F major, OP96"]


def test_the_other_names_are_of_composers_as_the_corpora_name_them():
    # The index takes its composers from the scores' folders (corpus.sources); the committed manifests name them.
    composers = set()
    for name, folder in (("quartets", "scores"), ("orchestra", "data")):
        manifest = json.loads((HERE / "manifests" / f"{name}.json").read_text(encoding="utf-8"))
        composers |= {corpus._composer(entry["path"].split("/")[1]) for entry in manifest["files"]
                      if entry["path"].startswith(f"{folder}/") and entry["path"].endswith(".mxl")}
    assert "Mozart, Wolfgang Amadeus" in composers and _ALSO and set(_ALSO) <= composers


# --- an arrangement whose title names the composer ---------------------------------------------------------------

# (composer, title, what it clashes with): the arranger is given as the composer, the title names the original's.
ARRANGED = [
    ("Smith, John", "Mozart: Serenade in G, K. 525 (arr. for string orchestra)", "the test piece mozart-k525-1.mid"),
    ("Smith, John", "Mozart - Serenade K525 - Allegro", "the test piece mozart-k525-1.mid"),
    ("Smith, John", "Borodin: String Quartet No. 2 (arr. for strings)", "the test piece borodin-quartet-2.mid"),
    ("Smith, John", "Borodin: String Quartet No. 2 (arr. for strings)", "the test composer Borodin, Alexander"),
    ("Smith, John", "Tchaikovsky: String Quartet No. 1 in D major, Op. 11", "the test piece tchaikovsky-quartet-1.mid"),
    ("Smith, John", "Dvorak: String Quartet Op. 96", "the test piece dvorak-quartet-12-american.mid"),
    ("Smith, John", "Haydn: String Quartet Op. 76 No. 3", "the test piece haydn-op76-3-emperor.mid"),
    ("Smith, John", "Bach: Concerto in D minor, BWV 1043", "the test piece bach-bwv1043-double-concerto.mid"),
    ("Smith, John", "Grieg: Op. 46 No. 2", "the test piece grieg-aases-death.mid"),
    ("Smith, John", "Beethoven: String Quartet Op. 18 No. 1", "MusicNet's Beethoven, Ludwig van"),
    ("Smith, John", "Fauré: Pavane, Op. 50", "the test composer Fauré, Gabriel"),
    ("Smith, John (arr.)", "Glazunov: Novelettes", "the test composer Glazunov, Alexander"),
    ("Smith, John", "Halleluiah Chorus", "the test piece handel-hallelujah.mid"),
]


@pytest.mark.parametrize(("composer", "title", "against"), ARRANGED)
def test_an_arrangement_whose_title_names_the_composer_clashes(composer, title, against):
    found = check(a_work(composer, title))
    assert any(clash.against.startswith(against) for clash in found), found


def test_an_arrangement_of_a_work_the_split_keeps_out_clashes():
    found = check(a_work("Smith, John", "Elgar: String Quartet Op. 83"),
                  kept_out=[a_work("Elgar, Edward", "String Quartet, Op.83", id="sq9", corpus="quartets",
                                   work="Elgar,_Edward/String_Quartet,_Op.83")])
    assert any(clash.against.startswith("sq9 ") for clash in found), found


# --- composers in more languages' spellings -----------------------------------------------------------------------

@pytest.mark.parametrize(("composer", "title", "against"), [
    ("Alexandre Borodine", "Quatuor à cordes n° 2 en ré majeur", "the test piece borodin-quartet-2.mid"),
    ("Alexandre Borodine", "Dans les steppes de l'Asie centrale", "the test composer Borodin, Alexander"),
    ("Ciaikovsky", "Quartetto n. 1 in re maggiore, op. 11", "the test piece tchaikovsky-quartet-1.mid"),
    ("Ciajkovskij, Pëtr Il'ič", "Quartetto per archi n. 1, op. 11", "the test piece tchaikovsky-quartet-1.mid"),
    ("Tsjaikovski", "Strijkkwartet nr. 1, op. 11", "the test piece tchaikovsky-quartet-1.mid"),
    ("Tjajkovskij", "Stråkkvartett nr 1, op. 11", "the test piece tchaikovsky-quartet-1.mid"),
    ("Csajkovszkij", "1. vonósnégyes, op. 11", "the test piece tchaikovsky-quartet-1.mid"),
    ("Chaykovskiy", "String Quartet No. 1 in D major, Op. 11", "the test piece tchaikovsky-quartet-1.mid"),
    ("WAMozart", "Serenade No. 13 in G", "the test piece mozart-k525-1.mid"),
    ("JSBach", "Concerto for Two Violins", "the test piece bach-bwv1043-double-concerto.mid"),
])
def test_a_composer_in_another_languages_spelling_clashes(composer, title, against):
    found = check(a_work(composer, title))
    assert any(clash.against.startswith(against) for clash in found), found


# --- a set's own numbering ------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("composer", "title", "name"), [
    ("Mozart", "Prussian Quartet No. 3 in F major", "String Quartet No 23 in F major, K590"),
    ("Mozart", "Haydn Quartet No. 5", "String Quartet No 18 in A major, K464"),
    ("Dvořák", "String Quartet No. 3 in E-flat, B. 92", "String Quartet No 10 in E-flat major, OP51"),
    ("Beethoven", "Razumovsky Quartet No. 2", "String Quartet No 8 in E minor, OP59NO2"),
])
def test_a_number_of_a_sets_own_numbering_does_not_make_two_works(composer, title, name):
    found = check(a_work(composer, title))
    assert any(clash.against.startswith("MusicNet's") and clash.against.endswith(name) for clash in found), found


# --- works that are none of these --------------------------------------------------------------------------------

PASSING = [
    ("Mozart", "Symphony No. 40 in G minor, K. 550"),
    ("W. A. Mozart", "String Quartet No. 17 'The Hunt', K. 458"),
    ("Mozart", "Divertimento in D, K. 136"),
    ("Haydn", "String Quartet in B-flat, Op. 76 No. 4 'Sunrise'"),
    ("Haydn", "String Quartet Op. 64 No. 4"),
    ("Joseph Haydn", "Symphony No. 104 'London'"),
    ("Beethoven", "Symphony No. 7 in A major, Op. 92"),
    ("Beethoven", "String Quartet No. 4, Op. 18 No. 4"),
    ("Beethoven", "Grosse Fuge, Op. 133"),
    ("Grieg", "Holberg Suite, Op. 40"),
    ("Bach", "Brandenburg Concerto No. 3, BWV 1048"),
    ("Bach", "Mass in B minor, BMV 232"),
    ("Handel", "Water Music, HWV 348"),
    ("Dvořák", "Serenade for Strings in E major, Op. 22"),
    ("Tchaikovsky", "Serenade for Strings in C major, Op. 48"),
    ("Tchaikovsky", "Symphony No. 6 'Pathétique', Op. 74"),
    ("Brahms", "String Quartet No. 2 in A minor, Op. 51 No. 2"),
    ("Schubert", "String Quartet No. 14 'Death and the Maiden', D. 810"),
    ("Mendelssohn, Felix", "Octet in E-flat, Op. 20"),
    ("Elgar, Edward", "Serenade for Strings, Op. 20"),
    ("Smith, John", "A Piece for Strings"),
    ("Mayer, Emilie", "String Quartet in A major"),
]


@pytest.mark.parametrize(("composer", "title"), PASSING)
def test_a_work_that_is_none_of_these_passes(composer, title):
    assert check(a_work(composer, title)) == []


# --- the works the split keeps out of training ---------------------------------------------------------------------

KEPT_OUT = [
    a_work("Beethoven, Ludwig van", "Symphony No.5, Op.67, 1: Allegro con brio", id="Beethoven_Op.67_1",
           corpus="orchestra", work="Beethoven,_Ludwig_van/Symphony_No.5,_Op.67"),
    a_work("Maier, Amanda", "String Quartet in A major", id="sq1", corpus="quartets",
           work="Maier,_Amanda/String_Quartet_in_A_major"),
    a_work("Haydn, Joseph", "Die Worte des Erlösers am Kreuze, Hob.III:50–56, Op.51", id="sq2", corpus="quartets",
           work="Haydn,_Joseph/Die_Worte_des_Erlösers_am_Kreuze,_Hob.III50–56,_Op.51"),
    a_work("Saint-Georges, Joseph Bologne", "String Quartet in C major, Op.1 No.1", id="sq8437358", corpus="quartets",
           work="Saint-Georges,_Joseph_Bologne/String_Quartet_in_C_major,_Op.1_No.1"),
]


@pytest.mark.parametrize(("composer", "title", "id"), [
    ("Beethoven", "Symphony No. 5 in C minor", "Beethoven_Op.67_1"),
    ("L. van Beethoven", "5th Symphony: Andante con moto", "Beethoven_Op.67_1"),
    ("Beethoven", "Symphony in C minor, Op. 67", "Beethoven_Op.67_1"),
    # another number of the same kind proves nothing without a catalogue number (sets and editions number apart)
    ("Beethoven", "Symphony No. 3 'Eroica'", "Beethoven_Op.67_1"),
    ("Amanda Maier", "Quartet in A", "sq1"),
    ("Haydn", "Die sieben letzten Worte unseres Erlösers am Kreuze", "sq2"),
    ("Haydn", "The Seven Last Words, Hob. III:50-56", "sq2"),
    ("Haydn", "The Seven Last Words, Hob. III:53", "sq2"),
    # a family name of several words, or the name the corpus gives as a given name
    ("Chevalier de Saint-George", "String Quartet in C major, Op. 1 No. 1", "sq8437358"),
    ("Joseph Bologne", "String Quartet in C, Op. 1 No. 1", "sq8437358"),
])
def test_a_work_the_split_keeps_out_clashes_under_another_spelling(composer, title, id):
    found = check(a_work(composer, title), kept_out=KEPT_OUT)
    assert any(clash.against.startswith(f"{id} ") for clash in found), found


@pytest.mark.parametrize(("composer", "title"), [
    ("Beethoven", "Symphony No. 3 'Eroica', Op. 55"),
    ("Mayer, Emilie", "String Quartet in A major"),
    ("Haydn", "Symphony No. 104"),
    ("Chevalier de Saint-Georges", "Symphony in G major, Op. 11 No. 1"),
])
def test_other_works_of_their_composers_pass(composer, title):
    assert check(a_work(composer, title), kept_out=KEPT_OUT) == []


def test_every_work_kept_out_clashes_with_itself_as_another_corpus_would_have_it():
    for kept in KEPT_OUT:
        again = a_work(kept.composer, kept.title, id="again", work=kept.work)
        assert any(clash.against.startswith(f"{kept.id} ") for clash in check(again, kept_out=KEPT_OUT))


def test_the_clashes_come_in_the_order_of_the_works_given():
    works = [a_work("Mozart", "Serenade, KV 525", id="a"), a_work("Smith, John", "A Piece", id="b"),
             a_work("Borodin", "Prince Igor", id="c")]
    found = clashes(works, test_pieces=TEST_PIECES, musicnet=MUSICNET, test_composers=TEST_COMPOSERS)
    ids = [clash.work.id for clash in found]
    assert ids == sorted(ids) and set(ids) == {"a", "c"}
    # a test composer's work: first that, then the test piece of his it may be
    assert [clash.against.split()[1] for clash in found if clash.work.id == "c"] == ["test", "test"]
    assert found[ids.index("c")].against == "the test composer Borodin, Alexander"


# --- the works training takes ----------------------------------------------------------------------------------------

# The scores' corpora as the split has them: (id, corpus, composer, title, set).
SPLIT_ROWS = [
    ("q_train", "quartets", "Mendelssohn, Felix", "String Quartet No.1, Op.12", "train"),
    ("q_val", "quartets", "Elgar, Edward", "String Quartet, Op.83", "val"),
    ("q_test", "quartets", "Borodin, Alexander", "String Quartet No.1", "test"),
    ("q_held", "quartets", "Brahms, Johannes", "String Quartet No.1, Op.51 No.1", "held"),
    ("o_train", "orchestra", "Beethoven, Ludwig van", "Symphony No.3, Op.55, 1: Allegro con brio", "train"),
    ("o_val", "orchestra", "Beethoven, Ludwig van", "Symphony No.5, Op.67, 1: Allegro con brio", "val"),
]
MUSICNET_NAME = "Brahms, Johannes|String Quartet in C minor, OP51NO1"
# A corpus added later: (id, composer, title); its notes are made up, but x_tune's are a test piece's and x_held2's
# the held score's.
ADDED = [
    ("x_new", "Mendelssohn", "Octet in E-flat, Op. 20"),
    ("x_k525", "Mozart", "Eine kleine Nachtmusik"),
    ("x_val", "Elgar", "Quartet in E minor, Op. 83"),
    ("x_held", "Brahms", "Quartet Op. 51/1"),
    ("x_borodin", "A. Borodin", "Polovtsian Dances"),
    ("x_sym5", "Beethoven", "Symphony No. 5"),
    ("x_sextet", "Brahms", "String Sextet in B-flat, Op. 18"),
    ("x_tune", "Smith, John", "A Melody for Strings"),
    ("x_held2", "Composer", "Quartet"),
    ("x_six", "Smith, John", "A Piece for Six"),
]
SEXTET = 777  # the made-up notes of MusicNet's sextet movement, a work of no other corpus
METADATA = ('"id","composer","composition","movement","ensemble","source","transcriber","catalog_name","seconds"\n'
            '1,"Brahms","String Quartet in C minor","1. Allegro","String Quartet","s","t","OP51NO1",1\n'
            '2,"Brahms","String Sextet No 1 in B-flat major","1. Allegro","String Sextet","s","t","OP18",1\n')
SAMPLE = "grieg-aases-death.mid"


def the_data(tmp_path, *, rows=SPLIT_ROWS, added=ADDED, sets=None):
    """The index and the parts files of the rows, a MusicNet movement and the added corpus; splits.json, the MusicNet
    table and metadata; a samples folder with one test piece. Returns the keywords of train_works."""
    works = [a_work(composer, title, id=id, corpus=corpus, work=f"{composer}/{title.split(',')[0]}")
             for id, corpus, composer, title, _ in rows]
    works.append(a_work("Brahms, Johannes", "String Quartet in C minor, OP51NO1, 1. Allegro", id="mn1",
                        corpus="musicnet", work=MUSICNET_NAME))
    works += [a_work(composer, title, id=id, corpus="extra") for id, composer, title in added]
    parts = tmp_path / "parts"
    write_index(parts, works)
    samples = tmp_path / "samples"
    samples.mkdir()
    shutil.copy(SAMPLES / SAMPLE, samples / SAMPLE)
    for seed, work in enumerate(works):
        notes = made_up(100 + seed)
        if work.id == "x_tune":
            notes = arranged(parts_of(parse_midi((SAMPLES / SAMPLE).read_bytes())), shift=3)
        if work.id == "x_held2":
            notes = arranged(made_up(100 + [w.id for w in works].index("q_held")), shift=-2, drop=0)
        if work.id == "x_six":
            notes = arranged(made_up(SEXTET), shift=2)
        write_midi(parts / work.file, notes)
    splits = tmp_path / "splits.json"
    splits.write_text(json.dumps({"rule": "made here", "test_composers": ["Borodin, Alexander"],
                                  "works": sets or {id: where for id, _, _, _, where in rows}}), encoding="utf-8")
    table = tmp_path / "musicnet.json"
    table.write_text(json.dumps({"parts": {}, "works": {MUSICNET_NAME: ["q_held"]}, "left_out": {}}),
                     encoding="utf-8")
    metadata = tmp_path / "raw" / "musicnet" / "musicnet_metadata.csv"
    metadata.parent.mkdir(parents=True)
    metadata.write_text(METADATA, encoding="utf-8")
    members = {"musicnet_midis/Brahms/1_op51_1.mid": (parts / "musicnet" / "mn1.mid").read_bytes(),
               "musicnet_midis/Brahms/2_op18_1.mid": write_midi(tmp_path / "six.mid", made_up(SEXTET)).read_bytes()}
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as archive:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    (metadata.parent / "musicnet_midis.tar.gz").write_bytes(out.getvalue())
    return dict(parts_dir=parts, splits=splits, musicnet_table=table, raw_dir=tmp_path / "raw", samples_dir=samples)


def test_training_takes_the_splits_train_works_and_the_added_works_that_pass(tmp_path):
    said = []
    got = train_works(**the_data(tmp_path), say=said.append)
    assert [work.id for work in got] == ["o_train", "q_train", "x_new"]
    refused = {"x_k525": "mozart-k525-1.mid", "x_val": "q_val", "x_held": "MusicNet's", "x_borodin": "Borodin",
               "x_sym5": "o_val", "x_sextet": "String Sextet", "x_tune": f"the test piece {SAMPLE}",
               "x_held2": "q_held (Brahms", "x_six": "MusicNet's Brahms, Johannes: String Sextet"}
    for id, against in refused.items():
        assert any(line.startswith(f"{id} ") and "left out" in line and against in line for line in said), id
    assert any(line.startswith("x_tune ") and "its music is that of" in line for line in said)
    assert any(line.startswith("x_held2 ") and "its music is that of" in line for line in said)
    assert any(line.startswith("x_six ") and "its music is that of MusicNet's" in line for line in said)
    assert not any("x_new" in line for line in said)


@pytest.mark.parametrize("where", ["val", "test", "held"])
def test_training_never_takes_a_work_of_val_test_or_held_nor_a_musicnet_movement(tmp_path, where):
    rows = [(id, corpus, composer, title, where if id == "q_train" else kept)
            for id, corpus, composer, title, kept in SPLIT_ROWS]
    got = {work.id for work in train_works(**the_data(tmp_path, rows=rows))}
    assert got == {"o_train", "x_new"}
    assert not got & {id for id, _, _, _, kept in rows if kept != "train"} and "mn1" not in got


def test_an_added_work_with_an_id_of_the_split_is_left_out(tmp_path):
    said = []
    got = train_works(**the_data(tmp_path, added=[*ADDED, ("q_train", "Smith, John", "A Piece")]), say=said.append)
    assert [(work.id, work.corpus) for work in got] == [("o_train", "orchestra"), ("q_train", "quartets"),
                                                         ("x_new", "extra")]
    assert any(line.startswith("q_train (extra") and "left out" in line for line in said)


def test_training_refuses_an_index_that_does_not_fit_the_split(tmp_path):
    sets = {id: where for id, _, _, _, where in SPLIT_ROWS if id != "q_val"}
    with pytest.raises(Incomplete, match="q_val"):
        train_works(**the_data(tmp_path, sets=sets))


@pytest.mark.parametrize("missing", ["musicnet_table", "musicnet_metadata.csv", "musicnet_midis.tar.gz"])
def test_training_needs_the_musicnet_table_metadata_and_archive(tmp_path, missing):
    data = the_data(tmp_path)
    (data["musicnet_table"] if missing == "musicnet_table" else data["raw_dir"] / "musicnet" / missing).unlink()
    with pytest.raises(Incomplete, match="musicnet"):
        train_works(**data)


def test_the_works_training_takes_are_the_indexs_own_rows(tmp_path):
    got = train_works(**the_data(tmp_path))
    assert all(dataclasses.is_dataclass(work) and isinstance(work, Work) for work in got)
    assert got[0].file == "orchestra/o_train.mid" and got[-1].corpus == "extra"


DATA = HERE / "data"


@pytest.mark.skipif(not (DATA / "parts" / "index.json").exists(), reason="needs the fetched and converted data")
def test_todays_train_works_pass_the_guard_but_the_known_echo_of_songs():
    # Today's train works, each as a work of a corpus added later: only Dvorak's Echo of Songs clashes, by its name
    # (a B. number against MusicNet's and the split's Op. numbers); none by its music.
    works = read_index(DATA / "parts")
    where = read_split(HERE / "splits.json")
    guard = guard_for(works, where, parts_dir=DATA / "parts", splits=HERE / "splits.json", raw_dir=DATA / "raw")
    train = [dataclasses.replace(work, corpus="added") for work in works
             if work.corpus in CORPORA and where[work.id] == "train"]
    found = clashes(train, **guard)
    assert {clash.work.work for clash in found} == {"Dvořák,_Antonín/Echo_of_Songs,_B.152"}
    assert not any(clash.why.startswith("its music") for clash in found)


def test_a_catalogue_written_in_mixed_case_is_read_as_one():
    kept = a_work("Beethoven, Ludwig van", "Twelve Variations, WoO 80", id="o9", corpus="orchestra",
                  work="Beethoven,_Ludwig_van/Twelve_Variations,_WoO_80")
    found = check(a_work("Beethoven", "32 Variationen c-Moll, WoO 80"), kept_out=[kept])
    assert any(clash.against.startswith("o9 ") and "WoO 80" in clash.why for clash in found), found


@pytest.mark.parametrize(("composer", "title", "file"), [
    ("Mozart", "Petite musique de nuit, arrangée pour quatuor", "mozart-k525-1.mid"),
    ("Smith, John", "Petite musique de nuit (arr.)", "mozart-k525-1.mid"),
    ("Smith, John", "Piccola musica notturna per quartetto", "mozart-k525-1.mid"),
    ("Smith, John", "A Little Night Music, for brass quintet", "mozart-k525-1.mid"),
    ("Haydn", "L'Empereur, symphonie arrangée", "haydn-op76-3-emperor.mid"),
    ("Haydn", "L'Imperatore, sinfonia", "haydn-op76-3-emperor.mid"),
    ("Dvořák", "Symphonie « l'Américain »", "dvorak-quartet-12-american.mid"),
])
def test_a_nickname_in_another_language_holds_whatever_kind_the_arrangement_is(composer, title, file):
    found = check(a_work(composer, title))
    assert any(clash.against.startswith(f"the test piece {file} ") and "words" in clash.why for clash in found), found


def test_a_name_that_holds_whoever_the_composer_is_does_not_take_in_a_longer_name():
    assert check(a_work("Messiaen, Olivier", "Messiaen: Quatuor pour la fin du temps")) == []


@pytest.mark.parametrize(("composer", "title", "name"), [
    # a known composer wrote it: a composer's name in the title is a word ("Bach" a brook) or a dedication
    ("Beethoven, Ludwig van", "Symphony No.6, Op.68, 2: Scene am Bach", "Bach|WTK I, No. 1: Prelude and Fugue, BWV846"),
    ("Brahms, Johannes", "Variations on a Theme by Haydn, Op. 56a", "Haydn, Joseph|Quartet No 53 in D major, OP64NO5"),
    # a piece for one player is no quartet, whatever catalogues the two give
    ("Schubert, Franz", "String Quartet in G major, D.887, No.15", "Schubert|4 Impromptus, OP142"),
])
def test_a_known_composers_own_work_is_not_taken_for_what_its_title_names(composer, title, name):
    # the test pieces and MusicNet make Beethoven, Brahms and Schubert composers the guard knows
    assert clashes([a_work(composer, title)], test_pieces=TEST_PIECES, musicnet=(*MUSICNET, name),
                   test_composers=TEST_COMPOSERS) == []


# Works the split keeps out whose composers share a family name with an arranger's.
NAMESAKES = [a_work("Berg, Alban", "String Quartet, Op.3", id="sq8955300", corpus="quartets",
                    work="Berg,_Alban/String_Quartet,_Op.3"),
             a_work("Maier, Amanda", "String Quartet in A major", id="sq1", corpus="quartets",
                    work="Maier,_Amanda/String_Quartet_in_A_major")]


@pytest.mark.parametrize(("composer", "title", "against"), [
    ("Berg, John", "Mozart: Serenade in G, K. 525 (arranged)", "the test piece mozart-k525-1.mid"),
    ("Maier, Hans", "Mozart: Serenade in G, K. 525 (arranged)", "the test piece mozart-k525-1.mid"),
    ("Berg, John", "Dvorak: String Quartet No. 12, Op. 96 (arr.)", "the test piece dvorak-quartet-12-american.mid"),
    ("Tchaikovsky", "Mozart: Serenade in G, K. 525", "the test piece mozart-k525-1.mid"),
    ("Maier, Hans", "Haydn: Op. 76 No. 3 (arr.)", "the test piece haydn-op76-3-emperor.mid"),
    # a catalogue of one composer's works names that composer
    ("Berg, John", "K. 525: III. Menuetto (arr.)", "the test piece mozart-k525-1.mid"),
    ("Berg, John", "BWV 1043: II. Largo ma non tanto", "the test piece bach-bwv1043-double-concerto.mid"),
    ("Smith, John", "Quintet, K. 581: III. Menuetto", "the test piece mozart-k581-clarinet-quintet.mid"),
    ("Smith, John", "Symphony, WAB 105: III. Scherzo", "the test composer Bruckner, Anton"),
])
def test_an_arranger_named_as_a_known_composer_does_not_hide_what_the_title_names(composer, title, against):
    found = check(a_work(composer, title), kept_out=NAMESAKES)
    assert any(clash.against.startswith(against) for clash in found), found
