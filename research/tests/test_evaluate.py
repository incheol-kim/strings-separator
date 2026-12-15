"""The score sheet, on a small made-up corpus (parts files, the index, a split, two test pieces with their
sketches) and on engines made here."""

import dataclasses
import hashlib
import io
import json
import random
import sys
from pathlib import Path

import mido
import pytest

import evaluate
from evaluate import FITTED, Options, count, engine_code, file_name, main, run, score, times_of
from lab.baselines import ENGINES, default_bounds, fit_zones
from lab.corpus import DEFAULT_VARIANTS, Incomplete, Work, load, read_index, write_index
from strings_separator.midi_io import parse_midi
from strings_separator.sketch import sketches_of, truth_to_json

PITCH = {"vn1": 76, "vn2": 69, "va": 60, "vc": 48, "cb": 36}  # each instrument plays this and the three above
OWNER = {PITCH[instrument] + step: instrument for instrument in PITCH for step in range(4)}
PROGRAM = {"vn1": 40, "vn2": 40, "va": 41, "vc": 42, "cb": 43}
FLUTE = 90  # a pitch no string here plays: an engine that sees it fails


def midi_of(tracks) -> bytes:
    """A format 1 file at 480 ticks a quarter: a first chunk with the tempo, then a chunk for each (name, channel,
    program, notes), the notes (tick, length, pitch)."""
    file = mido.MidiFile(type=1, ticks_per_beat=480)
    file.tracks.append(mido.MidiTrack([mido.MetaMessage("set_tempo", tempo=500_000)]))
    for name, channel, program, notes in tracks:
        track = mido.MidiTrack([mido.MetaMessage("track_name", name=name),
                                mido.Message("program_change", channel=channel, program=program)])
        events = sorted([(tick + length, 0, pitch) for tick, length, pitch in notes]
                        + [(tick, 1, pitch) for tick, _, pitch in notes])  # at one tick the ends first
        now = 0
        for at, on, pitch in events:
            track.append(mido.Message("note_on" if on else "note_off", channel=channel, note=pitch,
                                      velocity=80 if on else 0, time=at - now))
            now = at
        file.tracks.append(track)
    out = io.BytesIO()
    file.save(file=out)
    return out.getvalue()


def strings(counts: dict[str, int], shift=0) -> list:
    """A track for each instrument, playing its count of quarter notes on its own pitches (moved by `shift`)."""
    return [(instrument, place, PROGRAM[instrument],
             [(480 * step, 480, PITCH[instrument] + (step + shift) % 4) for step in range(number)])
            for place, (instrument, number) in enumerate(counts.items())]


QUARTET = {"vn1": 4, "vn2": 4, "va": 4, "vc": 4}
FIVE = {**QUARTET, "cb": 4}


def put_work(parts_dir: Path, id: str, corpus: str, counts: dict[str, int], shift=0) -> Work:
    (parts_dir / corpus).mkdir(parents=True, exist_ok=True)
    (parts_dir / corpus / f"{id}.mid").write_bytes(midi_of(strings(counts, shift)))
    return Work(id, corpus, "Someone", f"{corpus}/{id}", id, f"{corpus}/{id}.mid",
                {str(place): instrument for place, instrument in enumerate(counts, 1)}, dict(counts), True, {}, ())


# id -> (corpus, its set in the split or None for MusicNet, the notes of each instrument)
WORKS = {"sq1": ("quartets", "train", QUARTET), "sq2": ("quartets", "val", QUARTET),
         "sq3": ("quartets", "test", QUARTET), "sq4": ("quartets", "held", QUARTET),
         "or1": ("orchestra", "train", FIVE), "or2": ("orchestra", "val", FIVE),
         "mn1": ("musicnet", None, QUARTET)}


def made_up(tmp_path, works=WORKS):
    """The data folder, the samples folder (two pieces: a quartet with a flute kept beside its sketch, and five
    parts) and the split."""
    data, samples = tmp_path / "data", tmp_path / "samples"
    write_index(data / "parts", [put_work(data / "parts", id, corpus, counts)
                                 for id, (corpus, _, counts) in works.items()])
    splits = {id: where for id, (_, where, _) in works.items() if where is not None}
    entries = {"piece-a.mid": {"parts": {"1": "vn1", "2": "vn2", "3": "va", "4": "vc"}, "keep": ["5"], "bars": None},
               "piece-b.mid": {"parts": {"1": "vn1", "2": "vn2", "3": "va", "4": "vc", "5": "cb"}, "keep": [],
                               "bars": None}}
    (samples / "sketches").mkdir(parents=True)
    (samples / "sketches.json").write_text(json.dumps(entries), encoding="utf-8")
    pieces = {"piece-a.mid": strings(QUARTET) + [("Flute", 4, 73, [(0, 960, FLUTE)])], "piece-b.mid": strings(FIVE)}
    for name, entry in entries.items():
        (samples / name).write_bytes(midi_of(pieces[name]))
        for variant, sketch in sketches_of(parse_midi(midi_of(pieces[name])), entry).items():
            stem = f"{Path(name).stem}.{variant}"
            (samples / "sketches" / f"{stem}.mid").write_bytes(sketch.midi)
            (samples / "sketches" / f"{stem}.truth.json").write_text(
                json.dumps(truth_to_json(sketch, entry["parts"])), encoding="utf-8")
    return data, samples, splits


def perfect(doc, formation, divisi, fitted):
    """Knows whose each pitch is, and puts every note on a track of its instrument."""
    where = {f"{track.id}:{index}": OWNER[note.pitch] for track in doc.tracks for index, note in enumerate(track.notes)}
    return {id: frozenset((instrument,)) for id, instrument in where.items()}, where


