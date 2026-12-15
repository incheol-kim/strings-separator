"""Pins which notes the piano roll's divisi switch shows, by the rules engine's own reading of what sounds together
on a target track, so that the page's reading of the same (web/state.js, divisiNotes) cannot drift from it.

    uv run python tools/dev/pin_divisi.py [--out tests/pinned/divisi.json]

A note is divisi when, on a string target it is on, another note placed there sounds with it: each begins before
the other has ended. On its target a note sounds as the rules engine counts it (separate/decode.py, its rule 3):
from its start to its held end (`Sounding.held`: as written, or with the piece's pedal on as long as the sustain
pedal of its track holds it), or to the start of the first later note of the same target, by start, that the
two-note legato rule takes (`Prepared.legato`). Legato is never taken between notes of two targets. A note on other
or deleted is never divisi.

The pin holds the bounds of the rule as the engine has them (`constants`: prepare's LEGATO_SHARE, LEGATO_FREE,
LEGATO_MOST, its _EDGE as EDGE and its _DOWN as PEDAL_DOWN), which the page's copy must equal, and four cases
(`cases`), each as the page has it: the document (`doc_to_json`; or `{"of": <another case>, "pedal": [...]}`, that
case's document with this pedal on every track, see `doc_of`), the state with the placement (`state_to_json`), the
notes that are no music (`aside`), the ids of the divisi notes in order, and two counts that show the reading's
parts are tried: `legato`, the notes that a later note of their own target ends by legato, and `pedalled`, the notes
held past their written end.

- "mozart-k525-2.one": the Mozart sketch with the quartet, the piece's divisi 2 and doubling on, rendered by the
  rules engine (the page's smoke test renders the same and counts the same);
- PLAYED: a sketch played as by hand (overlaps of legato, changes of tempo) with the quartet at divisi 2, rendered
  by the rules engine; and PLAYED+pedal, the same with a sustain pedal laid over it here (no sample has one: see
  `pedal_over`, its last down never lifted) and the pedal on;
- "edges": figures on every bound of the legato rule, exact in ticks at two tempos whose ticks are no exact seconds,
  placed by hand on two violins, with notes on other and deleted beside them.

tests/test_divisi_pinned.py makes the pin again and compares it with the committed file; web-tests/state.test.js
runs the page's reading on the same placements. The file is written as it is made: the same code gives the same
bytes.
"""

import argparse
import dataclasses
import json
from bisect import bisect_left, bisect_right
from collections import defaultdict
from pathlib import Path
from typing import Iterable, Mapping, Sequence

from strings_separator.midi_io import Document, Note, Track, doc_to_json, parse_midi
from strings_separator.project import NoteId, ProjectState, TargetState, aside, default_state, state_to_json
from strings_separator.separate import prepare, separate
from strings_separator.separate.prepare import Prepared, prepared
from strings_separator.tempo import TempoMap

ROOT = Path(__file__).resolve().parents[2]
SKETCHES = ROOT / "samples" / "sketches"
OUT = ROOT / "tests" / "pinned" / "divisi.json"
QUARTET = ("vn1", "vn2", "va", "vc")
PLAYED = "tchaikovsky-quartet-1.human"  # a sketch played as by hand, with changes of tempo
_SUSTAIN = 64


def soundings(prep: Prepared, placement: Mapping[NoteId, Sequence[str]], strings: Iterable[str]) -> dict[str, list[tuple[int, int]]]:
    """For every target of `strings` (the string targets) its notes, by start, as (index into `prep.notes`, the tick
    it sounds to there)."""
    strings = set(strings)
    on: dict[str, list[int]] = defaultdict(list)
    for index, note in enumerate(prep.notes):
        for target in placement.get(note.id, ()):
            if target in strings:
                on[target].append(index)
    found = {}
    for target, indices in on.items():
        indices.sort(key=lambda index: prep.notes[index].start)
        starts = [prep.notes[index].start for index in indices]
        sounds = []
        for index in indices:
            note = prep.notes[index]
            # the first later note of the target, by start, that the legato rule takes ends it there
            later = range(bisect_right(starts, note.start), bisect_left(starts, note.held))
            sounds.append((index, next((starts[j] for j in later if prep.legato(index, indices[j])), note.held)))
        found[target] = sounds
    return found


