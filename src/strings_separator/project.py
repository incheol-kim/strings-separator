"""The state of a piece of work and its rules: which source tracks are in use and as what, the
target tracks (each with its own divisi, doubling main and doubling sub, or the piece's), divisi,
doubling, pedal, ranges, the notes fixed or deleted by hand and the present placement; the state a
file is opened with, whether a track opens in use, which notes are no music, which notes play, a
track's divisi, whether a note of one track may be doubled onto another and the score's order of
the targets, and reading the state from JSON."""

import re
from dataclasses import dataclass, field
from typing import Iterable, Mapping, Sequence

from .instruments import DEFAULT_RANGES, INSTRUMENTS, STRINGS, WIDEST_RANGES, named
from .midi_io import Document, Note, Track
from .notes import aside as _aside

NoteId = str

_DRUM_CHANNEL = 9  # channel 10 for people


class BadState(ValueError):
    """A state that cannot be used. `kind` says what is wrong: shape, source, instrument, target,
    other, range or note; the message is a short English sentence."""

    def __init__(self, message: str, kind: str):
        super().__init__(message)
        self.kind = kind


@dataclass(frozen=True)
class SourceState:
    removed: bool
    use: bool
    instrument: str
    named: bool
    sift: bool = True


@dataclass(frozen=True)
class TargetState:
    """A target track: its id (t1, t2, ...), its instrument, whether the engine made it (an other
    track it may take away again), and its own settings, each None while it follows the piece's:
    divisi (how many notes it may sound at once), doubling_main (whether its notes may be doubled
    onto another track) and doubling_sub (whether a note of another track may be doubled onto it).
    The other track has none of its own."""

    id: str
    instrument: str
    auto: bool = False
    divisi: int | None = None
    doubling_main: bool | None = None
    doubling_sub: bool | None = None


@dataclass(frozen=True)
class ProjectState:
    sources: Mapping[str, SourceState]
    targets: tuple[TargetState, ...] = ()
    divisi: int = 1
    doubling: bool = False
    pedal: bool = False
    ranges: Mapping[str, tuple[int, int]] = field(default_factory=lambda: dict(DEFAULT_RANGES))
    manual: Mapping[NoteId, tuple[str, ...]] = field(default_factory=dict)
    placement: Mapping[NoteId, tuple[str, ...]] = field(default_factory=dict)
    include_deleted: bool = False


def note_id(track_id: str, index: int) -> NoteId:
    return f"{track_id}:{index}"


def split_note_id(id: NoteId) -> tuple[str, int]:
    track_id, _, index = id.rpartition(":")
    return track_id, int(index)


def new_target_id(targets: Sequence[TargetState]) -> str:
    return f"t{max((int(t.id[1:]) for t in targets), default=0) + 1}"


def divisi_of(state: ProjectState, target: TargetState) -> int:
    """How many notes a target may sound at once: its own divisi, else the piece's; 1 at least."""
    return max(1, state.divisi if target.divisi is None else target.divisi)


def doubling_allowed(state: ProjectState, main: TargetState, sub: TargetState) -> bool:
    """Whether a note on `main` may be doubled onto `sub` (the same note at the same pitch on the
    other track too): main's doubling main and sub's doubling sub, each the piece's doubling where
    the track has none of its own. Never from or onto the other track, nor onto the track itself."""
    if "other" in (main.instrument, sub.instrument) or main.id == sub.id:
        return False

    def follow(own: bool | None) -> bool:
        return state.doubling if own is None else own

    return follow(main.doubling_main) and follow(sub.doubling_sub)


def in_score_order(targets: Iterable[TargetState]) -> tuple[TargetState, ...]:
    """The targets in the score's order, from the top: by the instruments' standard order
    (`INSTRUMENTS`: the first violins, the second violins, the violas, the cellos, the
    contrabasses, other), and of two targets of one instrument the one that comes first in
    `targets` first. This is what above and below mean between target tracks, whatever the order
    in which the targets are listed (the page adds a target at the bottom of its rows, and the
    command line keeps the order typed)."""
    return tuple(sorted(targets, key=lambda target: INSTRUMENTS.index(target.instrument)))


def target_to_json(target: TargetState) -> dict:
    """A target as the page has it; a setting it has none of its own is null."""
    return {"id": target.id, "instrument": target.instrument, "auto": target.auto, "divisi": target.divisi,
            "doublingMain": target.doubling_main, "doublingSub": target.doubling_sub}


