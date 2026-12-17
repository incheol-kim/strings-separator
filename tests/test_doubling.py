"""Doubling: where it is allowed, a track that rests plays a phrase of another track along with it, the whole
phrase or nothing of it. The engines that search: the rules, and the engine of a trained model, which adds the
network's test to the rules' fifth condition when its model has a doubling threshold (the dealing engine has a test of
its own that doubling changes nothing there). A beat is a quarter note and half a second (120 a minute)."""

import itertools
import json
import math
import random
import shutil
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

import strings_separator.separate.doubling as doubling_module
from helpers import make_midi, needs_runtime, runtime_marked
from strings_separator.instruments import DEFAULT_RANGES, STRINGS
from strings_separator.midi_io import parse_midi
from strings_separator.project import TargetState, default_state, divisi_of, doubling_allowed, note_id
from strings_separator.separate import model, separate
from strings_separator.separate.decode import decode
from strings_separator.separate.doubling import doubled
from strings_separator.separate.features import CANDIDATES
from strings_separator.separate.model import FAR, Scores
from strings_separator.separate.prepare import prepared

QUARTET = tuple(TargetState(f"t{i}", instrument) for i, instrument in enumerate(("vn1", "vn2", "va", "vc"), 1))
UPPER = (72, 74, 76, 77, 79, 77, 76, 74)  # from C5
LOWER = (48, 50, 52, 53, 55, 53, 52, 50)  # from C3: inside the ranges of the viola and the cello, below the violins'
TINY = Path(__file__).resolve().parent / "fixtures" / "tiny.onnx"  # an untrained model, for its file and description
RULES = Path(__file__).resolve().parents[1] / "src" / "strings_separator" / "separate" / "rules.json"
# The doubling threshold of the engine of the model here: a phrase is likely for an instrument when the network's mean
# -log p of it is below 1 (a p above about 0.37).
LIKELY = 1.0


def network_scores(prep, every=0.1, **of):
    """Scores of the notes of `prep` as a network might give them: -log p `every` (likely) of every instrument for every
    note, but of an instrument named in `of` its value for every note, or {note id: value} for some (the others
    `every`); every link option as likely as the others."""
    n = len(prep.notes)
    index = {note.id: i for i, note in enumerate(prep.notes)}
    rows = np.full((n, len(STRINGS)), float(every))
    for name, given in of.items():
        if isinstance(given, dict):
            for id, value in given.items():
                rows[index[id], STRINGS.index(name)] = value
        else:
            rows[:, STRINGS.index(name)] = given
    options = [min(x, CANDIDATES) + 1 for x in range(n)]
    start = np.array([round(math.log(k), 4) for k in options], dtype=np.float64)
    candidates = np.array([[round(math.log(options[x]), 4) if place < x else FAR for place in range(CANDIDATES)]
                           for x in range(n)], dtype=np.float64).reshape(n, CANDIDATES)
    nothing = np.zeros((n, 0), dtype=np.float32)
    return Scores(rows, nothing, nothing.copy(), start, candidates, np.arange(n))


def made_up_network(prep):
    """Scores of a made-up network that finds an instrument likely for some notes and not for others: of each note and
    instrument a -log p from 0 to 1.9 by tenths, from its pitch and the instrument's place."""
    return network_scores(prep, **{name: {note.id: ((7 * note.pitch + 3 * k) % 20) / 10 for note in prep.notes}
                                   for k, name in enumerate(STRINGS)})


def model_with(folder, threshold):
    """The test model (untrained) in `folder` as a model the program renders with: its description given the rules'
    weights and centres (the network's terms at 0, so that its search places what the rules' places) and, unless None,
    a doubling threshold."""
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(TINY, folder / "separator.onnx")
    rules = json.loads(RULES.read_text("utf-8"))
    description = {**json.loads(TINY.with_suffix(".json").read_text("utf-8")), "weights": rules["weights"],
                   "centres": rules["centres"]}
    if threshold is not None:
        description["doubling"] = {"threshold": threshold}
    (folder / "separator.json").write_text(json.dumps(description), encoding="utf-8")
    return folder / "separator.onnx"


def network_condition(engine, prep, says=network_scores):
    """What `doubled` is given besides the placement under the engine of that name, as `separate` gives it here: for
    the engine of the model the network's scores (`says`) and the threshold LIKELY; for the rules nothing."""
    return {"scores": says(prep), "threshold": LIKELY} if engine == "model" else {}


@pytest.fixture
def network():
    """What the network says of a piece under the engine of the model here (`model.scores` replaced): a function of
    the prepared notes, every instrument likely for every note unless a test sets another (`network["says"]`)."""
    return {"says": network_scores}


@pytest.fixture(params=runtime_marked(("rules", "model"), "model"))
def engine(request, monkeypatch, tmp_path, network):
    """Each engine that doubles, in turn: the rules, and the engine of a model weighed as the rules (its search
    places what theirs places) whose doubling takes the network's condition with the threshold LIKELY, the network
    saying what `network` says."""
    model.forget()
    if request.param == "model":
        monkeypatch.setattr(model, "MODEL_FILE", model_with(tmp_path / "model", LIKELY))
        monkeypatch.setattr(model, "scores", lambda trained, prep, state: network["says"](prep))
    yield request.param
    model.forget()


def doc_of(*tracks):
    """A document of tracks given as lists of (start beat, length in beats, pitch[, velocity]) (velocity 80 when
    left out), or as dicts for `make_midi` with such notes."""
    specs = [track if isinstance(track, dict) else {"notes": track} for track in tracks]
    specs = [{**spec, "notes": [note if len(note) == 4 else (*note, 80) for note in spec["notes"]]} for spec in specs]
    return parse_midi(make_midi(specs))