def divisi_ids(prep: Prepared, placement: Mapping[NoteId, Sequence[str]], strings: Iterable[str]) -> list[NoteId]:
    """The ids, in order, of the notes that sound with another note on one of the targets of `strings` they are on."""
    found: set[NoteId] = set()
    for sounds in soundings(prep, placement, strings).values():
        starts = [prep.notes[index].start for index, _ in sounds]
        for p, (index, until) in enumerate(sounds):
            # the notes that begin, from its start on, before it ends: each sounds with it unless it ended first
            for q in range(p + 1, bisect_left(starts, until)):
                if starts[p] < sounds[q][1]:
                    found.update((prep.notes[index].id, prep.notes[sounds[q][0]].id))
    return sorted(found)


def case(doc: Document, state: ProjectState) -> dict:
    """One case of the pin: the document, the state with its placement, the notes that are no music, the divisi
    notes, and the counts of the notes ended by legato on their own target and of those the pedal holds."""
    prep = prepared(doc, state)
    strings = [target.id for target in state.targets if target.instrument != "other"]
    sounds = soundings(prep, state.placement, strings)
    return {"doc": doc_to_json(doc), "state": state_to_json(state),
            "aside": {id: sorted(places) for id, places in aside(doc, state).items()},
            "divisi": divisi_ids(prep, state.placement, strings),
            "legato": len({index for notes in sounds.values() for index, until in notes if until < prep.notes[index].held}),
            "pedalled": sum(1 for note in prep.notes if note.held > note.end)}


def rendered(doc: Document, **settings) -> dict:
    """A case of the document with the quartet and these settings, placed by the rules engine."""
    targets = tuple(TargetState(f"t{n}", instrument) for n, instrument in enumerate(QUARTET, 1))
    state = dataclasses.replace(default_state(doc), targets=targets, **settings)
    found = separate(doc, state, engine="rules", hint=False)
    return case(doc, dataclasses.replace(state, targets=found.targets, placement=found.placement))