def _no_music(track: Track, ppq: int, instrument: str, sift: bool) -> frozenset[int]:
    """The places of the notes of a track that are no music: sifted under the instrument's widest
    range, or without sifting the notes without length."""
    if sift:
        return _aside(track.notes, ppq, *WIDEST_RANGES[instrument])
    return frozenset(i for i, note in enumerate(track.notes) if note.dur <= 0)


def opens_in_use(doc: Document, track: Track, instrument: str, sift: bool) -> bool:
    """Whether a track is in use when the file is opened, and again when its instrument or its
    sifting is set: not when it plays on the drum channel only, nor when none of its notes is music
    under that instrument's widest range and that sifting; otherwise it is."""
    if track.channels == (_DRUM_CHANNEL,):
        return False
    return len(_no_music(track, doc.ppq, instrument, sift)) < len(track.notes)


def default_state(doc: Document) -> ProjectState:
    sources = {}
    for track in doc.tracks:
        instrument = None if track.id.startswith("0:") else named(track.name)
        found = instrument or "other"
        sources[track.id] = SourceState(removed=track.made_here, use=opens_in_use(doc, track, found, True),
                                        instrument=found, named=instrument is not None)
    return ProjectState(sources=sources)


def aside(doc: Document, state: ProjectState) -> dict[str, frozenset[int]]:
    """For every track of the document the places of its notes that are no music."""
    return {track.id: _no_music(track, doc.ppq, state.sources[track.id].instrument, state.sources[track.id].sift)
            for track in doc.tracks}


def playing(doc: Document, state: ProjectState) -> list[tuple[NoteId, Note]]:
    sets = aside(doc, state)
    return [(note_id(track.id, i), note)
            for track in doc.tracks
            if not state.sources[track.id].removed and state.sources[track.id].use
            for i, note in enumerate(track.notes) if i not in sets[track.id]]


def _bool(value: object, what: str) -> bool:
    if not isinstance(value, bool):
        raise BadState(f"{what} must be true or false", "shape")
    return value


def _int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _source(data: object, id: str, default: SourceState) -> SourceState:
    if not isinstance(data, dict):
        raise BadState(f"source {id} must be an object", "shape")
    instrument = data.get("instrument", default.instrument)
    if not isinstance(instrument, str):
        raise BadState(f"the instrument of source {id} must be text", "shape")
    if instrument not in INSTRUMENTS:
        raise BadState(f"unknown instrument {instrument!r}", "instrument")
    return SourceState(
        removed=_bool(data.get("removed", default.removed), "removed"),
        use=_bool(data.get("use", default.use), "use"),
        instrument=instrument,
        named=_bool(data.get("named", default.named), "named"),
        sift=_bool(data.get("sift", default.sift), "sift"),
    )


def _own_divisi(value: object, id: str) -> int | None:
    """A target's own divisi: none (null, or not there), else a whole number, below 1 taken as 1."""
    if value is None:
        return None
    if not _int(value):
        raise BadState(f"the divisi of target {id} must be a whole number or null", "shape")
    return max(1, value)


def _own_switch(value: object, what: str, id: str) -> bool | None:
    """A target's own doubling main or sub: none (null, or not there), else true or false."""
    if value is None:
        return None
    if not isinstance(value, bool):
        raise BadState(f"{what} of target {id} must be true, false or null", "shape")
    return value


def _targets(data: object) -> tuple[TargetState, ...]:
    if not isinstance(data, list):
        raise BadState("targets must be a list", "shape")
    targets = []
    for item in data:
        if not isinstance(item, dict):
            raise BadState("a target must be an object", "shape")
        id, instrument = item.get("id"), item.get("instrument")
        if not isinstance(id, str) or not re.fullmatch(r"t[1-9][0-9]*", id):
            raise BadState(f"a target id must look like t1, not {id!r}", "target")
        if any(t.id == id for t in targets):
            raise BadState(f"target id {id} is used twice", "target")
        if not isinstance(instrument, str):
            raise BadState(f"the instrument of target {id} must be text", "shape")
        if instrument not in INSTRUMENTS:
            raise BadState(f"unknown instrument {instrument!r}", "instrument")
        auto = _bool(item.get("auto", False), "auto")
        if instrument == "other":  # it has no settings of its own, whatever is said
            targets.append(TargetState(id, instrument, auto))
            continue
        targets.append(TargetState(id, instrument, auto, _own_divisi(item.get("divisi"), id),
                                   _own_switch(item.get("doublingMain"), "doublingMain", id),
                                   _own_switch(item.get("doublingSub"), "doublingSub", id)))
    if sum(t.instrument == "other" for t in targets) > 1:
        raise BadState("only one target may be other", "other")
    return tuple(targets)


