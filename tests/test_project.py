import dataclasses

import pytest

from helpers import make_midi
from strings_separator.instruments import DEFAULT_RANGES
from strings_separator.midi_io import Note, marker, parse_midi
from strings_separator.project import (BadState, SourceState, TargetState, aside, default_state, divisi_of,
                                       doubling_allowed, in_score_order, new_target_id, note_id, opens_in_use,
                                       playing, split_note_id, state_from_json, state_to_json, target_to_json)


def doc_of(*tracks, **kw):
    return parse_midi(make_midi(list(tracks), **kw))


def test_a_file_as_it_is_opened():
    doc = doc_of({"name": "Piano", "notes": [(0, 1, 60, 80)]}, {"name": "Violin II", "notes": [(0, 1, 72, 80)]})
    state = default_state(doc)
    assert state.sources == {"1": SourceState(False, True, "other", False, True),
                             "2": SourceState(False, True, "vn2", True, True)}
    assert (state.targets, state.divisi, state.doubling, state.pedal, state.include_deleted) == ((), 1, False, False, False)
    assert state.ranges == DEFAULT_RANGES and state.manual == {} and state.placement == {}
    assert state.ranges is not DEFAULT_RANGES


def test_a_drum_track_and_a_track_of_key_switches_begin_out_of_use():
    doc = doc_of({"channel": 9, "notes": [(0, 1, 36, 80)]},
                 {"name": "Keys", "notes": [(0, 1, 12, 80), (1, 1, 14, 80)]},
                 {"name": "Violin", "notes": [(0, 1, 70, 80)]})
    state = default_state(doc)
    assert [state.sources[t.id].use for t in doc.tracks] == [False, False, True]


def test_whether_a_track_opens_in_use_depends_on_its_instrument_and_sifting():
    doc = doc_of({"channel": 9, "notes": [(0, 1, 36, 80)]},
                 {"name": "Keys", "notes": [(0, 1, 12, 80), (1, 1, 14, 80)]},
                 {"name": "Violin", "notes": [(0, 1, 48, 80), (1, 1, 50, 80)]},     # all below the violin
                 {"name": "Piano", "notes": [(0, 1, 70, 80)]})
    drums, keys, low, piano = doc.tracks
    assert not opens_in_use(doc, drums, "other", True) and not opens_in_use(doc, drums, "other", False)
    assert not opens_in_use(doc, keys, "other", True) and opens_in_use(doc, keys, "other", False)
    assert not opens_in_use(doc, low, "vn1", True) and opens_in_use(doc, low, "vc", True)
    assert opens_in_use(doc, low, "vn1", False) and opens_in_use(doc, piano, "other", True)
    state = default_state(doc)
    assert [state.sources[t.id].use for t in doc.tracks] == \
           [opens_in_use(doc, t, state.sources[t.id].instrument, True) for t in doc.tracks] == [False, False, False, True]


def test_a_result_track_of_an_earlier_save_begins_removed():
    doc = doc_of({"name": "Violin", "notes": [(0, 1, 70, 80)]},
                 {"name": "Violin 1", "text": [marker("vn1", False)], "notes": [(0, 1, 70, 80)]})
    state = default_state(doc)
    assert [state.sources[t.id].removed for t in doc.tracks] == [False, True]


def test_tracks_named_in_shift_jis_open_as_the_instruments_they_name():
    names = ["バイオリン1", "第2ヴァイオリン", "ヴィオラ", "チェロ", "コントラバス"]
    doc = doc_of(*({"name": name, "name_encoding": "shift_jis", "notes": [(0, 1, pitch, 80)]}
                   for name, pitch in zip(names, (76, 72, 62, 50, 40))))
    state = default_state(doc)
    assert [track.name for track in doc.tracks] == names
    assert [(state.sources[t.id].instrument, state.sources[t.id].named) for t in doc.tracks] == [
        ("vn1", True), ("vn2", True), ("va", True), ("vc", True), ("cb", True)]


def test_a_track_named_in_latin_1_opens_as_the_instrument_it_names():
    doc = doc_of({"name": "Kontrabässe", "name_encoding": "cp1252", "notes": [(0, 1, 40, 80)]})
    source = default_state(doc).sources[doc.tracks[0].id]
    assert (doc.tracks[0].name, source.instrument, source.named) == ("Kontrabässe", "cb", True)


