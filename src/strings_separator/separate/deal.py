"""The first engine: the chords of the notes that play are dealt, in time and each from its highest
note down, to the target tracks, keeping every hard constraint. A later engine optimises over the
whole piece; this one stays as the baseline it is measured against.

1. A note fixed by hand is where it was put (nowhere when deleted), whatever its range, divisi or
   overlap, and it holds its place on its tracks, also before it begins.
2. Any other note may go to a target that is not other, of its source's instrument when the
   source is pinned to one, and whose instrument's range holds its pitch.
3. It may sit on such a track when no note of its pitch there overlaps it as written (start..end)
   and while it sounds (start..until) no more notes there sound at one time, itself counted, than
   the track's divisi: its own, else the piece's (project.divisi_of).
4. The notes of a chord are seated from the highest down, each first on the track where the
   fewest notes sound when it begins (the chord's notes already there counted), of equal ones the
   upper. A note that finds no free seat takes one that a note of the chord seated before it can
   leave for another (an augmenting path). With divisi 1 on every track, a chord whose notes all
   sound together (every two overlap by start..until) gets as many of its notes seated as can be:
   the search is a maximum matching there. Otherwise it moves one note of the chord at a time and
   does not find a seat that only two notes leaving one track at once would free. On a track of
   divisi 2 or more that can happen, for instance, when two notes of the chord share a pitch and
   another note on that track begins while the chord sounds; and with any divisi when the chord
   holds notes that do not overlap each other (notes shorter than the chord window). Then a note
   may go to other although the whole chord could be seated.
5. A note that finds no seat at all goes to other, with the reason why.

A track keeps only the notes that still sound or are still held and the fixed notes ahead of it,
so the work does not grow with what lies behind.
"""

from typing import Sequence

from ..project import NoteId, ProjectState, TargetState, divisi_of
from .prepare import Sounding
from .report import why


class _Track:
    """A target track that is not other, as the dealing goes on in time: its divisi, the notes on
    it that still sound or are still held as written (`notes`), the chord's own notes dealt to it
    (`dealt`), and the notes fixed on it that begin after the chord (`ahead`, from `next` on)."""

    def __init__(self, target: TargetState, divisi: int, low: int, high: int, fixed: list[Sounding]):
        self.id = target.id
        self.instrument = target.instrument
        self.divisi = divisi
        self.low, self.high = low, high
        self.notes: list[Sounding] = []
        self.dealt: list[Sounding] = []
        self.ahead = fixed  # in order of start
        self.next = 0
        self.since = 0  # where the chord begins

    def reach(self, chord: Sequence[Sounding]) -> None:
        """Move on to a chord: take in the fixed notes that begin by its last note, let go of the
        notes that neither sound nor are held when its first note begins."""
        self.since = min(note.start for note in chord)
        last = max(note.start for note in chord)
        self.notes += self.dealt
        self.dealt = []
        while self.next < len(self.ahead) and self.ahead[self.next].start <= last:
            self.notes.append(self.ahead[self.next])
            self.next += 1
        self.notes = [note for note in self.notes if max(note.until, note.end) > self.since]

    def busy(self, note: Sounding) -> int:
        """Rule 4: the notes on the track when the note begins, the chord's own counted wherever
        they begin (of `notes`, the fixed ones that begin with the chord or after)."""
        return len(self.dealt) + sum(1 for other in self.notes
                                     if other.start >= self.since or other.start <= note.start < other.until)

    def fits(self, note: Sounding) -> bool:
        """Rule 3, against what is on the track now and the fixed notes that begin later."""
        near = self.notes + self.dealt
        stop, at = max(note.until, note.end), self.next
        while at < len(self.ahead) and self.ahead[at].start < stop:
            near.append(self.ahead[at])
            at += 1
        if any(other.pitch == note.pitch and other.start < note.end and note.start < other.end for other in near):
            return False
        # Of what sounds while the note does, the most at one time is where it or another begins.
        times = [note.start] + [other.start for other in near if note.start < other.start < note.until]
        return all(sum(1 for other in near if other.start <= time < other.until) < self.divisi for time in times)


def deal(chords: Sequence[Sequence[Sounding]],
         state: ProjectState) -> tuple[dict[NoteId, tuple[str, ...]], dict[NoteId, str]]:
    """Where the notes of the chords go: the fixed ones where they were put, every other one on a
    target track; and for each note that finds no seat the reason it goes to other ("short",
    "out_of_range" or "pinned")."""
    fixed = sorted((note for chord in chords for note in chord if note.id in state.manual), key=lambda note: note.start)
    tracks = [_Track(target, divisi_of(state, target), *state.ranges[target.instrument],
                     [note for note in fixed if target.id in state.manual[note.id]])
              for target in state.targets if target.instrument != "other"]
    placement: dict[NoteId, tuple[str, ...]] = {}
    reasons: dict[NoteId, str] = {}
    for chord in chords:
        for track in tracks:
            track.reach(chord)
        allowed = {note.id: [track for track in tracks
                             if state.sources[note.source].instrument in ("other", track.instrument)
                             and track.low <= note.pitch <= track.high]
                   for note in chord if note.id not in state.manual}
        for note in chord:
            if note.id in state.manual:
                placement[note.id] = tuple(state.manual[note.id])
            elif not _seat(note, set(), allowed):
                reasons[note.id] = why(note, state)
        for track in tracks:
            placement.update((note.id, (track.id,)) for note in track.dealt)
    return placement, reasons


def _seat(note: Sounding, moved: set[NoteId], allowed: dict[NoteId, list[_Track]]) -> bool:
    """Rule 4 for one note: seat it on a free place, else on the place of a note of the chord seated
    before, when that note can move on to another (and so on: an augmenting path). No note of the
    chord is asked to move twice in one search (`moved`, the note itself included). False, with
    nothing changed, when no place is found.

    With divisi 1 on every track and a chord whose notes all sound together this is a maximum
    matching. Otherwise one note of the chord moves at a time, and a seat that only two notes leaving
    one track at once would free is not found (on a track of divisi 2 or more, say two notes of one
    pitch in the chord and a note on that track that begins while the chord sounds; with any divisi,
    chord notes that do not overlap each other). Then a note may go to other although the whole chord
    could be seated."""
    moved.add(note.id)
    tracks = sorted(allowed[note.id], key=lambda track: track.busy(note))
    for track in tracks:  # stable: of equally busy tracks the upper first
        if track.fits(note):
            track.dealt.append(note)
            return True
    for track in tracks:
        for place, mate in enumerate(list(track.dealt)):
            if mate.id in moved:
                continue
            del track.dealt[place]
            if track.fits(note):
                track.dealt.append(note)  # the place is held while the mate looks for another
                if _seat(mate, moved, allowed):
                    return True
                track.dealt.pop()
            track.dealt.insert(place, mate)
    return False
