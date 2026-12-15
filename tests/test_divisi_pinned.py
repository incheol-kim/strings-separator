"""Which notes the piano roll's divisi switch shows is the rules engine's own reading of what sounds together on a
target track; the page reads it again in JavaScript (web/state.js, divisiNotes). The reading here, from the engine's
prepared notes, is pinned on a few cases (tests/pinned/divisi.json), and web-tests/state.test.js runs the page's
reading on the same placements: the two cannot drift apart unnoticed. `uv run python tools/dev/pin_divisi.py` makes
the file again."""

import json
import sys
from dataclasses import replace
from pathlib import Path

from helpers import make_midi
from strings_separator.midi_io import parse_midi
from strings_separator.project import default_state
from strings_separator.separate import prepare
from strings_separator.separate.prepare import prepared, sounding

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "dev"))

import pin_divisi  # noqa: E402

PINNED = ROOT / "tests" / "pinned"


def divisi(notes, placement, *, pedal=(), pedal_on=False, strings=("t1", "t2")):
    """The divisi notes of one track of notes (start beat, length in beats, pitch; a beat is 480 ticks and half a
    second), placed as `placement` says (a note's place in `notes` -> its targets), by the reading pinned."""
    doc = parse_midi(make_midi([{"notes": [(*note, 80) for note in notes], **({"cc": {64: list(pedal)}} if pedal else {})}]))
    state = replace(default_state(doc), pedal=pedal_on)
    return pin_divisi.divisi_ids(prepared(doc, state), {f"1:{place}": targets for place, targets in placement.items()}, strings)


def test_two_notes_that_sound_together_on_one_target_are_both_divisi():
    assert divisi([(0, 2, 60), (1, 2, 64), (2, 1, 67)], {0: ["t1"], 1: ["t1"], 2: ["t1"]}) == ["1:0", "1:1", "1:2"]
    assert divisi([(0, 2, 60), (1, 2, 64), (3, 1, 67)], {0: ["t1"], 1: ["t1"], 2: ["t1"]}) == ["1:0", "1:1"]
    # a chord's notes that begin together
    assert divisi([(0, 1, 60), (0, 1, 64)], {0: ["t1"], 1: ["t1"]}) == ["1:0", "1:1"]
    # one after the other: none
    assert divisi([(0, 1, 60), (1, 1, 64)], {0: ["t1"], 1: ["t1"]}) == []


def test_a_legato_pair_on_one_target_is_not_divisi():
    # a slight overlap (0.05 s), and one of 0.2 s that the later note outlasts
    assert divisi([(0, 1.1, 60), (1, 1, 62)], {0: ["t1"], 1: ["t1"]}) == []
    assert divisi([(0, 4, 60), (3.6, 1, 64)], {0: ["t1"], 1: ["t1"]}) == []
    # an overlap of 0.2 s that the later note does not outlast, and one of exactly LEGATO_MOST: not legato
    assert divisi([(0, 4, 60), (3.6, 0.4, 64)], {0: ["t1"], 1: ["t1"]}) == ["1:0", "1:1"]
    assert divisi([(0, 4, 60), (3.5, 2, 64)], {0: ["t1"], 1: ["t1"]}) == ["1:0", "1:1"]
    # more than half the earlier note's length: not legato
    assert divisi([(0, 0.15, 60), (0.05, 1, 64)], {0: ["t1"], 1: ["t1"]}) == ["1:0", "1:1"]


def test_legato_is_taken_only_between_notes_of_one_target():
    # On t1 a note held to beat 2, and one that begins at 1.7 and ends with it (not legato). A note of t2 at 1.6 that
    # the earlier note would be legato with ends it in the whole piece's reading, not on t1.
    notes = [(0, 2, 60), (1.6, 1, 62), (1.7, 0.3, 64)]
    doc = parse_midi(make_midi([{"notes": [(*note, 80) for note in notes]}]))
    assert sounding(doc, default_state(doc))[0].until == 768
    assert divisi(notes, {0: ["t1"], 1: ["t2"], 2: ["t1"]}) == ["1:0", "1:2"]


def test_notes_on_two_targets_on_other_or_deleted_are_not_divisi():
    overlapping = [(0, 2, 60), (1, 2, 64)]
    assert divisi(overlapping, {0: ["t1"], 1: ["t2"]}) == []
    assert divisi(overlapping, {0: ["t3"], 1: ["t3"]}) == []  # (t3 is no string target: other)
    assert divisi(overlapping, {0: ["t1"], 1: []}) == []
    assert divisi(overlapping, {0: ["t1"]}) == []
    # a note on two targets is divisi by the one where another note sounds with it
    assert divisi(overlapping, {0: ["t1", "t2"], 1: ["t2"]}) == ["1:0", "1:1"]


def test_with_the_pedal_a_note_sounds_until_the_pedal_is_lifted():
    # the first note ends at beat 1 under the pedal (down at 0.5, up at 3): held, it sounds with the second
    notes, placement, pedal = [(0, 1, 60), (1, 1, 64)], {0: ["t1"], 1: ["t1"]}, [(0.5, 127), (3, 0)]
    assert divisi(notes, placement, pedal=pedal) == []
    assert divisi(notes, placement, pedal=pedal, pedal_on=True) == ["1:0", "1:1"]
    # the same key struck again ends it there
    assert divisi([(0, 1, 60), (1, 1, 60)], placement, pedal=pedal, pedal_on=True) == []