def line(pitches, beat=0, length=1, velocity=80):
    """A line of notes one after the other, each `length` beats long."""
    return [(beat + k * length, length, pitch, velocity) for k, pitch in enumerate(pitches)]


def state_of(doc, targets, **settings):
    """The state the file opens with, these targets, doubling on unless the settings say otherwise."""
    return replace(default_state(doc), targets=targets, **{"doubling": True, **settings})


def run(doc, targets, engine="rules", **settings):
    """The separation by the engine of that name (which must be the one that runs)."""
    result = separate(doc, state_of(doc, targets, **settings), engine=engine)
    assert result.engine == engine
    return result


def on(result, doc):
    """For every target of the result the pitches of the notes on it, sorted."""
    pitch = {note_id(track.id, i): note.pitch for track in doc.tracks for i, note in enumerate(track.notes)}
    return {t.id: sorted(pitch[id] for id, where in result.placement.items() if t.id in where) for t in result.targets}


def searched(doc, state):
    """For every track the pitches the search itself puts on it, sorted (before any doubling)."""
    found = decode(prepared(doc, state), state)
    pitch = {note_id(track.id, i): note.pitch for track in doc.tracks for i, note in enumerate(track.notes)}
    return {t.id: sorted(pitch[id] for id, where in found.placement.items() if t.id in where) for t in state.targets}


def test_four_instruments_and_two_voices_the_upper_two_take_the_upper_voice(engine):
    # Two voices of eight notes each (C5.. and C3..) on vn1 vn2 va vc. The search puts each voice on one track: the
    # upper on t1 and the lower on t4 (the cello). The two tracks that rest double one voice each, so that each is
    # played by two instruments: t2 the upper (the only one in its range), t3 the lower (doubled by none yet, and the
    # nearer of the two).
    doc = doc_of(line(UPPER), line(LOWER))
    assert searched(doc, state_of(doc, QUARTET)) == {"t1": sorted(UPPER), "t2": [], "t3": [], "t4": sorted(LOWER)}
    result = run(doc, QUARTET, engine)
    assert on(result, doc) == {"t1": sorted(UPPER), "t2": sorted(UPPER), "t3": sorted(LOWER), "t4": sorted(LOWER)}
    assert result.targets == QUARTET and result.overflow.short == 0
    # a doubled note is on its own track first, then on the tracks it was doubled onto
    assert {where for where in result.placement.values()} == {("t1", "t2"), ("t4", "t3")}


def test_near_and_upper_are_the_scores_whatever_the_order_of_the_targets(engine):
    # The two voices above on the quartet listed in every order: the same instruments double the same voices, as in
    # the score's order (the second violin the upper; the viola, which by the score is nearer the cello than the first
    # violin and takes its turn after the second violin, the lower). The tracks a note is doubled onto are listed in
    # the order of the targets.
    doc = doc_of(line(UPPER), line(LOWER))

    def by_instrument(targets):
        result = run(doc, targets, engine)
        instrument = {target.id: target.instrument for target in result.targets}
        listed = [target.id for target in targets]
        assert all(list(where[1:]) == sorted(where[1:], key=listed.index) for where in result.placement.values())
        return {id: (instrument[where[0]], frozenset(instrument[t] for t in where[1:]))
                for id, where in result.placement.items()}

    score = by_instrument(QUARTET)
    assert set(score.values()) == {("vn1", frozenset({"vn2"})), ("vc", frozenset({"va"}))}
    for order in itertools.permutations(QUARTET):
        assert by_instrument(order) == score, [target.instrument for target in order]
    # One voice alone on the first violin, the second violin and the viola resting: it is doubled onto both, and they
    # are listed in the order of the targets, whatever that is (by the score the second violin comes first).
    alone = doc_of(line(UPPER))
    three = (TargetState("t1", "vn1"), TargetState("t2", "vn2"), TargetState("t3", "va"))
    for order in itertools.permutations(three):
        listed = [target.id for target in order]
        assert set(run(alone, order, engine).placement.values()) == {("t1", *sorted(("t2", "t3"), key=listed.index))}, \
            listed
    # Upper: a second violin as near to a phrase of the first violin as to one of the viola at the same time (one place
    # away from each by the score) doubles the upper one, whatever the order of the targets.
    doc = doc_of(line(UPPER), line((60, 62, 64, 65, 67, 65, 64, 62)))
    vn1, vn2, va = TargetState("t1", "vn1"), TargetState("t2", "vn2"), TargetState("t3", "va")
    for order in itertools.permutations((vn1, vn2, va)):
        state = state_of(doc, order)
        prep = prepared(doc, state)
        found = doubled(prep, state, {note.id: ("t1",) if note.source == "1" else ("t3",) for note in prep.notes},
                        **network_condition(engine, prep))
        assert {id: where for id, where in found.items() if len(where) > 1} == \
               {note.id: ("t1", "t2") for note in prep.notes if note.source == "1"}, [t.instrument for t in order]


def phrases_of(notes, ids):
    """The phrases of the notes `ids` of one track (notes: id -> (start s, held end s)): by start, a note begins a
    new phrase when the silence since the latest held end so far is 0.8 s or more."""
    found, latest = [], None
    for id in sorted(ids, key=lambda id: notes[id][0]):
        start, end = notes[id]
        if latest is None or start - latest >= 0.8:
            found.append([])
            latest = end
        found[-1].append(id)
        latest = max(latest, end)
    return found