def all_first_violin(doc, formation, divisi, fitted):
    where = {f"{track.id}:{index}": "vn1" for track in doc.tracks for index, _ in enumerate(track.notes)}
    return {id: frozenset(("vn1",)) for id in where}, where


def test_a_perfect_engine_scores_a_hundred(tmp_path):
    data, samples, splits = made_up(tmp_path)
    sheet, fits = score(data, samples, splits, Options(), perfect)
    assert fits is None
    assert {(row["set"], row["variant"]) for row in sheet["totals"]} == {
        (set, variant) for set in ("val", "test", "musicnet", "samples") for variant in ("one", "two", "human")}
    for row in sheet["rows"] + sheet["totals"]:
        assert row["accuracy"] == 100.0
        assert (row["precision"], row["recall"], row["f1"]) == (100.0, 100.0, 100.0)  # in percent
        assert row["jumps_per_1000"] == 0.0 and row["jumps"] == 0
        assert row["other_share"] == 0.0 and row["unplaced"] == 0
        assert row["true_links"] == row["guessed_links"] == row["both_links"] > 0


def test_the_card_has_a_row_for_every_group(tmp_path):
    data, samples, splits = made_up(tmp_path)
    sheet, _ = score(data, samples, splits, Options(set="val", variant="one"), perfect)
    assert [(row["set"], row["variant"], row["group"], row["works"], row["files"]) for row in sheet["rows"]] == [
        ("val", "one", "quartet", 1, 1), ("val", "one", "five", 1, 1)]
    assert [(row["set"], row["variant"], row["group"], row["works"], row["files"], row["notes"])
            for row in sheet["totals"]] == [
        ("val", "one", "all", 2, 2, 36)]
    lines = evaluate.table(sheet).splitlines()
    assert any(line.split()[:5] == ["val", "one", "quartet", "1", "1"] for line in lines)
    assert any(line.split()[:5] == ["val", "one", "five", "1", "1"] for line in lines)
    assert any(line.split()[:6] == ["val", "one", "all", "2", "2", "36"] for line in lines)
    # A third group for any other formation (here a trio, its viola dropped from a quartet).
    data, samples, splits = made_up(tmp_path / "trio", {**WORKS, "sq5": ("quartets", "val", {"vn1": 4, "vn2": 4,
                                                                                             "vc": 4})})
    sheet, _ = score(data, samples, splits, Options(set="val", variant="one"), perfect)
    assert [row["group"] for row in sheet["rows"]] == ["quartet", "five", "other"]
    assert [work["formation"] for work in sheet["works"] if work["id"] == "sq5"] == [["vn1", "vn2", "vc"]]


def test_rows_add_the_counts_of_their_works_not_their_percentages(tmp_path):
    big = {"vn1": 28, "vn2": 1, "va": 1, "vc": 1}  # 31 notes, 28 on the first violin
    data, samples, splits = made_up(tmp_path, {**WORKS, "sq6": ("quartets", "val", big)})
    sheet, _ = score(data, samples, splits, Options(set="val", variant="one"), all_first_violin)
    works = [work for work in sheet["works"] if work["group"] == "quartet"]
    assert [(work["id"], work["notes"], work["right"]) for work in works] == [("sq2", 16, 4), ("sq6", 31, 28)]
    (row,) = [row for row in sheet["rows"] if row["group"] == "quartet"]
    assert (row["works"], row["files"], row["notes"], row["right"]) == (2, 2, 47, 32)
    assert row["accuracy"] == 68.1  # 32 / 47, not the mean of 25.0 and 90.3
    true, guessed, both = (sum(work[key] for work in works) for key in ("true_links", "guessed_links", "both_links"))
    assert (row["true_links"], row["guessed_links"], row["both_links"]) == (true, guessed, both)
    precision, recall = both / guessed, both / true
    assert row["precision"] == round(100 * precision, 1) and row["recall"] == round(100 * recall, 1)
    assert row["f1"] == round(100 * 2 * precision * recall / (precision + recall), 1)
    assert row["jumps_per_1000"] == round(1000 * sum(work["jumps"] for work in works) / 47, 1)


def test_the_counts_of_a_work():
    # Four notes of one sketch track (times in milliseconds): two at 0, one at 480 that both parts play, one at 960.
    ticks = {"1:0": 0, "1:1": 0, "1:2": 480, "1:3": 960}
    tracks = {"1:0": ("a",), "1:1": ("b",), "1:2": ("a", "b"), "1:3": ("a",)}
    truth = {"1:0": frozenset({"vn1"}), "1:1": frozenset({"vc"}), "1:2": frozenset({"vn1", "vc"}),
             "1:3": frozenset({"vn1"})}
    guess = {"1:0": frozenset({"vn1"}), "1:1": frozenset({"other"}), "1:2": frozenset({"vc"}),
             "9:0": frozenset({"vn1"})}  # 1:3 unplaced; 9:0 is no note of the truth and does not count
    where = {"1:0": "t1", "1:1": "t3", "1:2": "t2", "9:0": "t1"}
    assert count(ticks, truth, tracks, guess, where) == {
        "notes": 4, "right": 2,
        "true_links": 3,  # a: 1:0-1:2, 1:2-1:3; b: 1:1-1:2
        "guessed_links": 0, "both_links": 0,  # every placed note on a track of its own
        "other": 1, "unplaced": 1,
        "jumps": 3,  # a: t1 to t2, t2 to its unplaced note; b: t3 to t2
    }
    where = {"1:0": "t1", "1:1": "t2", "1:2": "t2", "1:3": "t1"}
    counted = count(ticks, truth, tracks, {id: frozenset({"vn1"}) for id in where}, where)
    assert (counted["guessed_links"], counted["both_links"]) == (2, 1)  # 1:1-1:2 is b's; 1:0-1:3 passes over a's 1:2
    assert counted["right"] == 3 and counted["jumps"] == 2  # a goes to t2 and back


