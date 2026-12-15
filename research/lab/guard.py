"""Whether a work may be trained on: the check a corpus added later passes before a note of it trains.

The network must never have seen a work it is measured on. A work clashes when it may be, under any spelling:

- a test piece of the program (`TEST_PIECES`, the files of `samples/`);
- a work of MusicNet, which public research tests on (named as in `tables/musicnet.json`: "<composer>|<work>");
- any work of a test composer (the split's `test_composers`: every work of theirs is in the test set);
- a work the split keeps out of training (`kept_out`: its works of val, test and held).

When in doubt it clashes: a false clash costs one work of training data, a missed one makes the test numbers
worthless.

It looks twice. The decisive look is at the music (`music`, `phrases`): a work whose notes are largely those of a
protected file clashes whatever it is called, under any composer, arranger, title or spelling; it is what catches the
spellings no list holds. The first look is at the names, which also judges a work whose notes cannot be read, and
a work that is another version of a protected one without sharing its notes (another movement of the same work).

**The music.** Each track with notes, and all of them as one track, is read as two lines, its tune and its bass
(`_line`): onsets within TOGETHER (50 ms) of each other are one, of its highest (lowest) note, and an onset is left
out under a note taken before that still sounds above (below) it more than LEGATO (0.3 s) after it began, as a tune
held over an accompaniment does (a shorter overlap is a hand's legato). A line becomes intervals, and a phrase is
PHRASE of them; so key, tempo, octave, timing by hand and the parts kept, apart or lumped, change a file's phrases
little. Phrases most files hold (scales, repeated notes) are left out (`COMMON_SHARE`). Two files are the same music
when they share at least SAME_LEAST phrases that make at least SAME_SHARE of either's (so a movement is found in a
whole work, and a whole work in a movement); a work too short for that, when at least SHORT_LEAST of its phrases,
SHORT_SHARE of them all, are one file's. These numbers were set on the corpora of the split and on versions of them
played by hand. Every protected file (the test pieces, MusicNet's recordings, the split's kept-out works) shares at
least 0.106 of its phrases with its versions: its parts with onsets 40 ms astray (standard deviation) and legato
overlaps of up to 0.25 s (0.195 at 30 ms, 0.362 at 20 ms), all its parts in one track (0.366), the test pieces' one-
track and played sketches (0.691), MusicNet's movements against the held scores of the same works (0.200). No train
work shares more than 0.046 with any protected file as it is, or 0.049 played so: SAME_SHARE is about 1.6 times
that, and below the least a protected file shares with its versions. Of the protected files' half-minute
excerpts too short for the first rule, every one with five phrases or more meets the second; no train work's does
(at most 4 shared phrases).

**The names.** A work that names no composer, or one written in letters the guard cannot read, clashes, since it
cannot be told from a test composer's. Placeholders ("Composer", "Unknown", "N/A", "Various Artists"), an
arranger's credit ("(arr. Smith)"), dates and initials are not names.

Composers are compared by their family names in one plain spelling (`_spelled`): no accents, case or punctuation,
the names in any order ("Mozart, W.A.", "Wolfgang Amadeus Mozart", "MozartWA", "WAMozart"), and the
transliterations of several languages folded together (Tchaikovsky, Tschaikowsky, Chaikovsky, Čajkovskij,
Ciaikovsky, Tsjaikovski, Csajkovszkij; Glazunov and Glasunow; Händel and Haendel; Dvořák and Dworzak). A work is
by a known composer when one word of the known family name (`_family`, with the other names a corpus hides among
the given ones: `_ALSO`) is one of the words of the work's composer, or one letter longer or shorter at its end
("Borodine", "Saint-George"), for words of six letters and more (`_like`). Given names are not compared (Leopold
Mozart's works are compared with Wolfgang's). A title that names a known composer counts as well ("Mozart: Serenade,
K.525", arranged by someone else, under the arranger's name), and so does a number of a catalogue of one composer's
works (`_CATALOGUE_OF`: K. is Mozart's, BWV Bach's, Hob. Haydn's...). When the composer named is one the guard
knows, or an arranger of the same family name, the composer the title names counts by numbers and words only
(rules 1 to 4 below): a name in the title may be a word or a dedication ("Scene am Bach", "Variations on a theme by
Haydn"). A test composer the title names always counts.

A work is then compared with a known work of the same composer, and the first of these that holds decides:

1. a catalogue number in common (`_numbers`: Op. with its No., K./KV, BWV, HWV, Hob., D., B., RV, WoO and others),
   compared as numbers; a No. missing on either side is any No. ("Op.76" holds Op.76 No.3), a range holds its
   numbers ("Hob.III:50-56"): a clash;
2. the known work has numbers of a catalogue the work gives none of, and one of them stands alone in the work's
   title (its catalogue misspelt or left out: "Concerto in D minor, 1043"): a clash;
3. the words that name the known work (a nickname: "Eine kleine Nachtmusik", "Emperor"; for MusicNet and the split's
   works, the words of its name that are not of a catalogue, a kind of work, a key or a number), each the beginning
   of a word of the work's title: a clash. A few test pieces' names hold whoever the composer is ("Kleine
   Nachtmusik": `Piece.alone`);
4. both give numbers in a catalogue, and none is the same: two works;
5. both are of one kind (`_KINDS`: a symphony, a quartet, a serenade...) and give the same number of it ("Quartet
   No.12", "5th Symphony"): a clash. Different numbers prove nothing: a set numbers its own ("Prussian Quartet
   No.3" is Mozart's Quartet No.23) and editions number apart (Dvořák's Op.51 was his Quartet No.3);
6. they are of two kinds: two works;
7. else nothing tells them apart: a clash.

Keys are never compared: a movement's key is not its work's, and a key added or missing must not hide a work; nor
are movement numbers ("2nd movement", "Op.76 No.3, 2: Adagio").
"""

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable, Iterable, Sequence

