"""The instrument a score's part plays, read from the part's name.

A name is read word by word, in any language scores are written in and with the usual abbreviations
("Violino I", "2nd Violin", "Vc.", "Kontrabass"). Words beside the instrument ("solo", "div(2)", "tutti") do
not change it. A name with a word of another instrument (a wind, brass or percussion instrument, a keyboard, a
harp) or a singer's is surely no string's ("Bass Clarinet", "Contrabassoon"), unless it also names a violin,
viola or cello. A double bass beside another instrument is never read: it is that instrument's size
("Contrabass Clarinet"), or the name is doubtful ("Contrabasso e Fagotto"). Every name this module cannot read
that is not surely another instrument's ("Strings", "Viola da gamba", "Kontrabas", "Klang", a name in a script
it has no words of) may be a string's: `maybe_strings` says so, and the work is left out rather than lose one
of its string parts without a word.

Singers' names are the traps of choral works: "Bass" and "Alto" standing alone are the bass and alto voices
(the scores call the double bass "Contrabass" and the viola "Viola"), "Basso" is the bass line of the
orchestra, and "Bassi" the cellos and basses on one staff.
"""

import re
import unicodedata

_VIOLIN = {"violin", "violins", "violino", "violini", "violine", "violinen", "violon", "violons", "vl", "vln",
           "vlns", "vn", "vns", "vni", "geige", "geigen"}
_VIOLA = {"viola", "violas", "vla", "vlas", "va", "bratsche", "bratschen"}
# A viola word beside one of these is another instrument: the viol, the viola d'amore.
_OTHER_VIOLA = {"gamba", "gambe", "amore", "bastarda", "pomposa"}
_CELLO = {"violoncello", "violoncelli", "violoncelle", "violoncelles", "cello", "celli", "cellos", "vc", "vcs",
          "vlc", "vcl", "vcello", "vcelli"}
_CONTRABASS = {"contrabass", "contrabasses", "contrabasso", "contrabassi", "contrabbasso", "contrabbassi",
               "kontrabass", "kontrabasse", "contrebasse", "contrebasses", "doublebass", "doublebasses", "violone",
               "violoni", "cb", "cbs", "db", "kb"}
_CONTRABASS_PAIRS = {("double", "bass"), ("double", "basses"), ("contra", "bass"), ("contra", "basso"),
                     ("string", "bass"), ("upright", "bass")}
