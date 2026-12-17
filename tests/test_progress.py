"""Where the engines are in their work, and a stop asked of them (`separate.progress`): what they write to a progress
that is watched, that they leave by `Stopped` when asked to stop and that nothing on the way takes it for another
end, and that watching changes nothing of what they find. A beat is a quarter note and half a second (120 a
minute)."""

import random
import threading
import time
from dataclasses import replace
from pathlib import Path

import pytest

import strings_separator.separate as separate_module
import strings_separator.separate.auto as auto
import strings_separator.separate.decode as decode_module
from helpers import copy_of_tiny, make_midi, needs_runtime, python_gauge, time_limit
from strings_separator.instruments import DEFAULT_RANGES, STRINGS
from strings_separator.midi_io import parse_midi
from strings_separator.project import TargetState, default_state, note_id
from strings_separator.separate import ENGINES, auto_targets, model, progress, separate
from strings_separator.separate.decode import OutOfBudget
from strings_separator.separate.features import spans
from strings_separator.separate.prepare import prepared
from strings_separator.separate.progress import Progress, Stopped, watching

SKETCHES = Path(__file__).resolve().parents[1] / "samples" / "sketches"
QUARTET = tuple(TargetState(f"t{i}", kind) for i, kind in enumerate(("vn1", "vn2", "va", "vc"), 1))
FIVE = tuple(TargetState(f"t{i}", kind) for i, kind in enumerate(("vn1", "vn2", "va", "vc", "cb"), 1))
SIX = [(0, 1, pitch, 80) for pitch in (84, 79, 72, 67, 60, 48)]  # six notes at once


def doc_of(*tracks):
    return parse_midi(make_midi(list(tracks)))


def chords(*pitches, times=20):
    return {"notes": [(beat, 1, pitch, 80) for beat in range(times) for pitch in pitches]}


class Recorded(Progress):
    """A progress that keeps every state written to it, in order (`states`; the last is `now`)."""

    def __init__(self):
        self.states = []
        super().__init__()

    @property
    def now(self):
        return self.states[-1]

    @now.setter
    def now(self, state):
        self.states.append(state)


def counts(seen, phase):
    """The counts a recorded progress was given in a phase, in order."""
    return [done for _, _, _, named, done, _ in seen.states if named == phase]


@pytest.fixture
def tiny(monkeypatch, tmp_path):
    """The tiny model as the program's (its search weighed as the rules)."""
    monkeypatch.setattr(model, "usable", lambda: model.load(copy_of_tiny(tmp_path / "tiny")))


# --- the progress itself ---------------------------------------------------------------------------------------------

def test_without_anyone_watching_nothing_is_written_and_nothing_stops():
    # The command line, the tests and the research tools watch nothing: the engines' calls return at once.
    idle = Progress()
    idle.stop()  # stopped, but not watched: none of the engines' business
    progress.part("render"); progress.phase("search", 10); progress.done(3); progress.check()
    assert idle.now == ("render", 0, 0, "", 0, 0)
    with watching(idle):
        pass
    progress.done(4); progress.check()  # after the `with`, nothing is watched again
    assert idle.now == ("render", 0, 0, "", 0, 0)


def test_a_progress_holds_the_last_state_written_as_one_and_hears_a_stop_from_anywhere():
    seen = Progress()
    assert seen.now == ("render", 0, 0, "", 0, 0)
    with watching(seen):
        progress.phase("search", 10)
        assert seen.now == ("render", 0, 0, "search", 0, 10)
        progress.done(3)
        assert seen.now == ("render", 0, 0, "search", 3, 10)
        progress.part("extend", 2, 8)  # a part keeps nothing of the phase before it
        assert seen.now == ("extend", 2, 8, "", 0, 0)
        progress.phase("scores", 4)
        progress.done(4)
        assert seen.said() == {"part": "extend", "step": 2, "steps": 8, "phase": "scores", "done": 4, "total": 4}
        asking = threading.Thread(target=lambda: (seen.stop(), seen.stop()))  # from another thread, twice
        asking.start()
        asking.join()
        with pytest.raises(Stopped):
            progress.check()
        with pytest.raises(Stopped):
            progress.done(5)
        assert seen.now == ("extend", 2, 8, "scores", 5, 4)  # written, then stopped
        inner = Progress()
        with watching(inner):  # the innermost is the one watched
            progress.done(1)
        assert inner.now[4] == 1 and seen.now[4] == 5
    progress.check()  # outside: nothing watched