if TYPE_CHECKING:  # not at run time: corpus imports this module
    from strings_separator.midi_io import Document, Note

    from .corpus import Work


@dataclass(frozen=True)
class Piece:
    """A test piece of the program: its file in `samples/`, its composer ("Family, Given"), the titles of its work
    (each a way a catalogue or an edition gives it), the words that name it with its composer (`names`) and those
    that name it whoever is given as the composer (`alone`)."""
    file: str
    composer: str
    titles: tuple[str, ...]
    names: tuple[str, ...] = ()
    alone: tuple[str, ...] = ()


@dataclass(frozen=True)
class Clash:
    work: "Work"
    against: str  # what it clashed with
    why: str


# The test pieces of the program (samples/SOURCES.md says where each comes from), with what their works are
# called: every catalogue number of the work, and the nicknames and titles that name it. A test piece that is a
# movement or a number of a larger work stands for the whole work: Grieg's suite Op.46 and the incidental music
# Op.23 it comes from are each one work, so their Op. is given without the piece's No. (Op.46 No.1 is the same work).
TEST_PIECES = (
    *(Piece(f"mozart-k525-{movement}.mid", "Mozart, Wolfgang Amadeus", ("Serenade No.13 in G major, K.525",),
            names=("Nachtmusik",), alone=("Kleine Nachtmusik", "Petite musique de nuit", "Piccola musica notturna",
                                          "Pequena serenata nocturna", "Little Night Music"))
      for movement in (1, 2)),
    Piece("grieg-aases-death.mid", "Grieg, Edvard",
          ("Peer Gynt Suite No.1, Op.46: Death of Aase", "Peer Gynt, Op.23: Death of Aase"),
          names=("Aase", "Ase"), alone=("Peer Gynt", "Aase", "Ase death", "Ase dod", "Ase tod")),
    Piece("grieg-anitras-dance.mid", "Grieg, Edvard",
          ("Peer Gynt Suite No.1, Op.46: Anitra's Dance", "Peer Gynt, Op.23: Anitra's Dance"),
          names=("Anitra",), alone=("Peer Gynt", "Anitra")),
    Piece("beethoven-coriolan.mid", "Beethoven, Ludwig van", ("Coriolan Overture in C minor, Op.62",),
          alone=("Coriolan", "Koriolan")),
    Piece("bach-bwv1043-double-concerto.mid", "Bach, Johann Sebastian",
          ("Concerto for Two Violins in D minor, BWV 1043",),
          names=("Double Concerto", "Doppelkonzert", "two violins", "2 violins", "zwei Violinen", "deux violons",
                 "due violini")),
    Piece("handel-hallelujah.mid", "Handel, George Frideric", ("Messiah (oratorio), HWV 56: Hallelujah",),
          # "Hallelu" begins every spelling (Hallelujah, Halleluja, Halleluiah), "Messia" Messiah, Messias and Messia
          # (and Messiaen, so not without the composer)
          names=("Messia", "Messie", "Hallelu"),
          alone=("Messiah", "Messias", "Le Messie", "Il Messia", "Hallelu chor")),
    Piece("mozart-k581-clarinet-quintet.mid", "Mozart, Wolfgang Amadeus", ("Clarinet Quintet in A major, K.581",),
          names=("Clarinet Quintet", "Klarinettenquintett", "Stadler"), alone=("Stadler Quintet",)),
    Piece("haydn-op76-3-emperor.mid", "Haydn, Joseph", ("String Quartet in C major, Op.76 No.3, Hob.III:77",),
          names=("Emperor", "Kaiser", "Gott erhalte", "Empereur", "Imperatore", "Emperador"),
          alone=("Emperor Quartet", "Kaiserquartett", "Kaiser Quartett")),
    Piece("borodin-quartet-2.mid", "Borodin, Alexander", ("String Quartet No.2 in D major",),
          names=("Nocturne", "Notturno")),
    Piece("dvorak-quartet-12-american.mid", "Dvořák, Antonín",
          ("String Quartet No.12 in F major, Op.96, B.179", "String Quartet No.6 in F major"),  # its old number
          names=("American", "Amerikan", "Americain", "Americk"),  # Amerikanisch, Amerikansk, Americký
          alone=("American Quartet", "Amerikanisches Quartett")),
    Piece("tchaikovsky-quartet-1.mid", "Tchaikovsky, Pyotr Ilyich", ("String Quartet No.1 in D major, Op.11",),
          names=("Andante cantabile",)),
)


# --- spelling -----------------------------------------------------------------------------------------------------

