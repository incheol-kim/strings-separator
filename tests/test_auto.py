"""Auto-arrange: the fewest instruments that hold the notes, chosen by either engine (the dealing engine
deals every candidate; the rules engine runs its search on the candidates a count cannot rule out), and
after the choice, when asked, the two extends (divisi extend to, track extend to) and the check of safe.
A beat is a quarter note and half a second (120 a minute)."""

import itertools
import random
from dataclasses import replace
from pathlib import Path

import pytest

import strings_separator.separate.auto as auto
import strings_separator.separate.decode as decode_module
from helpers import in_time, make_midi, needs_runtime, python_gauge
from strings_separator.instruments import DEFAULT_RANGES, STRINGS
from strings_separator.midi_io import parse_midi
from strings_separator.project import TargetState, default_state, divisi_of, new_target_id, note_id, playing
from strings_separator.separate import ENGINES, auto_targets, model, separate
from strings_separator.separate.model import ModelProblem
from strings_separator.separate.prepare import prepared

SKETCHES = Path(__file__).resolve().parents[1] / "samples" / "sketches"


def doc_of(*tracks):
    return parse_midi(make_midi(list(tracks)))


def chords(*pitches, times=20):
    return {"notes": [(beat, 1, pitch, 80) for beat in range(times) for pitch in pitches]}


def line(first, length, pitch):
    return [(beat, 1, pitch, 80) for beat in range(first, first + length)]


def chosen(doc, engine, **settings):
    return tuple(t.instrument for t in auto_targets(doc, replace(default_state(doc), **settings), engine=engine))


def lost(overflow):
    """The notes the engine itself sent to other."""
    return overflow.short + overflow.out_of_range + overflow.pinned


def left_after(doc, state, targets, engine):
    """How many notes the engine sends to other with these targets and the state's own settings."""
    return lost(separate(doc, replace(state, targets=targets), engine=engine).overflow)


# --- the choice ------------------------------------------------------------------------------------------------

# The examples of the choice, each as the piece's tracks and the instruments chosen; each holds for every engine.
EXAMPLES = {
    "one line gets one violin": ([{"notes": [(beat, 1, 67 + beat % 13, 80) for beat in range(20)]}], ("vn1",)),
    "two lines get a violin and a cello": ([chords(72, 48)], ("vn1", "vc")),
    "four-part chords get a quartet": ([chords(76, 67, 60, 48)], ("vn1", "vn2", "va", "vc")),
    "notes below the cello bring the contrabass": ([chords(76, 67, 60, 48, 30)], ("vn1", "vn2", "va", "vc", "cb")),
    "one big chord in a long piece adds no instrument": (
        [{"notes": chords(72, 48, times=200)["notes"] + [(300, 1, pitch, 80) for pitch in (76, 67, 60, 48)]}],
        ("vn1", "vc")),
    "a named source brings its instrument": (
        [{"name": "Viola", "notes": [(beat, 1, 67 + beat % 6, 80) for beat in range(10)]}], ("va",)),
    # the line is too high for a viola; one pinned note is under 2%
    "a named source with few notes still brings its instrument": (
        [{"notes": line(0, 100, 98)}, {"name": "Viola", "notes": [(150, 1, 67, 80)]}], ("vn1", "va")),
    "notes that no instrument can play do not count against a smaller ensemble": (
        [{"notes": line(0, 20, 76) + line(30, 5, 106)}], ("vn1",)),
    "a source named the second violin brings it, alone": (
        [{"name": "Violin 2", "notes": [(beat, 1, 67 + beat % 13, 80) for beat in range(20)]}], ("vn2",)),
}


@pytest.mark.parametrize("engine", ENGINES)
def test_the_fewest_instruments_that_hold_the_notes_are_chosen(engine):
    for example, (tracks, instruments) in EXAMPLES.items():
        assert chosen(doc_of(*tracks), engine) == instruments, example


def test_a_second_violin_is_a_candidate_without_a_first_only_when_it_must_be_there():
    # No score has a second violin without a first: a lone violin is the first. A candidate with the second violin and
    # not the first is made only when the second must be there (a source pinned to it, or a target a fixed note keeps).
    def lone_second(required):
        return [chosen for chosen in auto._subsets(required) if "vn2" in chosen and "vn1" not in chosen]

    assert lone_second(set()) == [] and lone_second({"vc"}) == []
    assert ("vn2",) in lone_second({"vn2"}) and ("vn2", "vc") in lone_second({"vn2"})
    assert len(list(auto._subsets(set()))) == 2 ** len(STRINGS) - 2 ** (len(STRINGS) - 2)
    doc = doc_of({"notes": [(beat, 1, 67 + beat % 13, 80) for beat in range(10)]})
    state = replace(default_state(doc), targets=(TargetState("t5", "vn2"),), manual={"1:0": ("t5",)})
    for engine in ENGINES:
        assert auto_targets(doc, state, engine=engine) == (TargetState("t5", "vn2"),), engine