def assert_whole_phrases(doc, state, result):
    """For every pair of tracks and every phrase of the first as the search placed it (a note fixed on it
    included): either every note of the phrase that is not fixed is on the second track too, or none is."""
    prep = prepared(doc, state)
    notes = {note.id: (start, end) for note, start, end in zip(prep.notes, prep.starts, prep.ends)}
    tracks = [t.id for t in result.targets if t.instrument != "other"]
    main = {id: (where if id in state.manual else where[:1]) for id, where in result.placement.items()}
    for a in tracks:
        for phrase in phrases_of(notes, [id for id, where in main.items() if a in where]):
            free = [id for id in phrase if id not in state.manual]
            for b in tracks:
                if b != a:
                    doubled_there = [id for id in free if b in result.placement[id][1:]]
                    assert doubled_there in ([], free), (a, b, phrase)


def test_a_phrase_is_doubled_whole_or_not_at_all(engine, network):
    # A line of two halves on vn1 and a note of a second voice under its second half, which the search puts on vn2.
    # A rest of half a second between the halves (shorter than a phrase's rest): one phrase, which vn2 plays within,
    # so nothing is doubled. A rest of a second: two phrases, and vn2 doubles the first whole.
    first, second = (76, 77, 79, 81), (79, 77, 76, 74)
    for rest, doubled_first in ((1, False), (2, True)):
        doc = doc_of(line(first) + line(second, beat=4 + rest) + [(5 + rest, 1, 60)])
        result = run(doc, QUARTET[:2], engine)
        assert on(result, doc) == {"t1": sorted(first + second), "t2": sorted(first * doubled_first + (60,))}, rest
        assert_whole_phrases(doc, state_of(doc, QUARTET[:2]), result)
    # and on made-up pieces of every kind (the network finding some phrases likely for an instrument and some not)
    network["says"] = made_up_network
    rng = random.Random(20261221)
    for case in range(100):
        doc, state = random_case(rng)
        assert_whole_phrases(doc, state, separate(doc, state, engine=engine))


def test_one_written_figure_is_doubled_alike_wherever_it_falls(engine):
    # At 75 a minute a tick is 1/600 s, not exact in floats. A figure of four notes, a quarter rest of exactly 0.8 s
    # (the rest that ends a phrase) and four more over a note of a second voice, which the search puts on the second
    # violin: at every one of forty odd places the second violin doubles the first four, the phrase it rests
    # through, and nothing of the second.
    places = [960 + 6007 * k for k in range(40)]
    notes = []
    for place in places:
        at = place / 480
        notes += line((76, 77, 79, 81), beat=at) + line((79, 77, 76, 74), beat=at + 5) + [(at + 6, 1, 60, 80)]
    doc = parse_midi(make_midi([{"notes": notes}], tempos=((0, 75),)))
    result = run(doc, QUARTET[:2], engine)
    first = {note_id("1", i) for i, note in enumerate(doc.tracks[0].notes)
             if any(place <= note.tick < place + 4 * 480 for place in places)}
    doubled_at = [sum(result.placement[note_id("1", i)] == ("t1", "t2") for i, note in enumerate(doc.tracks[0].notes)
                      if place <= note.tick < place + 4 * 480) for place in places]
    assert doubled_at == [4] * 40
    assert all(len(where) == 1 for id, where in result.placement.items() if id not in first)
    # Three notes that last exactly 2.0 s from the first start to the last end (fewer than four notes, but long
    # enough): doubled at every place.
    places = [960 + 4007 * k for k in range(40)]
    notes = [note for place in places for note in line((76, 79, 83), beat=place / 480, length=400 / 480)]
    doc = parse_midi(make_midi([{"notes": notes}], tempos=((0, 75),)))
    result = run(doc, QUARTET[:2], engine)
    assert sum(where == ("t1", "t2") for where in result.placement.values()) == 3 * 40


def test_a_track_that_plays_within_the_phrase_does_not_double_it(engine):
    # The upper line alone is doubled by the second violin; with two notes of a second voice under its middle, which
    # the search puts on the second violin, nothing is.
    alone = doc_of(line(UPPER))
    assert on(run(alone, QUARTET[:2], engine), alone) == {"t1": sorted(UPPER), "t2": sorted(UPPER)}
    doc = doc_of(line(UPPER) + [(3, 1, 64), (4, 1, 64)])
    result = run(doc, QUARTET[:2], engine)
    assert on(result, doc) == {"t1": sorted(UPPER), "t2": [64, 64]}
    assert all(len(where) == 1 for where in result.placement.values())


def test_a_short_phrase_is_left_alone(engine):
    # Three notes within a second: neither four notes nor two seconds long, left alone. Four notes within a second,
    # or three notes over more than two seconds, are doubled.
    for notes, doubles in ((line((76, 77, 79), length=0.5), False),
                           (line((76, 77, 79, 81), length=0.5), True),
                           (line((76, 77, 79), length=1.5), True)):
        doc = doc_of(notes)
        pitches = sorted(pitch for _, _, pitch, _ in notes)
        assert on(run(doc, QUARTET[:2], engine), doc) == {"t1": pitches, "t2": pitches if doubles else []}, notes


SOFT_AND_LOUD = [((84, 86, 88, 89, 91, 89, 88, 86), 40), ((84, 86, 88, 89, 91, 89, 88, 86), 100),
                 ((64, 65, 67, 69, 71, 69, 67, 65), 40), ((84, 86, 88, 89, 91, 89, 88, 86), 100)]


