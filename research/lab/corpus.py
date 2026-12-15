"""The scores as the stage's corpus: for every work one MIDI file with a track for each string part, and a table
of the works (`index.json`) that everything after reads.

A part's instrument is read from its name (`strings.instrument_of`); a few parts whose name says what they are
not are read by hand (`BY_HAND`). A work is left out, with its reason, when its score cannot be read, when a
part's name may be a string's but cannot be read, or when fewer than three string parts have notes.

The notes written are the notes read: every onset and length becomes a whole number of ticks (the file's ppq
is chosen for that), and only what one MIDI track cannot hold changes: notes of one pitch that sound at once
in one part (see `_one_at_a_time`), counted in the work's `left_out` as "doubled".

MusicNet's string quartets come in apart (`convert_musicnet`), as a set to compare with public research, never
to train on: their reference MIDI files are taken as they are, and which track is whose (`musicnet_reading`), and
which scores of the quartets are the same works (`musicnet_works`), come from a table checked by eye
(`tables/musicnet.json`), made by the rules when there is none.

The sketches a work is scored on are made from its file by the program's own `sketch.merge` and kept, with their
answers, in a folder beside the parts (`sketch_of`), each with a record of what made it (`stored_sketch`).

Training takes its works from `train_works` only: the works the split puts in train, and the works of a corpus added
later that the guard (`guard.clashes`) lets through.
"""

import bisect
import csv
import functools
import hashlib
import io
import itertools
import json
import math
import re
import statistics
import tarfile
import unicodedata
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from fractions import Fraction
from pathlib import Path
from typing import Callable, Iterable, Mapping, Sequence

import mido

import strings_separator
from strings_separator.instruments import STRINGS
from strings_separator.midi_io import Document, Note, Track, UnsupportedMidi, parse_midi
from strings_separator.project import note_id, split_note_id
from strings_separator.sketch import Sketch, merge, truth_from_json, truth_to_json

from .fetch import check_fetched
from .guard import TEST_PIECES, clashes, kept_label, music, piece_label
from .musicxml import XPart, XScore, read_musicxml
from .strings import instrument_of, maybe_strings

CORPORA = ("quartets", "orchestra")  # the corpora read from scores; MusicNet's MIDI files come in apart
MUSICNET = "musicnet"
_PROGRAMS = {"vn1": 40, "vn2": 40, "va": 41, "vc": 42, "cb": 43}
_CHANNELS = (*range(9), *range(10, 16))  # in turn; 9 is the drums'
_VELOCITY = 80
_PPQ_STEP = 480  # the ppq is the smallest multiple of this that makes every time whole...
_PPQ_MOST = 32767  # ...unless that is more than a MIDI file can hold:
_PPQ_ROUNDED = 15360  # then this, and times go to the nearest tick
_LEFT_OUT_KINDS = ("grace", "cue", "unpitched", "invisible", "doubled")
# One person under two names in the two corpora's folders: the name the split knows them by.
_SAME_PERSON = {"Haydn, Franz": "Haydn, Joseph"}

# Parts whose name says what they are not, found by looking at the scores: (work id, part id) -> (the part's
# name, the instrument or None for a part no player plays). The name is the one the part was read under: when a
# work or a part is not there, or is named otherwise (another pin of the corpus may number its parts anew), the
# conversion stops rather than give another part this reading without a word.
BY_HAND: dict[tuple[str, str], tuple[str, str | None]] = {
    # Berg, Quartet Op.3: the two staves named "Klang" show the sound of harmonics (15 and 9 notes); the players'
    # notes are in the violin parts. The name may be a string's, so without this the work would be left out.
    ("sq8955300", "P1"): ("Klang", None),
    ("sq8955300", "P6"): ("Klang", None),
    # Janáček, Quartet No.1: the second "Violoncello" is an ossia staff of the cello in bar 5 (its part name is
    # not printed), an alternative to what the cello plays, not a second cello.
    ("sq7158117", "P5"): ("Violoncello", None),
    # Boulanger, D'un matin de printemps: the last "Violin" is a staff hidden in every system (751 notes that
    # double the tune of the flutes and violins); two divided parts are named only "Violin" and "Violins", and
    # their abbreviations say they are the second violins ("Vln. 2 Solo", "Vln 2 div.").
    ("D'un_matin_de_printemps", "P41"): ("Violin", None),
    ("D'un_matin_de_printemps", "P32"): ("Violin", "vn2"),
    ("D'un_matin_de_printemps", "P34"): ("Violins", "vn2"),
}


# What a reader is told when the data on disk is not what the index, the split or a table says. The likeliest cause
# is a fetch or a conversion that did not finish, never the committed files (the split, the tables checked by eye).
COMPLETE_THE_DATA = ("The data is probably not all fetched or converted: check it with `uv run python fetch_data.py "
                     "--check`, then convert it with `uv run python convert_scores.py` (in the research folder).")


class Incomplete(ValueError):
    """What a command needs is not on disk as the index, the split or a table says. The message is the sentence the
    command ends with."""


@dataclass(frozen=True)
class Work:
    id: str
    corpus: str
    composer: str  # "Family, Given", as the folders have it
    work: str  # what the movements of one work share: the unit of the split
    title: str
    file: str  # the MIDI file, from the parts folder ("quartets/sq7313978.mid")
    parts: dict[str, str]  # track id -> vn1 ... cb
    notes: dict[str, int]  # instrument -> notes written
    tempo_stated: bool  # False: the score names no tempo, and the file plays at 120
    left_out: dict[str, int]  # notes of the chosen parts not written, by kind (only the kinds that occur)
    flags: tuple[str, ...]  # rounded, uneven, shared_bass, continuo, duplicate: sorted, each once


@dataclass(frozen=True)
class _Written:
    midi: bytes
    parts: dict[str, str]
    flags: tuple[str, ...]
    notes: dict[str, int]
    doubled: int


def to_midi(score: XScore, chosen: Sequence[tuple[XPart, str]]) -> tuple[bytes, dict[str, str], tuple[str, ...]]:
    """A format 1 file: tempos and time signatures in its first chunk, then a track for each chosen part
    (instrument vn1 ... cb, "vc+cb" or "continuo") that has notes, named as the part, with its instrument's
    program and a channel of its own in turn (never 9). A staff the cellos and basses share becomes two tracks,
    the basses an octave lower; a continuo part a cello's. Returns the file, {track id: instrument} and the
    flags. A note of no length is refused with a ValueError."""
    written = _write(score, chosen)
    return written.midi, written.parts, written.flags