def test_a_low_line_gets_a_cello_when_dealt():
    # The fill order breaks the tie of the dealing engine; the rules engine weighs where the notes sit instead.
    doc = doc_of({"notes": [(beat, 1, 36 + beat % 15, 80) for beat in range(20)]})
    assert chosen(doc, "deal") == ("vc",)


def test_of_the_same_size_the_one_with_less_overflow_wins_when_dealt():
    notes = [(beat, 1, pitch, 80) for beat in range(200) for pitch in (60, 40)] + [(300, 1, 50, 80), (300, 1, 40, 80)]
    doc = doc_of({"notes": notes})
    assert chosen(doc, "deal") == ("va", "vc")


def test_a_low_note_under_the_cello_brings_the_double_bass():
    notes = chords(72, 48, times=10)["notes"] + [(5, 1, 30, 80)]
    assert chosen(doc_of({"notes": notes}), "rules") == ("vn1", "vc", "cb")


def test_of_two_ensembles_of_one_size_the_cheaper_one_is_chosen():
    # Three voices that vn1, vn2 and va hold as well as vn1, va and vc: alike in overflow (the dealing engine,
    # which takes the fill order then, chooses the second), the first is where the notes sit better.
    doc = doc_of(chords(79, 72, 64))
    assert chosen(doc, "deal") == ("vn1", "va", "vc")
    assert chosen(doc, "rules") == ("vn1", "vn2", "va")


@pytest.mark.parametrize("engine", ENGINES)
def test_raising_the_divisi_of_the_piece_or_of_a_track_does_not_draw_the_notes_onto_fewer_instruments(engine):
    doc = doc_of(chords(76, 67, 60, 48))
    quartet = ("vn1", "vn2", "va", "vc")
    assert chosen(doc, engine, divisi=4) == quartet
    own = tuple(TargetState(f"t{n}", instrument, divisi=4) for n, instrument in enumerate(STRINGS, 1))
    assert chosen(doc, engine, targets=own) == quartet


def test_candidates_that_cannot_hold_the_notes_are_never_run(monkeypatch):
    runs = []  # the tracks of every candidate the search was run on, and its width

    def counted(prep, state, **settings):
        runs.append((sum(t.instrument != "other" for t in state.targets), settings.get("width")))
        return decode_module.decode(prep, state, **settings)

    monkeypatch.setattr(auto, "decode", counted)
    assert chosen(doc_of(chords(76, 67, 60, 48)), "rules") == ("vn1", "vn2", "va", "vc")
    assert runs and not any(tracks <= 2 for tracks, _ in runs)  # four voices: no candidate of one or two tracks
    assert {width for _, width in runs} == {auto.WIDTH} and auto.WIDTH == decode_module.FAST == 2


@needs_runtime
def test_the_engine_of_the_model_chooses_the_instruments_by_the_rules_trials_and_renders_after_them(monkeypatch):
    # The network's probabilities hang on the instruments it is told, so the cost of one candidate under the network
    # does not compare with another's; the rules' cost does. The engine of the model chooses the instruments by the
    # rules' own trials (the rules' weights, no score of the network): the network is not asked, and the choice is the
    # rules'. What follows the choice (the extends, safe, the refused targets' hint) renders with the model.
    asked, runs = [], []
    real_scores, real_decode = model.scores, auto.decode

    def scores(found, prep, state):
        asked.append(state)
        return real_scores(found, prep, state)

    def counted(prep, state, **settings):
        runs.append(settings)
        return real_decode(prep, state, **settings)

    monkeypatch.setattr(model, "scores", scores)
    monkeypatch.setattr(auto, "decode", counted)
    for example, (tracks, _) in EXAMPLES.items():
        doc = doc_of(*tracks)
        assert chosen(doc, "model") == chosen(doc, "rules"), example
    assert asked == [] and runs and all(settings == {"width": auto.WIDTH} for settings in runs)
    doc = below_the_cello()
    auto_targets(doc, default_state(doc), engine="model", tracks_to=5)
    assert asked  # the extends' renders


def test_with_a_model_the_program_cannot_use_auto_arrange_is_the_rules(monkeypatch):
    def never(*args):
        raise AssertionError("the network was asked")

    monkeypatch.setattr(model, "usable", lambda: ModelProblem.BROKEN)
    monkeypatch.setattr(model, "scores", never)
    for tracks, _ in EXAMPLES.values():
        doc = doc_of(*tracks)
        assert chosen(doc, "model") == chosen(doc, "rules")
    doc = doc_of(chords(76, 67, 60, 48, 40))
    state = default_state(doc)
    assert auto_targets(doc, state, engine="model", divisi_to=2, tracks_to=5) == \
           auto_targets(doc, state, engine="rules", divisi_to=2, tracks_to=5)


def test_the_fewest_spans_that_must_go_for_a_room_are_counted_exactly():
    # Against every subset that could stay, on small made-up sets of spans (start, stop).
    rng = random.Random(20261215)
    for case in range(300):
        spans = []
        for _ in range(rng.randint(0, 8)):
            start = rng.randint(0, 12)
            spans.append((start, start + rng.randint(1, 6)))
        room = rng.randint(0, 3)

        def fits(kept):
            return all(sum(1 for start, stop in kept if start <= at < stop) <= room for at, _ in kept)

        fewest = next(len(spans) - size for size in range(len(spans), -1, -1)
                      if any(fits(kept) for kept in itertools.combinations(spans, size)))
        assert auto._must_go(spans, room) == fewest, (spans, room)