def pedal_over(doc: Document) -> list[tuple[int, int]]:
    """The sustain pedal `with_pedal` lays over every track, as a file gives it (in the order of the ticks, within the
    piece): down a quarter of a beat into every second beat (pressed again while down), up halfway through the beat
    after it (lifted again while up), up to two beats before the end; then down a beat before the end for good."""
    ppq, events = doc.ppq, []
    for at in range(0, doc.length - 2 * ppq - 7 * ppq // 4, 2 * ppq):
        events += [(at + ppq // 4, 127), (at + ppq // 2, 64), (at + 3 * ppq // 2, 63), (at + 7 * ppq // 4, 0)]
    events.append((doc.length - ppq, 100))
    assert all(a < b for (a, _), (b, _) in zip(events, events[1:])) and events[-1][0] < doc.length
    return events


def with_pedal(doc: Document) -> Document:
    """The document with the pedal of `pedal_over` on every track."""
    events = tuple(pedal_over(doc))
    return dataclasses.replace(doc, tracks=tuple(dataclasses.replace(track, cc={**track.cc, _SUSTAIN: events})
                                                 for track in doc.tracks))


def doc_of(cases: Mapping[str, dict], name: str) -> dict:
    """The document of a case of the pin as the page has it: a case's own, or the one of the case it names (`of`)
    with its pedal (`pedal`) laid over every track."""
    doc = cases[name]["doc"]
    if "of" not in doc:
        return doc
    like = cases[doc["of"]]["doc"]
    return {**like, "tracks": [{**track, "pedal": doc["pedal"]} for track in like["tracks"]]}


# The figures of "edges": an earlier note and a later one that begins `overlap` before its end and goes on for
# `later`, in seconds, then ticks added to the three; whether the later note ends the earlier by legato is beside.
_FIGURES = [
    ((0.8, 0.1, 0.2), (0, 0, 0)),     # an overlap of exactly LEGATO_FREE, outlasted by exactly as much: not legato
    ((0.8, 0.1, 0.2), (0, 0, 1)),     # the later note a tick longer, so that it outlasts the overlap: legato
    ((0.8, 0.1, 0.1), (0, -1, -1)),   # an overlap a tick shorter than LEGATO_FREE, the two ending together: legato
    ((0.8, 0.25, 0.8), (0, 0, 0)),    # an overlap of exactly LEGATO_MOST, outlasted: never legato
    ((0.8, 0.25, 0.8), (0, -1, 0)),   # an overlap a tick shorter, outlasted: legato
    ((0.1, 0.05, 0.3), (0, 0, 0)),    # the later note begins at exactly half the earlier note's length: legato
    ((0.1, 0.05, 0.3), (-1, 0, 0)),   # the earlier note a tick shorter, so that it begins before the half: not legato
]


def edges() -> dict:
    """Every figure three times at 100 beats a minute (a tick 1/800 s) and three times at 75 (1/600 s), each a little
    further on, the earlier note on violin 1 and the later on it too (the second time also on violin 2). After them, at
    each tempo, two notes that overlap on the two violins; at the end two that overlap on other, and a note of
    violin 1 that a deleted note overlaps."""
    ppq, change = 480, 40_000
    tempo = TempoMap.of(ppq, [(0, 600_000), (change, 800_000)])
    notes, placement = [], {}

    def note(tick: int, dur: int, pitch: int, targets: tuple[str, ...]) -> None:
        placement[f"1:{len(notes)}"] = targets
        notes.append(Note(tick, dur, pitch, 80, 0))

    at = 0
    for begin, per_second in ((0, 800), (change, 600)):
        at = begin + 997
        for time in range(3):
            for seconds, added in _FIGURES:
                earlier, overlap, later = (round(value * per_second) + more for value, more in zip(seconds, added))
                note(at, earlier, 60, ("t1",))
                note(at + earlier - overlap, later, 64, ("t1", "t2") if time == 1 else ("t1",))
                at += earlier - overlap + later + 601 + 13 * time
        note(at, 600, 67, ("t1",))
        note(at + 500, 600, 69, ("t2",))
        at += 2000
        assert begin > 0 or at < change  # (the figures of the first tempo end before the second begins)
    note(at, 960, 48, ("t3",))
    note(at + 480, 960, 50, ("t3",))
    note(at + 2000, 960, 72, ("t1",))
    note(at + 2480, 960, 74, ())
    length = max(n.tick + n.dur for n in notes)
    doc = Document(ppq, length, tempo, ((0, 4, 4),), (), (Track("1", 1, "Edges", None, (0,), tuple(notes), {}),))
    targets = (TargetState("t1", "vn1"), TargetState("t2", "vn2"), TargetState("t3", "other"))
    state = dataclasses.replace(default_state(doc), targets=targets, placement=placement)
    state = dataclasses.replace(state, sources={"1": dataclasses.replace(state.sources["1"], use=True, sift=False)})
    return case(doc, state)


def pins() -> dict[str, dict]:
    """The pin: the bounds of the rule as the engine has them (`constants`, which the page's copy is compared with)
    and every case by name (`cases`). The pedal case names the played case's document with the pedal laid over it,
    rather than holding it again."""
    mozart = parse_midi((SKETCHES / "mozart-k525-2.one.mid").read_bytes())
    played = parse_midi((SKETCHES / f"{PLAYED}.mid").read_bytes())
    cases = {"mozart-k525-2.one": rendered(mozart, divisi=2, doubling=True),
             PLAYED: rendered(played, divisi=2),
             f"{PLAYED}+pedal": rendered(with_pedal(played), divisi=2, pedal=True),
             "edges": edges()}
    whole = cases[f"{PLAYED}+pedal"]["doc"]
    cases[f"{PLAYED}+pedal"]["doc"] = {"of": PLAYED, "pedal": [list(event) for event in pedal_over(played)]}
    assert doc_of(cases, f"{PLAYED}+pedal") == whole
    constants = {"LEGATO_SHARE": prepare.LEGATO_SHARE, "LEGATO_FREE": prepare.LEGATO_FREE,
                 "LEGATO_MOST": prepare.LEGATO_MOST, "EDGE": prepare._EDGE, "PEDAL_DOWN": prepare._DOWN}
    return {"constants": constants, "cases": cases}


def main() -> None:
    parser = argparse.ArgumentParser(description="Pin which notes the piano roll's divisi switch shows.")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    made = pins()
    args.out.write_text(json.dumps(made, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {args.out} ({args.out.stat().st_size:,} bytes)")
    for name, found in made["cases"].items():
        placed = len(found["state"]["placement"])
        print(f"  {name}: {placed} notes placed, {len(found['divisi'])} divisi, {found['legato']} ended by legato"
              f" on their target, {found['pedalled']} held by the pedal")


if __name__ == "__main__":
    main()
