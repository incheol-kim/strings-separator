"""Training examples: augmented sketches of the training works, made on the fly (none is kept), each with the
network's input and its answers.

An example is one sketch of one work, made as `sketch.merge` makes the sketches the program is tried on, read back by
the program (`parse_midi`) and opened as the program opens a file (`project.default_state`), with a target for each
instrument of the sketch and some notes fixed by hand. So its input (`features`) is what the program gives the
network for the same file, the same targets and the same hand. What is drawn (`augmentation`, from one
`random.Random`, in this order, every draw made whatever the draws before it gave):

- speed: the tempo times U(0.8, 1.2): every tempo of the file divided by it (rounded to whole microseconds a quarter
  note, as a file holds them), so that the seconds change and the ticks do not;
- layout: one track (70 %) or two (30 %: the violins, and the lower strings), the two tracks in either order (each
  half the time: of two notes of one pitch in one chord the program takes the first track's first, and a person's
  file may have either track first);
- shaking: none (20 %), with the short overlaps (20 %) or with the played ones (60 %), each time with a new seed;
- an instrument left out: none (60 %), else one of the formation's, each as likely (never the only one);
- known: a share U(0, 0.10) of the notes that play, chosen evenly, fixed by hand (`state.manual`) on the targets of
  their true instruments (every one of them, for a doubled note), as a person fixes notes on the page.

The targets: one for each instrument of the sketch (the formation without what was left out), t1, t2, ... in the
standard order.

The answers, for every note in the order of `Prepared.notes`:

- instruments [n, 5]: 1 for each instrument that plays it in the score (two or more: a doubled note);
- links [n]: the note before it in its part, as its place among the note's candidates, the CANDIDATES notes before
  it in `Prepared.notes` (0 the note just before it, 1 the one before that, ...); -1 when there is none among them.
  Its part is the track of the parts file that plays it with its first instrument in the standard order (of two
  such tracks, the first in the file): a doubled note has one link answer, its first instrument's. The note before it
  is, of that part's notes in the chords before the note's own, the one in the latest such chord, of two or more
  there the nearest in pitch (of two as near, the higher). Notes of one chord never link: the engine's search links
  a note to what its track held before the note's chord;
- mask [n]: 1 where the link answer counts: the note before it is among its candidates, or the part has no note
  before it (the answer is then -1: it begins its part); 0 where the note before it is further back.

Examples are made only of training works, as `corpus.train_works` gives them: a work of the scores' corpora the
split puts in train, or a work of a corpus added later that is among the works given as `let_through` (the works
`train_works` gave: training calls it once, since the guard takes about half a minute, and gives its works to every
process that makes examples); never a work of val, test or held, nor a MusicNet movement.
"""

import dataclasses
import io
import random
from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping, Sequence

import mido
import numpy as np

from strings_separator.instruments import STRINGS
from strings_separator.midi_io import Document, parse_midi
from strings_separator.project import NoteId, ProjectState, TargetState, default_state, note_id, split_note_id
# The link candidates are numbered by the program's own rule, which its model reads them by too.
from strings_separator.separate.features import CANDIDATES, candidate_place, features  # noqa: F401
from strings_separator.separate.prepare import Prepared, prepared
from strings_separator.sketch import Sketch, merge
from strings_separator.tempo import TempoMap

from .corpus import CORPORA, MUSICNET, RESEARCH_DIR, Work, formation_of, load
from .metrics import place_among
from .splits import read_split

PARTS = RESEARCH_DIR / "data" / "parts"
SPLITS = RESEARCH_DIR / "splits.json"
_MOST_TEMPO = 0xFFFFFF  # microseconds a quarter note: the most a MIDI file holds


@dataclass(frozen=True)
class Augment:
    """The proportions of the augmentation (`AUGMENT`: the ones training takes)."""

    speed: tuple[float, float] = (0.8, 1.2)  # the range the tempo is multiplied by
    two: float = 0.3  # the share of sketches in two tracks
    lower_first: float = 0.5  # of those, the share with the lower track first in the file
    unshaken: float = 0.2  # the share not shaken
    short: float = 0.2  # the share shaken with the short overlaps; the rest are shaken with the played ones
    drop: float = 0.4  # the share with an instrument left out
    known: float = 0.10  # the most of the notes fixed by hand (each sketch's share is drawn up to it)


AUGMENT = Augment()