def test_a_stop_is_no_spent_budget_and_no_failed_model():
    # Those two are caught on the way (the hint goes on with its next divisi, a render goes on with the rules): a
    # stop must leave through both.
    assert Stopped.__bases__ == (Exception,)
    assert not issubclass(Stopped, (OutOfBudget, model.Failed))


# --- what a render writes ------------------------------------------------------------------------------------------

def test_a_render_tells_its_chords_and_ends_at_the_last():
    # Four-part chords on the quartet: every note finds a seat, so no hint is looked for.
    doc = doc_of(chords(79, 72, 64, 48, times=12))
    state = replace(default_state(doc), targets=QUARTET)
    seen = Recorded()
    with watching(seen):
        found = separate(doc, state)
    assert found.overflow.short == 0
    total = len(prepared(doc, state).chords)
    part, step, steps, phase, done, last = seen.now
    assert (part, phase) == ("render", "search")
    assert last == total and done == total
    told = counts(seen, "search")  # one chord after another, up to the last
    assert told == sorted(told) and set(told) == set(range(total + 1))


def test_the_hint_tells_its_own_search():
    # Six notes at once on the quartet: two lack a seat, and the hint searches divisi 2, which seats them all.
    doc = doc_of({"notes": SIX + [(1, 1, pitch, 80) for pitch in (79, 72, 64, 48)]})
    state = replace(default_state(doc), targets=QUARTET)
    seen = Recorded()
    with watching(seen):
        assert separate(doc, state).overflow.divisi_hint == 2
    total = len(prepared(doc, state).chords)
    phases = [phase for _, _, _, phase, _, _ in seen.states]
    assert phases.index("search") < phases.index("hint")
    assert {last for _, _, _, phase, _, last in seen.states if phase == "hint"} == {total}
    assert seen.now == ("render", 0, 0, "hint", total, total)


@needs_runtime
def test_the_network_tells_its_windows_before_the_search(tiny):
    # 2,400 notes: more than one window of the network.
    doc = doc_of(chords(79, 72, 64, 48, times=600))
    state = replace(default_state(doc), targets=QUARTET)
    seen = Recorded()
    with watching(seen):
        assert separate(doc, state, engine="model").engine == "model"
    windows = len(spans(2400))
    assert windows > 1
    phases = [phase for _, _, _, phase, _, _ in seen.states]
    assert phases.index("scores") < phases.index("search")
    assert {last for _, _, _, phase, _, last in seen.states if phase == "scores"} == {windows}
    told = counts(seen, "scores")
    assert told == sorted(told) and set(told) == set(range(windows + 1))


# --- a stop -------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("engine", ENGINES)
def test_a_stop_asked_before_the_search_leaves_by_stopped_and_not_by_a_fallback(engine, tiny):
    # A render and auto-arrange with every setting, asked to stop before they begin: neither the engine of the model
    # (the tiny model) nor any other answers with a result.
    doc = doc_of({"notes": SIX + [(1, 1, pitch, 80) for pitch in (79, 72, 64, 48)]})
    state = replace(default_state(doc), targets=QUARTET)
    seen = Progress()
    seen.stop()
    with watching(seen):
        with pytest.raises(Stopped):
            separate(doc, state, engine=engine)
        assert seen.now == ("render", 0, 0, "", 0, 0)  # heard once the notes were prepared: nothing read or searched
        with pytest.raises(Stopped):
            auto_targets(doc, state, engine=engine, safe=True, divisi_to=2, tracks_to=5)
        # heard as the first candidate's trial began: before its first chord, or before dealing
        part, step, _, phase, done, _ = seen.now
        assert (part, step, phase, done) == ("choice", 1, "" if engine == "deal" else "search", 0)


class AskingToStop:
    """A session of the network that asks the progress to stop as it runs a window, then runs it."""

    def __init__(self, session, seen):
        self.session, self.seen = session, seen

    def run(self, names, feeds):
        self.seen.stop()
        return self.session.run(names, feeds)

    def __getattr__(self, name):
        return getattr(self.session, name)