_LETTERS = str.maketrans({"ø": "o", "Ø": "O", "æ": "ae", "Æ": "Ae", "œ": "oe", "Œ": "Oe", "ß": "ss", "ł": "l",
                          "Ł": "L", "đ": "d", "Đ": "D", "ð": "d", "þ": "th", "ı": "i", "°": "o", "–": "-", "—": "-",
                          "’": "'", "‘": "'", "`": "'", "´": "'"})


def _folded(text: str) -> str:
    """The text in plain ASCII, its case kept: accents left out, underscores as blanks, a possessive's "'s" left
    out ("Anitra's Dance" -> "Anitra Dance")."""
    text = unicodedata.normalize("NFKD", text.translate(_LETTERS))
    text = "".join(char for char in text if not unicodedata.combining(char)).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"'s\b", "", text.replace("_", " "))


def _split_case(text: str) -> str:
    """A folded text with a word whose case changes inside split there ("MozartWA" -> "Mozart WA", "WAMozart" -> "WA
    Mozart", "QuartetOp76No3" -> "Quartet Op76No3"; but "WoO" -> "Wo O": catalogue numbers are read on both forms)."""
    return re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", text)


def _words(text: str) -> list[str]:
    """The words of a folded text in lower case, split where their case changes inside (`_split_case`), letters and
    digits apart ("no5" -> "no", "5")."""
    return re.findall(r"[a-z]+|\d+", _split_case(text).lower())


def _spelled(word: str) -> str:
    """A word of a name in one spelling of the transliterations of several languages: Tchaikovsky, Tschaikowsky,
    Chaikovsky, Chaykovskiy, Cajkovskij, Czajkowski, Ciaikovsky, Tsjaikovski, Tjajkovskij and Csajkovszkij are
    "caikovski"; Glazunov, Glasunow, Glazounov and Glazunoff "glasunov"; Handel and Haendel "handel"; Dvorak,
    Dworzak and Dvorzhak "dvorak"; a doubled consonant is one. Mayer and Maier stay two names."""
    word = re.sub(r"tsch|tsj|tch|ch|cz|cs|tj", "c", word)
    word = re.sub(r"ci(?=[aeou])", "c", word)
    word = re.sub(r"rzh|rz", "r", word)
    word = re.sub(r"ff$", "v", word)
    word = re.sub(r"(?<=[aeiou])j", "i", word)
    word = re.sub(r"([aou])e", r"\1", word)
    word = word.replace("ou", "u").replace("w", "v").replace("z", "s")
    word = re.sub(r"(?:ii|iy|y)$", "i", word)
    word = re.sub(r"y(?=[^aeiouy])", "i", word)
    return re.sub(r"([b-df-hj-np-tv-z])\1+", r"\1", word)


_PARTICLES = frozenset("von van de d da di del della der den du des la le ten ter y e zu af".split())
# Words of a family name that do not name it alone ("Saint-Georges" is not every "Saint-").
_COMMON = frozenset("saint sainte st san santa".split())
# What a composer's name says when it names nobody: placeholders, and what a list of credits calls its people.
_NOBODY = frozenset("""unknown anonymous anon anonym anonimo anonyme various artist artists none unbekannt inconnu na
    tbd composer composers arranger arrangers""".split())
# An arranger's credit: it and what follows it up to the next name ("/", ";", "|") or bracket is not the composer
# ("Mozart (arr. Smith)", "Tchaikovsky / arr. J. Smith", "J. Haydn arr. Smith").
_CREDIT = re.compile(r"\b(?:arr|arranged|arrangement|transcr|transcribed|transcription|orch|orchestrated|bearb|"
                     r"bearbeitet|bearbeitung)\b[^/|;()]*", re.IGNORECASE)
# The other family names of known composers, which the corpora write among the given names.
_ALSO = {"Saint-Georges, Joseph Bologne": ("Bologne",), "Dittersdorf, Carl Ditters von": ("Ditters",)}
_LIKE_FROM = 6  # a word of this many letters or more may be one letter longer or shorter at its end


def _family(composer: str) -> tuple[str, ...]:
    """The words of a known composer's family name, spelled plainly: before the comma of "Family, Given", else the
    last word, with its other names (`_ALSO`); particles ("van", "de") left out unless nothing else is left."""
    folded = _folded(composer)
    words = _words(folded.split(",")[0]) if "," in folded else _words(folded)[-1:]
    words = [word for word in words if word not in _PARTICLES] or words
    words += [word for name in _ALSO.get(composer, ()) for word in _words(_folded(name))]
    return tuple(_spelled(word) for word in words)


def _like(word: str, family: str) -> bool:
    """Whether a word may be a word of a family name, both spelled plainly: the same, or for six letters and more one
    letter longer or shorter at its end ("borodine", "george" for "georges")."""
    if word == family:
        return True
    short, long = sorted((word, family), key=len)
    return len(short) >= _LIKE_FROM and len(long) == len(short) + 1 and long.startswith(short)


def _names(words: Iterable[str], family: tuple[str, ...]) -> bool:
    """Whether words (spelled plainly) name a known composer: one word of the family name is like one of them
    ("Saint" alone is not enough)."""
    telling = [part for part in family if part not in _COMMON] or list(family)
    return any(_like(word, part) for part in telling for word in words)