def soft_and_loud():
    """Four phrases of eight notes a second apart on one source track, high or in the violin's weak register (the two
    middle strings, D4 to D#5), half the notes soft (40) and half loud (100): the median velocity is 70."""
    return doc_of([note for k, (pitches, velocity) in enumerate(SOFT_AND_LOUD)
                   for note in line(pitches, beat=10 * k, velocity=velocity)])


def doubled_phrases(result):
    """Of the four phrases of `soft_and_loud`, whether each is doubled (every note on two tracks) or not (on one)."""
    found = []
    for k in range(len(SOFT_AND_LOUD)):
        lengths = {len(result.placement[note_id("1", 8 * k + i)]) for i in range(8)}
        assert lengths in ({1}, {2}), k
        found.append(lengths == {2})
    return found


def test_a_soft_phrase_in_a_strong_register_is_left_alone_and_a_loud_one_is_doubled(engine):
    # A soft phrase high on the violin is left alone; the loud ones are doubled, and so is a soft one that lies in the
    # violin's weak register: by the rules, and by the engine of the model whose network finds every phrase likely.
    assert doubled_phrases(run(soft_and_loud(), QUARTET[:2], engine)) == [False, True, True, True]


def by_the_network(doc, targets, says, threshold=1.0, manual=None):
    """`doubled` with the network's condition on a placement made by hand: every note that plays on the first target,
    the network saying `says(prep)`."""
    state = state_of(doc, targets, **({"manual": manual} if manual else {}))
    prep = prepared(doc, state)
    placement = {note.id: tuple(manual[note.id]) if manual and note.id in manual else (targets[0].id,)
                 for note in prep.notes}
    return doubled(prep, state, placement, scores=says(prep), threshold=threshold)


def test_the_network_doubles_a_phrase_it_finds_likely_for_the_resting_instrument_and_leaves_one_it_does_not():
    # The upper line on the first violin, the second violin resting, the threshold 1 (a mean p of about 0.37): the
    # second violin doubles the line when the network's mean -log p of the second violin over its notes is below 1,
    # whatever it says of the first violin's, and leaves it alone when it is not.
    doc = doc_of(line(UPPER))
    pair = QUARTET[:2]
    assert taken(by_the_network(doc, pair, lambda prep: network_scores(prep, vn2=0.2)), "t2") == 8
    assert taken(by_the_network(doc, pair, lambda prep: network_scores(prep, vn2=2.0)), "t2") == 0
    assert taken(by_the_network(doc, pair, lambda prep: network_scores(prep, vn1=3.0, vn2=0.2)), "t2") == 8
    assert taken(by_the_network(doc, pair, lambda prep: network_scores(prep, vn1=0.1, vn2=2.0)), "t2") == 0
    # The mean of the phrase's notes: half of them at 0.5 and half at 1.25 is 0.875, below; half at 1.5 is exactly 1,
    # which is not below; half at 1.75, not either.
    ids = [note_id("1", i) for i in range(8)]

    def half(high):
        return lambda prep: network_scores(prep, vn2={id: high if k % 2 else 0.5 for k, id in enumerate(ids)})

    assert [taken(by_the_network(doc, pair, half(high)), "t2") for high in (1.25, 1.5, 1.75)] == [8, 0, 0]
    # A threshold of 0 doubles nothing: no mean is below it.
    assert taken(by_the_network(doc, pair, lambda prep: network_scores(prep, every=0.0), threshold=0.0), "t2") == 0
    # It is B's instrument that is asked: of a second violin and a viola resting, the one the network finds likely.
    three = (*QUARTET[:2], TargetState("t3", "va"))
    found = by_the_network(doc, three, lambda prep: network_scores(prep, vn2=0.2, va=2.0))
    assert (taken(found, "t2"), taken(found, "t3")) == (8, 0)
    found = by_the_network(doc, three, lambda prep: network_scores(prep, vn2=2.0, va=0.2))
    assert (taken(found, "t2"), taken(found, "t3")) == (0, 8)


def test_a_note_fixed_by_hand_is_left_out_of_the_networks_mean():
    # The upper line on the first violin, the network sure the second violin does not play its fourth note (-log p
    # FAR) and finding it likely for the others: the mean of all eight is far above the threshold, so the line is left
    # alone; with the fourth note fixed by hand on the first violin the mean is of the other seven, and they are doubled
    # (the fixed one stays where the hand put it).
    doc = doc_of(line(UPPER))
    fourth = note_id("1", 3)

    def says(prep):
        return network_scores(prep, vn2={**{note.id: 0.5 for note in prep.notes}, fourth: FAR})

    assert taken(by_the_network(doc, QUARTET[:2], says), "t2") == 0
    found = by_the_network(doc, QUARTET[:2], says, manual={fourth: ("t1",)})
    assert found[fourth] == ("t1",) and taken(found, "t2") == 7


def test_under_the_network_a_phrase_must_be_loud_or_in_a_weak_register_too():
    # The four phrases of the rules' test above (soft and high, loud, soft in the weak register, loud). The network's
    # test is added to the rules' condition, not put in its place: a phrase is doubled when it is loud or in a weak
    # register and the second violin is likely for it. The soft high one is left alone even when the network calls it
    # likely; one the network calls unlikely is left alone even when it is loud.
    doc = soft_and_loud()

    def phrases(likely):
        """The network finding the second violin likely (-log p 0.2) for the phrases of `likely`, unlikely (2) for the
        others."""
        chosen = {note_id("1", 8 * k + i) for k in likely for i in range(8)}
        found = by_the_network(doc, QUARTET[:2], lambda prep: network_scores(
            prep, vn2={note.id: 0.2 if note.id in chosen else 2.0 for note in prep.notes}))
        return doubled_phrases(SimpleNamespace(placement=found))

    assert phrases((0, 1, 2, 3)) == [False, True, True, True]
    assert phrases(()) == [False] * 4
    assert phrases((0,)) == [False] * 4
    assert phrases((0, 1)) == [False, True, False, False]
    assert phrases((2, 3)) == [False, False, True, True]