def _ranges(data: object) -> dict[str, tuple[int, int]]:
    if not isinstance(data, dict):
        raise BadState("ranges must be an object", "shape")
    ranges = dict(DEFAULT_RANGES)
    for instrument, pair in data.items():
        if instrument not in STRINGS:
            raise BadState(f"{instrument!r} has no range to set", "range")
        if not (isinstance(pair, (list, tuple)) and len(pair) == 2 and all(_int(p) for p in pair)):
            raise BadState(f"the range of {instrument} must be two integers", "range")
        low, high = pair
        if not (0 <= low <= 127 and 0 <= high <= 127) or low > high:
            raise BadState(f"the range of {instrument} must lie in 0..127, lowest first", "range")
        ranges[instrument] = (low, high)
    return ranges


def _by_note(data: object, what: str, doc: Document, targets: tuple[TargetState, ...]) -> dict[NoteId, tuple[str, ...]]:
    if not isinstance(data, dict):
        raise BadState(f"{what} must be an object", "shape")
    counts = {track.id: len(track.notes) for track in doc.tracks}
    known = {t.id for t in targets}
    found = {}
    for id, ids in data.items():
        try:
            track_id, index = split_note_id(id)
        except ValueError:
            raise BadState(f"{id!r} is not a note", "note") from None
        if note_id(track_id, index) != id:  # "1:00", "1:+0", "1: 0" would name the note "1:0" another way
            raise BadState(f"{id!r} is not a note id as the program writes it (as 1:0)", "note")
        if not 0 <= index < counts.get(track_id, 0):
            raise BadState(f"the file has no note {id}", "note")
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
            raise BadState(f"{what} of {id} must be a list of target ids", "shape")
        if not set(ids) <= known:
            raise BadState(f"{what} of {id} names a target that does not exist", "target")
        if len(set(ids)) < len(ids):
            raise BadState(f"{what} of {id} names a target twice", "target")
        found[id] = tuple(ids)
    return found


def state_from_json(data: object, doc: Document) -> ProjectState:
    if not isinstance(data, dict):
        raise BadState("the state must be an object", "shape")
    base = default_state(doc)

    sources = dict(base.sources)
    given = data.get("sources", {})
    if not isinstance(given, dict):
        raise BadState("sources must be an object", "shape")
    for id, item in given.items():
        if id not in base.sources:
            raise BadState(f"the file has no source {id}", "source")
        sources[id] = _source(item, id, base.sources[id])

    divisi = data.get("divisi", 1)
    if not _int(divisi):
        raise BadState("divisi must be a whole number", "shape")
    targets = _targets(data.get("targets", []))
    return ProjectState(
        sources=sources,
        targets=targets,
        divisi=max(1, divisi),
        doubling=_bool(data.get("doubling", False), "doubling"),
        pedal=_bool(data.get("pedal", False), "pedal"),
        ranges=_ranges(data.get("ranges", {})),
        manual=_by_note(data.get("manual", {}), "manual", doc, targets),
        placement=_by_note(data.get("placement", {}), "placement", doc, targets),
        include_deleted=_bool(data.get("includeDeleted", False), "includeDeleted"),
    )


def state_to_json(state: ProjectState) -> dict:
    return {
        "sources": {id: {"removed": s.removed, "use": s.use, "instrument": s.instrument, "named": s.named,
                         "sift": s.sift} for id, s in state.sources.items()},
        "targets": [target_to_json(t) for t in state.targets],
        "divisi": state.divisi,
        "doubling": state.doubling,
        "pedal": state.pedal,
        "ranges": {instrument: list(pair) for instrument, pair in state.ranges.items()},
        "manual": {id: list(ids) for id, ids in state.manual.items()},
        "placement": {id: list(ids) for id, ids in state.placement.items()},
        "includeDeleted": state.include_deleted,
    }