@dataclass(frozen=True)
class Augmentation:
    """What was drawn for one sketch."""

    speed: float  # the tempo is multiplied by it
    layout: str  # one or two
    lower_first: bool  # two tracks, the lower one first in the file
    overlaps: str | None  # short or played; None: not shaken
    seed: int | None  # the seed of the shaking; None when it is not shaken
    drop: str | None  # the instrument left out, or None
    known: float  # the share of the notes fixed by hand


@dataclass(frozen=True)
class Drawn:
    """One augmented sketch of a work as the program opens it: what was drawn (`augment`), the sketch's bytes
    (`midi`), the parts merged into it ({track of the parts file: instrument}, without those left out), the tracks
    of the parts file that play each of its notes (`truth`, as `sketch.merge` gives it), the sketch read back
    (`doc`), the state the program opens it with, given the targets and the notes fixed by hand (`state`), and its
    notes prepared (`prep`)."""

    augment: Augmentation
    midi: bytes
    parts: dict[str, str]
    truth: dict[NoteId, tuple[str, ...]]
    doc: Document
    state: ProjectState
    prep: Prepared


@dataclass(frozen=True)
class Example:
    """The network's input and its answers for every note of a sketch, in the order of `Prepared.notes`."""

    features: np.ndarray  # [n, len(FEATURES)] float32
    instruments: np.ndarray  # [n, 5] float32, 0 or 1, the columns in the order of STRINGS
    links: np.ndarray  # [n] int64: a place among the candidates, or -1
    mask: np.ndarray  # [n] float32, 0 or 1: whether the link answer counts


def example(work: Work, *, rng: random.Random, augment: Augment = AUGMENT, let_through: Iterable[Work] = (),
            parts_dir: Path = PARTS, splits: Path = SPLITS, candidates: int = CANDIDATES) -> Example:
    """One augmented sketch of a training work, with its input and its answers (see the head of the module). A work
    that is not a training work is refused with a ValueError; a work of a corpus added later is one only when it is
    among `let_through`, the works `corpus.train_works` gave. `candidates`: how far back the link answers reach (the
    program's number; another only for an experiment of training, `metrics.place_among`)."""
    return answered(drawn(work, rng=rng, augment=augment, let_through=let_through, parts_dir=parts_dir, splits=splits),
                    candidates)


def drawn(work: Work, *, rng: random.Random, augment: Augment = AUGMENT, let_through: Iterable[Work] = (),
          parts_dir: Path = PARTS, splits: Path = SPLITS) -> Drawn:
    """The sketch `example` makes of a work with these draws, before its answers."""
    _check_training(work, splits, let_through)
    doc, parts = load(parts_dir, work)
    drew = augmentation(rng, formation_of(parts.values()), augment)
    kept = {track: instrument for track, instrument in parts.items() if instrument != drew.drop}
    tempos = [(tick, max(1, min(_MOST_TEMPO, round(tempo / drew.speed)))) for tick, tempo in doc.tempo.changes]
    faster = dataclasses.replace(doc, tempo=TempoMap.of(doc.ppq, tempos))
    sketch = merge(faster, kept, layout=drew.layout, human=drew.seed, overlaps=drew.overlaps or "short")
    if drew.lower_first:
        sketch = _lower_first(sketch)
    read = parse_midi(sketch.midi)
    targets = tuple(TargetState(f"t{k}", instrument) for k, instrument in enumerate(formation_of(kept.values()), 1))
    opened = dataclasses.replace(default_state(read), targets=targets)
    prep = prepared(read, opened)  # a prep does not depend on the notes fixed by hand
    target_of = {target.instrument: target.id for target in targets}
    manual = {}
    for x in sorted(rng.sample(range(len(prep.notes)), round(drew.known * len(prep.notes)))):
        id = prep.notes[x].id
        played = {kept[track] for track in sketch.truth[id]}
        manual[id] = tuple(target_of[instrument] for instrument in STRINGS if instrument in played)
    return Drawn(drew, sketch.midi, kept, dict(sketch.truth), read, dataclasses.replace(opened, manual=manual), prep)