def test_the_networks_condition_takes_its_scores_and_threshold_together_and_checks_them():
    doc = doc_of(line(UPPER))
    state = state_of(doc, QUARTET[:2])
    prep = prepared(doc, state)
    placement = {note.id: ("t1",) for note in prep.notes}
    for wrong in ({"scores": network_scores(prep)}, {"threshold": 1.0},
                  {"scores": network_scores(prep), "threshold": -0.5},
                  {"scores": network_scores(prep), "threshold": math.nan},
                  {"scores": network_scores(prep), "threshold": math.inf},
                  {"scores": network_scores(prepared(doc_of(line(LOWER[:3])), state)), "threshold": 1.0}):
        with pytest.raises(ValueError):
            doubled(prep, state, placement, **wrong)


@needs_runtime
def test_the_engine_of_a_model_adds_the_networks_test_with_a_threshold_and_doubles_by_the_rules_without_one(
        monkeypatch, tmp_path):
    # The four phrases of the rules' test, the network finding the second violin likely for the two soft phrases and
    # unlikely for the two loud ones. The engine of a model whose description has a doubling threshold doubles what is
    # loud or in a weak register and likely: the soft one in the weak register only. Of a model with none, what the
    # rules double (the loud ones and the soft one in the weak register), as the rules engine does.
    doc = soft_and_loud()
    soft = {note_id("1", 8 * k + i) for k in (0, 2) for i in range(8)}

    def says(trained, prep, state):
        return network_scores(prep, vn2={note.id: 0.2 if note.id in soft else 2.0 for note in prep.notes})

    monkeypatch.setattr(model, "scores", says)
    for threshold, doubles in ((LIKELY, [False, False, True, False]), (None, [False, True, True, True])):
        model.forget()
        monkeypatch.setattr(model, "MODEL_FILE", model_with(tmp_path / f"model-{threshold}", threshold))
        assert model.load().doubling == threshold
        assert doubled_phrases(run(doc, QUARTET[:2], "model")) == doubles, threshold
    model.forget()


def test_a_note_outside_the_sub_tracks_range_keeps_the_phrase_from_it(engine):
    # The viola reaches up to A6 (93): a phrase of the first violin with a C7 (96) in it is not doubled there.
    plain = (79, 81, 83, 84, 86, 84, 83, 81)
    doc = doc_of(line(plain))
    targets = (TargetState("t1", "vn1"), TargetState("t2", "va"))
    assert on(run(doc, targets, engine), doc) == {"t1": sorted(plain), "t2": sorted(plain)}
    reaching = plain[:4] + (96,) + plain[5:]
    doc = doc_of(line(reaching))
    assert on(run(doc, targets, engine), doc) == {"t1": sorted(reaching), "t2": []}


def test_doubling_off_for_the_piece_and_on_for_one_pair_of_tracks_doubles_only_there(engine):
    # The upper line, which the search puts on t1, of three tracks. Doubling off for the piece; t1's own doubling main
    # on, and the doubling sub of t3 alone: only t3 doubles it.
    doc = doc_of(line(UPPER))
    three = QUARTET[:3]
    assert searched(doc, state_of(doc, three)) == {"t1": sorted(UPPER), "t2": [], "t3": []}
    pair = (replace(three[0], doubling_main=True), three[1], replace(three[2], doubling_sub=True))
    assert on(run(doc, pair, engine, doubling=False), doc) == {"t1": sorted(UPPER), "t2": [], "t3": sorted(UPPER)}
    # with the piece's doubling on both rest tracks double it; off and with no own settings, none
    assert on(run(doc, three, engine), doc) == {"t1": sorted(UPPER), "t2": sorted(UPPER), "t3": sorted(UPPER)}
    assert on(run(doc, three, engine, doubling=False), doc) == {"t1": sorted(UPPER), "t2": [], "t3": []}


def test_a_track_whose_doubling_sub_is_off_takes_none_and_one_whose_main_is_off_gives_none(engine):
    doc = doc_of(line(UPPER), line(LOWER))
    # t2's doubling sub off: it takes nothing; the viola doubles the lower voice as before, and the upper is played
    # by the first violin alone (the viola, nearer the lower one, takes that, whose span is the upper one's)
    sub_off = (QUARTET[0], replace(QUARTET[1], doubling_sub=False), *QUARTET[2:])
    assert on(run(doc, sub_off, engine), doc) == {"t1": sorted(UPPER), "t2": [], "t3": sorted(LOWER),
                                                  "t4": sorted(LOWER)}
    # t1's doubling main off: its voice is doubled by none, and the second violin may not take the lower one (its
    # range does not reach C3); the viola doubles the lower one
    main_off = (replace(QUARTET[0], doubling_main=False), *QUARTET[1:])
    assert on(run(doc, main_off, engine), doc) == {"t1": sorted(UPPER), "t2": [], "t3": sorted(LOWER),
                                                   "t4": sorted(LOWER)}


