"""The guard's decisive layer: a work whose notes are a protected work's clashes whatever it is called. On the test
pieces of samples/ (in the repository) and on works made up here; no fetched data."""

import dataclasses
import json
from pathlib import Path

import pytest

from lab.corpus import Work
from lab.guard import SAME_LEAST, TEST_PIECES, _line, clashes, music, phrases
from music_helpers import arranged, lumped, made_up, parts_of, played, write_midi
from strings_separator.midi_io import parse_midi

RESEARCH = Path(__file__).resolve().parents[1]
SAMPLES = RESEARCH.parent / "samples"
TEST_COMPOSERS = tuple(json.loads((RESEARCH / "splits.json").read_text(encoding="utf-8"))["test_composers"])
MUSICNET = tuple(json.loads((RESEARCH / "tables" / "musicnet.json").read_text(encoding="utf-8"))["works"])


def a_work(composer, title, file, *, id="x1", corpus="added") -> Work:
    return Work(id=id, corpus=corpus, composer=composer, work=f"{composer}/{title}", title=title, file=str(file),
                parts={}, notes={}, tempo_stated=True, left_out={}, flags=())


def read(work: Work):
    """A work's notes, or None when its file cannot be read (as the training side reads them)."""
    try:
        return parse_midi(Path(work.file).read_bytes())
    except ValueError:
        return None


# Works of test composers for whom the repository has no file: made up, as the split's test works would be.
KEPT = {"faure": ("Fauré, Gabriel", "Pavane, Op. 50", 11), "franck": ("Franck, César", "String Quartet", 12),
        "bruckner": ("Bruckner, Anton", "Symphony No.5, WAB.105", 13)}


@pytest.fixture(scope="module")
def protected(tmp_path_factory):
    """The test pieces and three made-up kept-out works, their files and the music the guard compares with."""
    folder = tmp_path_factory.mktemp("kept")
    files = {path.stem: path for path in sorted(SAMPLES.glob("*.mid"))}
    labels = {path.stem: f"the test piece {path.name}" for path in files.values()}
    for key, (composer, title, seed) in KEPT.items():
        files[key] = write_midi(folder / f"{key}.mid", made_up(seed))
        labels[key] = f"sq_{key} ({composer}: {title}), which the split keeps out of training"
    docs = {key: parse_midi(path.read_bytes()) for key, path in files.items()}
    return docs, labels, music([(labels[key], doc) for key, doc in docs.items()])


def check(work, protected):
    return clashes([work], test_pieces=TEST_PIECES, musicnet=MUSICNET, test_composers=TEST_COMPOSERS,
                   music=protected[2], notes=read)