def _write(score: XScore, chosen: Sequence[tuple[XPart, str]]) -> _Written:
    flags = {"uneven"} if score.uneven > 0 else set()
    chosen = [(part, instrument) for part, instrument in chosen if part.notes]
    for part, _ in chosen:
        for note in part.notes:
            if note.length <= 0:
                raise ValueError(f"part {part.id} has a note of no length at {note.onset}")

    # Notes, and the bar lines with them, fall on whole ticks; a tempo between two ticks goes to the nearer.
    times = [time for part, _ in chosen for note in part.notes for time in (note.onset, note.length)]
    ppq = math.lcm(_PPQ_STEP, *(time.denominator for time in (*times, *score.measures, score.length)))
    if ppq > _PPQ_MOST:
        ppq = _PPQ_ROUNDED
        flags.add("rounded")

    def tick(time: Fraction) -> int:
        return math.floor(time * ppq + Fraction(1, 2))

    tracks: list[tuple[str, str, list[list[int]]]] = []  # (name, instrument, [tick, length, pitch]...)
    doubled = 0
    for part, instrument in chosen:
        # Start and end go to their nearest ticks, so that notes that follow one another still do.
        notes = [[tick(n.onset), max(1, tick(n.onset + n.length) - tick(n.onset)), n.pitch] for n in part.notes]
        notes, changed = _one_at_a_time(notes)
        doubled += changed
        if instrument == "vc+cb":
            if min(pitch for _, _, pitch in notes) < 12:
                raise ValueError(f"part {part.id}: the basses would sound below MIDI's lowest note")
            tracks += [(part.name, "vc", notes), (part.name, "cb", [[t, d, p - 12] for t, d, p in notes])]
            flags.add("shared_bass")
        elif instrument == "continuo":
            tracks.append((part.name, "vc", notes))
            flags.add("continuo")
        elif instrument in _PROGRAMS:
            tracks.append((part.name, instrument, notes))
        else:
            raise ValueError(f"part {part.id}: no instrument {instrument!r}")

    file = mido.MidiFile(type=1, ticks_per_beat=ppq)
    file.tracks.append(_conductor(score, ppq, tick))
    parts, counts = {}, Counter()
    for place, (name, instrument, notes) in enumerate(tracks):
        file.tracks.append(_track(name, _CHANNELS[place % len(_CHANNELS)], _PROGRAMS[instrument], notes))
        parts[str(place + 1)] = instrument
        counts[instrument] += len(notes)
    out = io.BytesIO()
    file.save(file=out)
    return _Written(out.getvalue(), parts, tuple(sorted(flags)),
                    {instrument: counts[instrument] for instrument in STRINGS if counts[instrument]}, doubled)


def _one_at_a_time(notes: list[list[int]]) -> tuple[list[list[int]], int]:
    """A part's notes as one MIDI track can hold them: of one pitch begun at one tick one note (the longer),
    and a note begun while another of its pitch sounds ends that other there (as `sketch.merge` does within a
    sketch track). Returns them by tick and pitch, and how many notes were merged into another or cut short."""
    at: dict[tuple[int, int], list[int]] = {}
    changed = 0
    for note in sorted(notes, key=lambda n: (n[0], n[2])):
        same = at.get((note[0], note[2]))
        if same is None:
            at[(note[0], note[2])] = list(note)
        else:
            same[1] = max(same[1], note[1])
            changed += 1
    merged = sorted(at.values(), key=lambda n: (n[0], n[2]))
    sounding: dict[int, list[int]] = {}
    for note in merged:
        before = sounding.get(note[2])
        if before is not None and before[0] + before[1] > note[0]:
            before[1] = note[0] - before[0]
            changed += 1
        sounding[note[2]] = note
    return merged, changed


def _conductor(score: XScore, ppq: int, tick: Callable[[Fraction], int]) -> mido.MidiTrack:
    events = []
    for time, bpm in score.tempos:
        tempo = round(60_000_000 / bpm)
        if not 0 < tempo <= 0xFFFFFF:
            raise ValueError(f"a tempo a MIDI file cannot hold: {bpm} quarter notes a minute")
        events.append((tick(time), mido.MetaMessage("set_tempo", tempo=tempo)))
    events += [(at, mido.MetaMessage("time_signature", numerator=numerator, denominator=denominator))
               for at, numerator, denominator in _signatures(score, ppq, tick)]
    track, now = mido.MidiTrack(), 0
    for at, message in sorted(events, key=lambda e: e[0]):  # stable: at one tick the tempos, then the metre
        track.append(message.copy(time=at - now))
        now = at
    track.append(mido.MetaMessage("end_of_track", time=max(0, tick(score.length) - now)))
    return track


def _signatures(score: XScore, ppq: int, tick: Callable[[Fraction], int]) -> list[tuple[int, int, int]]:
    """The time signatures that make the file's bar lines the score's. A measure as long as the signature in
    force keeps it; one of another length (a pickup, half a measure at a repeat, a short last measure) gets a
    signature of its own length when one can be written (n/d, d a power of two up to 32), and the signature in
    force is written again where the next measure begins. A change of signature begins a bar where it stands
    (`meter.bar_ticks`), so a measure no signature is as long as (a triplet's third, a bar a tick longer from a
    tuplet rounded in one part) gets the shortest signature of the beat in force that holds it: no bar line
    falls inside it, and the next measure's signature begins the next bar where the score does."""
    meters = sorted(score.meters, key=lambda m: m[0])
    starts = [tick(start) for start in score.measures]
    ends = starts[1:] + [tick(score.length)]
    written: list[tuple[int, int, int]] = []
    since, on_grid = 0, True  # where the last signature was written; whether its bars fall where this measure begins
    for begins, start, end in zip(score.measures, starts, ends):
        in_force = next(((n, d) for at, n, d in reversed(meters) if at <= begins), (4, 4))
        if not _writable(*in_force):
            raise ValueError(f"a time signature a MIDI file cannot hold: {in_force[0]}/{in_force[1]}")
        wanted = in_force if end - start == _bar(in_force, ppq) else (
            _fitting(end - start, ppq, in_force[1]) or _holding(end - start, ppq, in_force[1]))
        if not written or wanted != written[-1][1:] or not on_grid:
            written.append((start, *wanted))
            since = start
        on_grid = (end - since) % _bar(written[-1][1:], ppq) == 0
    return written


def _bar(signature: tuple[int, int], ppq: int) -> Fraction:
    numerator, denominator = signature
    return Fraction(4 * ppq * numerator, denominator)


def _writable(numerator: int, denominator: int) -> bool:
    return 1 <= numerator <= 255 and denominator >= 1 and denominator & (denominator - 1) == 0


def _fitting(ticks: int, ppq: int, beat: int) -> tuple[int, int] | None:
    """A signature n/d that is `ticks` long, d a power of two up to 32: the beat in force first, else the
    smallest d that fits."""
    for denominator in (beat, 1, 2, 4, 8, 16, 32):
        if denominator > 32:
            continue
        numerator = Fraction(ticks * denominator, 4 * ppq)
        if numerator.denominator == 1 and _writable(int(numerator), denominator):
            return int(numerator), denominator
    return None


def _holding(ticks: int, ppq: int, beat: int) -> tuple[int, int]:
    """The shortest signature at least `ticks` long: of the beat in force, else of the longest beat it takes
    (a measure longer than 255 beats)."""
    for denominator in (beat, 1, 2, 4, 8, 16, 32):
        numerator = max(1, math.ceil(Fraction(ticks * denominator, 4 * ppq)))
        if _writable(numerator, denominator):
            return numerator, denominator
    raise ValueError(f"a measure no time signature can hold ({ticks} ticks)")


def _track(name: str, channel: int, program: int, notes: list[list[int]]) -> mido.MidiTrack:
    # At one tick: the ends of notes first, then the beginnings; among these by pitch.
    events = []
    for at, length, pitch in notes:
        events.append((at, 1, pitch, mido.Message("note_on", channel=channel, note=pitch, velocity=_VELOCITY)))
        events.append((at + length, 0, pitch, mido.Message("note_off", channel=channel, note=pitch, velocity=0)))
    # In UTF-8, which parse_midi reads first (mido writes text as Latin-1).
    track = mido.MidiTrack([mido.MetaMessage("track_name", name=name.encode("utf-8").decode("latin-1")),
                            mido.Message("program_change", channel=channel, program=program)])
    now = 0
    for at, _, _, message in sorted(events, key=lambda e: e[:3]):
        track.append(message.copy(time=at - now))
        now = at
    track.append(mido.MetaMessage("end_of_track", time=0))
    return track