@needs_runtime
def test_a_stop_while_the_network_reads_is_not_taken_for_a_failed_model(monkeypatch, tmp_path):
    # A model that fails while it scores leaves the piece to the rules; a stop asked while it scores ends the render
    # there, before any search.
    seen = Progress()
    trained = model.load(copy_of_tiny(tmp_path / "tiny"))
    monkeypatch.setattr(model, "usable", lambda: replace(trained, session=AskingToStop(trained.session, seen)))
    doc = doc_of(chords(79, 72, 64, 48))
    state = replace(default_state(doc), targets=QUARTET)
    with watching(seen), pytest.raises(Stopped):
        separate(doc, state, engine="model")
    assert seen.now[3] == "scores"


def test_a_stop_during_the_hint_is_not_taken_for_a_spent_budget(monkeypatch):
    # Two notes of one pitch at once on one track: no divisi seats the second, so the hint searches divisi 2 and then
    # 3 (a search that ran out of its budget would go on to the next). Asked to stop as its first search begins, the
    # render leaves at once: no search of divisi 3.
    doc = doc_of({"notes": [(0, 1, 72, 80)]}, {"notes": [(0, 1, 72, 80)]})
    state = replace(default_state(doc), targets=QUARTET[:1])
    searched = []  # the divisi of every search, the render's first
    asking = []  # the progress to stop as the second search begins
    real = separate_module._decode

    def stopping(prep, state, **settings):
        searched.append(state.divisi)
        if len(searched) == 2 and asking:
            asking[0].stop()
        return real(prep, state, **settings)

    monkeypatch.setattr(separate_module, "_decode", stopping)
    assert separate(doc, state).overflow.divisi_hint is None
    assert searched == [1, 2, 3]  # the render and both searches of the hint
    searched.clear()
    seen = Progress()
    asking.append(seen)
    with watching(seen), pytest.raises(Stopped):
        separate(doc, state)
    assert searched == [1, 2] and seen.now[3] == "hint"


EIGHT = tuple(TargetState(f"t{i}", kind)
              for i, kind in enumerate(("vn1", "vn1", "vn2", "vn2", "va", "va", "vc", "cb"), 1))


def test_a_stop_is_heard_inside_a_chord_that_takes_long(monkeypatch):
    # Twelve notes at once on eight targets: one chord, on which the search looks at more than 1,024 branches. Asked
    # to stop as the chord's search begins, it leaves inside the chord, before any chord is done.
    doc = doc_of({"notes": [(0, 1, 40 + 4 * k, 80) for k in range(12)]})
    state = replace(default_state(doc), targets=EIGHT)
    prep = prepared(doc, state)
    assert len(prep.chords) == 1
    with pytest.raises(OutOfBudget):
        decode_module.decode(prep, state, budget=1024)
    seen = Progress()
    real = decode_module._Search.prepare

    def stopping(search, c, width, since_next):
        seen.stop()
        return real(search, c, width, since_next)

    monkeypatch.setattr(decode_module._Search, "prepare", stopping)
    with watching(seen), pytest.raises(Stopped):
        separate(doc, state)
    assert seen.now == ("render", 0, 0, "search", 0, 1)


# The limit (helpers.time_limit) guards that a stop is heard in the middle of a render at all (else the render goes on
# to its end, many seconds later), not a speed: about the 1.5 s it was when it was written in seconds. Measured on
# 2026-12-17 in the balanced power mode, the python gauge before this test 0.098 to 0.103 s (its file alone, three
# runs): 1.5 / 0.0999 = 15. As the gauge reads at two levels there (0.098 to 0.144 s before the tests), the limit is
# 1.47 to 2.16 s in that mode. (time_limit adds its gauge, multiple and limit to the record STRINGS_SEPARATOR_TEST_TIMES
# names, so that this can be measured again.) Measured before in the quiet power mode (about two and a half times
# slower than the balanced; the render took 28 s): stops asked 1 to 7 s in were heard 1 to 9 ms later. The longest
# chord of the render took 0.34 s, and the longest stretch between two places that hear a stop (each chord, and every
# 1,024 branches inside one) 0.04 s.
STOP_TIMES = 15