# The spellings a real corpus gives that names alone let through: (composer, title, whose notes it carries).
LEAKS = [
    # a placeholder, or a composer written in letters the guard cannot read
    ("Composer / arranger", "Serenade", "mozart-k525-1"),
    ("Composer", "Quartet", "haydn-op76-3-emperor"),
    ("Arranger", "Concerto", "bach-bwv1043-double-concerto"),
    ("Unknown Composer", "Overture", "beethoven-coriolan"),
    ("N/A", "Suite", "grieg-aases-death"),
    ("Various Artists", "Chorus", "handel-hallelujah"),
    ("Anonymous (arr. Smith)", "Quintet", "mozart-k581-clarinet-quintet"),
    ("Чайковский (1840–1893)", "Квартет", "tchaikovsky-quartet-1"),
    ("Бородин А. П. (1833-1887)", "Ноктюрн", "borodin-quartet-2"),
    ("モーツァルト (1756-1791)", "セレナーデ", "mozart-k525-2"),
    ("Чайковский / arr. J. Smith", "Andante", "tchaikovsky-quartet-1"),
    # misspelt, mis-decoded, transliterated
    ("Tchaikovksy", "String Quartet No. 1", "tchaikovsky-quartet-1"),
    ("Tchiakovsky", "Quartet in D", "tchaikovsky-quartet-1"),
    ("Bethoven", "Overture in C minor", "beethoven-coriolan"),
    ("Dvorack", "String Quartet in F", "dvorak-quartet-12-american"),
    ("Beeth.", "Overture", "beethoven-coriolan"),
    ("DvoÅ™Ã¡k, AntonÃ­n", "String Quartet", "dvorak-quartet-12-american"),
    ("FaurÃ©, Gabriel", "Pavane", "faure"),
    ("HÃ¤ndel", "Chorus", "handel-hallelujah"),
    ("Dvo?ák", "Quartet", "dvorak-quartet-12-american"),
    ("Motsart", "Serenada", "mozart-k525-1"),
    ("Gaydn", "Kvartet", "haydn-op76-3-emperor"),
    ("Bakh", "Kontsert", "bach-bwv1043-double-concerto"),
    ("Grig", "Tanets Anitry", "grieg-anitras-dance"),
    ("Gendel", "Allilujya", "handel-hallelujah"),
    ("Betkhoven", "Uvertyura", "beethoven-coriolan"),
    ("Brukner", "Simfoniya", "bruckner"),
    ("Fore", "Pavana", "faure"),
    ("Frank, Sezar", "Kvartet", "franck"),
    ("Bich", "Konzert", "bach-bwv1043-double-concerto"),
    ("Betoven", "Overture", "beethoven-coriolan"),
    ("Ceaikovski", "Cvartet", "tchaikovsky-quartet-1"),
    ("Tšaikovski", "Jousikvartetto", "tchaikovsky-quartet-1"),
    ("Mōtsaruto", "Serenade", "mozart-k525-2"),
    ("Dovoruzāku", "Gengaku shijūsōkyoku", "dvorak-quartet-12-american"),
    # an arranger's credit, a title in another language that does not name the composer
    ("Smith, John", "Alléluia du Messie", "handel-hallelujah"),
    ("Smith, John", "Pequeña música nocturna", "mozart-k525-1"),
    ("Smith, John", "Kleine Nachtmuziek", "mozart-k525-2"),
    ("Smith, John", "Mała nocna muzyka", "mozart-k525-1"),
    ("Smith, John", "Malá noční hudba", "mozart-k525-2"),
    ("Smith, John", "En liten nattmusik", "mozart-k525-1"),
    ("Smith, John", "Keizerkwartet", "haydn-op76-3-emperor"),
    ("Smith, John", "Kwartet amerykański", "dvorak-quartet-12-american"),
    ("Smith, John", "Serenade (arr. for brass)", "mozart-k525-2"),
    ("Smith, John", "Åses död", "grieg-aases-death"),
    ("Smith, John", "Danse d'Anitra", "grieg-anitras-dance"),
    ("Smith, John", "Concerto pour deux violons", "bach-bwv1043-double-concerto"),
    ("Smith, John", "Ouverture de Coriolan", "beethoven-coriolan"),
    ("Smith, John", "Quintette avec clarinette", "mozart-k581-clarinet-quintet"),
    ("Smith, John", "Notturno", "borodin-quartet-2"),
    ("Smith, John", "Andante cantabile", "tchaikovsky-quartet-1"),
    ("Smith, John", "Lento", "dvorak-quartet-12-american"),
]


def test_the_leaks_are_fifty_two():
    assert len(LEAKS) == 52 and len({(composer, title) for composer, title, _ in LEAKS}) == 52


@pytest.mark.parametrize("case", range(len(LEAKS)), ids=lambda case: f"{LEAKS[case][0]}-{LEAKS[case][2]}")
def test_a_protected_works_notes_clash_whatever_the_work_is_called(case, protected, tmp_path):
    composer, title, source = LEAKS[case]
    docs, labels, _ = protected
    parts = parts_of(docs[source])
    shift = (2, -3, 5, -1, 4)[case % 5]
    changed = (arranged(parts, shift=shift, drop=0, stretch=2) if case % 2 and len(parts) > 1
               else arranged(parts, shift=shift, double=len(parts) - 1))
    work = a_work(composer, title, write_midi(tmp_path / "arranged.mid", changed, ppq=480 * (1 + case % 2)))
    found = check(work, protected)
    assert any(clash.against == labels[source] and clash.why.startswith("its music is that of")
               for clash in found), found