# --- the table of the works ---------------------------------------------------------------------------------


def write_index(parts_dir: Path, works: Sequence[Work]) -> None:
    rows = [{**asdict(work), "flags": list(work.flags)} for work in sorted(works, key=lambda w: w.id)]
    _write_json(parts_dir / "index.json", rows)


def read_index(parts_dir: Path) -> tuple[Work, ...]:
    if not (parts_dir / "index.json").exists():
        raise Incomplete(f"There are no parts files (no index.json in {parts_dir}). Make them with `uv run python "
                         "fetch_data.py`, then `uv run python convert_scores.py` (in the research folder).")
    rows = json.loads((parts_dir / "index.json").read_text(encoding="utf-8"))
    return tuple(Work(**{**row, "flags": tuple(row["flags"])}) for row in rows)


def formation_of(instruments: Iterable[str]) -> tuple[str, ...]:
    """The instruments, each once, in the standard order."""
    present = set(instruments)
    return tuple(instrument for instrument in STRINGS if instrument in present)


def parts_file(parts_dir: Path, work: Work) -> Path:
    """The parts file of a work, which must be there: the index names it."""
    path = parts_dir / work.file
    if not path.exists():
        raise Incomplete(f"The parts file {work.file} that the index names is not in {parts_dir}. {COMPLETE_THE_DATA}")
    return path


def load(parts_dir: Path, work: Work) -> tuple[Document, dict[str, str]]:
    """A work's file as the program reads it, and {track id: instrument}: what `sketch.merge` takes."""
    return parse_midi(parts_file(parts_dir, work).read_bytes()), dict(work.parts)


# --- the works training takes -------------------------------------------------------------------------------------

RESEARCH_DIR = Path(__file__).resolve().parents[1]
# The table checked by eye of MusicNet's quartets; its "works" are MusicNet's works, with their scores in the quartets.
MUSICNET_TABLE = RESEARCH_DIR / "tables" / "musicnet.json"
RAW_DIR = RESEARCH_DIR / "data" / "raw"  # what fetch_data.py fetched
SAMPLES_DIR = RESEARCH_DIR.parent / "samples"  # the program's test pieces


def musicnet_names(raw_dir: Path) -> list[str]:
    """Every work of MusicNet, whatever its ensemble, as "<composer>|<composition>, <catalogue name>" (its composer
    spelled as in the other corpora where `musicnet_recordings` knows how), each once, sorted: from its metadata,
    `<raw_dir>/musicnet/musicnet_metadata.csv`."""
    metadata = raw_dir / MUSICNET / "musicnet_metadata.csv"
    if not metadata.exists():
        raise Incomplete(f"There is no {metadata.name} in {metadata.parent}. {COMPLETE_THE_DATA}")
    with metadata.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    return sorted({f"{_MUSICNET_COMPOSERS.get(row['composer'].strip(), row['composer'].strip())}|"
                   f"{row['composition'].strip()}, {row['catalog_name'].strip()}" for row in rows})


def guard_for(works: Sequence[Work], where: Mapping[str, str], *, parts_dir: Path, splits: Path,
              raw_dir: Path = RAW_DIR, samples_dir: Path = SAMPLES_DIR, musicnet_table: Path = MUSICNET_TABLE) -> dict:
    """What the guard compares a work added later with, as `guard.clashes` takes it: by name, the test pieces
    (`TEST_PIECES`), every work MusicNet's metadata names, the split's test composers and the works the split keeps
    out of training (val, test, held); by notes (`guard.music`), the files of `samples_dir`, every MusicNet recording
    of its archive (of every ensemble; one that cannot be read is protected by its name only) and the parts files of
    those kept-out works, the common phrases counted over these and the split's train works. `notes` reads an added
    work's parts file, None when it cannot be read. `works` is the index, `where` the split's {id: set}. Every file is
    read again on each call (about six hundred files, the archive once: about forty seconds)."""
    if not musicnet_table.exists():
        raise Incomplete(f"There is no {musicnet_table.name}. It is kept in the repository (checked by eye): "
                         "restore it with git.")
    archive = raw_dir / MUSICNET / "musicnet_midis.tar.gz"
    if not archive.exists():
        raise Incomplete(f"There is no {archive.name} in {archive.parent}. {COMPLETE_THE_DATA}")
    musicnet = sorted({*musicnet_names(raw_dir), *json.loads(musicnet_table.read_text(encoding="utf-8"))["works"],
                       *(work.work for work in works if work.corpus == MUSICNET)})
    kept_out = [work for work in works if work.corpus in CORPORA and where[work.id] != "train"]

    def read(work: Work) -> Document:
        return parse_midi(parts_file(parts_dir, work).read_bytes())

    pieces = {piece.file: piece for piece in TEST_PIECES}
    protected = [(piece_label(pieces[path.name]) if path.name in pieces else f"the test piece {path.name}",
                  parse_midi(path.read_bytes())) for path in sorted(samples_dir.glob("*.mid"))]
    for recording in musicnet_recordings(raw_dir, None):
        try:
            protected.append((f"MusicNet's {recording.composer}: {recording.title} ({recording.id})",
                              parse_midi(recording.data)))
        except (UnsupportedMidi, TypeError):  # a file that cannot be read, or none in the archive
            continue
    protected += [(kept_label(work), read(work)) for work in kept_out]
    reference = (read(work) for work in works if work.corpus in CORPORA and where[work.id] == "train")

    def notes(work: Work) -> Document | None:
        try:
            return read(work)
        except UnsupportedMidi:
            return None

    return dict(test_pieces=TEST_PIECES, musicnet=musicnet,
                test_composers=json.loads(splits.read_text(encoding="utf-8"))["test_composers"], kept_out=kept_out,
                music=music(protected, reference), notes=notes)


def train_works(parts_dir: Path, splits: Path, *, musicnet_table: Path = MUSICNET_TABLE, raw_dir: Path = RAW_DIR,
                samples_dir: Path = SAMPLES_DIR, say: Callable[[str], None] = lambda line: None) -> tuple[Work, ...]:
    """The works training may take its examples from, in the index's order: the works of the scores' corpora that the
    split (`splits`, the file splits.json) puts in train, and the works of a corpus added later (any corpus but those
    and MusicNet) that the guard lets through (`guard.clashes`, by name and by notes, against what `guard_for` gives
    it). Never a work of val, test or held, nor a MusicNet movement. Each added work left out is said, with what it
    clashed with and why; so is one whose id is the split's, which could be taken for that work. The index must fit
    the split (`splits.check_fit`): a work of the scores' corpora the split does not name is data not completely
    converted, not a work added later. It changes nothing: a training example is made of an added work only when
    these works are given with it (`examples.example(..., let_through=)`)."""
    from .splits import check_fit, read_split  # here, not above: that module imports this one

    works = read_index(parts_dir)
    where = read_split(splits)
    check_fit(works, where)
    guard = guard_for(works, where, parts_dir=parts_dir, splits=splits, raw_dir=raw_dir, samples_dir=samples_dir,
                      musicnet_table=musicnet_table)
    added = [work for work in works if work.corpus not in (*CORPORA, MUSICNET)]

    def named(work: Work) -> str:
        return f"{work.id} ({work.corpus}: {work.composer}, {work.title})"

    refused = set()
    for work in added:
        if work.id in where:
            say(f"{named(work)} is left out of training: its id is one of the split's ({where[work.id]})")
            refused.add(work.id)
    for clash in clashes([work for work in added if work.id not in refused], **guard):
        say(f"{named(clash.work)} is left out of training: it clashes with {clash.against}: {clash.why}")
        refused.add(clash.work.id)
    return tuple(work for work in works if (work.corpus in CORPORA and where[work.id] == "train")
                 or (work.corpus not in (*CORPORA, MUSICNET) and work.id not in refused))