def test_notes_a_hand_strikes_together_are_counted_together():
    # A part's double stops, each struck by a hand a few milliseconds apart: two groups of two, so four links.
    times = {"1:0": 0, "1:1": 10, "1:2": 500, "1:3": 524}
    tracks = {id: ("a",) for id in times}
    truth = {id: frozenset({"vn1"}) for id in times}
    where = {id: "t1" for id in times}
    counted = count(times, truth, tracks, {id: frozenset({"vn1"}) for id in times}, where)
    assert (counted["true_links"], counted["guessed_links"], counted["both_links"]) == (4, 4, 4)
    struck_at_once = count({"1:0": 0, "1:1": 0, "1:2": 500, "1:3": 500}, truth, tracks,
                           {id: frozenset({"vn1"}) for id in times}, where)
    assert struck_at_once == counted
    # Thirty-one milliseconds apart is no longer together.
    apart = count({**times, "1:1": 31}, truth, tracks, {id: frozenset({"vn1"}) for id in times}, where)
    assert apart["true_links"] == 3


def test_a_shaken_sketch_has_the_links_of_the_sketch_it_was_shaken_from(tmp_path):
    # The first violin plays double stops; nothing is played in unison, so `human` differs from `one` by its times
    # alone. An engine that looks at pitch only places the same notes the same way in both.
    data, samples, splits = made_up(tmp_path)

    def with_a_second_note(notes):  # two semitones away, among the first violin's own pitches
        return notes + [(t, n, PITCH["vn1"] + (p - PITCH["vn1"] + 2) % 4) for t, n, p in notes]

    def split_parts(doc, formation, divisi, fitted):
        """By pitch alone, with bounds inside two parts: each double stop of the first violin on two tracks at once
        (78-79 on vn1, 76-77 on vn2), and the second violin's line moving from one track (69-70 on va) to another."""
        return ENGINES["zones"](doc, formation, divisi, (78, 71, 55))

    double_stops = [(name, channel, program, with_a_second_note(notes) if name == "vn1" else notes)
                    for name, channel, program, notes in strings(QUARTET)]
    (data / "parts" / "quartets" / "sq2.mid").write_bytes(midi_of(double_stops))
    for engine in (perfect, all_first_violin, split_parts):
        sheet, _ = score(data, samples, splits, Options(set="val"), engine)
        by_variant = {work["variant"]: work for work in sheet["works"] if work["id"] == "sq2"}
        assert by_variant["one"]["notes"] == 20
        for key in ("notes", "right", "true_links", "guessed_links", "both_links", "jumps"):
            assert by_variant["human"][key] == by_variant["one"][key], (engine.__name__, key)
    assert by_variant["one"]["jumps"] > 0  # split_parts: the second violin's line changes track


def test_the_engine_sees_only_the_sketch_tracks(tmp_path):
    data, samples, splits = made_up(tmp_path)
    seen = []

    def watching(doc, formation, divisi, fitted):
        seen.append((tuple(track.name for track in doc.tracks), formation, divisi, fitted))
        return perfect(doc, formation, divisi, fitted)  # it would fail on the flute's pitch

    sheet, _ = score(data, samples, splits, Options(set="samples", divisi=2), watching)
    assert sorted(set(seen)) == [
        (("Sketch",), ("vn1", "vn2", "va", "vc"), 2, None), (("Sketch",), ("vn1", "vn2", "va", "vc", "cb"), 2, None),
        (("Sketch upper", "Sketch lower"), ("vn1", "vn2", "va", "vc"), 2, None),
        (("Sketch upper", "Sketch lower"), ("vn1", "vn2", "va", "vc", "cb"), 2, None)]
    assert [(work["id"], work["variant"], work["group"]) for work in sheet["works"]] == [
        ("piece-a", "one", "quartet"), ("piece-b", "one", "five"), ("piece-a", "two", "quartet"),
        ("piece-b", "two", "five"), ("piece-a", "human", "quartet"), ("piece-b", "human", "five")]


def train_examples(data, ids):
    for id in ids:
        work = next(work for work in read_index(data / "parts") if work.id == id)
        doc, parts = load(data / "parts", work)
        for track in doc.tracks:
            yield from ((note.pitch, frozenset((parts[track.id],))) for note in track.notes)


def test_zones_are_fitted_on_training_only(tmp_path):
    data, samples, splits = made_up(tmp_path)
    _, fits = score(data, samples, splits, Options(), ENGINES["zones"], fitting=FITTED["zones"])
    quartet, five = ("vn1", "vn2", "va", "vc"), ("vn1", "vn2", "va", "vc", "cb")
    assert fits == [
        {"formation": list(quartet), "bounds": list(fit_zones(train_examples(data, ["sq1"]), quartet)),
         "from": "train", "works": 1, "notes": 16},
        {"formation": list(five), "bounds": list(fit_zones(train_examples(data, ["or1"]), five)),
         "from": "train", "works": 1, "notes": 20}]
    # Every work that is not training played an octave lower, and its sketches made again: the bounds stay.
    for id, (corpus, where, counts) in WORKS.items():
        if where != "train":
            (data / "parts" / corpus / f"{id}.mid").write_bytes(midi_of(
                [(name, channel, program, [(t, n, p - 12) for t, n, p in notes])
                 for name, channel, program, notes in strings(counts)]))
    for stored in (data / "sketches").rglob("*"):
        if stored.is_file():
            stored.unlink()
    assert score(data, samples, splits, Options(), ENGINES["zones"], fitting=FITTED["zones"])[1] == fits
    # A training work played otherwise moves them.
    (data / "parts" / "quartets" / "sq1.mid").write_bytes(midi_of(
        [(name, channel, program, [(t, n, p - 12 * (name == "vn2")) for t, n, p in notes])
         for name, channel, program, notes in strings(QUARTET)]))
    assert score(data, samples, splits, Options(), ENGINES["zones"], fitting=FITTED["zones"])[1][0] != fits[0]