def test_the_count_that_leaves_a_candidate_out_never_exceeds_what_the_search_leaves():
    # The count is a lower bound of the notes the search leaves without a seat, whatever the targets, their
    # divisi, the fixed notes, the ranges and the pedal: so a candidate it rules out is one the search would
    # leave as many notes or more.
    rng = random.Random(20261214)
    bounded = 0
    for case in range(150):
        doc, state = random_case(rng)
        prep = prepared(doc, state)
        bound, short = auto._least_lost(prep, state), auto.least_short(prep, state)
        for width in (decode_module.FAST, decode_module.WIDTH):
            reasons = decode_module.decode(prep, state, width=width).reasons
            assert bound <= len(reasons), case
            # its part that counts notes short of a seat never exceeds those the search leaves short of one
            assert short <= sum(1 for reason in reasons.values() if reason == "short"), case
        bounded += bound > 0
    assert bounded > 50  # the count is not nothing in most cases


# Its limit (helpers.in_time), measured on 2026-12-17 in the balanced power mode (its file alone three times, all the
# tests three times): the job 5.39 to 5.67 s. R_max = 5.675 / 0.0978 = 58.0 (its slowest over the python gauge's
# fastest). H 4 (the old 45 s over the slowest seen before, 8.2 s late in a long process, is 5.5; at most 4).
# 4 × 58.0 = 232.1: 240. Tenfold: 240 / (5.41 / 0.1443) = 6.4.
AUTO_TIMES = 240


def test_auto_arrange_of_the_long_sample_as_it_opens_is_done_in_time():
    # The file as it opens: the sketch track and the seven wind parts the file keeps beside it are all in use. The
    # candidates the count cannot rule out are searched over chords of strings and winds that hold many more notes
    # than seats.
    doc = parse_midi((SKETCHES / "beethoven-coriolan.one.mid").read_bytes())
    found = in_time(lambda: auto_targets(doc, default_state(doc), engine="rules"), gauge=python_gauge, times=AUTO_TIMES)
    assert found and all(t.instrument in STRINGS for t in found)


# --- the targets kept, their ids and their order ---------------------------------------------------------------


@pytest.mark.parametrize("engine", ENGINES)
def test_a_track_with_a_fixed_note_stays_as_it_is(engine):
    doc = doc_of({"notes": [(beat, 1, 67 + beat % 13, 80) for beat in range(10)]})
    state = replace(default_state(doc), targets=(TargetState("t5", "vn2"),), manual={"1:0": ("t5",)})
    assert TargetState("t5", "vn2") in auto_targets(doc, state, engine=engine)


@pytest.mark.parametrize("engine", ENGINES)
def test_tracks_that_fit_keep_their_ids_and_the_rest_go(engine):
    doc = doc_of(chords(72, 48))
    old = (TargetState("t3", "vc"), TargetState("t2", "vn1"), TargetState("t7", "va"), TargetState("t8", "other"))
    state = replace(default_state(doc), targets=old)
    assert auto_targets(doc, state, engine=engine) == (TargetState("t2", "vn1"), TargetState("t3", "vc"))


@pytest.mark.parametrize("engine", ENGINES)
def test_new_tracks_get_new_ids(engine):
    doc = doc_of(chords(76, 67, 60, 48))
    state = replace(default_state(doc), targets=(TargetState("t4", "vn1"),))
    assert [(t.id, t.instrument) for t in auto_targets(doc, state, engine=engine)] == [
        ("t4", "vn1"), ("t5", "vn2"), ("t6", "va"), ("t7", "vc")]


@pytest.mark.parametrize("engine", ENGINES)
def test_nothing_to_compute(engine):
    doc = doc_of(chords(72, 48))
    state = default_state(doc)
    off = {id: replace(s, use=False) for id, s in state.sources.items()}
    assert auto_targets(doc, replace(state, sources=off), engine=engine) == ()


@pytest.mark.parametrize("engine", ENGINES)
def test_an_unused_named_source_brings_nothing(engine):
    doc = doc_of({"notes": line(0, 20, 76)}, {"name": "Viola", "notes": line(0, 20, 60)})
    state = default_state(doc)
    off = {**state.sources, "2": replace(state.sources["2"], use=False)}
    assert tuple(t.instrument for t in auto_targets(doc, replace(state, sources=off), engine=engine)) == ("vn1",)


@pytest.mark.parametrize("engine", ENGINES)
def test_a_kept_track_is_put_in_score_order_with_a_new_one(engine):
    doc = doc_of(chords(72, 48))
    state = replace(default_state(doc), targets=(TargetState("t5", "vc"),), manual={"1:0": ("t5",)})
    assert [(t.id, t.instrument) for t in auto_targets(doc, state, engine=engine)] == [("t6", "vn1"), ("t5", "vc")]