# --- the sketches of a work ---------------------------------------------------------------------------------------

# The sketches a work is scored on: variant -> the settings of `merge`. The first three are those the program makes
# of its test pieces (`sketch.sketches_of`); "played" is shaken as "human" is, with a player's overlaps.
VARIANTS = {"one": {"layout": "one", "human": None}, "two": {"layout": "two", "human": None},
            "human": {"layout": "one", "human": 1}, "played": {"layout": "one", "human": 1, "overlaps": "played"}}
# The variants of the default sheet (`evaluate.py --variant all`), which are also the sketches samples/sketches/ keeps
# of each test piece and those the rules are fitted on; played is scored only when it is named.
DEFAULT_VARIANTS = ("one", "two", "human")


def instruments_to_drop(drop: Sequence[str]) -> tuple[str, ...]:
    """The instruments of `drop` in the standard order, each once; an instrument that is no string's is refused."""
    unknown = sorted(set(drop) - set(STRINGS))
    if unknown:
        raise ValueError(f"no instrument to drop: {', '.join(unknown)} (they are {', '.join(STRINGS)})")
    return tuple(instrument for instrument in STRINGS if instrument in drop)


def sketch_name(id: str, variant: str, drop: Sequence[str] = ()) -> str:
    """The name of a kept sketch, without its ending: `<id>.<variant>[.drop-<instruments>]`."""
    dropped = instruments_to_drop(drop)
    return f"{id}.{variant}" + (f".drop-{'-'.join(dropped)}" if dropped else "")


def sketch_of(data_dir: Path, work: Work, *, layout: str = "one", human: int | None = None, overlaps: str = "short",
              drop: Sequence[str] = ()) -> tuple[Document, dict[str, frozenset[str]], dict[str, tuple[str, ...]]]:
    """A sketch of a work's parts (those of `drop`'s instruments left out), as `merge` makes it: its Document, the
    instruments that play each note, and the tracks of the parts file that play it. It is kept in
    `data_dir/sketches/<corpus>/<id>.<variant>[.drop-<instruments>].mid` with its answer beside it
    (`.truth.json`) and read from there when what made it is what is there now (`stored_sketch`);
    the variant is one, two, human (layout one, seed 1) or played (human with the played overlaps), which is all a
    file's name can tell apart. The record of a variant made before the played overlaps names no overlaps, as
    before, so that what was kept then is still read."""
    wanted = {"layout": layout, "human": human, **({} if overlaps == "short" else {"overlaps": overlaps})}
    variant = next((name for name, settings in VARIANTS.items() if settings == wanted), None)
    if variant is None:
        raise ValueError(f"no variant of a sketch has layout {layout!r}, seed {human!r} and overlaps {overlaps!r}: "
                         "they are " + ", ".join(f"{name} ({settings['layout']}, {settings['human']}, "
                                                 f"{settings.get('overlaps', 'short')})"
                                                 for name, settings in VARIANTS.items()))
    dropped = instruments_to_drop(drop)
    kept = {track: instrument for track, instrument in work.parts.items() if instrument not in dropped}
    return stored_sketch(data_dir / "sketches" / work.corpus / sketch_name(work.id, variant, dropped),
                         parts_file(data_dir / "parts", work), kept, {**wanted, "drop": dropped},
                         lambda doc: merge(doc, kept, layout=layout, human=human, overlaps=overlaps))


@functools.cache
def code_stamp() -> str:
    """The program's code a sketch is made by: the SHA-256 (hex) of every top-level module of the package (the
    `*.py` directly in its folder), in the order of their names, each as its name and its bytes. A sketch depends on
    several of them (sketch, midi_io, tempo, meter, project, instruments), and a wrong guess of which is worse than
    making the sketches again; the engines' subpackage (`separate/`) is left out, so that changing an engine does
    not make them again."""
    digest = hashlib.sha256()
    for file in sorted(Path(strings_separator.__file__).parent.glob("*.py"), key=lambda file: file.name):
        data = file.read_bytes()
        digest.update(f"{file.name}\0{len(data)}\0".encode("utf-8"))
        digest.update(data)
    return digest.hexdigest()


def read_sketch(stem: Path) -> tuple[Document, dict[str, frozenset[str]], dict[str, tuple[str, ...]]] | None:
    """The sketch `<stem>.mid` with its answer `<stem>.truth.json` (as `sketch_of` returns them), or None when either
    is missing or cannot be read, or the answer does not fit the sketch (it must name every note of the sketch tracks
    it names and nothing else, and give each original track its instrument). Nothing here says what made them: the
    program's own test pieces are read so; what this stage keeps is read through `stored_sketch`."""
    try:
        return _sketch_from(_beside(stem, ".mid").read_bytes(), _beside(stem, ".truth.json").read_bytes())
    except OSError:
        return None


def _sketch_from(midi: bytes, answer: bytes):
    try:
        doc = parse_midi(midi)
        tracks, parts = truth_from_json(json.loads(answer.decode("utf-8")))
    except (ValueError, KeyError, AttributeError, TypeError):  # a file that is no sketch or no answer
        return None
    named = {split_note_id(id)[0] for id in tracks}
    notes = {note_id(track.id, index) for track in doc.tracks if track.id in named for index in range(len(track.notes))}
    if notes != set(tracks) or not {track for played in tracks.values() for track in played} <= set(parts):
        return None
    return doc, {id: frozenset(parts[track] for track in played) for id, played in tracks.items()}, tracks


def stored_sketch(stem: Path, source: Path, parts: Mapping[str, str], settings: Mapping,
                  make: Callable[[Document], Sketch]
                  ) -> tuple[Document, dict[str, frozenset[str]], dict[str, tuple[str, ...]]]:
    """The sketch `make` makes of the file `source` with the tracks of `parts` (and `settings`, what else decides
    it), kept as `<stem>.mid` with its answer `<stem>.truth.json` and a record of what made them,
    `<stem>.made.json`: the SHA-256 of the source, the parts, the settings, the `code_stamp`, and the SHA-256 of the
    two files as written. The kept pair is read only when its record says the same as the present source, parts,
    settings and code, and its files are the ones written; else the sketch is made again. The record is removed
    before and written after the two files (each under a passing name, then renamed), so that whatever a run
    leaves when it is interrupted, no record vouches for it."""
    data = source.read_bytes()
    record = json.loads(json.dumps({"source": _sha256(data), "parts": dict(parts), "settings": dict(settings),
                                    "code": code_stamp()}))  # as it reads back from the file
    made = _beside(stem, ".made.json")
    try:
        kept = json.loads(made.read_text(encoding="utf-8"))
        midi, answer = _beside(stem, ".mid").read_bytes(), _beside(stem, ".truth.json").read_bytes()
    except (OSError, ValueError):
        kept = None
    if (isinstance(kept, dict) and {key: kept.get(key) for key in record} == record
            and kept.get("midi") == _sha256(midi) and kept.get("truth") == _sha256(answer)):
        found = _sketch_from(midi, answer)
        if found is not None:
            return found
    made.unlink(missing_ok=True)
    sketch = make(parse_midi(data))
    answer = (json.dumps(truth_to_json(sketch, parts), ensure_ascii=False) + "\n").encode("utf-8")
    stem.parent.mkdir(parents=True, exist_ok=True)
    _put(_beside(stem, ".mid"), sketch.midi)
    _put(_beside(stem, ".truth.json"), answer)
    _put(made, (json.dumps({**record, "midi": _sha256(sketch.midi), "truth": _sha256(answer)}, ensure_ascii=False,
                           indent=1) + "\n").encode("utf-8"))
    return parse_midi(sketch.midi), {id: frozenset(parts[track] for track in played)
                                     for id, played in sketch.truth.items()}, dict(sketch.truth)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _beside(stem: Path, suffix: str) -> Path:
    return stem.with_name(stem.name + suffix)  # not with_suffix: a stem holds dots ("sq1.one.drop-vn2")