def test_a_fixed_note_is_never_doubled_and_a_track_holding_a_fixed_note_in_the_phrase_does_not_double_it(engine):
    doc = doc_of(line(UPPER))
    fourth = note_id("1", 3)
    # the fourth note fixed on t1: the other seven are doubled, the fixed one stays where the hand put it
    result = run(doc, QUARTET[:2], engine, manual={fourth: ("t1",)})
    assert result.placement[fourth] == ("t1",)
    assert all(where == ("t1", "t2") for id, where in result.placement.items() if id != fourth)
    # fixed on both: t2 holds a note within the phrase, so it doubles none of the others
    result = run(doc, QUARTET[:2], engine, manual={fourth: ("t1", "t2")})
    assert result.placement[fourth] == ("t1", "t2")
    assert all(where == ("t1",) for id, where in result.placement.items() if id != fourth)
    # a short note of another voice fixed on t2 under the line: the same
    doc = doc_of(line(UPPER), [(3.25, 0.5, 60)])
    result = run(doc, QUARTET[:2], engine, manual={"2:0": ("t2",)})
    assert on(result, doc) == {"t1": sorted(UPPER), "t2": [60]}


def test_a_note_of_a_pinned_source_is_doubled_only_onto_its_instrument(engine):
    # The line on t1 of vn1, vn2, vn1: unnamed, both other tracks double it; from a source named Violin (pinned to
    # the first violin) only the second track of the first violin does.
    targets = (TargetState("t1", "vn1"), TargetState("t2", "vn2"), TargetState("t3", "vn1"))
    doc = doc_of(line(UPPER))
    assert on(run(doc, targets, engine), doc) == {"t1": sorted(UPPER), "t2": sorted(UPPER), "t3": sorted(UPPER)}
    doc = doc_of({"name": "Violin", "notes": line(UPPER)})
    assert on(run(doc, targets, engine), doc) == {"t1": sorted(UPPER), "t2": [], "t3": sorted(UPPER)}


NAMES = ("", "", "Violin", "Viola", "Cello", "Bass")


def random_case(rng):
    """A made-up piece of voices that play phrases with rests between them (some notes overlapping the next, each
    phrase soft or loud, now and then the pedal), in one or two source tracks, now and then named; and a state to
    separate it with: doubling on or off for the piece, every target now and then with a divisi, doubling main or
    doubling sub of its own, an other track now and then, narrowed ranges, notes fixed or deleted."""
    tracks = []
    for _ in range(rng.randint(1, 2)):
        notes = []
        for _ in range(rng.randint(1, 2)):
            at, pitch = rng.randint(0, 16) / 4, rng.randint(30, 100)
            for _ in range(rng.randint(1, 4)):
                velocity = rng.randint(20, 120)
                for _ in range(rng.randint(2, 10)):
                    length = rng.choice((1, 2, 3, 4, 6)) / 4
                    loudness = max(1, min(127, velocity + rng.randint(-10, 10)))
                    notes.append((at, length * rng.choice((1, 1, 1, 1.3)), pitch, loudness))
                    at += length
                    pitch = max(24, min(105, pitch + rng.randint(-5, 5)))
                at += rng.choice((0, 0.5, 1, 1.5, 2, 4))
        track = {"notes": notes}
        if rng.random() < 0.3:
            track["cc"] = {64: [(rng.randint(0, 32) / 4, 127), (rng.randint(32, 64) / 4, 0)]}
        name = rng.choice(NAMES)
        if name:
            track["name"] = name
        tracks.append(track)
    doc = doc_of(*tracks)
    kinds = [rng.choice(STRINGS) for _ in range(rng.randint(2, 6))]
    if rng.random() < 0.3:
        kinds.insert(rng.randint(0, len(kinds)), "other")
    switch = (None, None, None, None, None, True, False)
    made = tuple(TargetState(f"t{i}", kind) if kind == "other" else
                 TargetState(f"t{i}", kind, divisi=rng.choice((None, None, 1, 2)), doubling_main=rng.choice(switch),
                             doubling_sub=rng.choice(switch))
                 for i, kind in enumerate(kinds, 1))
    ranges = {instrument: (low + rng.randint(0, 5), high - rng.randint(0, 5)) if rng.random() < 0.5 else (low, high)
              for instrument, (low, high) in DEFAULT_RANGES.items()}
    every = [note_id(track.id, i) for track in doc.tracks for i in range(len(track.notes))]
    manual = {id: tuple(rng.sample([t.id for t in made], min(len(made), rng.randint(0, 2))))
              for id in rng.sample(every, min(len(every), rng.randint(0, 4)))}
    state = replace(default_state(doc), targets=made, divisi=rng.randint(1, 2), doubling=rng.random() < 0.9,
                    pedal=rng.random() < 0.3, ranges=ranges, manual=manual)
    return doc, state


