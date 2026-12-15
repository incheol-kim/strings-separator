"""The six instruments, the one a track's name plainly says, the ranges, the names of result
tracks and pitch names. Nothing is guessed from a program number or a range."""

import re

INSTRUMENTS = ("vn1", "vn2", "va", "vc", "cb", "other")
STRINGS = INSTRUMENTS[:5]
TRACK_NAMES = {"vn1": "Violin 1", "vn2": "Violin 2", "va": "Viola", "vc": "Cello", "cb": "Contrabass",
               "other": "Other", "deleted": "Deleted"}
DEFAULT_RANGES = {"vn1": (55, 103), "vn2": (55, 103), "va": (48, 93), "vc": (36, 90), "cb": (24, 67)}
# The range an instrument is comfortable in, for scores only: never a limit on where a note may go.
COMFORTABLE_RANGES = {"vn1": (55, 88), "vn2": (55, 88), "va": (48, 79), "vc": (36, 67), "cb": (28, 62)}
# For telling key switches from music: fixed, not what the page edits.
WIDEST_RANGES = {"vn1": (55, 108), "vn2": (55, 108), "va": (48, 100), "vc": (36, 96), "cb": (23, 86),
                 "other": (23, 108)}

# Words a name is made of, in the languages scores are written in and their usual abbreviations.
_CELLO = {"violoncello", "violoncelli", "violoncelle", "violoncelles", "violoncell", "cello", "celli", "cellos",
          "vc", "vlc", "vcl", "첼로"}
_BASS = {"contrabass", "contrabasses", "contrabasso", "contrabassi", "contrabbasso", "contrabbassi", "kontrabass",
         "kontrabässe", "contrebasse", "contrebasses", "doublebass", "violone", "cb", "db",
         "콘트라베이스", "더블베이스"}
_BASS_PAIRS = {("double", "bass"), ("double", "basses"), ("contra", "bass"), ("string", "bass"),
               ("upright", "bass"), ("더블", "베이스"), ("콘트라", "베이스")}
_VIOLIN = {"violin", "violins", "violino", "violini", "violine", "violinen", "violon", "violons", "vln", "vlns",
           "vn", "vns", "vl", "geige", "geigen", "바이올린"}
_VIOLA = {"viola", "violas", "viole", "vla", "vlas", "va", "bratsche", "bratschen", "비올라"}
# A name for the lowest line that does not say which instrument plays it: the owner's answer is the contrabass.
_PLAIN_BASS = {"bass", "basses", "basso", "bassi", "베이스"}
# Words that make a "bass" a bass guitar, a synth or a continuo part, not a string's.
_NOT_A_STRING_BASS = {"continuo", "electric", "elec", "fretless", "slap", "fingered", "picked", "sub", "kick"}
# A word of another instrument: a name that holds one is not a string's ("Contrabass Clarinet", "Clarinet in Db").
_NOT_STRINGS = {
    "flute", "flutes", "flauto", "flauti", "flöte", "piccolo", "oboe", "oboes", "oboi", "clarinet", "clarinets",
    "clarinetto", "clarinetti", "klarinette", "bassoon", "bassoons", "fagott", "fagotto", "fagotti", "sax", "saxophone",
    "horn", "horns", "corno", "corni", "trumpet", "trumpets", "tromba", "trombe", "trompete", "trombone", "trombones",
    "tromboni", "posaune", "tuba", "timpani", "timp", "pauken", "percussion", "drum", "drums", "triangle", "triangolo",
    "cymbals", "piatti", "harp", "arpa", "piano", "pianoforte", "klavier", "organ", "organo", "celesta", "harpsichord",
    "cembalo", "guitar", "guitars", "lute", "synth", "voice", "vocal", "choir", "chorus", "coro", "soprano", "sop",
    "tenor", "baritone",
}
# Words that name a string instrument whatever stands beside them ("Tenor Violin", "Piano Quintet - Violin I").
_SURELY_STRINGS = _VIOLIN | _VIOLA | _CELLO
_FIRST = {"1", "i", "one", "first", "primo", "prima", "erste", "퍼스트"}
_SECOND = {"2", "ii", "two", "second", "secondo", "seconda", "zweite", "세컨드", "세컨"}


def _tokens(name: str) -> list[str]:
    """The words of a name. Of "staff:voice" (LilyPond) the staff, or the voice when there is no
    staff; "ViolinII" and "violiniI" are a word and a number, as are "Vn1" and "제2바이올린"."""
    before, _, after = name.partition(":")
    part = before.strip() or after.strip()
    part = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", part)
    part = re.sub(r"(?<=\D)(?=\d)|(?<=\d)(?=\D)", " ", part)
    return [word for word in re.split(r"[\W_]+", part.lower()) if word]


def named(name: str) -> str | None:
    """The instrument a track's name plainly says, else None."""
    tokens = _tokens(name)
    words = set(tokens)
    if words & _NOT_STRINGS and not words & _SURELY_STRINGS:
        return None
    if words & _CELLO:
        return "vc"
    if words & _BASS or set(zip(tokens, tokens[1:])) & _BASS_PAIRS:
        return "cb"
    if words & _VIOLIN:
        return _which_violin(tokens)
    if words & _VIOLA:
        return "va"
    if words & _PLAIN_BASS and not words & _NOT_A_STRING_BASS:
        return "cb"
    return None


def _which_violin(tokens: list[str]) -> str:
    """vn1 or vn2 by the number next to a violin word (the word after it, else the one before it),
    so that "Quartet No. 2 - Violin I" is the first; only when no violin word has a number beside
    it does a number elsewhere in the name count ("2nd Violin"); with none it is vn1."""
    def which(word: str) -> str | None:
        return "vn1" if word in _FIRST else "vn2" if word in _SECOND else None

    for place, word in enumerate(tokens):
        if word in _VIOLIN:
            for beside in (*tokens[place + 1:place + 2], *tokens[max(0, place - 1):place]):
                if which(beside):
                    return which(beside)
    return next((which(word) for word in tokens if which(word)), "vn1")


_PITCH = re.compile(r"([A-Ga-g])([#b]?)(-?\d+)")
_SEMITONES = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}
_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")


def pitch_number(text: str) -> int:
    """"G3" -> 55, "C4" -> 60, "F#6" -> 90, "Bb2" -> 46, "48" -> 48; anything else is a ValueError."""
    text = text.strip()
    if text.isascii() and text.isdigit():
        number = int(text)
    else:
        found = _PITCH.fullmatch(text)
        if not found:
            raise ValueError(f"not a pitch: {text!r}")
        letter, accidental, octave = found.groups()
        number = (int(octave) + 1) * 12 + _SEMITONES[letter.lower()] + {"": 0, "#": 1, "b": -1}[accidental]
    if not 0 <= number <= 127:
        raise ValueError(f"pitch out of 0..127: {text!r}")
    return number


def pitch_name(number: int) -> str:
    """55 -> "G3", 61 -> "C#4"."""
    return f"{_NAMES[number % 12]}{number // 12 - 1}"