def test_the_channels_of_a_format_0_file_are_not_named():
    doc = doc_of({"name": "Violin", "notes": [(0, 1, 70, 80)]}, {"name": "Violin", "notes": [(0, 1, 72, 80)]}, format=0)
    state = default_state(doc)
    assert len(state.sources) == 2 and all(k.startswith("0:") for k in state.sources)
    assert all(s.instrument == "other" and not s.named for s in state.sources.values())


def violin_doc():
    doc = doc_of({"name": "Violin", "notes": [(0, 1, 70, 80)]},
                  {"name": "Violin", "text": [marker("vn1", False)], "notes": [(0, 1, 70, 80)]},
                  {"name": "Violin", "notes": [(0, 0.1, 24, 80), (1, 4, 60, 80), (5, 4, 62, 80), (9, 4, 64, 80), (9, 4, 65, 80)]})
    notes = doc.tracks[2].notes  # the helper cannot make a note without length: make one here
    track = dataclasses.replace(doc.tracks[2], notes=notes[:3] + (dataclasses.replace(notes[3], dur=0),) + notes[4:])
    return dataclasses.replace(doc, tracks=doc.tracks[:2] + (track,))


def test_the_notes_that_play():
    doc = violin_doc()
    state = default_state(doc)
    state = dataclasses.replace(state, sources={**state.sources, "1": dataclasses.replace(state.sources["1"], use=False)})
    got = playing(doc, state)
    notes = doc.tracks[2].notes
    assert [i for i, _ in got] == ["3:1", "3:2", "3:4"]
    assert [n for _, n in got] == [notes[1], notes[2], notes[4]]
    assert isinstance(got[0][1], Note)


def test_without_sifting_every_note_with_a_length_plays():
    doc = violin_doc()
    state = default_state(doc)
    sources = {"1": dataclasses.replace(state.sources["1"], use=False), "2": state.sources["2"],
               "3": dataclasses.replace(state.sources["3"], sift=False)}
    got = playing(doc, dataclasses.replace(state, sources=sources))
    assert [i for i, _ in got] == ["3:0", "3:1", "3:2", "3:4"]


def test_a_pinned_track_is_sifted_by_its_own_range():
    shorts = [(i, 0.2, 100, 80) for i in range(4)]
    doc = doc_of({"name": "Contrabass", "notes": shorts}, {"name": "Other", "notes": shorts})
    out = aside(doc, default_state(doc))
    assert out["1"] == frozenset(range(4))
    assert out["2"] == frozenset()


def test_note_ids():
    assert note_id("0:5", 17) == "0:5:17"
    assert split_note_id("0:5:17") == ("0:5", 17)
    assert split_note_id("3:2") == ("3", 2)


def test_new_target_ids_count_on():
    assert new_target_id(()) == "t1"
    assert new_target_id((TargetState("t1", "vn1"), TargetState("t4", "va"))) == "t5"


def two_track_doc():
    return doc_of({"name": "Violin", "notes": [(0, 1, 70, 80), (1, 1, 72, 80), (2, 1, 74, 80)]},
                  {"name": "Cello", "notes": [(0, 1, 50, 80)]})


def test_json_round_trip():
    doc = two_track_doc()
    state = dataclasses.replace(
        default_state(doc),
        targets=(TargetState("t1", "vn1"), TargetState("t2", "vn2", True), TargetState("t3", "other")),
        divisi=2, pedal=True, ranges={**DEFAULT_RANGES, "va": (50, 90)},
        manual={"1:0": ("t1", "t2"), "1:1": ()}, placement={"1:2": ("t2",), "2:0": ("t3",)})
    again = state_from_json(state_to_json(state), doc)
    assert again == state
    assert state_from_json(state_to_json(again), doc) == again


def test_missing_fields_take_their_defaults():
    doc = two_track_doc()
    base = default_state(doc)
    assert state_from_json({}, doc) == base
    assert state_from_json({"divisi": 3}, doc) == dataclasses.replace(base, divisi=3)
    got = state_from_json({"sources": {"1": {"use": False}}}, doc)
    assert got.sources["1"] == dataclasses.replace(base.sources["1"], use=False)
    assert got.sources["2"] == base.sources["2"]
    assert dataclasses.replace(got, sources=base.sources) == base