def test_whatever_the_input_the_constraints_hold_with_doubling(engine, network):
    network["says"] = made_up_network
    rng = random.Random(20261220)
    doubled_notes, doubling_cases = 0, 0
    for case in range(200):
        doc, state = random_case(rng)
        prep = prepared(doc, state)
        result = separate(doc, state, engine=engine)
        search = decode(prep, state)
        assert set(result.placement) == {note.id for note in prep.notes}, case       # every note that plays, once
        targets = {t.id: t for t in result.targets}
        order = [t.id for t in result.targets]
        other = next((t.id for t in result.targets if t.instrument == "other"), None)
        for id, where in result.placement.items():
            if id in state.manual:
                assert where == tuple(state.manual[id]), case                         # where the hand put it
            elif id in search.reasons:
                assert where == (other,), case                                       # no seat: other alone
            else:
                assert where[0] == search.placement[id][0], case                     # first where the search put it
                rest = where[1:]
                assert rest == tuple(sorted(rest, key=order.index)) and len(set(where)) == len(where), case
                for sub in rest:                                                     # onto a track that may take it
                    assert doubling_allowed(state, targets[where[0]], targets[sub]), case
                doubled_notes += len(rest)
        doubling_cases += any(len(where) > 1 for id, where in result.placement.items() if id not in state.manual)
        index = {note.id: i for i, note in enumerate(prep.notes)}
        for target in result.targets:
            if target.instrument == "other":
                continue
            mine = [index[id] for id, where in result.placement.items() if target.id in where]
            stops = {i: min([prep.ends[i]] + [prep.starts[j] for j in mine if prep.legato(i, j)]) for i in mine}
            for i in mine:
                note = prep.notes[i]
                if note.id in state.manual:
                    continue
                low, high = state.ranges[target.instrument]
                assert low <= note.pitch <= high, case                                       # range
                assert state.sources[note.source].instrument in ("other", target.instrument), case  # pinned source
                assert not any(prep.notes[j].pitch == note.pitch and prep.notes[j].start < note.end
                               and note.start < prep.notes[j].end for j in mine if j != i), case  # one pitch once
                times = [prep.starts[i]] + [prep.starts[j] for j in mine if prep.starts[i] < prep.starts[j] < stops[i]]
                most = max(sum(1 for j in mine if prep.starts[j] <= at < stops[j]) for at in times)
                assert most <= divisi_of(state, target), case                                # divisi, within the track
        sent = sum(1 for id, where in result.placement.items() if id not in state.manual and where == (other,))
        assert sent == result.overflow.short + result.overflow.out_of_range + result.overflow.pinned, case
    # The cases do double: by the rules 467 notes in 31 of them, with the made-up network's test added 293 in 25. In the
    # others every phrase is too short, too soft (half the phrases are softer than the median) or unlikely for the
    # instrument, or every track that could take it plays then, or may not take it.
    least_notes, least_cases = {"rules": (300, 20), "model": (200, 20)}[engine]
    assert doubled_notes > least_notes and doubling_cases > least_cases, (doubled_notes, doubling_cases)


def by_hand(doc, targets, on_first, engine="rules"):
    """`doubled` on a placement made by hand: every note that plays on the target `on_first`, doubling on; with the
    network's condition under the engine of the model (every instrument likely for every note)."""
    state = state_of(doc, targets)
    prep = prepared(doc, state)
    return doubled(prep, state, {note.id: (on_first,) for note in prep.notes}, **network_condition(engine, prep))


def taken(found, track):
    """How many notes were doubled onto the track."""
    return sum(track in where[1:] for where in found.values())


def test_a_sub_track_takes_a_phrase_only_where_its_divisi_holds_it(engine):
    # A phrase in thirds, eight two-note chords, on a first violin of divisi 2: a second violin of divisi 1 takes none
    # of it, one of divisi 2 the whole of it.
    thirds = doc_of([note for k, (upper, lower) in enumerate(zip((76, 77, 79, 81, 83, 81, 79, 77),
                                                                 (72, 74, 76, 77, 79, 77, 76, 74)))
                     for note in ((k, 1, upper), (k, 1, lower))])
    first = TargetState("t1", "vn1", divisi=2)
    assert taken(by_hand(thirds, (first, TargetState("t2", "vn2", divisi=1)), "t1", engine), "t2") == 0
    assert taken(by_hand(thirds, (first, TargetState("t2", "vn2", divisi=2)), "t1", engine), "t2") == 16


def test_on_the_sub_track_a_note_sounds_to_the_next_that_a_hands_legato_takes(engine):
    # A line whose each note overlaps the next by 0.075 s (a hand's legato) is one note at a time on a second violin of
    # divisi 1, which takes it whole; one whose notes overlap by 0.3 s (two voices, not legato) is two at a time there,
    # and it takes none.
    first = TargetState("t1", "vn1", divisi=2)
    sub = TargetState("t2", "vn2", divisi=1)
    legato = doc_of([(k, 1.15, pitch) for k, pitch in enumerate(UPPER)])
    assert taken(by_hand(legato, (first, sub), "t1", engine), "t2") == 8
    overlapping = doc_of([(k, 1.6, pitch) for k, pitch in enumerate(UPPER)])
    assert taken(by_hand(overlapping, (first, sub), "t1", engine), "t2") == 0


def test_a_sub_track_takes_no_phrase_with_two_notes_of_one_pitch_at_once(engine):
    # The upper line and, from a second source, a C5 struck with its first note: whatever its divisi, the second
    # violin may not hold the two C5 at once, and takes none of the phrase; without the second C5 it takes it whole.
    first = TargetState("t1", "vn1", divisi=3)
    sub = TargetState("t2", "vn2", divisi=3)
    assert taken(by_hand(doc_of(line(UPPER), [(0, 1, 72)]), (first, sub), "t1", engine), "t2") == 0
    assert taken(by_hand(doc_of(line(UPPER)), (first, sub), "t1", engine), "t2") == 8