@pytest.mark.parametrize(("composer", "title", "against"), [
    ("Mozart", "Serenade K. 525", "the test piece mozart-k525-1.mid"),
    ("Haydn", "Emperor Quartet", "the test piece haydn-op76-3-emperor.mid"),
    ("Bach", "Concerto for Two Violins, BWV 1043", "the test piece bach-bwv1043-double-concerto.mid"),
])
def test_other_music_under_a_protected_name_clashes_by_the_name_alone(composer, title, against, protected, tmp_path):
    work = a_work(composer, title, write_midi(tmp_path / "other.mid", made_up(99)))
    found = check(work, protected)
    assert any(clash.against.startswith(against) for clash in found), found
    assert not any(clash.why.startswith("its music") for clash in found), found


def test_music_no_one_protected_passes(protected, tmp_path):
    for seed in (21, 22, 23):
        work = a_work("Smith, John", f"Suite No. {seed}", write_midi(tmp_path / f"{seed}.mid", made_up(seed)))
        assert check(work, protected) == []


def test_a_work_whose_notes_cannot_be_read_is_judged_by_its_names(protected, tmp_path):
    broken = tmp_path / "broken.mid"
    broken.write_bytes(b"not a MIDI file")
    assert check(a_work("Smith, John", "A Piece", broken), protected) == []
    found = check(a_work("Mozart", "Eine kleine Nachtmusik", broken), protected)
    assert found and not any(clash.why.startswith("its music") for clash in found)


# --- the phrases ----------------------------------------------------------------------------------------------------


def doc_of(tmp_path, parts, name="a.mid", ppq=480):
    return parse_midi(write_midi(tmp_path / name, parts, ppq=ppq).read_bytes())


def test_phrases_do_not_change_with_key_tempo_or_octave(tmp_path):
    parts = made_up(5, parts=1)
    same = phrases(doc_of(tmp_path, parts))
    assert len(same) > 100
    assert phrases(doc_of(tmp_path, arranged(parts, shift=-5, stretch=3), "b.mid", ppq=960)) == same
    assert phrases(doc_of(tmp_path, arranged(parts, shift=12), "c.mid")) == same
    assert phrases(doc_of(tmp_path, made_up(6, parts=1), "d.mid")) != same


def test_a_held_note_hides_what_starts_under_it_but_a_hands_legato_and_spread_chord_do_not():
    # (start, end, pitch) in seconds
    held = [(0.0, 2.0, 72), (0.25, 0.5, 60), (0.5, 0.75, 62), (1.0, 1.25, 64), (2.0, 3.0, 74)]
    assert _line(held, 1) == [72, 74] and _line(held, -1) == [72, 60, 62, 64, 74]
    legato = [(0.0, 0.7, 72), (0.5, 1.2, 69), (1.0, 1.5, 65), (1.45, 2.0, 62)]  # each held 0.05-0.2 s into the next
    assert _line(legato, 1) == [72, 69, 65, 62]
    spread = [(0.0, 1.0, 60), (0.002, 1.0, 64), (0.004, 1.0, 67), (1.0, 2.0, 72), (1.003, 2.0, 55)]
    assert _line(spread, 1) == [67, 72] and _line(spread, -1) == [60, 55]