@pytest.mark.parametrize("engine", ENGINES)
def test_a_kept_other_track_comes_back_as_it_was_made(engine):
    doc = doc_of(chords(72, 48))
    state = replace(default_state(doc), targets=(TargetState("t2", "other", auto=True),), manual={"1:0": ("t2",)})
    assert auto_targets(doc, state, engine=engine)[-1] == TargetState("t2", "other", auto=True)


@pytest.mark.parametrize("engine", ENGINES)
def test_a_made_other_track_kept_by_a_fixed_note_goes_once_the_note_is_let_go(engine):
    doc = doc_of(chords(72, 48))
    state = replace(default_state(doc), targets=(TargetState("t2", "other", auto=True),), manual={"1:0": ("t2",)})
    state = replace(state, targets=auto_targets(doc, state, engine=engine), manual={})
    assert [t.instrument for t in separate(doc, state, engine=engine).targets] == ["vn1", "vc"]


@pytest.mark.parametrize("engine", ENGINES)
def test_of_two_unused_tracks_of_an_instrument_the_upper_one_is_reused(engine):
    doc = doc_of({"notes": [(beat, 1, 67 + beat % 13, 80) for beat in range(20)]})
    state = replace(default_state(doc), targets=(TargetState("t1", "vn1"), TargetState("t2", "vn1")))
    assert auto_targets(doc, state, engine=engine) == (TargetState("t1", "vn1"),)


@pytest.mark.parametrize("engine", ENGINES)
def test_nothing_to_compute_still_keeps_the_fixed_tracks(engine):
    doc = doc_of(chords(72, 48))
    state = default_state(doc)
    off = {id: replace(s, use=False) for id, s in state.sources.items()}
    state = replace(state, sources=off, targets=(TargetState("t1", "vn1"), TargetState("t2", "vc")),
                    manual={"1:0": ("t2",)})
    assert auto_targets(doc, state, engine=engine) == (TargetState("t2", "vc"),)


# --- safe and the two extends ----------------------------------------------------------------------------------


def the_piece():
    """Three lines and a fourth voice that sounds for two notes only: the usual choice is three tracks, the two
    notes within the 2% of the notes that play."""
    lines = [(beat, 1, pitch, 80) for beat in range(40) for pitch in (79, 64, 48)]
    return doc_of({"notes": lines + [(10, 1, 71, 80), (30, 1, 71, 80)]})


# Ranges under which 56..59 are the viola's alone.
VIOLA_ALONE = {**DEFAULT_RANGES, "vn1": (60, 103), "vn2": (60, 103), "vc": (36, 55), "cb": (24, 50)}


def at_once(*pitches):
    """Twenty chords of these notes, and a state with the ranges of VIOLA_ALONE."""
    doc = doc_of(chords(*pitches))
    return doc, replace(default_state(doc), ranges=VIOLA_ALONE)


@pytest.mark.parametrize("engine", ENGINES)
def test_safe_changes_nothing_of_the_choice_and_refuses_when_the_engine_sends_a_note_to_other(engine):
    doc = the_piece()
    state = default_state(doc)
    usual = auto_targets(doc, state, engine=engine)
    assert len(usual) == 3
    with pytest.raises(auto.NoSafeEnsemble) as refused:
        auto_targets(doc, state, engine=engine, safe=True)
    assert refused.value.overflow.short == 2
    assert refused.value.overflow == separate(doc, replace(state, targets=usual), engine=engine).overflow


@pytest.mark.parametrize("engine", ENGINES)
def test_safe_returns_the_usual_choice_when_that_sends_nothing_to_other(engine):
    doc = doc_of(chords(76, 67, 60, 48))
    state = replace(default_state(doc), targets=(TargetState("t3", "vc", divisi=2, doubling_sub=True),))
    usual = auto_targets(doc, state, engine=engine)
    assert auto_targets(doc, state, engine=engine, safe=True) == usual
    assert [t.instrument for t in usual] == ["vn1", "vn2", "va", "vc"]


@pytest.mark.parametrize("engine", ENGINES)
def test_safe_counts_by_the_render_with_the_real_settings(engine):
    doc = doc_of(chords(84, 76, 67, 60, 48, 36))  # six at once
    with pytest.raises(auto.NoSafeEnsemble):
        auto_targets(doc, default_state(doc), engine=engine, safe=True)
    found = auto_targets(doc, replace(default_state(doc), divisi=2), engine=engine, safe=True)
    assert tuple(t.instrument for t in found) == STRINGS