def test_a_formation_training_does_not_hold_takes_the_default_bounds(tmp_path):
    data, samples, splits = made_up(tmp_path, {**WORKS, "sq5": ("quartets", "val", {"vn1": 4, "va": 4, "vc": 4})})
    _, fits = score(data, samples, splits, Options(set="val", variant="one"), ENGINES["zones"],
                    fitting=FITTED["zones"])
    assert [fit["formation"] for fit in fits] == [["vn1", "vn2", "va", "vc"], ["vn1", "vn2", "va", "vc", "cb"],
                                                  ["vn1", "va", "vc"]]  # in the order of the instruments
    assert fits[2] == {"formation": ["vn1", "va", "vc"], "bounds": list(default_bounds(("vn1", "va", "vc"))),
                       "from": "default", "works": 0, "notes": 0}


def files_under(folder):
    return {path.relative_to(folder).as_posix(): path.read_bytes() for path in folder.rglob("*") if path.is_file()}


def put_splits(tmp_path, splits) -> Path:
    file = tmp_path / "splits.json"
    file.write_text(json.dumps({"rule": "made up", "test_composers": [], "works": splits}), encoding="utf-8")
    return file


def test_the_same_run_gives_the_same_file(tmp_path):
    data, samples, splits = made_up(tmp_path)
    folders = dict(data_dir=data, samples_dir=samples, splits_file=put_splits(tmp_path, splits),
                   runs_dir=tmp_path / "runs")
    for engine in ("deal", "zones"):
        run(engine, Options(), **folders)  # the first makes the sketches, the second reads them
    first = files_under(tmp_path / "runs")
    assert sorted(first) == ["deal.json", "zones-fitted.json", "zones.json"]
    for engine in ("deal", "zones"):
        run(engine, Options(), **folders)
    assert files_under(tmp_path / "runs") == first
    sheet = json.loads(first["deal.json"])
    assert list(sheet) == ["engine", "engine_code", "separate_engine", "options", "units", "rows", "totals", "works"]
    assert list(json.loads(first["zones.json"]))[:3] == ["engine", "engine_code", "options"]
    assert sheet["options"] == {"set": "all", "variant": "all", "divisi": 1, "drop": [], "limit": None}
    assert list(sheet["works"][0]) == ["id", "work", "set", "variant", "formation", "group", "notes", "right",
                                       "true_links", "guessed_links", "both_links", "other", "unplaced", "jumps"]
    assert [list(row)[:5] for row in sheet["rows"][:1]] == [["set", "variant", "group", "works", "files"]]
    assert first["deal.json"].endswith(b"}\n") and b"\r" not in first["deal.json"]


def test_a_run_with_other_options_writes_a_file_of_its_own(tmp_path):
    assert file_name("deal", Options()) == "deal.json"
    assert file_name("zones", Options(), fitted=True) == "zones-fitted.json"
    options = Options(set="val", variant="one", divisi=2, drop=("vn2", "va"), limit=1)
    assert file_name("deal", options) == "deal.set-val.variant-one.divisi-2.drop-vn2-va.limit-1.json"
    assert file_name("zones", Options(drop=("vn2",)), fitted=True) == "zones-fitted.drop-vn2.json"
    data, samples, splits = made_up(tmp_path)
    folders = dict(data_dir=data, samples_dir=samples, splits_file=put_splits(tmp_path, splits),
                   runs_dir=tmp_path / "runs")
    run("zones", Options(variant="two", drop=("vn2",)), **folders)
    written = files_under(tmp_path / "runs")
    assert sorted(written) == ["zones-fitted.variant-two.drop-vn2.json", "zones.variant-two.drop-vn2.json"]
    assert json.loads(written["zones.variant-two.drop-vn2.json"])["options"] == {
        "set": "all", "variant": "two", "divisi": 1, "drop": ["vn2"], "limit": None}


def test_limit_takes_the_first_works_of_each_set_and_drop_takes_an_instrument_out(tmp_path):
    data, samples, splits = made_up(tmp_path, {**WORKS, "sq0": ("quartets", "train", QUARTET),
                                               "mn0": ("musicnet", None, QUARTET)})
    sheet, fits = score(data, samples, splits, Options(variant="one", drop=("vn2",), limit=1), ENGINES["zones"],
                        fitting=FITTED["zones"])
    assert [(work["set"], work["id"], work["formation"], work["group"]) for work in sheet["works"]] == [
        ("val", "or2", ["vn1", "va", "vc", "cb"], "five"), ("test", "sq3", ["vn1", "va", "vc"], "other"),
        ("musicnet", "mn0", ["vn1", "va", "vc"], "other"), ("samples", "piece-a", ["vn1", "va", "vc"], "other")]
    assert all(work["notes"] == 12 for work in sheet["works"][1:])  # the second violin's four notes left out
    # Training is not limited, and loses the second violin too.
    assert [(fit["formation"], fit["works"], fit["notes"]) for fit in fits] == [
        (["vn1", "va", "vc"], 2, 24), (["vn1", "va", "vc", "cb"], 1, 16)]
    # A test piece's sketch without an instrument is made from the piece, as its entry says, beside the corpora's.
    assert sorted(path.name for path in (data / "sketches" / "samples").iterdir()) == [
        "piece-a.one.drop-vn2.made.json", "piece-a.one.drop-vn2.mid", "piece-a.one.drop-vn2.truth.json"]
    # Training can be scored too, and is no part of "all".
    sheet, _ = score(data, samples, splits, Options(set="train", variant="one"), perfect)
    assert [work["id"] for work in sheet["works"]] == ["or1", "sq0", "sq1"]