def _named_by(composer: str) -> frozenset[str] | None:
    """The words of a work's composer, spelled plainly, in whatever order they come, without an arranger's credit,
    placeholders, dates and initials; None when that leaves nothing (it names nobody, or nothing the guard can
    read)."""
    folded = re.sub(r"\([^()]*\)", lambda bracket: " " if _CREDIT.search(bracket[0]) else bracket[0], _folded(composer))
    words = [word for word in _words(_CREDIT.sub(" ", folded))
             if not word.isdigit() and len(word) > 1 and word not in _NOBODY]
    return frozenset(map(_spelled, words)) or None


def _nobody(composer: str) -> str:
    """Why a composer `_named_by` reads as nobody cannot be trusted."""
    if any(char.isalpha() and not _folded(char).strip() for char in composer):
        return (f"its composer ({composer!r}) is written in letters the guard cannot read, so it cannot be told from "
                "a test composer's work")
    return f"no composer is named ({composer!r}), so it cannot be told from a test composer's work"


# --- catalogue numbers ----------------------------------------------------------------------------------------------

_MAIN = r"(\d+(?:[A-Za-z](?![A-Za-z]))?(?:\.\d+(?:[A-Za-z](?![A-Za-z]))?)*)"  # 525, 417b, 2a.2
# Catalogues by the ways they are written before their numbers: the name shown, the pattern. A single capital is
# not taken after "in" (a key: "in D").
_SYSTEMS = (
    ("K", r"(?i:k(?:v|ochel)?)"), ("BWV", r"(?i:bwv|bmv)"),  # BMV: a misspelling met in real titles
    ("HWV", r"(?i:hwv)"), ("WoO", r"(?i:woo)"), ("RV", r"(?i:rv)"), ("WAB", r"(?i:wab)"), ("TWV", r"(?i:twv)"),
    ("MWV", r"(?i:mwv)"), ("Sz", r"(?i:sz)"), ("BB", r"(?i:bb)"), ("BV", r"(?i:bv)"), ("Kr", r"(?i:kr)"),
    ("RH", r"(?i:rh)"), ("Wq", r"(?i:wq)"), ("TH", r"(?i:th)"), ("TrV", r"(?i:trv)"), ("JW", r"(?i:jw)"),
    ("FS", r"(?i:fs)"), ("Hess", r"(?i:hess)"),
    *((letter, letter) for letter in "BDGHLMSWZ"),
)
_CATALOGUES = tuple(
    (name, re.compile(rf"(?<![A-Za-z0-9])(?<!\bin )(?<!\bIn ){pattern}\.?\s*{_MAIN}"
                      rf"(?:\s*(?:/|\()\s*{_MAIN}\)?)?(?:\s*-\s*(\d+)(?![\d.]))?"))
    for name, pattern in _SYSTEMS)
_OPUS = re.compile(r"(?<![A-Za-z0-9])(?i:op(?:us)?)\.?\s*(\d+)(?:[A-Za-z](?![A-Za-z]))?"
                   r"(?:(?:\s*,)?\s*(?:(?i:numbers?|nos?|nrs?|n)\.?|#)\s*(\d+)(?:\s*-\s*(\d+))?|[/-](\d+))?")
_HOBOKEN = re.compile(r"(?<![A-Za-z0-9])(?i:hob(?:oken)?)\.?\s*(?:((?i:[ivxl]+))\s*[:/.]?\s*|(\d+)\s*[:/.]\s*)"
                      r"(\d+)(?:[A-Za-z](?![A-Za-z]))?(?:\s*-\s*(\d+))?")
_ROMAN = ("", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII", "XIII", "XIV", "XV", "XVI",
          "XVII", "XVIII", "XIX", "XX", "XXI", "XXII", "XXIII", "XXIV", "XXV", "XXVI", "XXVII", "XXVIII", "XXIX",
          "XXX", "XXXI", "XXXII")
_SPAN = 100  # a range of more numbers than this is not read as one ("D.485 - 1." is no range either way)

Number = tuple[str, str, int | None]  # (catalogue, number, No. or None)


def _through(first: str, last: str | None) -> list[str]:
    """A number, or the numbers of a range from it."""
    if last and first.isdigit() and int(first) < int(last) <= int(first) + _SPAN:
        return [str(number) for number in range(int(first), int(last) + 1)]
    return [first]


def _numbers(text: str) -> tuple[set[Number], str]:
    """The catalogue numbers of a folded text, and the text with them blanked out."""
    found: set[Number] = set()
    spans = []
    for match in _OPUS.finditer(text):
        subs = ([int(match[4])] if match[4] else
                [int(sub) for sub in _through(match[2], match[3])] if match[2] else [None])
        found |= {("Op.", match[1].lstrip("0") or "0", sub) for sub in subs}
        spans.append(match.span())
    for match in _HOBOKEN.finditer(text):
        group = match[1].upper() if match[1] else _ROMAN[int(match[2])] if int(match[2]) < len(_ROMAN) else match[2]
        found |= {(f"Hob.{group}", number, None) for number in _through(match[3], match[4])}
        spans.append(match.span())
    for name, pattern in _CATALOGUES:
        for match in pattern.finditer(text):
            if any(start <= match.start() < end for start, end in spans):
                continue  # within an Op. or a Hob. already read ("Op.76 No.3" has no catalogue "No")
            numbers = [*_through(match[1], match[3]), *([match[2]] if match[2] else [])]
            found |= {(name, number.lower().lstrip("0") or "0", None) for number in numbers}
            spans.append(match.span())
    for start, end in spans:
        text = text[:start] + " " * (end - start) + text[end:]
    return found, text