@pytest.mark.parametrize("divisi", [0, -4])
def test_divisi_below_one_is_one(divisi):
    assert state_from_json({"divisi": divisi}, two_track_doc()).divisi == 1


def test_the_state_says_doubling():
    doc = two_track_doc()
    assert state_from_json({"doubling": True}, doc).doubling is True
    assert state_to_json(state_from_json({"doubling": True}, doc))["doubling"] is True
    # the old name is no other name for it
    assert state_from_json({"unison": True}, doc).doubling is False
    assert "unison" not in state_to_json(default_state(doc))


# ---------------------------------------------------------------------------------------------
# a target track's own divisi, doubling main and doubling sub

def test_a_target_reads_its_own_divisi_and_doubling_and_gives_them_back():
    doc = two_track_doc()
    item = {"id": "t1", "instrument": "vn1", "divisi": 2, "doublingMain": False, "doublingSub": None}
    state = state_from_json({"targets": [item]}, doc)
    assert state.targets == (TargetState("t1", "vn1", False, 2, False, None),)
    written = state_to_json(state)["targets"]
    assert written == [{"id": "t1", "instrument": "vn1", "auto": False, "divisi": 2, "doublingMain": False, "doublingSub": None}]
    assert written == [target_to_json(target) for target in state.targets]
    assert state_from_json(state_to_json(state), doc) == state


def test_a_target_without_the_new_fields_follows_the_global_setting():
    state = state_from_json({"targets": [{"id": "t1", "instrument": "vn1"}, {"id": "t2", "instrument": "va", "auto": False}]},
                            two_track_doc())
    assert [(t.divisi, t.doubling_main, t.doubling_sub) for t in state.targets] == [(None, None, None)] * 2
    assert state.targets == (TargetState("t1", "vn1"), TargetState("t2", "va"))


@pytest.mark.parametrize("divisi", [0, -3])
def test_a_target_s_divisi_below_one_is_one(divisi):
    state = state_from_json({"targets": [{"id": "t1", "instrument": "vn1", "divisi": divisi}]}, two_track_doc())
    assert state.targets[0].divisi == 1


@pytest.mark.parametrize("key, value", [("divisi", True), ("divisi", "2"), ("divisi", 1.5), ("doublingMain", "on"), ("doublingMain", 1),
                                        ("doublingSub", "off"), ("doublingSub", 0)])
def test_a_target_s_setting_of_another_kind_is_refused(key, value):
    with pytest.raises(BadState) as refused:
        state_from_json({"targets": [{"id": "t1", "instrument": "vn1", key: value}]}, two_track_doc())
    assert refused.value.kind == "shape"
    assert str(refused.value).strip()


@pytest.mark.parametrize("divisi, main, sub", [(3, True, False), ("x", "on", 1), (None, None, None)])
def test_an_other_target_has_no_settings_of_its_own(divisi, main, sub):
    item = {"id": "t2", "instrument": "other", "auto": True, "divisi": divisi, "doublingMain": main, "doublingSub": sub}
    state = state_from_json({"targets": [item]}, two_track_doc())
    assert state.targets == (TargetState("t2", "other", True),)
    assert target_to_json(state.targets[0]) == {"id": "t2", "instrument": "other", "auto": True, "divisi": None,
                                                 "doublingMain": None, "doublingSub": None}


def test_a_track_s_divisi_is_its_own_else_the_global():
    state = dataclasses.replace(default_state(two_track_doc()), divisi=3)
    assert divisi_of(state, TargetState("t1", "vn1")) == 3
    assert divisi_of(state, TargetState("t1", "vn1", divisi=1)) == 1
    assert divisi_of(state, TargetState("t1", "vn1", divisi=5)) == 5
    assert divisi_of(dataclasses.replace(state, divisi=1), TargetState("t1", "vn1", divisi=2)) == 2
    assert divisi_of(state, TargetState("t1", "vn1", divisi=0)) == 1  # (made by hand, not read: still 1 at least)