def test_the_default_variants_are_named_once():
    # What --variant all scores, the sketches samples/ keeps of a test piece and what the rules are fitted on.
    import fit_rules
    assert DEFAULT_VARIANTS == ("one", "two", "human")
    assert Options().variants == DEFAULT_VARIANTS and fit_rules.FITTED_ON == DEFAULT_VARIANTS
    assert not hasattr(evaluate, "ALL_VARIANTS") and not hasattr(evaluate, "SAMPLE_VARIANTS")


def test_the_played_variant_is_scored_only_when_named(tmp_path):
    # "all" is the three variants it always was; the sketch shaken with a player's overlaps only when asked for.
    assert Options().variants == ("one", "two", "human")
    assert Options(variant="played").variants == ("played",)
    data, samples, splits = made_up(tmp_path)
    sheet, _ = score(data, samples, splits, Options(variant="played"), perfect)
    assert [(work["set"], work["id"], work["variant"]) for work in sheet["works"]] == [
        ("val", "or2", "played"), ("val", "sq2", "played"), ("test", "sq3", "played"), ("musicnet", "mn1", "played"),
        ("samples", "piece-a", "played"), ("samples", "piece-b", "played")]
    assert all(row["accuracy"] == 100.0 for row in sheet["totals"])
    assert sorted(path.name for path in (data / "sketches" / "quartets").iterdir()) == [
        "sq2.played.made.json", "sq2.played.mid", "sq2.played.truth.json", "sq3.played.made.json", "sq3.played.mid",
        "sq3.played.truth.json"]
    # A test piece's played sketch is made from the piece as its entry says and kept beside the corpora's.
    kept = data / "sketches" / "samples"
    assert sorted(path.name for path in kept.iterdir()) == [
        "piece-a.played.made.json", "piece-a.played.mid", "piece-a.played.truth.json", "piece-b.played.made.json",
        "piece-b.played.mid", "piece-b.played.truth.json"]
    record = json.loads((kept / "piece-a.played.made.json").read_text(encoding="utf-8"))
    assert record["settings"] == {"layout": "one", "human": 1, "overlaps": "played", "drop": [], "keep": ["5"],
                                  "bars": None}
    assert [track.name for track in parse_midi((kept / "piece-a.played.mid").read_bytes()).tracks] == ["Sketch",
                                                                                                         "Flute"]
    assert file_name("deal", Options(set="val", variant="played")) == "deal.set-val.variant-played.json"
    folders = dict(data_dir=data, samples_dir=samples, splits_file=put_splits(tmp_path, splits),
                   runs_dir=tmp_path / "runs")
    assert main(["--engine", "deal", "--set", "test", "--variant", "played"], **folders) == 0
    assert json.loads((tmp_path / "runs" / "deal.set-test.variant-played.json").read_bytes())["options"]["variant"] \
        == "played"


def test_a_test_pieces_sketch_without_an_instrument_is_made_again_when_its_entry_changes(tmp_path):
    data, samples, splits = made_up(tmp_path)
    options = Options(set="samples", variant="one", drop=("vn2",))
    score(data, samples, splits, options, perfect)
    kept = data / "sketches" / "samples" / "piece-a.one.drop-vn2.mid"
    assert [track.name for track in parse_midi(kept.read_bytes()).tracks] == ["Sketch", "Flute"]
    entries = json.loads((samples / "sketches.json").read_text(encoding="utf-8"))
    entries["piece-a.mid"]["keep"] = []  # the flute no longer kept beside the sketch
    (samples / "sketches.json").write_text(json.dumps(entries), encoding="utf-8")
    score(data, samples, splits, options, perfect)
    assert [track.name for track in parse_midi(kept.read_bytes()).tracks] == ["Sketch"]
    record = json.loads((data / "sketches" / "samples" / "piece-a.one.drop-vn2.made.json").read_text(encoding="utf-8"))
    assert record["settings"] == {"layout": "one", "human": None, "drop": ["vn2"], "keep": [], "bars": None}


def test_a_work_of_several_files_is_one_work(tmp_path):
    # Two movements of one work in val: one work, two files.
    data, samples, splits = made_up(tmp_path, {**WORKS, "sq7": ("quartets", "val", QUARTET)})
    works = [dataclasses.replace(work, work=work.work.replace("sq7", "sq2")) for work in read_index(data / "parts")]
    write_index(data / "parts", works)
    sheet, _ = score(data, samples, splits, Options(variant="one"), perfect)
    by_group = {(row["set"], row["group"]): (row["works"], row["files"]) for row in sheet["rows"]}
    assert by_group[("val", "quartet")] == (1, 2) and by_group[("val", "five")] == (1, 1)
    assert [(row["set"], row["works"], row["files"]) for row in sheet["totals"]] == [
        ("val", 2, 3), ("test", 1, 1), ("musicnet", 1, 1), ("samples", 2, 2)]
    assert {work["id"]: work["work"] for work in sheet["works"]} == {
        "or2": "orchestra/or2", "sq2": "quartets/sq2", "sq7": "quartets/sq2", "sq3": "quartets/sq3",
        "mn1": "musicnet/mn1", "piece-a": "piece-a", "piece-b": "piece-b"}  # a test piece is a work of its own
    assert "movements" in evaluate.table(sheet).splitlines()[0]


def test_a_split_that_does_not_fit_the_index_is_refused(tmp_path):
    data, samples, splits = made_up(tmp_path)
    del splits["sq3"]
    with pytest.raises(Incomplete, match="not all fetched or converted.*not in the split: sq3") as raised:
        score(data, samples, splits, Options(), perfect)
    assert "make_splits" not in str(raised.value)