def _same_number(a: Number, b: Number) -> bool:
    return a[:2] == b[:2] and (a[2] is None or b[2] is None or a[2] == b[2])


def _shown(number: Number) -> str:
    catalogue, main, sub = number
    if catalogue == "Op.":
        return f"Op.{main}" + (f" No.{sub}" if sub is not None else "")
    if catalogue.startswith("Hob."):
        return f"{catalogue}:{main}"
    return f"{catalogue} {main}"


# --- kinds of work, their numbers, names ---------------------------------------------------------------------------

# A kind of work, by the ends of the words that name it in a few languages ("Streichquartett" is a quartet).
_KINDS = {
    "symphony": ("symphony", "symphonie", "sinfonia", "sinfonie", "symfoni"),
    "quartet": ("quartet", "quartett", "quatuor", "quartetto", "cuarteto", "kvartet"),
    "quintet": ("quintet", "quintett", "quintette", "quintetto", "quinteto", "kvintet"),
    "sextet": ("sextet", "sextett", "sestetto", "sextuor"),
    "septet": ("septet", "septett", "settimino", "septuor"),
    "octet": ("octet", "oktett", "ottetto", "octuor"),
    "trio": ("trio",),
    "concerto": ("concerto", "konzert", "concierto"),
    "serenade": ("serenade", "serenata"),
    "divertimento": ("divertimento", "divertissement"),
    "overture": ("overture", "ouverture"),
    "suite": ("suite",),
    "sonata": ("sonata", "sonate"),
    "mass": ("mass", "messe", "missa"),
    "requiem": ("requiem",),
    "oratorio": ("oratorio", "oratorium"),
    "cantata": ("cantata", "kantate", "cantate"),
    "opera": ("opera",),
    # pieces for one player that MusicNet has, which no string work's movement is called
    "impromptu": ("impromptu",), "etude": ("etude",), "bagatelle": ("bagatelle",), "partita": ("partita",),
    "invention": ("invention",), "mazurka": ("mazurka",), "polonaise": ("polonaise",), "ballade": ("ballade",),
}
_KIND_OF = {end: kind for kind, ends in _KINDS.items() for end in ends}
_ENDS = "|".join(sorted(_KIND_OF, key=len, reverse=True))
_KIND_WORD = re.compile(rf"\b[a-z]*?({_ENDS})s?\b")
# A kind's number: "Quartet No.12", "Quartet No 1", "Symphony 5", "Quartet #3" (not "Quartet 2nd" or
# "Quartet, 2: Adagio", a movement), and "5th Symphony".
_COUNTED = re.compile(rf"\b[a-z]*?({_ENDS})s?\s+(?:(?:(?:numbers?|nos?|nrs?|n)\.?|#)\s*(\d+)\b"
                      rf"|(\d+)\b(?!\s*(?:st|nd|rd|th)\b|\s*[.:]))")
_ORDINAL = re.compile(rf"\b(\d+)\s*(?:st|nd|rd|th)\s+(?:[a-z]+\s+)?[a-z]*?({_ENDS})s?\b")
# The corpora whose works are string quartets whatever their titles say.
_KIND_OF_CORPUS = {"quartets": "quartet", "musicnet": "quartet"}

# Words that name no work in particular: kinds, instruments, keys, numbering, movements, tempos, small words.
_PLAIN = frozenset("""
    string strings violin violins viola violas cello cellos violoncello bass contrabass double piano orchestra
    orchestral chamber ensemble solo for and with the of a an in on to at by from et und e y de la le les des du
    die der das dem den am im zu von van il lo per pour fur major minor dur moll flat sharp no nos nr op opus
    number posth movement movements mvt mvts arr arranged version complete part parts set book vol
    allegro allegretto adagio adagietto andante andantino largo larghetto lento grave presto prestissimo vivace
    moderato molto poco piu meno ma non troppo assai con brio sostenuto cantabile espressivo maestoso scherzo
    menuetto minuetto minuet menuet trio finale rondo tema theme variations variazioni fuga fugue romanze romance
    intermezzo introduction introduzione tempo primo giusto agitato
    """.split())


def _kind(text: str) -> str | None:
    found = _KIND_WORD.search(text.lower())
    return _KIND_OF[found[1]] if found else None


def _counted(text: str) -> set[tuple[str, int]]:
    lower = text.lower()
    found = {(_KIND_OF[match[1]], int(match[2] or match[3])) for match in _COUNTED.finditer(lower)}
    return found | {(_KIND_OF[match[2]], int(match[1])) for match in _ORDINAL.finditer(lower)}