def test_a_pedal_never_lifted_holds_to_the_end_of_the_piece_exactly():
    # The second note begins 0.2 s before the first ends and ends under a pedal pressed at 4.1 and never lifted, so
    # it is held to the end of the piece at 4.4 (a note of no target ends there): it outlasts the overlap by exactly
    # as much, which is not legato. Held a tick longer, it would be.
    notes, placement = [(0, 4, 60), (3.6, 0.6, 64), (4.3, 0.1, 40)], {0: ["t1"], 1: ["t1"]}
    doc = parse_midi(make_midi([{"notes": [(*note, 80) for note in notes], "cc": {64: [(4.1, 127)]}}]))
    assert doc.length == 2112
    assert [note.held for note in sounding(doc, replace(default_state(doc), pedal=True))][:2] == [1920, 2112]
    assert divisi(notes, placement, pedal=[(4.1, 127)], pedal_on=True) == ["1:0", "1:1"]


def test_the_reading_counts_what_the_engine_counts_against_divisi():
    # The engine never lets more notes sound at once on a target than its divisi (none fixed, no doubling): by this
    # reading a render at divisi 1 has no divisi note, and one at divisi 2 never three notes sounding together.
    played = parse_midi((pin_divisi.SKETCHES / f"{pin_divisi.PLAYED}.mid").read_bytes())
    for doc, pedal in ((played, False), (pin_divisi.with_pedal(played), True)):
        for limit in (1, 2):
            found = pin_divisi.rendered(doc, divisi=limit, pedal=pedal)
            state = replace(default_state(doc), targets=tuple(pin_divisi.TargetState(target["id"], target["instrument"])
                                                              for target in found["state"]["targets"]),
                            placement={id: tuple(ids) for id, ids in found["state"]["placement"].items()}, pedal=pedal)
            prep = prepared(doc, state)
            strings = [target.id for target in state.targets if target.instrument != "other"]
            assert (found["divisi"] == []) == (limit == 1)
            for notes in pin_divisi.soundings(prep, state.placement, strings).values():
                starts = [prep.notes[index].start for index, _ in notes]
                assert all(sum(1 for (_, until), begun in zip(notes, starts) if begun <= start < until) <= limit
                           for start in starts)


def test_the_divisi_of_the_pinned_cases_are_the_engines():
    pinned = json.loads((PINNED / "divisi.json").read_text(encoding="utf-8"))
    assert pin_divisi.pins() == pinned


def test_the_pin_holds_the_bounds_of_the_rule_as_the_engine_has_them():
    # (the page's copy of them is compared with these)
    pinned = json.loads((PINNED / "divisi.json").read_text(encoding="utf-8"))
    assert pinned["constants"] == {"LEGATO_SHARE": prepare.LEGATO_SHARE, "LEGATO_FREE": prepare.LEGATO_FREE,
                                   "LEGATO_MOST": prepare.LEGATO_MOST, "EDGE": prepare._EDGE, "PEDAL_DOWN": prepare._DOWN}


def test_the_pinned_cases_try_every_part_of_the_reading():
    # each case has divisi notes; the sketch played by hand has notes its own target's legato ends, and with the pedal
    # notes held past their end, some to the end of the piece; the edges hold notes on both sides of every bound
    cases = json.loads((PINNED / "divisi.json").read_text(encoding="utf-8"))["cases"]
    assert set(cases) == {"mozart-k525-2.one", pin_divisi.PLAYED, f"{pin_divisi.PLAYED}+pedal", "edges"}
    assert all(len(case["divisi"]) > 0 for case in cases.values())
    assert cases[pin_divisi.PLAYED]["legato"] > 100
    assert cases[f"{pin_divisi.PLAYED}+pedal"]["pedalled"] > 100
    assert cases["mozart-k525-2.one"]["state"]["doubling"] is True
    assert any(len(targets) > 1 for targets in cases["mozart-k525-2.one"]["state"]["placement"].values())
    edges = cases["edges"]
    assert 0 < len(edges["divisi"]) < len(edges["state"]["placement"]) and edges["legato"] > 0


def test_the_pedal_laid_over_the_played_sketch_is_as_a_file_gives_it_and_held_to_the_end_at_last():
    # The pedal case names the played case's document and the pedal laid over its every track: in the order of the
    # ticks, all within the piece, the last a down never lifted that holds notes to the end of the piece.
    cases = json.loads((PINNED / "divisi.json").read_text(encoding="utf-8"))["cases"]
    pedalled = cases[f"{pin_divisi.PLAYED}+pedal"]["doc"]
    assert pedalled["of"] == pin_divisi.PLAYED and "tracks" not in pedalled
    doc = pin_divisi.doc_of(cases, f"{pin_divisi.PLAYED}+pedal")
    events = pedalled["pedal"]
    assert all(track["pedal"] == events for track in doc["tracks"])
    assert [tick for tick, _ in events] == sorted({tick for tick, _ in events}) and events[-1][0] < doc["length"]
    assert events[-1][1] >= prepare._DOWN and events[-2][1] < prepare._DOWN
    played = pin_divisi.with_pedal(parse_midi((pin_divisi.SKETCHES / f"{pin_divisi.PLAYED}.mid").read_bytes()))
    held = [note for note in sounding(played, replace(default_state(played), pedal=True)) if note.held > note.end]
    assert sum(1 for note in held if note.held == played.length) > 0
