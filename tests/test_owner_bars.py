"""Bars of the sketch of the second movement of Mozart's Eine kleine Nachtmusik (K. 525) where, dealt by pitch, a
line kept changing track: another instrument's notes came into it. The rules engine follows the lines, and so does the
engine of the trained model (the search of the rules with the network's scores), so there a line changes track no
more often than with dealing, and far less often in all.

The sketch is separated as its pin is made (tools/dev/pin_separation.py: the quartet vn1 vn2 va vc, divisi 1, the
rest as the file opens). A bar is counted as the page's ruler counts it, bar 1 at tick 0, and a note belongs to the
bar its start lies in. The piece is a test piece: it is only measured, never fitted to."""

import functools
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "dev"))

import pin_separation  # noqa: E402
from strings_separator.meter import bar_ticks  # noqa: E402
from strings_separator.project import note_id  # noqa: E402

SKETCH = ROOT / "samples" / "sketches" / "mozart-k525-2.one.mid"
BARS = [(3, 4), (5, 6), (7, 7), (24, 24), (27, 28), (30, 31), (34, 35), (36, 37), (39, 40), (56, 57)]


@functools.cache
def separated(engine):
    """(the starts of the notes by id, the answer {id: true instruments}, the placement {id: instruments}) of the
    sketch separated by the engine."""
    found = pin_separation.separated(SKETCH, engine)
    starts = {note_id(track.id, i): note.tick for track in found.doc.tracks for i, note in enumerate(track.notes)}
    placed = {id: {found.instrument_of[t] for t in where} for id, where in found.result.placement.items()}
    return starts, found.truth, placed, found


@functools.cache
def in_bars(bars):
    """The ids of the answer's notes whose start lies in the bars (first, last), both counted."""
    starts, truth, _, found = separated("deal")
    ticks = bar_ticks(found.doc)
    first, last = bars
    return tuple(id for id in truth if ticks[first - 1] <= starts[id] < ticks[last])


def jumps(engine, bars):
    """How often a line changes track in the bars: for each instrument of the answer, its notes of those bars grouped
    by start (the tracks of a group: every track a note of it is on), the pairs of consecutive groups whose tracks
    share none."""
    starts, truth, _, found = separated(engine)
    count = 0
    for instrument in sorted(set().union(*truth.values())):
        groups = {}
        for id in in_bars(bars):
            if instrument in truth[id]:
                groups.setdefault(starts[id], set()).update(found.result.placement[id])
        ordered = [groups[tick] for tick in sorted(groups)]
        count += sum(1 for one, following in zip(ordered, ordered[1:]) if not one & following)
    return count


def right(engine, bars):
    """The notes of the bars put on one of their true instruments."""
    _, truth, placed, _ = separated(engine)
    return sum(1 for id in in_bars(bars) if placed[id] & set(truth[id]))


LINES = ("rules", "model")  # the engines that follow the lines: the rules, and the engine of the program's trained model


@pytest.fixture
def engine(request):
    """An engine of LINES; the model's only where ONNX Runtime can run it (else the program renders with the rules)."""
    if request.param == "model":
        pytest.importorskip("onnxruntime", reason="ONNX Runtime has no wheel for this computer, so the program cannot "
                                                  "run its model here and renders with the rules")
    return request.param


@pytest.mark.parametrize("engine", LINES, indirect=True)
def test_in_the_bars_the_owner_pointed_at_a_line_changes_track_no_more_often_than_with_dealing_and_less_than_half_in_all(
        engine):
    for bars in BARS:
        assert jumps(engine, bars) <= jumps("deal", bars), bars
    # measured: the rules 17, the model 19, against 80
    assert 2 * sum(jumps(engine, b) for b in BARS) < sum(jumps("deal", b) for b in BARS)


@pytest.mark.parametrize("engine", LINES, indirect=True)
def test_in_the_bars_the_owner_pointed_at_an_engine_that_follows_the_lines_places_more_notes_right_in_all(engine):
    # Not asserted bar by bar: in bars 3-4, 5-6, 30-31 and 34-35 the rules keep the middle line whole on the viola
    # where the score gives it to the second violin (the viola rests there), so fewer notes are "right" there; the
    # model places fewer than dealing in bars 3-4, 5-6 and 30-31.
    assert sum(right(engine, b) for b in BARS) > sum(right("deal", b) for b in BARS)  # measured: 288, 302 against 242