@pytest.mark.parametrize("engine", ENGINES)
def test_notes_handled_by_hand_are_not_counted(engine):
    # Each of the three lies above every range: the engine itself would send it to other.
    doc = doc_of({"notes": chords(76, 67, 60, 48, times=10)["notes"] + [(12, 1, 104, 80), (13, 1, 105, 80),
                                                                          (14, 1, 106, 80)]})
    state = default_state(doc)
    id_of = {note.pitch: id for id, note in playing(doc, state) if note.tick >= 12 * 480}
    state = replace(state, targets=(TargetState("t8", "vc"), TargetState("t9", "other")),
                    manual={id_of[104]: ("t9",),  # fixed on the other track
                            id_of[105]: (),  # deleted
                            id_of[106]: ("t8",)})  # fixed on a track whose range does not hold it
    found = auto_targets(doc, state, engine=engine, safe=True)
    assert TargetState("t8", "vc") in found and TargetState("t9", "other") in found
    assert left_after(doc, state, found, engine) == 0


@pytest.mark.parametrize("engine", ENGINES)
def test_tracks_to_adds_tracks_for_the_notes_left_up_to_its_number(engine):
    doc = the_piece()
    state = default_state(doc)
    usual = auto_targets(doc, state, engine=engine)
    four = auto_targets(doc, state, engine=engine, tracks_to=4)
    assert len(four) == 4 and set(usual) < set(four)
    added = next(t for t in four if t not in usual)
    assert added.instrument not in {t.instrument for t in usual}
    assert added == TargetState(added.id, added.instrument)  # it follows the piece's settings
    assert left_after(doc, state, four, engine) == 0
    for number in (3, 0):  # no more than were chosen
        assert auto_targets(doc, state, engine=engine, tracks_to=number) == usual


@pytest.mark.parametrize("engine", ENGINES)
def test_tracks_to_goes_beyond_the_five_instruments(engine):
    doc, state = at_once(84, 76, 58, 57, 45, 30)  # six at once at divisi 1, two of them the viola's alone
    found = auto_targets(doc, state, engine=engine, tracks_to=6)
    assert [t.instrument for t in found] == ["vn1", "vn2", "va", "va", "vc", "cb"]
    assert left_after(doc, state, found, engine) == 0


@pytest.mark.parametrize("engine", ENGINES)
def test_tracks_to_stops_at_its_number(engine):
    doc, state = at_once(84, 76, 59, 58, 57, 45, 30)  # seven at once, three of them the viola's alone
    found = auto_targets(doc, state, engine=engine, tracks_to=6)
    assert [t.instrument for t in found] == ["vn1", "vn2", "va", "va", "vc", "cb"]
    result = separate(doc, replace(state, targets=found), engine=engine)
    assert lost(result.overflow) == 20 and result.overflow.missing == 1  # one note a chord still on other
    with pytest.raises(auto.NoSafeEnsemble) as refused:
        auto_targets(doc, state, engine=engine, tracks_to=6, safe=True)
    assert refused.value.overflow == result.overflow


@pytest.mark.parametrize("engine", ENGINES)
def test_divisi_to_raises_only_the_tracks_that_need_it_up_to_its_number(engine):
    doc = the_piece()
    state = default_state(doc)
    usual = auto_targets(doc, state, engine=engine)
    found = auto_targets(doc, state, engine=engine, divisi_to=2)
    assert [t.id for t in found] == [t.id for t in usual]
    assert sorted(t.divisi for t in found if t.divisi is not None) == [2]
    assert sum(t.divisi is None for t in found) == 2
    assert left_after(doc, state, found, engine) == 0
    # Three notes the viola's alone: raised to 2 it seats one more, and to 3 only when the number allows it.
    doc, state = at_once(84, 76, 59, 58, 57, 45, 30)
    for number, divisi, left in ((2, 2, 20), (3, 3, 0), (6, 3, 0)):
        found = auto_targets(doc, state, engine=engine, divisi_to=number)
        assert [(t.instrument, t.divisi) for t in found] == [
            ("vn1", None), ("vn2", None), ("va", divisi), ("vc", None), ("cb", None)]
        assert left_after(doc, state, found, engine) == left


@pytest.mark.parametrize("engine", ENGINES)
def test_divisi_to_at_or_below_a_tracks_divisi_changes_nothing_on_it(engine):
    doc, state = at_once(84, 76, 59, 58, 57, 45, 30)  # a note the viola's alone is left at divisi 2
    two = replace(state, divisi=2)
    assert auto_targets(doc, two, engine=engine, divisi_to=2) == auto_targets(doc, two, engine=engine)
    assert left_after(doc, two, auto_targets(doc, two, engine=engine), engine) == 20
    # A viola of its own divisi 3 and four notes at once only it may take: one is left, so the extends look for a
    # step, and a divisi_to of 2 neither raises nor lowers it.
    doc, state = at_once(84, 76, 59, 58, 57, 56, 45, 30)
    own = replace(state, targets=(TargetState("t3", "va", divisi=3),))
    usual = auto_targets(doc, own, engine=engine)
    assert left_after(doc, own, usual, engine) == 20
    found = auto_targets(doc, own, engine=engine, divisi_to=2)
    assert found == usual
    assert TargetState("t3", "va", divisi=3) in found  # not lowered