def test_doubling_needs_the_main_of_one_track_and_the_sub_of_the_other():
    base = default_state(two_track_doc())
    off, on = dataclasses.replace(base, doubling=False), dataclasses.replace(base, doubling=True)
    a, b = TargetState("t1", "vn1"), TargetState("t2", "vn2")
    assert doubling_allowed(off, dataclasses.replace(a, doubling_main=True), dataclasses.replace(b, doubling_sub=True))
    assert not doubling_allowed(on, a, dataclasses.replace(b, doubling_sub=False))
    assert not doubling_allowed(on, dataclasses.replace(a, doubling_main=False), b)
    assert doubling_allowed(on, a, b)
    assert not doubling_allowed(off, a, b)
    # only the main of the one and the sub of the other count
    assert doubling_allowed(on, dataclasses.replace(a, doubling_sub=False), dataclasses.replace(b, doubling_main=False))
    assert not doubling_allowed(off, dataclasses.replace(a, doubling_sub=True), dataclasses.replace(b, doubling_main=True))
    # never from or onto the other track, nor onto the track itself
    other = TargetState("t3", "other", True)
    assert not doubling_allowed(on, a, other) and not doubling_allowed(on, other, a)
    assert not doubling_allowed(on, a, a)
    assert not doubling_allowed(off, dataclasses.replace(a, doubling_main=True, doubling_sub=True),
                                dataclasses.replace(a, doubling_main=True, doubling_sub=True))


def test_the_score_order_is_the_instruments_and_of_one_instrument_the_order_given():
    # From the top: the first violins, the second violins, the violas, the cellos, the contrabasses, other; of two
    # targets of one instrument the one given first.
    given = tuple(TargetState(f"t{n}", instrument)
                  for n, instrument in enumerate(("other", "vc", "vn1", "cb", "vn1", "va", "vn2"), 1))
    assert [target.id for target in in_score_order(given)] == ["t3", "t5", "t7", "t6", "t2", "t4", "t1"]
    assert [target.id for target in in_score_order(given[::-1])] == ["t5", "t3", "t7", "t6", "t2", "t4", "t1"]
    assert in_score_order(target for target in given if target.instrument == "vn1") == (given[2], given[4])
    assert in_score_order(()) == ()


@pytest.mark.parametrize("data, kind", [
    ([], "shape"),
    ({"divisi": "2"}, "shape"),
    ({"divisi": True}, "shape"),
    ({"sources": {"9": {}}}, "source"),
    ({"sources": {"1": {"instrument": "flute"}}}, "instrument"),
    ({"targets": [{"id": "x", "instrument": "vn1"}]}, "target"),
    ({"targets": [{"id": "t1", "instrument": "vn1"}, {"id": "t1", "instrument": "va"}]}, "target"),
    ({"targets": [{"id": "t1", "instrument": "other"}, {"id": "t2", "instrument": "other"}]}, "other"),
    ({"ranges": {"vn1": [70, 60]}}, "range"),
    ({"ranges": {"vn1": [0, 200]}}, "range"),
    ({"manual": {"1:99": []}}, "note"),
    ({"manual": {"7:0": []}}, "note"),
    ({"manual": {"1:0": ["t9"]}}, "target"),
    ({"placement": {"1:0": ["t9"]}}, "target"),
    ({"manual": {"1:00": []}}, "note"),
    ({"manual": {"1: 0": []}}, "note"),
    ({"manual": {"1:+0": []}}, "note"),
    ({"manual": {"1:-0": []}}, "note"),
    ({"manual": {"1:١": []}}, "note"),                               # an Arabic-Indic one
    ({"placement": {"1:01": []}}, "note"),
    ({"targets": [{"id": "t1", "instrument": "vn1"}], "manual": {"1:0": ["t1", "t1"]}}, "target"),
    ({"targets": [{"id": "t1", "instrument": "vn1"}], "placement": {"1:0": ["t1", "t1"]}}, "target"),
    ({"targets": [{"id": "t01", "instrument": "vn1"}]}, "target"),
    ({"targets": [{"id": "t1", "instrument": "vn1"}, {"id": "t01", "instrument": "va"}]}, "target"),
    ({"targets": [{"id": "t0", "instrument": "vn1"}]}, "target"),
    ({"targets": [{"id": "t١", "instrument": "vn1"}]}, "target"),
])
def test_what_is_refused(data, kind):
    with pytest.raises(BadState) as refused:
        state_from_json(data, two_track_doc())
    assert refused.value.kind == kind
    assert str(refused.value).strip()