class Searching(Progress):
    """A progress that tells another thread (`searching`, an event) once the search of a render has told its first
    chord done."""

    def __init__(self):
        self.searching = threading.Event()
        self._now = None
        super().__init__()

    @property
    def now(self):
        return self._now

    @now.setter
    def now(self, state):
        self._now = state
        if state[3] == "search" and state[4] >= 1:
            self.searching.set()


def test_a_stop_is_heard_promptly_on_the_long_sample():
    # The long sample as it opens (its wind parts in use beside the sketch), the five strings at divisi 2: a render
    # of many seconds, whose chords of strings and winds hold more notes than there are seats. Asked to stop from
    # another thread once its search has told its first chord done (not after a time: on a fast computer the render
    # could be over by then).
    doc = parse_midi((SKETCHES / "beethoven-coriolan.one.mid").read_bytes())
    state = replace(default_state(doc), targets=FIVE, divisi=2)
    limit = time_limit(python_gauge, STOP_TIMES)
    seen = Searching()
    asked = []

    def ask():
        seen.searching.wait()
        asked.append(time.perf_counter())
        seen.stop()

    asking = threading.Thread(target=ask)
    asking.start()
    try:
        with watching(seen), pytest.raises(Stopped):
            separate(doc, state, engine="rules")
        left = time.perf_counter()
    finally:
        seen.searching.set()  # (the thread let go, also when the search never told a chord)
        asking.join()
    assert seen.now[3] == "search" and 0 < seen.now[4] < seen.now[5]  # in the middle of the search
    heard = left - asked[0]
    assert heard < limit, (f"the stop was heard {heard:.2f} s after it was asked, more than {STOP_TIMES} × the gauge's "
                           f"{limit / STOP_TIMES:.3f} s ({limit:.2f} s)")


# --- watching changes nothing ------------------------------------------------------------------------------------

NAMES = ("", "Violin", "Viola", "Bass")


def random_case(rng):
    """A made-up piece and a state to separate or arrange it with: targets of its own (some with a divisi of their
    own, some doubling), notes fixed or deleted by hand, narrowed ranges, a divisi, the pedal and doubling."""
    tracks = []
    for _ in range(rng.randint(1, 3)):
        notes = [(rng.randint(0, 64) / 4, rng.randint(1, 16) / 4, rng.randint(20, 110), rng.randint(40, 120))
                 for _ in range(rng.randint(5, 40))]
        track = {"notes": notes, "cc": {64: [(rng.randint(0, 64) / 4, rng.choice((0, 127)))
                                             for _ in range(rng.randint(0, 3))]}}
        if name := rng.choice(NAMES):
            track["name"] = name
        tracks.append(track)
    doc = doc_of(*tracks)
    kinds = [rng.choice(STRINGS) for _ in range(rng.randint(0, 5))]
    if kinds and rng.random() < 0.3:
        kinds[rng.randrange(len(kinds))] = "other"
    made = tuple(TargetState(f"t{n}", kind, auto=kind == "other" and rng.random() < 0.5,
                             divisi=None if kind == "other" else rng.choice((None, None, 1, 2, 3)))
                 for n, kind in enumerate(kinds, 1))
    ranges = {instrument: (low + rng.randint(0, 5), high - rng.randint(0, 5)) if rng.random() < 0.5 else (low, high)
              for instrument, (low, high) in DEFAULT_RANGES.items()}
    every = [note_id(track.id, i) for track in doc.tracks for i in range(len(track.notes))]
    manual = {id: tuple(rng.sample([t.id for t in made], min(len(made), rng.randint(0, 2))))
              for id in rng.sample(every, min(len(every), rng.randint(0, 4)))}
    state = replace(default_state(doc), targets=made, divisi=rng.randint(1, 3), pedal=rng.random() < 0.5,
                    doubling=rng.random() < 0.5, ranges=ranges, manual=manual)
    numbers = {"safe": rng.random() < 0.3, "divisi_to": rng.randint(0, 3), "tracks_to": rng.choice((0, 4, 6))}
    return doc, state, numbers