def _alone_numbers(blanked: str) -> set[int]:
    """The numbers of 10 and more that stand alone in a text whose catalogue numbers are blanked: not a kind's
    number, nor one of a series ("No.13"), nor a movement's ("2nd")."""
    lower = blanked.lower()
    counted = {match.start(2) if match[2] else match.start(3) for match in _COUNTED.finditer(lower)}
    return {int(match[1]) for match in re.finditer(r"(?<![\w.])(\d+)(?![\w])", lower)
            if int(match[1]) >= 10 and match.start(1) not in counted
            and not re.search(r"(?:\bnos?|\bnrs?|#)\.?\s*$", lower[:match.start(1)])}


def _phrase(text: str) -> tuple[str, ...]:
    return tuple(_words(_folded(text)))


def _holds(words: Sequence[str], phrases: Iterable[tuple[str, ...]]) -> tuple[str, ...] | None:
    """The first phrase each of whose words begins a word of `words`."""
    return next((phrase for phrase in phrases
                 if phrase and all(any(word.startswith(part) for word in words) for part in phrase)), None)


# --- what is compared ------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Known:
    """A work that must not be trained on, as the guard compares it."""
    against: str
    composer: str  # as written
    family: tuple[str, ...]
    numbers: frozenset[Number]
    kind: str | None
    counted: frozenset[tuple[str, int]]
    names: tuple[tuple[str, ...], ...]
    alone: tuple[tuple[str, ...], ...] = ()


@dataclass(frozen=True)
class _Seen:
    """What a work's own composer and titles say."""
    composer: frozenset[str] | None  # its words, spelled plainly; None when it names nobody the guard can read
    words: tuple[str, ...]  # of its titles
    titled: frozenset[str]  # the same, spelled plainly: a composer the title names
    numbers: frozenset[Number]
    kind: str | None
    counted: frozenset[tuple[str, int]]
    alone: frozenset[int]


def _name_of(work: str) -> str:
    """The name of a work without its composer: "Bach,_Johann_Sebastian/Brandenburg_Concerto_No.3,_BWV.1048" and
    "Beethoven, Ludwig van|String Quartet No 1 in F Major, OP18NO1" as the corpora write it."""
    return re.split(r"[/|]", work, maxsplit=1)[-1]


def _texts(texts: Iterable[str]) -> tuple[set[Number], str | None, set[tuple[str, int]], list[str]]:
    """Catalogue numbers, the first kind named, kinds' numbers and the blanked texts, of texts in their order."""
    numbers, kind, counted, blanked = set(), None, set(), []
    for text in texts:
        folded = _folded(text)
        found, rest = _numbers(folded)
        numbers |= found | _numbers(_split_case(folded))[0]  # "QuartetOp76No3" is read only split, "WoO" only whole
        kind = kind or _kind(rest)
        counted |= _counted(rest)
        blanked.append(rest)
    return numbers, kind, counted, blanked


def _own_names(name: str, family: tuple[str, ...]) -> tuple[tuple[str, ...], ...]:
    """The words of a work's name that name it in particular: not of a catalogue, a kind, a key, a number, a
    movement or the composer's name; none when none is left."""
    _, rest = _numbers(_folded(name))
    words = tuple(word for word in _words(rest) if not word.isdigit() and len(word) > 1 and word not in _PLAIN
                  and not _KIND_WORD.fullmatch(word) and _spelled(word) not in family)
    return (words,) if words else ()


def piece_label(piece: Piece) -> str:
    """What a clash calls a test piece."""
    return f"the test piece {piece.file} ({piece.composer}: {piece.titles[0]})"


def kept_label(work: "Work") -> str:
    """What a clash calls a work the split keeps out of training."""
    name = _name_of(work.work).replace("_", " ")
    return f"{work.id} ({work.composer}: {name}), which the split keeps out of training"


def _piece(piece: Piece) -> _Known:
    numbers, kind, counted, _ = _texts(piece.titles)
    return _Known(piece_label(piece), piece.composer,
                  _family(piece.composer), frozenset(numbers), kind, frozenset(counted),
                  tuple(_phrase(name) for name in piece.names), tuple(_phrase(name) for name in piece.alone))


def _musicnet(name: str) -> _Known:
    composer, _, work = name.partition("|")
    family = _family(composer)
    numbers, kind, counted, _ = _texts([work])
    return _Known(f"MusicNet's {composer}: {work}", composer, family, frozenset(numbers), kind, frozenset(counted),
                  _own_names(work, family))


def _kept(work: "Work") -> _Known:
    family = _family(work.composer)
    numbers, kind, counted, _ = _texts([work.title, _name_of(work.work)])
    return _Known(kept_label(work), work.composer, family, frozenset(numbers),
                  kind or _KIND_OF_CORPUS.get(work.corpus), frozenset(counted), _own_names(_name_of(work.work), family))


# Catalogues of one composer's works: a number of one names its composer ("K. 525: III. Menuetto" is Mozart's).
_CATALOGUE_OF = {"K": "Mozart", "BWV": "Bach", "HWV": "Handel", "Hob.": "Haydn", "WAB": "Bruckner", "B": "Dvorak",
                 "D": "Schubert", "TH": "Tchaikovsky", "BV": "Busoni"}