# Short forms that beside another instrument's name are more often a key ("Clarinet in Db") than a double bass.
_KEYLIKE = {"cb", "cbs", "db", "kb"}
# Words for the lowest line that name no one instrument: alone, "basso" is the double bass, "bassi" the cellos
# and basses together, "bass" the singer and "basses" either the basses of a choir or of an orchestra.
_PLAIN_BASS = {"bass", "basses", "basso", "bassi"}
_CONTINUO = {"continuo", "bc"}
# Words of instruments that are no strings, and of singers.
_NOT_STRINGS = {
    # woodwinds
    "flute", "flutes", "flauto", "flauti", "flote", "floten", "traverso", "traversflote", "piccolo",
    "ottavino", "oboe", "oboes", "oboi", "hautbois", "english", "anglais", "clarinet", "clarinets", "clarinetto",
    "clarinetti", "klarinette", "klarinetten", "clarinette", "bassoon", "bassoons", "fagott", "fagotte", "fagotto",
    "fagotti", "basson", "bassons", "contrabassoon", "contrabassoons", "kontrafagott", "contrafagotto",
    "contrebasson", "sarrusophone", "saxophone", "sax", "recorder", "blockflote", "basset", "bassethorn",
    # brass
    "horn", "horns", "corno", "corni", "cor", "cors", "trumpet", "trumpets", "tromba", "trombe", "trompete",
    "trompeten", "trompette", "cornet", "cornetto", "flugelhorn", "trombone", "trombones", "tromboni", "posaune",
    "posaunen", "tuba", "tubas", "ophicleide", "serpent", "euphonium",
    # percussion
    "timpani", "timp", "timbales", "pauke", "pauken", "percussion", "drum", "drums", "tamburo", "triangle",
    "triangolo", "cymbal", "cymbals", "piatti", "tambourine", "tamburin", "tamburino", "glockenspiel",
    "xylophone", "bells", "campane",
    # keyboards, harp, plucked
    "piano", "pianoforte", "klavier", "organ", "organo", "orgel", "orgue", "cembalo", "clavicembalo",
    "harpsichord", "clavecin", "celesta", "harp", "harfe", "arpa", "harpe", "guitar", "guitars", "lute", "liuto",
    "archlute", "arciliuto", "archiliuto", "theorbo", "tiorba", "mandolin",
    # voices
    "soprano", "sopran", "sopranos", "soprani", "alto", "alt", "altos", "contralto", "mezzo", "tenor", "tenore",
    "tenors", "tenori", "baritone", "bariton", "baritono", "chorus", "choir", "coro", "chor", "voice", "voices",
    "vocal", "voce",
}
_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8}
_ORDINAL_WORDS = {
    "first": 1, "primo": 1, "prima": 1, "primi": 1, "prime": 1, "erste": 1, "ersten": 1, "erster": 1,
    "premier": 1, "premiers": 1, "premiere": 1, "premieres": 1,
    "second": 2, "seconds": 2, "secondo": 2, "seconda": 2, "secondi": 2, "seconde": 2, "zweite": 2, "zweiten": 2,
    "zweiter": 2, "deuxieme": 2, "deuxiemes": 2,
    "third": 3, "terzo": 3, "terza": 3, "terzi": 3, "dritte": 3, "dritten": 3, "troisieme": 3,
}
_JOINING = {"e", "ed", "and", "und", "et", "y"}  # "Violins I e II": a staff of both violins
# A key between a size and its instrument ("Contrabass in Bb Clarinet"): a note name, flat or sharp ("bb", "es",
# "fis"), "flat", "sharp", "in". "e" is a joining word before it is the key of E.
_KEY = re.compile(r"[a-h](b|s|es|is)?|flat|sharp|in")


def _spans(name: str) -> list[tuple[str, str]]:
    """The words of a name, in lower case and without accents, each with what stands between it and the next
    word. "ViolinII" and "Vln1" are a word and a number; a number with letters after it stays one word ("2nd",
    "1er")."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c))
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", plain).casefold()
    found = list(re.finditer(r"\d+[^\W\d_]*|[^\W\d_]+", text))
    return [(word.group(), text[word.end():after.start()] if after else text[word.end():])
            for word, after in zip(found, found[1:] + [None])]


def _number(word: str) -> int | None:
    """1 for "1", "1st", "I", "first", "primo"...; 2 for the second, and so on; None for any other word."""
    digits = re.match(r"\d+", word)
    if digits:
        return int(digits.group())
    return _ROMAN.get(word) or _ORDINAL_WORDS.get(word)


def _violin(words: list[str]) -> str | None:
    """vn1 or vn2 by the number beside the first violin word: the one after it, else the one before it
    ("2nd Violin"); 3 and more are second violins too. With no number it is the first. A name that gives
    two numbers ("Violins I & II") holds both violins and is not read."""
    at = next(place for place, word in enumerate(words) if word in _VIOLIN)
    after = words[at + 1:]
    number = _number(after[0]) if after else None
    if number is not None:
        rest = after[1:]
        if rest and rest[0] in _JOINING:
            rest = rest[1:]
        if rest and _number(rest[0]) is not None:
            return None
    elif at > 0:
        number = _number(words[at - 1])
    return "vn1" if number in (None, 1) else "vn2"


def _beside_another(spans: list[tuple[str, str]]) -> bool | None:
    """For a name with another instrument's word and no word of a violin, viola or cello: True when it is surely
    that instrument's, False when it is doubtful. None for every other name.

    A double-bass word there is never read, for a bass word is also a size: read wrongly, the other instrument's
    notes would go into the bass's track without a word, while a doubt leaves the work out and lists it. It is
    that instrument's size when it stands before the instrument's word with nothing between them but blanks, a
    hyphen, keys and numbers ("Contrabass Clarinet", "Kontrabass-Klarinette", "Contrabass in Bb Clarinet");
    otherwise the name is doubtful ("Contrabasso e Fagotto", "Contrabass (Clarinet)", "Fagotti e Bassi"). A
    short form ("Db", "Cb") beside another instrument is a key ("Clarinet in Db"), unless a joining word or sign
    stands between them ("Cb. e Fagotto"). "basso" is no double bass here: it is a horn's key in the scores ("Bb
    basso Horn") and a clarinet's size ("Clarinetto basso")."""
    words = [word for word, _ in spans]
    named = set(words)
    if named & (_VIOLIN | _VIOLA | _CELLO) or not named & _NOT_STRINGS:
        return None
    others = [place for place, word in enumerate(words) if word in _NOT_STRINGS]
    for place, word in enumerate(words):
        if word in _KEYLIKE:
            if any(_joined(spans, place, other) for other in others):
                return False
        elif word in _CONTRABASS or word == "bassi" or place > 0 and (words[place - 1], word) in _CONTRABASS_PAIRS:
            if not _a_size(spans, place):
                return False
    return True