def _put(path: Path, data: bytes) -> None:
    passing = _beside(path, ".partial")
    passing.write_bytes(data)
    passing.replace(path)


def _rows(parts_dir: Path) -> tuple[Work, ...]:
    return read_index(parts_dir) if (parts_dir / "index.json").exists() else ()


def _put_rows(parts_dir: Path, corpora: Sequence[str], works: Sequence[Work]) -> None:
    """The index with the rows of `corpora` made anew from `works`; the rows of the other corpora stay as they
    are, so that one corpus can be converted again without the others."""
    write_index(parts_dir, [*(work for work in _rows(parts_dir) if work.corpus not in corpora), *works])


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(data, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))


# --- the fetched folders --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Source:
    id: str
    corpus: str
    composer: str
    work: str
    title: str
    path: Path


def fetched(raw_dir: Path, manifests_dir: Path, corpora: Sequence[str]) -> dict[str, tuple[str, ...]]:
    """The files of the corpora as their manifests name them, once the fetched data is exactly that (nothing
    missing, wrong or unnamed: `fetch_data.py --check`); else Incomplete, with what that check says."""
    entries, said = check_fetched(raw_dir, manifests_dir, corpora)
    if said:
        raise Incomplete("\n".join(said))
    return {corpus: tuple(entry.path for entry in entries[corpus]) for corpus in corpora}


def _score(corpus: str, path: str) -> bool:
    """Whether a file a manifest names is a score of its corpus."""
    if not path.endswith(".mxl"):
        return False
    if corpus == "quartets":
        return path.startswith("scores/") and path.rsplit("/", 1)[-1].startswith("sq")
    return path.startswith("data/")


def sources(raw_dir: Path, manifests_dir: Path) -> list[Source]:
    """The scores of both corpora that their manifests name (`fetched`), by corpus and then by id, with their
    composers, works and titles from the folders and the tables. Quartets: `quartets/scores/<composer>/<set>/
    sq<id>.mxl` (a set's folder holds the movements of one work when they are separate files) and
    `quartets/data/scores.tsv`. Orchestra: `orchestra/data/<composer>/<set>[/<movement>]/<name>.mxl` and the
    tables `scores.tsv`, `sets.tsv` beside them (which do not name every movement)."""
    named = fetched(raw_dir, manifests_dir, CORPORA)
    scores = {corpus: sorted(raw_dir / corpus / path for path in named[corpus] if _score(corpus, path))
              for corpus in CORPORA}
    found = []
    folder = raw_dir / "quartets" / "scores"
    titles = {row["id"]: row["name"] for row in _table(raw_dir / "quartets" / "data" / "scores.tsv")}
    for path in scores["quartets"]:
        where = path.parent.relative_to(folder).parts
        number = path.stem[2:]
        found.append(Source(path.stem, "quartets", _composer(where[0]), _plain("/".join(where[:2])),
                            _spaced(titles.get(number) or where[-1]), path))
    folder = raw_dir / "orchestra" / "data"
    sets = {row["id"]: row["name"] for row in _table(folder / "sets.tsv")}
    movements = {row["path"]: row for row in _table(folder / "scores.tsv")}
    for path in scores["orchestra"]:
        where = path.parent.relative_to(folder).parts
        row = movements.get("/".join(where), {})
        title = _spaced(sets.get(row.get("set_id", "")) or where[1])
        if len(where) > 2:
            title += f", {where[2]}"
        if row.get("name"):
            title += f": {_spaced(row['name'])}"
        found.append(Source(path.stem, "orchestra", _composer(where[0]), _plain("/".join(where[:2])), title, path))
    ids = Counter(source.id for source in found)
    if any(count > 1 for count in ids.values()):
        raise ValueError(f"two scores with one id: {sorted(id for id, count in ids.items() if count > 1)}")
    return found


def _table(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file, delimiter="\t"))