@pytest.mark.parametrize("engine", ENGINES)
def test_a_track_step_taken_back_uses_up_no_id(engine, monkeypatch):
    # The first track the extend tries seats nothing (its render is made to leave the notes it left before) and is
    # taken back: the next track tried gets the id the first one had, the one it would have had had the first never
    # been tried.
    doc = the_piece()
    state = default_state(doc)
    usual = auto_targets(doc, state, engine=engine)
    monkeypatch.setattr(auto, "_chosen", lambda doc, state, engine: usual)
    tried = []  # the track each render of a step adds

    def first_seats_nothing(doc, state, **settings):
        added = [t for t in state.targets if t not in usual]
        if added:
            tried.append(added[0])
            if len(tried) == 1:
                state = replace(state, targets=usual)
        return separate(doc, state, **settings)

    monkeypatch.setattr(auto, "separate", first_seats_nothing)
    found = auto_targets(doc, state, engine=engine, tracks_to=4)
    assert len(tried) == 2 and tried[0].instrument != tried[1].instrument
    assert tried[0].id == tried[1].id == new_target_id([*state.targets, *usual])
    assert tried[1] in found and len(found) == 4


@pytest.mark.parametrize("engine", ENGINES)
def test_the_extends_try_no_more_steps_than_their_most_and_the_last_step_kept_stands(engine, monkeypatch):
    # Four notes at once only the viola may take: its divisi raised to 2, 3 and 4 seats one more each time, three
    # steps. With room for two, the viola stays at 3, and safe refuses: the steps stopped, so larger numbers would let
    # them try nothing more.
    doc, state = at_once(84, 76, 59, 58, 57, 56, 45, 30)
    assert auto.MOST_STEPS == 8
    viola = lambda targets: [t.divisi for t in targets if t.instrument == "va"]  # noqa: E731
    assert viola(auto_targets(doc, state, engine=engine, divisi_to=4)) == [4]
    renders = []  # the renders of the extends (the usual choice, then each step tried)

    def counted(doc, state, **settings):
        if settings.get("hint") is False:
            renders.append(viola(state.targets))
        return separate(doc, state, **settings)

    monkeypatch.setattr(auto, "separate", counted)
    monkeypatch.setattr(auto, "MOST_STEPS", 2)
    found = auto_targets(doc, state, engine=engine, divisi_to=4)
    assert viola(found) == [3] and renders == [[None], [2], [3]]
    assert left_after(doc, state, found, engine) == 20
    with pytest.raises(auto.NoSafeEnsemble) as refused:
        auto_targets(doc, state, engine=engine, divisi_to=4, safe=True)
    assert (refused.value.stopped, refused.value.more) == (2, False)
    assert refused.value.overflow == separate(doc, replace(state, targets=found), engine=engine).overflow
    # Steps that end before their most: as without it, and a refusal that says they did not stop.
    monkeypatch.setattr(auto, "MOST_STEPS", 3)
    assert viola(auto_targets(doc, state, engine=engine, divisi_to=4)) == [4]
    with pytest.raises(auto.NoSafeEnsemble) as refused:
        auto_targets(doc, state, engine=engine, divisi_to=3, safe=True)
    assert (refused.value.stopped, refused.value.more) == (0, True)


@pytest.mark.parametrize("engine", ENGINES)
def test_with_both_numbers_the_divisi_is_raised_before_a_track_is_added(engine):
    doc = doc_of(chords(84, 76, 67, 60, 48, 36))  # six at once
    state = default_state(doc)
    found = auto_targets(doc, state, engine=engine, divisi_to=2, tracks_to=8)
    assert len(found) == 5 and sorted(divisi_of(state, t) for t in found) == [1, 1, 1, 1, 2]
    assert left_after(doc, state, found, engine) == 0


@pytest.mark.parametrize("engine", ENGINES)
def test_a_step_that_seats_no_note_is_taken_back(engine, monkeypatch):
    doc = doc_of({"notes": chords(72, 48)["notes"] + [(25, 1, 106, 80)]})  # the 106 lies above every range
    state = default_state(doc)
    usual = auto_targets(doc, state, engine=engine)
    assert auto_targets(doc, state, engine=engine, divisi_to=6, tracks_to=1000) == usual
    with pytest.raises(auto.NoSafeEnsemble) as refused:
        auto_targets(doc, state, engine=engine, divisi_to=6, tracks_to=1000, safe=True)
    assert refused.value.overflow.out_of_range == 1 and lost(refused.value.overflow) == 1
    # A track that may take the note left by its range is raised, but one pitch never sounds twice at once on a
    # track: the render seats nothing more, and the step is taken back.
    doc = doc_of({"notes": line(0, 60, 72)}, {"notes": [(30, 1, 72, 80)]})
    state = default_state(doc)
    usual = auto_targets(doc, state, engine=engine)
    raised = []  # the own divisi of every track rendered (the trials of the choice have none)

    def watched(doc, state, **settings):
        raised.extend(t.divisi for t in state.targets if t.divisi is not None)
        return separate(doc, state, **settings)

    monkeypatch.setattr(auto, "separate", watched)
    assert auto_targets(doc, state, engine=engine, divisi_to=6) == usual
    assert [t.instrument for t in usual] == ["vn1"] and raised == [2]  # the step was rendered, then taken back