def without_the_index(data, splits_file):
    (data / "parts" / "index.json").unlink()


def without_the_split(data, splits_file):
    splits_file.unlink()


def without_a_parts_file(data, splits_file):
    (data / "parts" / "quartets" / "sq3.mid").unlink()


def with_a_split_that_does_not_fit(data, splits_file):
    frozen = json.loads(splits_file.read_text(encoding="utf-8"))
    del frozen["works"]["sq3"]
    splits_file.write_text(json.dumps(frozen), encoding="utf-8")


@pytest.mark.parametrize("break_it, says", [
    (without_the_index, "There are no parts files"), (without_the_split, "There is no splits.json"),
    (without_a_parts_file, "quartets/sq3.mid"), (with_a_split_that_does_not_fit, "not in the split: sq3")])
def test_the_command_ends_with_a_sentence_when_the_data_is_not_all_there(tmp_path, capsys, break_it, says):
    data, samples, splits = made_up(tmp_path)
    splits_file = put_splits(tmp_path, splits)
    break_it(data, splits_file)
    assert main(["--engine", "deal"], data_dir=data, samples_dir=samples, splits_file=splits_file,
                runs_dir=tmp_path / "runs") == 1
    said = capsys.readouterr().out
    assert says in said and "make_splits" not in said
    assert not (tmp_path / "runs").exists()


def test_the_table_says_what_its_numbers_are(tmp_path):
    data, samples, splits = made_up(tmp_path)
    sheet, _ = score(data, samples, splits, Options(set="musicnet", variant="one"), perfect)
    text = evaluate.table(sheet)
    assert "%" in text.splitlines()[0] and "1,000" in text.splitlines()[0]
    assert any(line.split() == ["musicnet", "one", "quartet", "1", "1", "16", "100.0", "100.0", "100.0", "100.0", "0.0",
                                "0.0"] for line in text.splitlines())


def test_an_unknown_engine_is_refused(capsys):
    with pytest.raises(SystemExit) as raised:
        main(["--engine", "nope"])
    assert raised.value.code == 2
    said = capsys.readouterr().err
    assert "nope" in said and "deal" in said and "rules" in said and "zones" in said


def stamp(*files):
    digest = hashlib.sha256()
    for name, data in files:
        digest.update(f"{name}\0{len(data)}\0".encode("utf-8"))
        digest.update(data)
    return digest.hexdigest()


PROGRAM_FILES = ("instruments.py", "midi_io.py", "notes.py", "project.py", "tempo.py")  # by name


def test_the_code_of_an_engine_covers_every_file_of_the_program_it_runs_and_the_weights(tmp_path):
    package, baselines, models = tmp_path / "strings_separator", tmp_path / "baselines.py", tmp_path / "models"
    separate = package / "separate"
    (separate / "__pycache__").mkdir(parents=True)
    (separate / "prepare.py").write_bytes(b"two")
    (separate / "deal.py").write_bytes(b"one")
    (separate / "rules.json").write_bytes(b'{"weights": {}}')
    (separate / "__pycache__" / "deal.cpython-312.pyc").write_bytes(b"compiled")
    for name in PROGRAM_FILES:
        (package / name).write_bytes(name.encode())
    (package / "server.py").write_bytes(b"serves the page")  # no engine runs it
    baselines.write_bytes(b"three")
    models.mkdir()
    (models / "separator.onnx").write_bytes(b"four")
    (models / "separator.json").write_bytes(b"{}")

    def code(engine):
        return engine_code(engine, package_dir=package, baselines_file=baselines, models_dir=models)

    assert code("deal") == code("rules") == stamp(
        ("separate/deal.py", b"one"), ("separate/prepare.py", b"two"), ("separate/rules.json", b'{"weights": {}}'),
        *((name, name.encode()) for name in PROGRAM_FILES), ("models/separator.json", b"{}"),
        ("models/separator.onnx", b"four"), ("lab/baselines.py", b"three"))
    assert code("zones") == stamp(("lab/baselines.py", b"three"))
    # What the engines do not run changes no code: compiled files, other modules, and the passing file a writer of
    # rules.json leaves when it is cut short.
    before = {engine: code(engine) for engine in ("deal", "rules", "zones")}
    (separate / "__pycache__" / "deal.cpython-312.pyc").write_bytes(b"compiled again")
    (package / "server.py").write_bytes(b"serves the page otherwise")
    (separate / "rules.json.partial").write_bytes(b'{"weights": {"cut": "short"}}')
    assert {engine: code(engine) for engine in before} == before
    # Every file the program's engines run, and the weights, change the code of those engines only.
    for touched in [separate / "prepare.py", separate / "rules.json", *(package / name for name in PROGRAM_FILES),
                    models / "separator.onnx", models / "separator.json"]:
        touched.write_bytes(touched.read_bytes() + b" ")
        after = {engine: code(engine) for engine in before}
        assert after["deal"] != before["deal"] and after["rules"] == after["deal"], touched.name
        assert after["zones"] == before["zones"], touched.name
        before = after
    (baselines).write_bytes(b"three again")
    assert all(code(engine) != before[engine] for engine in before)


def test_the_engine_code_changes_when_the_model_file_changes(tmp_path):
    # The program's model (models/, the program reads it) is part of the code of every engine that runs the program;
    # with no models folder there is nothing of it to hash.
    package, baselines, models = tmp_path / "strings_separator", tmp_path / "baselines.py", tmp_path / "models"
    (package / "separate").mkdir(parents=True)
    (package / "separate" / "decode.py").write_bytes(b"one")
    for name in PROGRAM_FILES:
        (package / name).write_bytes(name.encode())
    baselines.write_bytes(b"two")

    def code(engine="rules"):
        return engine_code(engine, package_dir=package, baselines_file=baselines, models_dir=models)

    without = code()
    models.mkdir()
    (models / "separator.onnx").write_bytes(b"trained")
    (models / "separator.json").write_bytes(b'{"features_version": 1}')
    trained = code()
    assert trained != without
    (models / "separator.onnx").write_bytes(b"trained again")
    assert code() != trained and code() == code("deal")
    assert code("zones") == stamp(("lab/baselines.py", b"two"))
    # The default is the repository's own models folder.
    assert engine_code("rules") == engine_code("rules", models_dir=evaluate.HERE.parent / "models")
    assert evaluate.MODELS == evaluate.HERE.parent / "models"