def _seen(work: "Work") -> _Seen:
    numbers, kind, counted, blanked = _texts([work.title, _name_of(work.work)])
    words = tuple(_words(" ".join(_folded(text) for text in (work.title, work.work))))
    named = {_CATALOGUE_OF.get("Hob." if catalogue.startswith("Hob.") else catalogue) for catalogue, _, _ in numbers}
    titled = {*words, *(word for name in named if name for word in _words(name.lower()))}
    return _Seen(_named_by(work.composer), words, frozenset(map(_spelled, titled)), frozenset(numbers),
                 kind or _KIND_OF_CORPUS.get(work.corpus), frozenset(counted),
                 frozenset(number for text in blanked for number in _alone_numbers(text)))


# --- the comparison --------------------------------------------------------------------------------------------------


def _why(seen: _Seen, known: _Known, own: bool = False) -> str | None:
    """Why a work may be the known one, or None when they are two works (see the module's rules, in their order).
    `own`: the work's composer is one the guard knows, so a composer its title names (only) counts for the rules of
    numbers and words, 1 to 4, not for the rules of kinds, 5 to 7 ("Scene am Bach" is no work of Bach's)."""
    named = _holds(seen.words, known.alone)
    if named:
        return f"its title has the words {' '.join(named)!r}, which name it whoever the composer is"
    numbers_only = False
    if _names(seen.composer or (), known.family):
        who = f"the same composer ({known.composer})"
    elif _names(seen.titled, known.family):
        who, numbers_only = f"its title names the composer ({known.composer})", own
    else:
        return None
    common = sorted(_shown(number) for number in seen.numbers for other in known.numbers
                    if _same_number(number, other))
    if common:
        return f"{who} and catalogue number {common[0]}"
    given = {number[0] for number in seen.numbers}
    alone = sorted((number for number in known.numbers if number[0] not in given and number[1].isdigit()
                    and int(number[1]) in seen.alone), key=_shown)
    if alone:
        return f"{who}, and the number {alone[0][1]} of {_shown(alone[0])} stands alone in its title"
    named = _holds(seen.words, known.names)
    if named:
        return f"{who} and the words {' '.join(named)!r}"
    if given & {number[0] for number in known.numbers} or numbers_only:
        return None
    same = {number for kind, number in seen.counted if kind == seen.kind} & {
        number for kind, number in known.counted if kind == seen.kind} if seen.kind == known.kind else set()
    if same:
        return f"{who} and {seen.kind} No.{min(same)}"
    if seen.kind and known.kind and seen.kind != known.kind:
        return None
    return f"{who}, and neither a catalogue number nor a kind of work tells them apart"


# --- the music --------------------------------------------------------------------------------------------------------

PHRASE = 8  # the steps of a phrase
TOGETHER = 0.05  # seconds: onsets this close are one onset (a chord played by hand is never quite together)
LEGATO = 0.3  # seconds: a note hides an onset under it only if it sounds longer than this after it (a hand's legato
# holds a note over into the next by up to a quarter of a second)
SAME_SHARE = 0.08  # the phrases two files share are at least this share of either's...
SAME_LEAST = 20  # ...and at least this many: the same music
SHORT_LEAST = 5  # or, of a work too short for that, at least this many phrases...
SHORT_SHARE = 0.6  # ...that are at least this share of all its phrases
COMMON_SHARE = 0.05  # a phrase more than this share of the files compared hold...
COMMON_LEAST = 10  # ...and more than this many is common: it tells no work from another
_LEAP = 24  # an interval wider than this counts as this wide
_STEPS = 2 * _LEAP + 1  # the kinds of step


def _timed(doc: "Document") -> list[list[tuple[float, float, int]]]:
    """The notes of each track with notes as (start, end, pitch), in seconds, by start."""
    tracks = []
    for track in doc.tracks:
        if track.notes:
            starts = doc.tempo.seconds([note.tick for note in track.notes]).tolist()
            ends = doc.tempo.seconds([note.tick + note.dur for note in track.notes]).tolist()
            tracks.append(sorted(zip(starts, ends, (note.pitch for note in track.notes))))
    return tracks


def _line(notes: Sequence[tuple[float, float, int]], sign: int) -> list[int]:
    """The tune (sign 1) or the bass (sign -1) of notes (start, end, pitch) by start, as pitches. Onsets within
    TOGETHER of the first of them are one onset, of its highest (lowest) note; an onset is left out under a note
    taken before that still sounds above (below) it more than LEGATO after it began, as a tune held over an
    accompaniment does (a shorter overlap is a hand's legato)."""
    onsets: list[tuple[float, float, int]] = []
    for start, end, pitch in notes:
        key = pitch * sign
        if onsets and start - onsets[-1][0] <= TOGETHER:
            if key > onsets[-1][2]:
                onsets[-1] = (onsets[-1][0], end, key)
        else:
            onsets.append((start, end, key))
    line, sounding = [], []
    for start, end, key in onsets:
        sounding = [(until, held) for until, held in sounding if until - start > LEGATO]
        if any(held > key for _, held in sounding):
            continue
        line.append(key * sign)
        sounding.append((end, key))
    return line