def refusal(doc, state, engine, **numbers):
    """The NoSafeEnsemble that auto-arrange with safe and these numbers raises."""
    with pytest.raises(auto.NoSafeEnsemble) as refused:
        auto_targets(doc, state, engine=engine, safe=True, **numbers)
    return refused.value


def test_the_renders_of_the_extends_ask_for_no_hint_and_a_refusal_carries_the_hint_of_the_targets_it_ended_with(monkeypatch):
    # Seven at once, three of them the viola's alone: the steps add tracks up to six, and one note a chord is still
    # left. With the rules engine the refusal names divisi 2, with which the two violas seat the three; the renders
    # of the steps, of which only the last one's count is shown, never paid for it.
    doc, state = at_once(84, 76, 59, 58, 57, 45, 30)
    asked = []

    def watched(doc, state, **settings):
        asked.append(settings.get("hint", True))
        return separate(doc, state, **settings)

    monkeypatch.setattr(auto, "separate", watched)
    found = refusal(doc, state, "rules", tracks_to=6)
    assert len(asked) > 1 and not any(asked)
    assert found.overflow.short == 20 and found.overflow.divisi_hint == 2
    ended = auto_targets(doc, state, engine="rules", tracks_to=6)
    assert found.overflow == separate(doc, replace(state, targets=ended), engine="rules").overflow
    # the dealing engine names none
    assert refusal(doc, state, "deal", tracks_to=6).overflow.divisi_hint is None


@pytest.mark.parametrize("engine", ENGINES)
def test_a_note_no_instrument_may_take_is_counted_and_larger_numbers_would_try_nothing_more(engine):
    doc = doc_of({"notes": chords(72, 48)["notes"] + [(25, 1, 106, 80)]})  # the 106 lies above every range
    state = default_state(doc)
    for numbers in ({}, {"divisi_to": 2, "tracks_to": 3}, {"divisi_to": auto.MOST_DIVISI, "tracks_to": 1000}):
        found = refusal(doc, state, engine, **numbers)
        assert (found.hopeless, found.more) == (1, False), numbers
        assert found.overflow.out_of_range == 1 and lost(found.overflow) == 1, numbers
    # a source pinned to the viola, its notes above the viola's range: none may take them either
    pinned = doc_of(chords(76, 48, times=40), {"name": "Viola", "notes": line(20, 3, 100)})
    found = refusal(pinned, default_state(pinned), engine)
    assert (found.overflow.pinned, found.hopeless, found.more) == (3, 3, False)


def below_the_cello():
    """Four-part chords and two notes below the cello, which only a contrabass may take: the usual choice is the
    quartet (the two are within what it allows to go to other), and the two lie outside every chosen range."""
    return doc_of({"notes": chords(76, 67, 60, 48, times=40)["notes"] + [(10, 1, 30, 80), (30, 1, 30, 80)]})


@pytest.mark.parametrize("engine", ENGINES)
def test_notes_out_of_range_of_the_tracks_chosen_that_another_instrument_may_take_are_not_counted_as_none_may(engine):
    doc = below_the_cello()
    state = default_state(doc)
    assert [t.instrument for t in auto_targets(doc, state, engine=engine)] == ["vn1", "vn2", "va", "vc"]
    found = refusal(doc, state, engine)
    assert found.overflow.out_of_range == 2 and (found.hopeless, found.more) == (0, True)
    # with room for a fifth track the contrabass is added and takes them
    seated = auto_targets(doc, state, engine=engine, safe=True, tracks_to=5)
    assert [t.instrument for t in seated] == ["vn1", "vn2", "va", "vc", "cb"]


@pytest.mark.parametrize("engine", ENGINES)
def test_larger_numbers_would_try_more_while_the_tracks_reached_their_number_or_a_divisi_its_own(engine):
    # One pitch twice at once: no divisi seats the second (the step is tried and taken back), a second track does.
    doc = doc_of({"notes": line(0, 60, 72)}, {"notes": [(30, 1, 72, 80)]})
    state = default_state(doc)
    found = refusal(doc, state, engine, divisi_to=auto.MOST_DIVISI, tracks_to=1)  # the one track chosen: reached
    assert lost(found.overflow) == 1 and (found.hopeless, found.more) == (0, True)
    assert len(auto_targets(doc, state, engine=engine, safe=True, divisi_to=auto.MOST_DIVISI, tracks_to=2)) == 2
    # with no numbers at all a larger divisi would be tried as well
    assert refusal(doc, state, engine).more is True
    # with a note above every range besides: the largest divisi tried and taken back, a track added for the second
    # 72, and with tracks to spare nothing more could be tried for what is left
    doc = doc_of({"notes": line(0, 60, 72) + [(45, 1, 106, 80)]}, {"notes": [(30, 1, 72, 80)]})
    state = default_state(doc)
    numbers = {"divisi_to": auto.MOST_DIVISI, "tracks_to": 1000}
    found = refusal(doc, state, engine, **numbers)
    assert lost(found.overflow) == 1 and (found.hopeless, found.more) == (1, False)
    unsafe = auto_targets(doc, state, engine=engine, **numbers)
    assert len(unsafe) == 2 and all(t.divisi is None for t in unsafe)