def arranged(doc, state, engine, numbers):
    """What auto-arrange gives: the targets, or what its refusal says."""
    try:
        return auto_targets(doc, state, engine=engine, **numbers)
    except auto.NoSafeEnsemble as refused:
        return refused.overflow, refused.hopeless, refused.more, refused.stopped


@pytest.mark.parametrize("engine", ENGINES)
def test_watching_changes_nothing_of_the_result(engine, tiny):
    rng = random.Random(20261215)
    for case in range(40):
        doc, state, numbers = random_case(rng)
        alone = separate(doc, state, engine=engine), arranged(doc, state, engine, numbers)
        with watching(Progress()):
            watched = separate(doc, state, engine=engine), arranged(doc, state, engine, numbers)
        assert watched == alone, case
        assert list(watched[0].placement.items()) == list(alone[0].placement.items()), case


# --- what auto-arrange writes ----------------------------------------------------------------------------------------

# Ranges under which 56..59 are the viola's alone.
VIOLA_ALONE = {**DEFAULT_RANGES, "vn1": (60, 103), "vn2": (60, 103), "vc": (36, 55), "cb": (24, 50)}


@pytest.mark.parametrize("engine", ("rules", "deal"))
def test_auto_arrange_tells_its_parts_in_order(engine, monkeypatch):
    # Four notes at once only the viola may take: raising its divisi to 2, 3 and 4 would seat one more each time, but
    # the extends try no more than two steps here.
    monkeypatch.setattr(auto, "MOST_STEPS", 2)
    doc = doc_of(chords(84, 76, 59, 58, 57, 56, 45, 30))
    state = replace(default_state(doc), ranges=VIOLA_ALONE)
    seen = Recorded()
    with watching(seen):
        found = auto_targets(doc, state, engine=engine, divisi_to=4)
    assert [t.divisi for t in found if t.instrument == "va"] == [3]
    parts = [seen.states[0][0]]
    for part, *_ in seen.states:
        if part != parts[-1]:
            parts.append(part)
    assert parts == ["render", "choice", "extend"]  # a new progress begins as a render
    choice = [(step, steps) for part, step, steps, *_ in seen.states if part == "choice"]
    assert len({steps for _, steps in choice}) == 1 and choice[0][1] > 1  # out of the candidates, at the most
    assert [step for step, _ in choice] == sorted(step for step, _ in choice)
    assert all(step <= steps for step, steps in choice) and choice[-1][0] > 0
    extend = [(step, steps) for part, step, steps, *_ in seen.states if part == "extend"]
    assert {steps for _, steps in extend} == {2}
    assert sorted({step for step, _ in extend}) == [0, 1, 2]  # the usual choice's render, then each step tried
    assert [step for step, _ in extend] == sorted(step for step, _ in extend)
    if engine == "rules":  # each render of the extends tells its search under the part, which it leaves as it is
        assert {phase for part, *_, phase, _, _ in seen.states if part == "extend"} == {"", "search"}


@pytest.mark.parametrize("engine", ENGINES)
def test_the_choices_trials_tell_their_search(engine, tiny):
    # The engines that search choose by the rules' quick trials (the engine of the model too: the tiny model here):
    # each trial that runs tells its chords as the phase "search", so that a count never stands against a total of
    # 0, and ends at its last chord. Dealing has no search: its trials tell their step alone.
    doc = doc_of(chords(76, 67, 60, 48))
    state = default_state(doc)
    seen = Recorded()
    with watching(seen):
        auto_targets(doc, state, engine=engine)
    choice = [now for now in seen.states if now[0] == "choice"]
    assert choice
    if engine == "deal":
        assert {(phase, done, total) for _, _, _, phase, done, total in choice} == {("", 0, 0)}
        return
    counting = [now for now in choice if now[4] > 0]
    assert counting and all(phase == "search" and 0 < done <= total for _, _, _, phase, done, total in counting)
    total = len(prepared(doc, replace(state, divisi=1, doubling=False)).chords)
    last = {}  # the last state of each trial, by its step
    for now in choice:
        last[now[1]] = now
    trials = [now for step, now in last.items() if step > 0]
    assert trials and all(now[3:] == ("search", total, total) for now in trials)