def test_hints_fix_a_seeded_share_of_the_notes_on_their_true_tracks_and_score_the_rest_only(tmp_path):
    # The second violin plays the first violin's line in unison: each of its notes is of both instruments.
    data, samples, splits = made_up(tmp_path)
    (data / "parts" / "quartets" / "sq2.mid").write_bytes(midi_of(
        [(name, channel, program, [(t, n, p + (PITCH["vn1"] - PITCH["vn2"]) * (name == "vn2")) for t, n, p in notes])
         for name, channel, program, notes in strings(QUARTET)]))
    given = []

    def hinted(doc, formation, divisi, fitted, *, hints=None):
        """Every note on the first violin, but a hinted note on the instrument of its hint."""
        given.append(dict(hints))
        guess, where = all_first_violin(doc, formation, divisi, fitted)
        for id, instrument in hints.items():
            guess[id], where[id] = frozenset((instrument,)), instrument
        return guess, where

    options = Options(set="val", hints=25)
    sheet, _ = score(data, samples, splits, options, hinted)
    plain, _ = score(data, samples, splits, dataclasses.replace(options, hints=0), all_first_violin)
    sketches = [(work["id"], work["variant"]) for work in sheet["works"]]
    assert [(work["id"], work["variant"]) for work in plain["works"]] == sketches
    by_sketch = dict(zip([(id, variant) for id in ("or2", "sq2") for variant in ("one", "two", "human")], given))
    for work, without in zip(sheet["works"], plain["works"]):
        hints = by_sketch[work["id"], work["variant"]]
        notes = without["notes"]
        assert len(hints) == work["fixed"] == round(25 / 100 * notes)
        assert work["notes"] == notes - len(hints)  # accuracy is of the notes not fixed...
        assert work["right"] == without["right"] - sum(1 for id in hints if hints[id] == "vn1")
        for key in ("true_links", "other", "unplaced"):  # ...the other counts of every note
            assert work[key] == without[key]
    # Each hint is the first of the note's true instruments in the order of the formation: here vn1 for the unison.
    doc, truth, _ = evaluate.sketch_of(data, next(w for w in read_index(data / "parts") if w.id == "sq2"),
                                       layout="one")
    hints, formation = by_sketch["sq2", "one"], tuple(QUARTET)
    assert sum(len(played) == 2 for played in truth.values()) == 4
    assert set(hints) <= set(truth) and all(hints[id] == min(truth[id], key=formation.index) for id in hints)
    both = {"1:0": frozenset({"vn2", "vn1"}), "1:1": frozenset({"vc", "va"})}
    assert evaluate.hints_for("x", "one", 50, both, formation) in ({"1:0": "vn1"}, {"1:1": "va"})
    # The choice is seeded by the sketch, its variant and the share: the same run chooses the same notes.
    assert evaluate.hints_for("sq2", "one", 25, truth, formation) == hints
    chosen = random.Random(int.from_bytes(hashlib.sha256("sq2\0one\x0025".encode()).digest(), "big")).sample(
        sorted(truth), round(25 / 100 * len(truth)))
    assert set(hints) == set(chosen)
    assert set(evaluate.hints_for("sq2", "human", 25, truth, formation)) != set(hints)
    assert set(evaluate.hints_for("sq2", "one", 50, truth, formation)) != set(hints)
    assert evaluate.hints_for("sq2", "one", 0, truth, formation) == {}
    # The sheet says so, and is written to a file of its own.
    assert sheet["options"]["hints"] == 25 and "hints" not in plain["options"]
    assert "25% of the notes" in sheet["units"] and "hints" not in plain["units"]
    assert file_name("deal", options) == "deal.set-val.hints-25.json"
    assert file_name("deal", Options(hints=2.5)) == "deal.hints-2.5.json"
    assert "hints 25%" in evaluate.table(sheet).splitlines()[1]


def test_only_the_engines_that_run_the_program_take_hints(tmp_path, capsys):
    for wrong in (-1, 50.5):
        with pytest.raises(ValueError, match="hints"):
            Options(hints=wrong)
    data, samples, splits = made_up(tmp_path)
    folders = dict(data_dir=data, samples_dir=samples, splits_file=put_splits(tmp_path, splits),
                   runs_dir=tmp_path / "runs")
    with pytest.raises(ValueError, match="hints"):
        run("zones", Options(set="val", hints=2), **folders)
    with pytest.raises(SystemExit) as raised:
        main(["--engine", "zones", "--hints", "2"], **folders)
    assert raised.value.code == 2 and "deal" in capsys.readouterr().err
    assert main(["--engine", "deal", "--set", "val", "--variant", "one", "--hints", "50"], **folders) == 0
    written = json.loads((tmp_path / "runs" / "deal.set-val.variant-one.hints-50.json").read_bytes())
    assert written["options"]["hints"] == 50
    assert [(work["id"], work["notes"], work["fixed"]) for work in written["works"]] == [("or2", 10, 10),
                                                                                          ("sq2", 8, 8)]
    assert sorted(file.name for file in (tmp_path / "runs").iterdir()) == ["deal.set-val.variant-one.hints-50.json"]