def _plain(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _spaced(text: str) -> str:
    """A name from a folder or a table, its underscores blanks."""
    return " ".join(_plain(text).replace("_", " ").split())


def _composer(folder: str) -> str:
    name = _spaced(folder)
    return _SAME_PERSON.get(name, name)


# --- converting -----------------------------------------------------------------------------------------------


def choose(score: XScore, id: str, by_hand: Mapping | None = None) -> tuple[list[tuple[XPart, str]], str | None]:
    """The string parts of a score that have notes, with their instruments; or why the work is left out. A part
    read by hand (`by_hand`, `BY_HAND` when None) must be there under the name it was read by, else ValueError."""
    by_hand = BY_HAND if by_hand is None else by_hand
    names = {part.id: part.name for part in score.parts}
    for (work, part_id), (name, _) in sorted(by_hand.items()):
        if work == id and names.get(part_id) != name:
            raise ValueError(f"{id} {part_id} is read by hand as the part named {name!r}, but "
                             + (f"it is named {names[part_id]!r}" if part_id in names else "the score has no such part")
                             + ": the table BY_HAND does not fit this score (another pin of the corpus?)")
    chosen, doubtful = [], []
    for part in score.parts:
        if (id, part.id) in by_hand:
            instrument = by_hand[(id, part.id)][1]
        else:
            instrument = instrument_of(part.name)
            if instrument is None and maybe_strings(part.name):
                doubtful.append(part.name)
        if instrument is not None and part.notes:
            chosen.append((part, instrument))
    if doubtful:
        return [], "a part that may be strings: " + ", ".join(repr(name) for name in doubtful)
    if len(chosen) < 3:
        return [], f"fewer than three string parts ({len(chosen)})"
    return chosen, None


def convert(raw_dir: Path, parts_dir: Path, left_out_file: Path, manifests_dir: Path, *,
            by_hand: Mapping | None = None, say: Callable[[str], None] = lambda line: None
            ) -> tuple[tuple[Work, ...], dict[str, str]]:
    """Every score the manifests name (`sources`, which refuses fetched data that is not exactly theirs) into
    `parts_dir`: `<corpus>/<id>.mid`, the rows of `index.json` (those of MusicNet stay as they are), and
    `names.json` (every part name of the scores read, with its count, for the check). The works left out and why
    go to `left_out_file`. A file of an earlier run that this one does not write is removed from the folders of
    the scores' corpora. The corpora's rows leave the index before the first file is written and come back at
    the end, so that an interrupted run leaves an index that claims none of the files it was writing. `by_hand`
    is `BY_HAND` when None."""
    by_hand = BY_HAND if by_hand is None else by_hand
    found = sources(raw_dir, manifests_dir)
    unmet = sorted({id for id, _ in by_hand} - {source.id for source in found})
    if unmet:
        raise ValueError(f"parts read by hand (BY_HAND) in works that are not among the scores: {', '.join(unmet)}: "
                         "the table does not fit these scores (another pin of the corpus?)")
    _put_rows(parts_dir, CORPORA, ())
    works, left_out = [], {}
    names = {corpus: Counter() for corpus in CORPORA}
    for place, source in enumerate(found, 1):
        say(f"[{place}/{len(found)}] {source.corpus} {source.id}")
        try:
            score = read_musicxml(source.path.read_bytes())
        except ValueError as error:
            left_out[source.id] = f"cannot be read: {error}"
            continue
        names[source.corpus].update(part.name for part in score.parts)
        chosen, why = choose(score, source.id, by_hand)
        if why is not None:
            left_out[source.id] = why
            continue
        try:
            written = _write(score, chosen)
        except ValueError as error:
            left_out[source.id] = f"cannot be written: {error}"
            continue
        file = f"{source.corpus}/{source.id}.mid"
        (parts_dir / source.corpus).mkdir(parents=True, exist_ok=True)
        (parts_dir / file).write_bytes(written.midi)
        counts = Counter()
        for part, _ in chosen:
            counts.update(part.left_out)
        counts["doubled"] += written.doubled
        works.append(Work(source.id, source.corpus, source.composer, source.work, source.title, file, written.parts,
                          written.notes, bool(score.tempos),
                          {kind: counts[kind] for kind in _LEFT_OUT_KINDS if counts[kind]}, written.flags))

    kept = {work.file for work in works}
    for corpus in CORPORA:
        for stale in sorted((parts_dir / corpus).glob("*.mid")):
            if f"{corpus}/{stale.name}" not in kept:
                stale.unlink()
    works.sort(key=lambda work: work.id)
    _put_rows(parts_dir, CORPORA, works)
    _write_json(parts_dir / "names.json", {corpus: dict(sorted(names[corpus].items())) for corpus in sorted(names)})
    left_out = dict(sorted(left_out.items()))
    _write_json(left_out_file, left_out)
    return tuple(works), left_out


# --- MusicNet ---------------------------------------------------------------------------------------------------

# The value of `ensemble` in MusicNet's metadata that means a string quartet.
MUSICNET_ENSEMBLE = "String Quartet"
# MusicNet names a composer by the family name only; the other corpora as "Family, Given".
_MUSICNET_COMPOSERS = {"Beethoven": "Beethoven, Ludwig van", "Brahms": "Brahms, Johannes",
                       "Dvorak": "Dvořák, Antonín", "Haydn": "Haydn, Joseph", "Mozart": "Mozart, Wolfgang Amadeus",
                       "Ravel": "Ravel, Maurice"}
_PLAYERS = ("vn1", "vn2", "va", "vc")  # a quartet's, from the highest
# General MIDI's programs (counted from 0) of the string players. Pizzicato strings are anyone's.
_PROGRAMS_OF = {40: "violin", 41: "va", 42: "vc", 45: "pizzicato"}
# An instrument rests while a track sounds when it sounds with at most this share of the track's notes (a note
# held over the beginning of the next is not playing along); two tracks sound together when either sounds with
# more than this share of the other's notes.
_RESTS = 0.1

# Tracks read by hand, found by looking at the files: (work id, track id) -> the instrument, or None for a track
# that is no part.
MUSICNET_BY_HAND: dict[tuple[str, str], str | None] = {
    # Ravel, Quartet in F, 4th movement: the track "Tempo" holds, besides the tempos, 79 notes of which 76 sound
    # at the pitch of another track's note (71 begin with it): the sequencer's flute and pizzicato colour over
    # the second violin's and the cello's harmonics and over the viola. By its first program it would be a
    # viola's, and the viola would be a true answer for notes that are the others'.
    ("mn2180", "9"): None,
}
# MusicNet works whose scores in the quartets are found by hand: work -> the quartets' ids.
MUSICNET_WORKS_BY_HAND: dict[str, tuple[str, ...]] = {
    # Ravel wrote one string quartet. MusicNet's catalogue name "35" is its number in Marnat's catalogue, which
    # the score's title ("String Quartet in F major") does not give.
    "Ravel, Maurice|String Quartet in F, 35": ("sq8482283",),
}


@dataclass(frozen=True)
class Recording:
    """A movement of a string quartet in MusicNet, as its metadata and its archive give it."""
    id: str  # "mn" and the recording's number
    composer: str  # spelled as in the other corpora
    work: str  # "<composer>|<composition>, <catalogue name>": what the movements of one work share
    title: str  # composition, catalogue name, movement
    catalogue: str  # the catalogue name as MusicNet writes it ("OP18NO1", "K465")
    data: bytes | None  # its reference MIDI file; None when the archive holds none


def musicnet_recordings(raw_dir: Path, ensemble: str | None = MUSICNET_ENSEMBLE) -> list[Recording]:
    """The recordings of MusicNet of one ensemble (its string quartets unless said; None: every one), by recording
    number: `musicnet/musicnet_metadata.csv` names them and `musicnet/musicnet_midis.tar.gz` holds a file for each,
    its name beginning with the number. The archive is read in memory, its regular files only; no name in it is
    ever a place to write to."""
    folder = raw_dir / MUSICNET
    with (folder / "musicnet_metadata.csv").open(encoding="utf-8", newline="") as file:
        rows = [row for row in csv.DictReader(file) if ensemble is None or row["ensemble"].strip() == ensemble]
    numbers = {row["id"].strip() for row in rows}
    data: dict[str, bytes] = {}
    with tarfile.open(folder / "musicnet_midis.tar.gz", "r:gz") as archive:
        for member in archive:
            number = re.match(r"\d*", member.name.rsplit("/", 1)[-1]).group()
            if member.isfile() and number in numbers:
                if number in data:
                    raise ValueError(f"the archive holds two files of recording {number}")
                data[number] = archive.extractfile(member).read()
    found = []
    for row in sorted(rows, key=lambda row: int(row["id"])):
        number, catalogue = row["id"].strip(), row["catalog_name"].strip()
        composer = _MUSICNET_COMPOSERS.get(row["composer"].strip(), row["composer"].strip())
        work = f"{row['composition'].strip()}, {catalogue}"
        found.append(Recording(f"mn{number}", composer, f"{composer}|{work}", f"{work}, {row['movement'].strip()}",
                               catalogue, data.get(number)))
    return found


def musicnet_reading(doc: Document, id: str, by_hand=MUSICNET_BY_HAND
                     ) -> tuple[list[tuple[Track, str | None, str]], str | None]:
    """How the tracks with notes of a MusicNet quartet are read: (track, instrument or None for no part, how), in
    the file's order; or ([], why) when the file cannot be told. In turn: by hand; by a name that reads as a
    quartet's instrument, over the program (the program is the sound the sequencer chose; a second voice of one
    player goes on a channel of its own, often with another sound); by the program, the violins whose names give
    no number in their order, the first the first violin; a pizzicato track no name reads to an instrument that
    rests while it sounds, the one whose middle pitch is nearest (see `_pizzicati`). Each of the four players
    must have a track."""
    tracks = [track for track in doc.tracks if track.notes]
    read: dict[str, tuple[str | None, str]] = {}
    violins, pizzicati = [], []
    for track in tracks:
        if (id, track.id) in by_hand:
            read[track.id] = (by_hand[(id, track.id)], "by hand")
            continue
        named, played = instrument_of(track.name), _PROGRAMS_OF.get(track.program)
        if named in _PLAYERS:
            agrees = played in (named, "pizzicato") or (played == "violin" and named in ("vn1", "vn2"))
            read[track.id] = (named, "name" if agrees else f"name, not program {track.program}")
        elif named is not None:
            return [], f"track {track.id} ({track.name!r}): a name of no quartet's instrument"
        elif played == "violin":
            violins.append(track)
        elif played == "pizzicato":
            pizzicati.append(track)
        elif played is not None:
            read[track.id] = (played, "program")
        else:
            return [], f"track {track.id} ({track.name!r}): program {track.program} and no name of a string"
    free = [number for number in ("vn1", "vn2") if number not in {instrument for instrument, _ in read.values()}]
    if len(violins) > len(free):
        return [], (f"{len(violins)} violin tracks without a number in their names, for {len(free)} "
                    f"violin{'s' * (len(free) != 1)}")
    read.update({track.id: (number, "program, in order") for track, number in zip(violins, free)})
    if pizzicati:
        given, why = _pizzicati(pizzicati, {track.id: track for track in tracks}, read)
        if why is not None:
            return [], why
        read.update(given)
    missing = [player for player in _PLAYERS if player not in {instrument for instrument, _ in read.values()}]
    if missing:
        return [], "no track for " + ", ".join(missing)
    return [(track, *read[track.id]) for track in tracks], None


def _pizzicati(pizzicati: Sequence[Track], tracks: dict[str, Track], read: dict[str, tuple[str | None, str]]
               ) -> tuple[dict[str, tuple[str, str]], str | None]:
    """The pizzicato tracks no name reads, given to the players together: each to one that rests while it sounds,
    the middle pitches as near as can be (the sum of the distances, the first such way in the players' order);
    tracks that sound together are different players, the higher track the higher player (below two players'
    middles either way round is as near, and only their order tells them)."""
    notes_of: dict[str, list[Note]] = defaultdict(list)
    for track_id, (instrument, _) in read.items():
        if instrument is not None:
            notes_of[instrument] += tracks[track_id].notes
    middle = {instrument: statistics.median(note.pitch for note in notes) for instrument, notes in notes_of.items()}
    resting = []
    for track in pizzicati:
        players = [player for player in _PLAYERS if player in notes_of
                   and _sounds_with(track.notes, notes_of[player]) <= _RESTS]
        if not players:
            return {}, f"pizzicato track {track.id}: no instrument rests while it sounds"
        resting.append(players)
    own = [statistics.median(note.pitch for note in track.notes) for track in pizzicati]
    together = [(a, b) for a, b in itertools.combinations(range(len(pizzicati)), 2)
                if max(_sounds_with(pizzicati[a].notes, pizzicati[b].notes),
                       _sounds_with(pizzicati[b].notes, pizzicati[a].notes)) > _RESTS]

    def apart(choice: tuple[str, ...], a: int, b: int) -> bool:
        """Two tracks that sound together: different players, the higher track the higher player."""
        above = _PLAYERS.index(choice[a]) < _PLAYERS.index(choice[b])
        return choice[a] != choice[b] and (own[a] == own[b] or above == (own[a] > own[b]))

    best, nearest = None, math.inf
    for choice in itertools.product(*resting):
        if not all(apart(choice, a, b) for a, b in together):
            continue
        distance = sum(abs(pitch - middle[player]) for pitch, player in zip(own, choice))
        if distance < nearest:
            best, nearest = choice, distance
    if best is None:
        return {}, (f"pizzicato tracks {', '.join(track.id for track in pizzicati)}: no resting players for them, "
                    "different ones in their order for those that sound together")
    return {track.id: (player, "pizzicato") for track, player in zip(pizzicati, best)}, None


def _sounds_with(notes: Sequence[Note], others: Sequence[Note]) -> float:
    """The share of `notes` during which a note of `others` sounds (a note of no length as one tick)."""
    if not notes:
        return 0.0
    spans = sorted((other.tick, other.tick + max(other.dur, 1)) for other in others)
    starts = [start for start, _ in spans]
    reach = list(itertools.accumulate((end for _, end in spans), max))  # the latest end of the spans so far
    sounding = 0
    for note in notes:
        before = bisect.bisect_left(starts, note.tick + max(note.dur, 1))  # the spans that begin before it ends
        sounding += before > 0 and reach[before - 1] > note.tick
    return sounding / len(notes)


def musicnet_parts(doc: Document, id: str, by_hand=MUSICNET_BY_HAND) -> tuple[dict[str, str], str | None]:
    """{track id: instrument} for the tracks of a MusicNet quartet that are parts (see `musicnet_reading`); or
    ({}, why) when the file cannot be told."""
    reading, why = musicnet_reading(doc, id, by_hand)
    return {track.id: instrument for track, instrument, _ in reading if instrument is not None}, why


# A catalogue name of MusicNet ("OP18NO1", "K465", "OP96"), and the same numbers in the scores' titles
# ("Op.18 No.1", "Op. 10, No. 6", "K.421/417b"; "K. 134b" is a number of another catalogue, not Köchel's 134).
_CATALOGUE = re.compile(r"(OP|K|D|B)(\d+)(?:NO(\d+))?")
_IN_TITLES = (("OP", re.compile(r"\bOp\.?\s*(\d+)(?:\s*,?\s*No\.?\s*(\d+))?", re.IGNORECASE)),
              *((kind, re.compile(rf"\b{kind}\.?\s*(\d+)()(?![\da-z])", re.IGNORECASE)) for kind in ("K", "D", "B")))


def _numbers_in(title: str) -> set[tuple[str, int, int | None]]:
    return {(kind, int(number), int(sub) if sub else None)
            for kind, pattern in _IN_TITLES for number, sub in pattern.findall(title)}


def musicnet_works(recordings: Sequence[Recording], quartets: Sequence[Work], by_hand=MUSICNET_WORKS_BY_HAND
                   ) -> dict[str, list[str]]:
    """For each MusicNet work, by name, the ids of its scores in the quartets: those of its composer whose title
    has its catalogue number (Op. and No., K., D., B.; Op.51 is not Op.51 No.1), with every other file of the same
    works (a work's movements may be files of their own); by hand where the catalogue name is no such number. A
    work with no score gets an empty list."""
    works = {}
    for name in sorted({recording.work for recording in recordings}):
        recording = next(recording for recording in recordings if recording.work == name)
        if name in by_hand:
            works[name] = sorted(by_hand[name])
            continue
        found = _CATALOGUE.fullmatch(recording.catalogue.upper())
        number = (found[1], int(found[2]), int(found[3]) if found[3] else None) if found else None
        same = {work.work for work in quartets if number is not None and work.composer == recording.composer
                and number in _numbers_in(work.title)}
        works[name] = sorted(work.id for work in quartets if work.work in same)
    return works


def musicnet_table(recordings: Sequence[Recording], quartets: Sequence[Work], *, by_hand=MUSICNET_BY_HAND,
                   works_by_hand=MUSICNET_WORKS_BY_HAND) -> dict:
    """The table of MusicNet as the rules make it: {"parts": {id: {track id: instrument}}, "works": {work: [the
    quartets' ids]}, "left_out": {id: why}}. It is checked by eye and kept in git; `convert_musicnet` reads it."""
    parts, left_out = {}, {}
    for recording in recordings:
        if recording.data is None:
            left_out[recording.id] = "no MIDI file in the archive"
            continue
        try:
            doc = parse_midi(recording.data)
        except UnsupportedMidi as error:
            left_out[recording.id] = f"cannot be read: {error}"
            continue
        taken, why = musicnet_parts(doc, recording.id, by_hand)
        if why is None:
            parts[recording.id] = taken
        else:
            left_out[recording.id] = why
    return {"parts": parts, "works": musicnet_works(recordings, quartets, works_by_hand), "left_out": left_out}


def musicnet_differences(table: dict, rules: dict) -> list[str]:
    """Where a table checked by eye differs from the table the rules make (`musicnet_table`), as lines: each
    movement whose parts or reason for being left out differ, by id, then each work whose scores differ, by name;
    the table's value against the rules'. A hand edit anywhere in the table shows here."""
    def movement(of: dict, id: str) -> str:
        if id in of["parts"]:
            return ", ".join(f"{track} {instrument}" for track, instrument in of["parts"][id].items())
        return f"left out: {of['left_out'][id]}" if id in of["left_out"] else "nothing"

    def scores(of: dict, name: str) -> str:
        ids = of["works"].get(name)
        return "nothing" if ids is None else ", ".join(ids) or "no score"

    lines = []
    for id in sorted({*table["parts"], *table["left_out"], *rules["parts"], *rules["left_out"]}):
        if movement(table, id) != movement(rules, id):
            lines.append(f"{id}: the table {movement(table, id)}; the rules {movement(rules, id)}")
    for name in sorted({*table["works"], *rules["works"]}):
        if scores(table, name) != scores(rules, name):
            lines.append(f"{name}: the table {scores(table, name)}; the rules {scores(rules, name)}")
    return lines


def convert_musicnet(raw_dir: Path, parts_dir: Path, table_file: Path, manifests_dir: Path, *,
                     by_hand=MUSICNET_BY_HAND, works_by_hand=MUSICNET_WORKS_BY_HAND,
                     say: Callable[[str], None] = lambda line: None) -> tuple[tuple[Work, ...], dict[str, str]]:
    """MusicNet's string quartets into `parts_dir`: `musicnet/<id>.mid` (the archive's file as it is) and their
    rows in `index.json` (the rows of the other corpora stay as they are). Whose each track is and what is left
    out come from the table `table_file`, checked by eye; when there is none, the rules make it from the files and
    the quartets in the index, and it is written to be checked. A movement whose file is byte for byte an
    earlier one's (MusicNet has two recordings of a few movements) is flagged "duplicate". A file of an earlier
    run that this one does not write is removed from `musicnet/`, and from nowhere else. The fetched files must be
    exactly what the manifest names (`fetched`), and MusicNet's rows leave the index while its files are written,
    as in `convert`."""
    fetched(raw_dir, manifests_dir, (MUSICNET,))
    found = musicnet_recordings(raw_dir)
    quartets = [work for work in _rows(parts_dir) if work.corpus == "quartets"]
    if table_file.exists():
        table = json.loads(table_file.read_text(encoding="utf-8"))
        _fits(table, found, {work.id for work in quartets}, table_file.name)
    else:
        if not quartets:
            raise ValueError(f"there is no {table_file.name}, and making it needs the quartets converted first "
                             "(the works are matched to their scores)")
        table = musicnet_table(found, quartets, by_hand=by_hand, works_by_hand=works_by_hand)
        _write_json(table_file, table)
        say(f"{table_file.name} was made by the rules: check it by eye before anything relies on it")

    _put_rows(parts_dir, (MUSICNET,), ())
    works, left_out, earlier = [], {}, set()
    for recording in found:
        if recording.id in table["left_out"]:
            left_out[recording.id] = table["left_out"][recording.id]
            continue
        parts = table["parts"][recording.id]
        if recording.data is None:
            raise ValueError(f"{table_file.name} does not fit the data: {recording.id} has no file in the archive")
        try:
            doc = parse_midi(recording.data)
        except UnsupportedMidi as error:
            raise ValueError(f"{table_file.name} does not fit the data: {recording.id} cannot be read ({error})")
        with_notes = {track.id for track in doc.tracks if track.notes}
        if not set(parts) <= with_notes:
            raise ValueError(f"{table_file.name} does not fit the data: {recording.id} has no track "
                             f"{', '.join(sorted(set(parts) - with_notes))} with notes")
        counts = Counter()
        for track in doc.tracks:
            if track.id in parts:
                counts[parts[track.id]] += len(track.notes)
        file = f"{MUSICNET}/{recording.id}.mid"
        (parts_dir / MUSICNET).mkdir(parents=True, exist_ok=True)
        (parts_dir / file).write_bytes(recording.data)
        works.append(Work(recording.id, MUSICNET, recording.composer, recording.work, recording.title, file,
                          dict(parts), {instrument: counts[instrument] for instrument in STRINGS if counts[instrument]},
                          _states_tempo(recording.data), {}, ("duplicate",) if recording.data in earlier else ()))
        earlier.add(recording.data)

    kept = {work.file for work in works}
    for stale in sorted((parts_dir / MUSICNET).glob("*.mid")):
        if f"{MUSICNET}/{stale.name}" not in kept:
            stale.unlink()
    works.sort(key=lambda work: work.id)
    _put_rows(parts_dir, (MUSICNET,), works)
    return tuple(works), dict(sorted(left_out.items()))


def _fits(table: dict, found: Sequence[Recording], quartets: set[str], name: str) -> None:
    """A table checked by eye must still be the data's: every quartet either taken or left out, every work named,
    nothing else, no instrument but the strings', and the works' scores rows of the quartets in the index
    (`quartets`, their ids), each under one work only: what the split holds out of training must exist."""
    ids, works = {recording.id for recording in found}, {recording.work for recording in found}
    taken, gone = set(table.get("parts", {})), set(table.get("left_out", {}))
    problems = []
    if set(table) != {"parts", "works", "left_out"}:
        problems.append("its keys are " + ", ".join(sorted(table)))
    if taken & gone:
        problems.append(f"taken and left out: {', '.join(sorted(taken & gone))}")
    if ids - taken - gone:
        problems.append(f"neither taken nor left out: {', '.join(sorted(ids - taken - gone))}")
    if (taken | gone) - ids:
        problems.append(f"no quartet of MusicNet: {', '.join(sorted((taken | gone) - ids))}")
    if set(table.get("works", {})) != works:
        problems.append(f"its works are not the quartets': {sorted(set(table.get('works', {})) ^ works)}")
    wrong = {instrument for parts in table.get("parts", {}).values() for instrument in parts.values()} - set(STRINGS)
    if wrong:
        problems.append(f"no instrument: {', '.join(sorted(wrong))}")
    held = Counter(id for ids in table.get("works", {}).values() for id in ids)
    if set(held) - quartets:
        problems.append("ids in its works that are no row of the quartets in the index: "
                        + ", ".join(sorted(set(held) - quartets)) + ("" if quartets else " (none are converted)"))
    if any(count > 1 for count in held.values()):
        problems.append(f"ids under two works: {', '.join(sorted(id for id, count in held.items() if count > 1))}")
    if problems:
        raise Incomplete(f"{name} does not fit the data ({'; '.join(problems)}). {COMPLETE_THE_DATA} The table was "
                         "checked by eye: complete the data, and keep the table.")


def _states_tempo(data: bytes) -> bool:
    tracks = mido.MidiFile(file=io.BytesIO(data)).tracks
    return any(message.type == "set_tempo" for track in tracks for message in track)