def stacked_case(rng):
    """One to three voices in the compass the violins, the viola and the cello all hold (G3 to F#6), in phrases
    with rests between them, each phrase soft or loud, some notes overlapping the next (a hand's legato, or longer);
    the two violins, the viola and the cello, or some of them, each with a divisi of its own from 1 to 3."""
    notes = []
    for _ in range(rng.randint(1, 3)):
        at = rng.randint(0, 8) / 4
        for _ in range(rng.randint(2, 5)):
            velocity = rng.randint(40, 110)
            for _ in range(rng.randint(4, 8)):
                length = rng.choice((1, 2, 3, 4)) / 4
                notes.append((at, length * rng.choice((1, 1, 1.15, 1.6)), rng.randint(55, 90), velocity))
                at += length
            at += rng.choice((1, 2, 4))
    doc = doc_of(notes)
    kinds = rng.sample(("vn1", "vn2", "va", "vc"), rng.randint(2, 4))
    return doc, state_of(doc, tuple(TargetState(f"t{n}", kind, divisi=rng.randint(1, 3))
                                    for n, kind in enumerate(kinds, 1)))


def test_whatever_the_placement_a_note_doubled_onto_a_track_keeps_its_divisi_and_one_pitch_once(monkeypatch, engine):
    # Placements made at random, the notes stacked on one or a few tracks whatever their divisi (so that many a phrase
    # is more than a resting track may hold), given to `doubled` (under the engine of the model with the network's
    # condition, a made-up network's): on every track a note is doubled onto, no more notes sound at once than its
    # divisi, counted as they sound within the track, and no two of one pitch overlap.
    refused = []  # the phrases the condition refused a track
    real = doubling_module._fits

    def counted(*args):
        fits = real(*args)
        if not fits:
            refused.append(args)
        return fits

    monkeypatch.setattr(doubling_module, "_fits", counted)
    rng = random.Random(20261222)
    doubled_notes = 0
    for case in range(200):
        doc, state = stacked_case(rng) if case % 2 else random_case(rng)
        tracks = [t for t in state.targets if t.instrument != "other"]
        if len(tracks) < 2:
            continue
        prep = prepared(doc, state)
        players = rng.sample(tracks, rng.randint(1, len(tracks) - 1))
        placement = {note.id: tuple(state.manual[note.id]) if note.id in state.manual else (rng.choice(players).id,)
                     for note in prep.notes}
        found = doubled(prep, state, placement, **network_condition(engine, prep, made_up_network))
        index = {note.id: i for i, note in enumerate(prep.notes)}
        for target in tracks:
            mine = [index[id] for id, where in found.items() if target.id in where]
            onto = [index[id] for id, where in found.items() if target.id in where[1:] and id not in state.manual]
            doubled_notes += len(onto)
            stops = {i: min([prep.ends[i]] + [prep.starts[j] for j in mine if prep.legato(i, j)]) for i in mine}
            for i in onto:
                note = prep.notes[i]
                assert not any(prep.notes[j].pitch == note.pitch and prep.notes[j].start < note.end
                               and note.start < prep.notes[j].end for j in mine if j != i), case
                times = [prep.starts[i]] + [prep.starts[j] for j in mine if prep.starts[i] < prep.starts[j] < stops[i]]
                most = max(sum(1 for j in mine if prep.starts[j] <= at < stops[j]) for at in times)
                assert most <= divisi_of(state, target), case
    # The cases double (by the rules 1,205 notes, with the made-up network's test added 819), and the condition does
    # refuse phrases (by the rules 96 times, with the network's test 62 times).
    least_notes, least_refused = {"rules": (800, 50), "model": (600, 40)}[engine]
    assert doubled_notes > least_notes and len(refused) > least_refused, (doubled_notes, len(refused))


def test_the_other_track_neither_gives_nor_takes(engine):
    # The upper line, a note above every range (to other for that), and later a phrase fixed on other by hand, on
    # vn1, an other track of one's own and vn2: the second violin doubles the line, the other track takes no note of
    # it, and nothing of the other track is doubled onto the violins resting beside it.
    later = line((72, 74, 76, 77, 79, 77, 76, 74), beat=20)
    doc = doc_of(line(UPPER) + [(12, 1, 106)] + later)
    targets = (TargetState("t1", "vn1"), TargetState("t2", "other"), TargetState("t3", "vn2"))
    fixed = {note_id("1", 9 + k): ("t2",) for k in range(8)}
    result = run(doc, targets, engine, manual=fixed)
    assert on(result, doc) == {"t1": sorted(UPPER), "t2": sorted((106, *(p for _, _, p, _ in later))),
                               "t3": sorted(UPPER)}
    assert result.overflow.out_of_range == 1
    assert all(where == ("t2",) for id, where in result.placement.items() if "t2" in where)


def test_without_an_allowed_pair_the_placement_is_returned_as_it_came(engine):
    doc = doc_of(line(UPPER), line(LOWER))
    off = (replace(QUARTET[0], doubling_main=True), *QUARTET[1:])  # a main with no sub to take it
    for state in (state_of(doc, QUARTET, doubling=False),                                  # doubling off
                  state_of(doc, QUARTET[:1]),                                              # one track only
                  state_of(doc, (*QUARTET[:1], TargetState("t2", "other"))),               # and other
                  state_of(doc, tuple(replace(t, doubling_sub=False) for t in QUARTET)),   # every sub off
                  state_of(doc, tuple(replace(t, doubling_main=False) for t in QUARTET)),  # every main off
                  state_of(doc, off, doubling=False)):
        prep = prepared(doc, state)
        placement = decode(prep, state).placement
        assert doubled(prep, state, placement, **network_condition(engine, prep)) == placement
        assert separate(doc, state, engine=engine) == separate(doc, replace(state, doubling=False), engine=engine)
