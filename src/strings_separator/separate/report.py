"""What went to the other track and why: the notes counted by reason, and the count in JSON."""

from collections import Counter
from dataclasses import dataclass
from typing import Mapping, Sequence

from ..project import NoteId, ProjectState
from .prepare import Sounding


@dataclass(frozen=True)
class Overflow:
    """The notes the engine sent to other, by reason: `short` found no seat on the tracks that
    could take them, `out_of_range` lie outside the range of every target, `pinned` come from a
    source pinned to an instrument that has no target or whose range they leave. `missing` is the
    most `short` notes sounding at one time; `divisi_hint` the divisi of the piece that would leave
    none short, which only the rules engine looks for, and only as far as a fixed amount of search
    (`separate.divisi_hint`; None: not known)."""

    short: int = 0
    missing: int = 0
    out_of_range: int = 0
    pinned: int = 0
    divisi_hint: int | None = None


def overflow(notes: Sequence[Sounding], reasons: Mapping[NoteId, str]) -> Overflow:
    """The count of `reasons` ("short", "out_of_range" or "pinned" for a note's id)."""
    counts = Counter(reasons.values())
    short = [note for note in notes if reasons.get(note.id) == "short"]
    return Overflow(short=counts["short"], missing=_most_at_once(short),
                    out_of_range=counts["out_of_range"], pinned=counts["pinned"])


def overflow_to_json(overflow: Overflow) -> dict:
    """The overflow in JSON, as the command line and the server give it."""
    return {"short": overflow.short, "missing": overflow.missing, "outOfRange": overflow.out_of_range,
            "pinned": overflow.pinned, "divisiHint": overflow.divisi_hint}


def _most_at_once(notes: Sequence[Sounding]) -> int:
    """The most of the notes that sound (start..until) at one time."""
    steps = sorted([(note.start, 1) for note in notes] + [(note.until, -1) for note in notes])  # an end first
    most = now = 0
    for _, step in steps:
        now += step
        most = max(most, now)
    return most


def why(note: Sounding, state: ProjectState) -> str:
    """Why a note that found no seat goes to other: "short", "out_of_range" or "pinned"."""
    pinned = state.sources[note.source].instrument
    strings = {target.instrument for target in state.targets if target.instrument != "other"}
    if pinned != "other":
        low, high = state.ranges[pinned]
        return "short" if pinned in strings and low <= note.pitch <= high else "pinned"
    if strings and not any(state.ranges[instrument][0] <= note.pitch <= state.ranges[instrument][1]
                           for instrument in strings):
        return "out_of_range"
    return "short"