def test_a_result_file_carries_the_code_of_its_engine_and_its_table_shows_it(tmp_path):
    data, samples, splits = made_up(tmp_path)
    folders = dict(data_dir=data, samples_dir=samples, splits_file=put_splits(tmp_path, splits),
                   runs_dir=tmp_path / "runs")
    options = Options(set="musicnet", variant="one")
    tables = {engine: run(engine, options, **folders) for engine in ("deal", "rules", "zones")}
    written = {name: json.loads(data) for name, data in files_under(tmp_path / "runs").items()}
    deal, zones = written["deal.set-musicnet.variant-one.json"], written["zones.set-musicnet.variant-one.json"]
    rules = written["rules.set-musicnet.variant-one.json"]
    assert deal["engine_code"] == engine_code("deal") != engine_code("zones") == zones["engine_code"]
    assert rules["engine_code"] == engine_code("rules") == engine_code("deal")  # the same files: the program's
    assert written["zones-fitted.set-musicnet.variant-one.json"]["engine_code"] == engine_code("zones")
    assert deal["separate_engine"] == "deal" and rules["separate_engine"] == "rules" and "separate_engine" not in zones
    assert tables["deal"].splitlines()[1].startswith(f"deal (separate: deal; code {engine_code('deal')[:12]}): set ")
    assert tables["rules"].splitlines()[1].startswith(
        f"rules (separate: rules; code {engine_code('rules')[:12]}): set ")
    assert tables["zones"].splitlines()[1].startswith(f"zones (code {engine_code('zones')[:12]}): set ")


def test_when_notes_begin_is_in_milliseconds_through_the_changes_of_tempo():
    # 96 ticks a quarter (a tick is 5.2 ms at 120), 120 a minute and then 60 from tick 192
    file = mido.MidiFile(type=1, ticks_per_beat=96)
    file.tracks.append(mido.MidiTrack([mido.MetaMessage("set_tempo", tempo=500_000),
                                       mido.MetaMessage("set_tempo", tempo=1_000_000, time=192)]))
    track, now = mido.MidiTrack(), 0
    for tick in (0, 1, 96, 192, 250, 288):
        track.append(mido.Message("note_on", note=60, velocity=80, time=tick - now))
        track.append(mido.Message("note_off", note=60, velocity=0, time=1))
        now = tick + 1
    file.tracks.append(track)
    out = io.BytesIO()
    file.save(file=out)
    doc = parse_midi(out.getvalue())
    times = times_of(doc)
    assert sorted(times.values()) == pytest.approx([0, 500 / 96, 500, 1000, 1000 + 58 * 1000 / 96, 2000])


def test_the_network_alone_is_given_its_weights_and_its_sheet_is_named_by_them(tmp_path, capsys):
    assert file_name("net", Options(set="val", variant="played"), model="first") == \
        "net-first.set-val.variant-played.json"
    assert file_name("net", Options(), model="first") == "net-first.json"
    data, samples, splits = made_up(tmp_path)
    folders = dict(data_dir=data, samples_dir=samples, splits_file=put_splits(tmp_path, splits),
                   runs_dir=tmp_path / "runs")
    with pytest.raises(SystemExit) as raised:
        main(["--engine", "net", "--set", "val"], **folders)
    assert raised.value.code == 2 and "--model" in capsys.readouterr().err
    with pytest.raises(SystemExit) as raised:
        main(["--engine", "deal", "--model", str(tmp_path / "best.pt")], **folders)
    assert raised.value.code == 2 and "--model" in capsys.readouterr().err
    with pytest.raises(SystemExit) as raised:
        main(["--engine", "rules", "--device", "cpu"], **folders)
    assert raised.value.code == 2 and "--device" in capsys.readouterr().err
    with pytest.raises(ValueError, match="model"):
        run("net", Options(set="val"), **folders)
    with pytest.raises(ValueError, match="model"):
        run("deal", Options(set="val"), model=tmp_path / "best.pt", **folders)
    assert not (tmp_path / "runs").exists()


def test_the_code_of_the_network_alone_covers_the_program_it_reads_its_module_and_its_weights(tmp_path):
    package, baselines, network, weights = (tmp_path / "strings_separator", tmp_path / "baselines.py",
                                            tmp_path / "net.py", tmp_path / "best.pt")
    (package / "separate").mkdir(parents=True)
    (package / "separate" / "features.py").write_bytes(b"two")
    for name in PROGRAM_FILES:
        (package / name).write_bytes(name.encode())
    baselines.write_bytes(b"three")
    network.write_bytes(b"four")
    weights.write_bytes(b"weights")

    def code():
        return engine_code("net", package_dir=package, baselines_file=baselines, net_file=network, model=weights)

    assert code() == stamp(("separate/features.py", b"two"), *((name, name.encode()) for name in PROGRAM_FILES),
                           ("lab/baselines.py", b"three"), ("lab/net.py", b"four"), ("model", b"weights"))
    before = code()
    weights.write_bytes(b"trained again")
    assert code() != before
    with pytest.raises(ValueError, match="model"):
        engine_code("net", package_dir=package, baselines_file=baselines, net_file=network)


def test_the_network_alone_without_pytorch_ends_with_a_sentence_that_says_how_to_run_it(tmp_path, capsys,
                                                                                       monkeypatch):
    data, samples, splits = made_up(tmp_path)
    monkeypatch.setitem(sys.modules, "lab.net", None)  # as in the research environment without the train group
    assert main(["--engine", "net", "--set", "val", "--model", str(tmp_path / "best.pt")], data_dir=data,
                samples_dir=samples, splits_file=put_splits(tmp_path, splits), runs_dir=tmp_path / "runs") == 1
    said = capsys.readouterr().out
    assert "uv run --group train python evaluate.py --engine net" in said
    assert not (tmp_path / "runs").exists()