def _phrases(tracks: Sequence[Sequence[tuple[float, float, int]]]) -> frozenset[int]:
    found = set()
    lumped = [sorted(note for notes in tracks for note in notes)] if len(tracks) > 1 else []
    for notes in [*tracks, *lumped]:
        for sign in (1, -1):
            pitches = _line(notes, sign)
            steps = [max(-_LEAP, min(_LEAP, after - before)) + _LEAP for before, after in zip(pitches, pitches[1:])]
            for start in range(len(steps) - PHRASE + 1):
                phrase = 0
                for step in steps[start:start + PHRASE]:
                    phrase = phrase * _STEPS + step
                found.add(phrase)
    return frozenset(found)


def phrases(doc: "Document") -> frozenset[int]:
    """The phrases of a file's notes, whatever their key, tempo, octave, timing by hand, or parts kept, lumped or
    apart: of each track with notes, and of all of them as one track, its tune and its bass (`_line`), every run of
    PHRASE intervals (in semitones, at most _LEAP either way). A phrase is one whole number: its steps as digits."""
    return _phrases(_timed(doc))


@dataclass(frozen=True)
class Music:
    """What the guard compares a work's notes with: the phrases of each protected file with what a clash calls it,
    the common phrases (`music`) left out; and those common phrases."""
    prints: tuple[tuple[str, frozenset[int]], ...]
    common: frozenset[int]


def music(protected: Iterable[tuple[str, "Document"]], reference: Iterable["Document"] = ()) -> Music:
    """The music of the protected files, given as (what a clash calls it, its notes). A phrase is common when more
    than COMMON_SHARE of the files, the protected ones and the `reference` (the other files of their corpora, which
    train), and more than COMMON_LEAST of them hold it: scales, repeated notes and arpeggios every work has."""
    prints = [(against, phrases(doc)) for against, doc in protected]
    counts = Counter(phrase for _, held in prints for phrase in held)
    files = len(prints)
    for doc in reference:
        counts.update(phrases(doc))
        files += 1
    common = frozenset(phrase for phrase, count in counts.items() if count > max(COMMON_SHARE * files, COMMON_LEAST))
    return Music(tuple((against, held - common) for against, held in prints), common)


def _heard(ours: frozenset[int], theirs: frozenset[int]) -> str | None:
    """How a work's phrases are a protected file's, or None when they are not the same music: at least SAME_LEAST
    shared that are at least SAME_SHARE of either's; or, of a work too short for that, at least SHORT_LEAST shared
    that are at least SHORT_SHARE of all its phrases (an excerpt)."""
    shared = len(ours & theirs)
    if shared >= SAME_LEAST and shared >= SAME_SHARE * len(ours):
        return f"{shared} of its {len(ours)} phrases are there"
    if shared >= SAME_LEAST and shared >= SAME_SHARE * len(theirs):
        return f"{shared} of the {len(theirs)} phrases there are in it"
    if shared >= SHORT_LEAST and shared >= SHORT_SHARE * len(ours):
        return f"{shared} of its only {len(ours)} phrases are there"
    return None


def clashes(works: Iterable["Work"], *, test_pieces: Iterable[Piece], musicnet: Iterable[str],
            test_composers: Iterable[str], kept_out: Iterable["Work"] = (), music: Music | None = None,
            notes: Callable[["Work"], "Document | None"] | None = None) -> list[Clash]:
    """The clashes of `works`, for each work in their order. By its names (see the module's rules): once when it
    names no composer the guard can read; else with each test composer (named by its composer or its title), test
    piece, MusicNet work ("<composer>|<work>") and work of `kept_out` (those the split keeps out of training: val,
    test, held) it may be, in that order. Then by its notes (`notes(work)`, None when they cannot be read, and then
    only its names judge it): with each protected file of `music` whose music it is."""
    if music is not None and notes is None:
        raise TypeError("clashes() was given music but no notes: the function that reads a work's notes "
                        "(None when they cannot be read)")
    composers = [(name, _family(name)) for name in test_composers]
    known = [*map(_piece, test_pieces), *map(_musicnet, musicnet), *map(_kept, kept_out)]
    found = []
    families = [family for _, family in composers] + [other.family for other in known]
    for work in works:
        seen = _seen(work)
        # a composer the guard knows wrote it (or an arranger of the same name): a composer its title names counts by
        # numbers and words only ("Scene am Bach", "Variations on a theme by Haydn, Op.56a")
        own = seen.composer is not None and any(_names(seen.composer, family) for family in families)
        if seen.composer is None:
            found.append(Clash(work, "the test composers", _nobody(work.composer)))
        else:
            for name, family in composers:
                by = (f"{work.composer!r} names" if _names(seen.composer, family)
                      else "its title names" if _names(seen.titled, family) else None)
                if by is not None:
                    found.append(Clash(work, f"the test composer {name}",
                                       f"every work of a test composer is in the test set, and {by} {name}"))
            for other in known:
                why = _why(seen, other, own)
                if why is not None:
                    found.append(Clash(work, other.against, why))
        if music is not None:
            doc = notes(work)
            if doc is not None:
                ours = phrases(doc) - music.common
                for against, theirs in music.prints:
                    heard = _heard(ours, theirs)
                    if heard is not None:
                        found.append(Clash(work, against, f"its music is that of {against}: {heard}"))
    return found