def test_a_work_with_too_few_phrases_is_not_matched_by_its_notes(tmp_path):
    parts = made_up(7, parts=1)
    heard = music([("the made-up work", doc_of(tmp_path, parts))])
    short = [part[:SAME_LEAST // 2] for part in parts]
    work = a_work("Smith, John", "A Short Piece", write_midi(tmp_path / "short.mid", short))
    assert clashes([work], test_pieces=(), musicnet=(), test_composers=(), music=heard, notes=read) == []
    whole = a_work("Smith, John", "A Piece", write_midi(tmp_path / "whole.mid", arranged(parts, shift=3)))
    assert clashes([whole], test_pieces=(), musicnet=(), test_composers=(), music=heard, notes=read)


def test_phrases_most_works_share_tell_no_work_apart(tmp_path):
    # twelve made-up works that all hold one long passage, and a thirteenth with it: the passage is common
    figure = made_up(500, parts=1)[0]
    docs = [doc_of(tmp_path, [figure, *made_up(30 + n, parts=1)], f"{n}.mid") for n in range(12)]
    heard = music([("the work with the figure", docs[0])], reference=docs[1:])
    work = a_work("Smith, John", "Figures", write_midi(tmp_path / "fig.mid", [figure, *made_up(77, parts=1)]))
    assert clashes([work], test_pieces=(), musicnet=(), test_composers=(), music=heard, notes=read) == []
    alone = music([("the work with the figure", docs[0])])
    assert clashes([work], test_pieces=(), musicnet=(), test_composers=(), music=alone, notes=read)


def test_the_same_notes_give_the_same_phrases_every_time(tmp_path):
    doc = doc_of(tmp_path, made_up(8))
    assert phrases(doc) == phrases(dataclasses.replace(doc))
    assert all(isinstance(phrase, int) for phrase in phrases(doc))


# --- played by hand -------------------------------------------------------------------------------------------------


def as_played(doc, how, seed=3):
    """A file's notes as a hand plays them, with its ppq and first tempo: its parts apart with onsets 20 ms astray
    and legato overlaps of up to a quarter second, or all its parts in one track with onsets 3 ms astray."""
    tempo = doc.tempo.changes[0][1]
    parts = parts_of(doc)
    if how == "parts":
        return played(parts, ppq=doc.ppq, tempo=tempo, noise=20, overlap=250, seed=seed), tempo
    return lumped(parts, ppq=doc.ppq, tempo=tempo, jitter=3, seed=seed), tempo


@pytest.mark.parametrize(("source", "how"), [
    ("grieg-aases-death", "parts"), ("bach-bwv1043-double-concerto", "parts"), ("haydn-op76-3-emperor", "parts"),
    ("mozart-k525-2", "lumped"), ("dvorak-quartet-12-american", "lumped"), ("faure", "lumped"),
])
def test_a_protected_piece_played_by_hand_clashes_by_its_music(source, how, protected, tmp_path):
    docs, labels, _ = protected
    notes, tempo = as_played(docs[source], how)
    work = a_work("Smith, John", "A Piece for Strings",
                  write_midi(tmp_path / "played.mid", notes, ppq=docs[source].ppq, tempo=tempo))
    found = check(work, protected)
    assert any(clash.against == labels[source] and clash.why.startswith("its music is that of")
               for clash in found), found


@pytest.mark.parametrize("piece", ["mozart-k525-1", "grieg-aases-death", "dvorak-quartet-12-american",
                                   "borodin-quartet-2", "handel-hallelujah"])
def test_a_test_pieces_own_human_sketch_clashes_with_it_by_its_music(piece, protected):
    docs, labels, _ = protected
    work = a_work("Smith, John", "A Sketch", SAMPLES / "sketches" / f"{piece}.human.mid")
    found = check(work, protected)
    assert any(clash.against == labels[piece] and clash.why.startswith("its music") for clash in found), found


def test_music_no_one_protected_passes_played_by_hand_too(protected, tmp_path):
    for seed in (41, 42):
        for how in ("parts", "lumped"):
            notes = (played(made_up(seed), ppq=480, tempo=500_000, noise=40, overlap=250, seed=seed) if how == "parts"
                     else lumped(made_up(seed), ppq=480, tempo=500_000, jitter=3, seed=seed))
            work = a_work("Smith, John", f"Suite No. {seed}", write_midi(tmp_path / f"{seed}{how}.mid", notes))
            assert check(work, protected) == [], (seed, how)


def test_a_short_excerpt_of_a_protected_piece_clashes(protected, tmp_path):
    docs, labels, _ = protected
    tune = sorted(parts_of(docs["mozart-k525-1"])[0])[:26]  # its first violin's opening: fewer than 20 phrases
    excerpt = write_midi(tmp_path / "excerpt.mid", [tune], ppq=docs["mozart-k525-1"].ppq)
    work = a_work("Smith, John", "An Excerpt", excerpt)
    found = check(work, protected)
    assert any(clash.against == labels["mozart-k525-1"] and "only" in clash.why for clash in found), found
    short = a_work("Smith, John", "A Short Piece", write_midi(tmp_path / "short.mid", [made_up(51, parts=1)[0][:26]]))
    assert check(short, protected) == []


def test_music_without_a_way_to_read_the_notes_is_refused_plainly(protected):
    with pytest.raises(TypeError, match="notes"):
        clashes([a_work("Smith, John", "A Piece", "x.mid")], test_pieces=(), musicnet=(), test_composers=(),
                music=protected[2])