def test_the_numbers_are_whole_and_not_below_zero_and_the_divisi_within_its_limit():
    doc = doc_of(chords(72, 48))
    state = default_state(doc)
    for bad in ({"divisi_to": -1}, {"tracks_to": -1}, {"divisi_to": 7}, {"divisi_to": 1.5}, {"divisi_to": True},
                {"tracks_to": 1.5}, {"tracks_to": True}):
        with pytest.raises(ValueError):
            auto_targets(doc, state, **bad)
    assert auto.MOST_DIVISI == 6
    usual = auto_targets(doc, state)
    assert auto_targets(doc, state, tracks_to=1000) == usual
    assert auto_targets(doc, state, divisi_to=auto.MOST_DIVISI) == usual


def test_an_unknown_engine_is_refused():
    doc = doc_of(chords(72, 48))
    with pytest.raises(ValueError):
        auto_targets(doc, default_state(doc), engine="nothing")


@pytest.mark.parametrize("engine", ENGINES)
def test_a_very_large_tracks_to_adds_no_more_tracks_than_seat_a_note(engine):
    doc, state = at_once(84, 76, 59, 58, 57, 45, 30)  # seven at once
    found = auto_targets(doc, state, engine=engine, tracks_to=1000)
    assert [t.instrument for t in found] == ["vn1", "vn2", "va", "va", "va", "vc", "cb"]
    assert left_after(doc, state, found, engine) == 0


NAMES = ("", "Violin", "Viola", "Bass")


def random_case(rng):
    """A made-up piece and a state to arrange it from: targets of its own (some with a divisi of their own),
    notes fixed or deleted by hand, narrowed ranges, a divisi and the pedal."""
    tracks = []
    for _ in range(rng.randint(1, 3)):
        notes = [(rng.randint(0, 64) / 4, rng.randint(1, 16) / 4, rng.randint(20, 110), 80)
                 for _ in range(rng.randint(5, 40))]
        pedal = [(rng.randint(0, 64) / 4, rng.choice((0, 127))) for _ in range(rng.randint(0, 3))]
        track = {"notes": notes, "cc": {64: pedal}}
        name = rng.choice(NAMES)
        if name:
            track["name"] = name
        tracks.append(track)
    doc = doc_of(*tracks)
    kinds = [rng.choice(STRINGS) for _ in range(rng.randint(0, 4))]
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
                    ranges=ranges, manual=manual)
    return doc, state


def random_numbers(rng):
    # A very large tracks_to has a test of its own: on a made-up piece whose notes all sound at once under the
    # pedal it adds a track a render for every few notes, which is slow with the search.
    return {"divisi_to": rng.randint(0, auto.MOST_DIVISI), "tracks_to": rng.choice((0, rng.randint(1, 8)))}


@pytest.mark.parametrize("engine", ENGINES)
def test_the_extends_never_leave_more_notes_on_other_than_the_usual_choice(engine):
    rng = random.Random(20261216)
    for case in range(100):
        doc, state = random_case(rng)
        numbers = random_numbers(rng)
        usual = auto_targets(doc, state, engine=engine)
        found = auto_targets(doc, state, engine=engine, **numbers)
        assert left_after(doc, state, found, engine) <= left_after(doc, state, usual, engine), case
        # What the extends do: a track of the usual choice keeps all but its divisi, raised up to the number; a
        # track added is a new one of a string, only while the tracks are too few, that follows the piece's
        # settings but for a divisi a later step may have raised up to the number.
        by_id = {t.id: t for t in found}
        for target in usual:
            again = by_id.pop(target.id)
            assert replace(again, divisi=target.divisi) == target, case
            if again.divisi != target.divisi:
                assert divisi_of(state, target) < again.divisi <= numbers["divisi_to"], case
        for added in by_id.values():
            assert replace(added, divisi=None) == TargetState(added.id, added.instrument), case
            assert added.instrument in STRINGS, case
            assert added.divisi is None or state.divisi < added.divisi <= numbers["divisi_to"], case
        strings = sum(t.instrument != "other" for t in found)
        assert not by_id or strings <= numbers["tracks_to"], case


@pytest.mark.parametrize("engine", ENGINES)
def test_whatever_the_input_safe_gives_targets_whose_render_sends_nothing_to_other_or_refuses(engine):
    rng = random.Random(20261217)
    refused = 0
    for case in range(100):
        doc, state = random_case(rng)
        numbers = random_numbers(rng)
        unsafe = auto_targets(doc, state, engine=engine, **numbers)
        try:
            found = auto_targets(doc, state, engine=engine, safe=True, **numbers)
        except auto.NoSafeEnsemble as error:
            refused += 1
            assert lost(error.overflow) > 0, case
            assert error.overflow == separate(doc, replace(state, targets=unsafe), engine=engine).overflow, case
        else:
            assert found == unsafe and left_after(doc, state, found, engine) == 0, case
    assert 0 < refused < 100