def augmentation(rng: random.Random, formation: Sequence[str], augment: Augment = AUGMENT) -> Augmentation:
    """What is drawn for one sketch of a work of this formation (its instruments in the standard order)."""
    speed = rng.uniform(*augment.speed)
    layout = "two" if rng.random() < augment.two else "one"
    order = rng.random()
    lower_first = layout == "two" and order < augment.lower_first
    shaking, seed = rng.random(), rng.getrandbits(32)
    overlaps = (None if shaking < augment.unshaken else "short" if shaking < augment.unshaken + augment.short
                else "played")
    dropping, which = rng.random(), rng.randrange(max(1, len(formation)))
    drop = formation[which] if dropping < augment.drop and len(formation) > 1 else None
    known = rng.uniform(0, augment.known)
    return Augmentation(speed, layout, lower_first, overlaps, None if overlaps is None else seed, drop, known)


def _lower_first(sketch: Sketch) -> Sketch:
    """A sketch of two tracks with the lower track first: the file's two sketch chunks (after the tempo's) change
    places, and each note's answer goes with it to the id its track now has."""
    file = mido.MidiFile(file=io.BytesIO(sketch.midi))
    file.tracks[1], file.tracks[2] = file.tracks[2], file.tracks[1]
    out = io.BytesIO()
    file.save(file=out)
    moved = {"1": "2", "2": "1"}
    truth = {}
    for id, played in sketch.truth.items():
        track, index = split_note_id(id)
        truth[note_id(moved[track], index)] = played
    return Sketch(out.getvalue(), truth)


def answered(drawn: Drawn, candidates: int = CANDIDATES) -> Example:
    """A drawn sketch's input and answers (the link answers among `candidates` candidates)."""
    prep, parts = drawn.prep, drawn.parts
    tracks = [drawn.truth[note.id] for note in prep.notes]
    instruments = np.zeros((len(prep.notes), len(STRINGS)), dtype=np.float32)
    for row, played in enumerate(tracks):
        for track in played:
            instruments[row, STRINGS.index(parts[track])] = 1
    links, mask = link_answers(prep, tracks, parts, candidates)
    return Example(features(prep, drawn.state), instruments, links, mask)


def link_answers(prep: Prepared, tracks: Sequence[tuple[str, ...]], parts: Mapping[str, str],
                 candidates: int = CANDIDATES) -> tuple[np.ndarray, np.ndarray]:
    """The link answers and their mask (see the head of the module), from the tracks of the parts file that play
    each note (in the file's order) and their instruments; among `candidates` candidates (`metrics.place_among`: the
    program's number, or another for an experiment of training)."""
    n = len(prep.notes)
    chord_of = [c for c, chord in enumerate(prep.chords) for _ in chord]
    chords: dict[str, list[int]] = defaultdict(list)  # a part's chords, in order
    notes: dict[str, list[list[int]]] = defaultdict(list)  # its notes in each of them, from the highest
    for x, played in enumerate(tracks):
        for track in played:
            if chords[track] and chords[track][-1] == chord_of[x]:
                notes[track][-1].append(x)
            else:
                chords[track].append(chord_of[x])
                notes[track].append([x])
    links = np.full(n, -1, dtype=np.int64)
    mask = np.ones(n, dtype=np.float32)
    for x, played in enumerate(tracks):
        part = min(played, key=lambda track: STRINGS.index(parts[track]))  # of two as early, the first
        at = bisect_left(chords[part], chord_of[x]) - 1
        if at < 0:
            continue  # it begins its part
        pitch = prep.notes[x].pitch
        before = min(notes[part][at], key=lambda y: abs(prep.notes[y].pitch - pitch))  # of two as near, the higher
        place = place_among(x, before, candidates)
        if place is None:
            mask[x] = 0
        else:
            links[x] = place
    return links, mask


def _check_training(work: Work, splits: Path, let_through: Iterable[Work]) -> None:
    """A ValueError unless the work is a training work (see the head of the module)."""
    if work.corpus == MUSICNET:
        raise ValueError(f"{work.id} is a MusicNet movement: MusicNet is never trained on")
    if work.corpus in CORPORA:
        where = read_split(splits).get(work.id)
        if where is None:
            raise ValueError(f"{work.id} ({work.corpus}) is not in the split: take the training works from train_works")
        if where != "train":
            raise ValueError(f"{work.id} is in {where}, not in train: examples are made of training works only")
    elif (work.corpus, work.id) not in {(given.corpus, given.id) for given in let_through}:
        raise ValueError(f"{work.id} ({work.corpus}) is a work of a corpus added later that is not among the works let "
                         "through: give the works train_works gave as let_through")