def _a_size(spans: list[tuple[str, str]], place: int) -> bool:
    """Whether the bass word at `place` comes before another instrument's word with nothing between them but
    blanks, hyphens, keys and numbers."""
    for at in range(place + 1, len(spans)):
        word = spans[at][0]
        if not re.fullmatch(r"[\s-]*", spans[at - 1][1]):
            return False
        if word in _NOT_STRINGS:
            return True
        if word in _JOINING or not (word[0].isdigit() or _KEY.fullmatch(word)):
            return False
    return False


def _joined(spans: list[tuple[str, str]], one: int, other: int) -> bool:
    """Whether a joining word ("e", "und"...) or sign ("&", "+") stands between the words at `one` and `other`."""
    low, high = sorted((one, other))
    return (any(spans[at][0] in _JOINING for at in range(low + 1, high))
            or any("&" in spans[at][1] or "+" in spans[at][1] for at in range(low, high)))


def _surely_no_string(spans: list[tuple[str, str]]) -> bool:
    """A name of another instrument (see `_beside_another`) or of a singer: "bass" with nothing that makes it a
    double bass, and no word of a violin, viola or cello."""
    beside = _beside_another(spans)
    if beside is not None:
        return beside
    words = [word for word, _ in spans]
    named = set(words)
    return not named & (_VIOLIN | _VIOLA | _CELLO) and "bass" in named \
        and not named & (_CONTRABASS | _CONTINUO | {"basso", "bassi"}) \
        and not set(zip(words, words[1:])) & _CONTRABASS_PAIRS


def instrument_of(part_name: str) -> str | None:
    """"vn1", "vn2", "va", "vc" or "cb"; "vc+cb" for a staff the cellos and basses share; "continuo" for a
    continuo part; None for a part that is no string's, and for a name that cannot be read."""
    spans = _spans(part_name)
    words = [word for word, _ in spans]
    named = set(words)
    if not words or _beside_another(spans) is not None or _surely_no_string(spans):  # another instrument's: never read
        return None
    if named & _CONTINUO:
        return "continuo"
    double_bass = bool(named & _CONTRABASS or set(zip(words, words[1:])) & _CONTRABASS_PAIRS)
    families = [family for family, found in (("vn", named & _VIOLIN), ("va", named & _VIOLA), ("vc", named & _CELLO),
                                              ("cb", double_bass or named & _PLAIN_BASS)) if found]
    if families == ["vc", "cb"]:
        return "vc+cb"
    if len(families) != 1:  # none, or two instruments on one staff ("Violino e Viola", "Violini e Bassi")
        return None
    if families == ["vn"]:
        return _violin(words)
    if families == ["va"]:
        return None if named & _OTHER_VIOLA else "va"
    if families == ["vc"]:
        return "vc"
    if double_bass or "basso" in named:
        return "cb"
    return "vc+cb" if "bassi" in named else None  # "basses" says not whose


def maybe_strings(part_name: str) -> bool:
    """Whether a name `instrument_of` cannot read may still be a string's: whatever it holds, unless it is
    surely another instrument's or a singer's ("Bassoon", "Bass Clarinet" and the singer "Bass" are not; "Klang",
    "Kontrabas", "V. 1" and an empty name are)."""
    return instrument_of(part_name) is None and not _surely_no_string(_spans(part_name))
